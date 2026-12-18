"""Read one file from an https address that a study's owner saved (account group D, step D1). No page, no database.

The reader is careful because the address comes from a person and the answer from a host we do not control:
- the address is checked before any lookup (https, port 443, a public host name, the optional allow-list);
- the host name is looked up once, every answer must be a public address, and the connection goes to the checked
  address (a second DNS answer cannot move it); the certificate is checked against the host name;
- one deadline covers every step: connecting, the TLS handshake, the headers and the body, because every received
  byte passes CheckedReader (a host that sends one byte at a time cannot hold a server thread);
- at most `max_bytes` are taken, no compressed answer is accepted, and a cut-off file is refused;
- at most 3 redirects, each checked again by the same rules (with a longer limit for signed addresses).

Every refusal is one plain sentence (FetchRefused.sentence) that names at most a host name, never the address,
because members see these sentences and an address can hold a secret in its path or query. Python's own
http.client is used over our own socket instead of requests or urllib3: those look names up again, follow
redirects, read proxy settings, and cannot hold one deadline over the headers.

Known limits: the DNS lookup has no time limit of its own; a file that is read while it is still being written can
look complete (publish it by renaming); there is no way out through a proxy.
"""

import hashlib
import http.client
import io
import ipaddress
import logging
import re
import socket
import ssl
import time
from collections import namedtuple
from urllib.parse import urldefrag, urljoin, urlsplit

import requests

from genomics.surveillance_overview import address_issue
from studies.config import FETCH_MAX_BYTES

LOGGER = logging.getLogger(__name__)

SAVED_LIMIT = 500  # characters of a saved address
REDIRECT_LIMIT = 8_000  # characters of an address a host redirects to (signed download addresses are long)
MOST_REDIRECTS = 3
REDIRECTS = (301, 302, 303, 307, 308)
HEADER_ROOM = 1024 * 1024  # bytes allowed beyond the file itself, for headers and chunk marks
PIECE = 64 * 1024
USER_AGENT = "study-source-reader/1.0"  # generic: no name of the project, no address of the server
# A host name of letters, digits, "-" and "_", with a dot, whose last label starts with a letter: this refuses
# IP numbers, "localhost", "%" and a dot at the end before anything is looked up.
HOST_NAME = re.compile(r"^[a-z0-9_-]+(\.[a-z0-9_-]+)*\.[a-z][a-z0-9-]*$")

# Networks never contacted, besides every address that Python does not call global or calls reserved: Python's
# is_global alone accepts a few local or special ones (for example ::7f00:1, 192.0.0.8, fec0::1, 224.0.0.1,
# 64:ff9b::7f00:1, 2002:7f00:1::1) and the IPv6 ranges that are handed out to nobody (for example 5f00::1, which
# is_reserved names). The last two networks are an old relay range and addresses for documents. IPv4-mapped IPv6
# addresses are refused as they are, so nothing is unpacked.
BLOCKED = [ipaddress.ip_network(name) for name in (
    "0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 192.0.0.0/24 192.0.2.0/24 "
    "192.168.0.0/16 198.18.0.0/15 198.51.100.0/24 203.0.113.0/24 224.0.0.0/4 240.0.0.0/4 ::/96 ::ffff:0:0/96 "
    "::ffff:0:0:0/96 64:ff9b::/96 64:ff9b:1::/48 2001::/32 2001:db8::/32 2002::/16 fc00::/7 fe80::/10 fec0::/10 "
    "ff00::/8 192.88.99.0/24 3fff::/20").split()]

BAD_ADDRESS = ("The address must be a complete https address of a file, without spaces, a user name or a "
               "password.")
TOO_LARGE = f"This source is larger than {FETCH_MAX_BYTES // (1024 * 1024)} MB in total, so it was not read."

Fetched = namedtuple("Fetched", "content sha256")


class FetchRefused(Exception):
    """The file was not read; `sentence` says why in words a member may see."""

    def __init__(self, sentence):
        super().__init__(sentence)
        self.sentence = sentence


class TooLarge(FetchRefused):
    def __init__(self):
        super().__init__(TOO_LARGE)


def address_problem(address, allowed_hosts, limit=SAVED_LIMIT):
    """Why this address is not read, as a sentence, or None. Nothing is looked up here."""

    if len(address) > limit:
        return f"The address is longer than {limit:,} characters."
    if address_issue(address, limit=limit):
        return BAD_ADDRESS
    parts = urlsplit(address)
    if parts.port not in (None, 443):
        return f"Only the standard https port is used; remove :{parts.port} from the address."
    host = parts.hostname or ""
    if not host.isascii() or not HOST_NAME.match(host):
        return "The address must name a public host, such as files.example.org."
    if allowed_hosts and host not in allowed_hosts:
        return f"The host {host} is not on this server's list of allowed source hosts."
    return None


def is_blocked(ip):
    """Is this IP address (text) private, local, reserved or special, so that it is never contacted?"""

    address = ipaddress.ip_address(ip)
    return not address.is_global or address.is_reserved or any(address in network for network in BLOCKED)


def checked_addresses(host):
    """The host's addresses, looked up once: refused when any answer is blocked; IPv4 first, at most 3."""

    try:
        answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise FetchRefused(f"The host {host} could not be found.") from None
    ips = list(dict.fromkeys(answer[4][0] for answer in answers))
    if not ips:
        raise FetchRefused(f"The host {host} could not be found.")
    if any(is_blocked(ip) for ip in ips):
        raise FetchRefused(f"The host {host} has a private, local or reserved network address, so it is not "
                           "contacted.")
    return sorted(ips, key=lambda ip: ":" in ip)[:3]


def time_left(deadline, most):
    """Seconds for the next socket step: what is left of the deadline, at most `most`. A socket timeout of 0 would
    switch waiting off and a negative one is refused, so a used-up deadline raises TimeoutError instead."""

    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return min(most, left)


def connect(ip, host, deadline):
    """A TLS connection to the checked address `ip`, with the certificate checked against `host`."""

    raw = socket.create_connection((ip, 443), timeout=time_left(deadline, 5))
    try:
        raw.settimeout(time_left(deadline, 20))  # this limit covers the whole handshake
        context = ssl.create_default_context(cafile=requests.certs.where())
        return context.wrap_socket(raw, server_hostname=host, suppress_ragged_eofs=False)
    except BaseException:
        raw.close()
        raise


class CheckedReader(io.RawIOBase):
    """Every byte of the answer, headers and body, passes here: the deadline and the byte budget hold for all."""

    def __init__(self, sock, deadline, budget):
        super().__init__()
        self.sock, self.deadline, self.budget = sock, deadline, budget

    def readable(self):
        return True

    def readinto(self, target):
        self.sock.settimeout(time_left(self.deadline, 20))
        count = self.sock.recv_into(target)
        self.budget -= count
        if self.budget < 0:
            raise TooLarge()
        return count


class Wire:
    """The three methods of a socket that http.client uses. close does nothing: fetch closes the real socket."""

    def __init__(self, sock, deadline, budget):
        self.sock, self.deadline, self.budget = sock, deadline, budget

    def sendall(self, data):
        self.sock.settimeout(time_left(self.deadline, 20))
        self.sock.sendall(data)

    def makefile(self, mode):
        return io.BufferedReader(CheckedReader(self.sock, self.deadline, self.budget))

    def close(self):
        pass


def fetch(address, *, max_bytes, deadline, allowed_hosts=(), accept="*/*"):
    """Fetched(content, sha256) of the file at `address`, or FetchRefused. `deadline` is a time.monotonic() value
    by which everything must have arrived."""

    previous = None  # the host that redirected to `address`
    for hop in range(MOST_REDIRECTS + 1):
        try:  # the saved address and every redirect target pass the same rules, and one lookup each
            problem = address_problem(address, allowed_hosts, SAVED_LIMIT if previous is None else REDIRECT_LIMIT)
            if problem:
                raise FetchRefused(problem)
            host = urlsplit(address).hostname
            ips = checked_addresses(host)
        except FetchRefused as refusal:
            if previous is None:
                raise
            raise FetchRefused(f"{previous} redirected to an address that is not accepted. "
                               f"{refusal.sentence}") from None
        answer = read_once(address, host, ips, max_bytes, deadline, accept)
        if isinstance(answer, bytes):
            return Fetched(answer, hashlib.sha256(answer).hexdigest())
        if hop == MOST_REDIRECTS:
            raise FetchRefused(f"{host} redirected more than {MOST_REDIRECTS} times.")
        try:
            address, previous = urldefrag(urljoin(address, answer)).url, host
        except ValueError:  # a Location that is no address at all, for example "https://[::1/x"
            raise FetchRefused(f"{host} redirected to an address that is not accepted. {BAD_ADDRESS}") from None


def read_once(address, host, ips, max_bytes, deadline, accept):
    """One request to the checked addresses `ips`: the file's bytes, or the Location of a redirect (text)."""

    sock = None
    try:
        for ip in ips:  # the next checked address only when one cannot be reached
            try:
                sock = connect(ip, host, deadline)
                break
            except ssl.SSLError:
                raise
            except OSError:
                if ip == ips[-1]:
                    raise
        parts = urlsplit(address)
        target = requests.utils.requote_uri(parts.path + (f"?{parts.query}" if parts.query else ""))
        connection = http.client.HTTPSConnection(host, 443)
        connection.sock = Wire(sock, deadline, max_bytes + HEADER_ROOM)
        connection.request("GET", target, headers={"Host": host, "Accept-Encoding": "identity", "Accept": accept,
                                                   "Connection": "close", "User-Agent": USER_AGENT})
        response = connection.getresponse()
        if response.status in REDIRECTS and response.getheader("Location"):
            return response.getheader("Location")
        if response.status != 200:
            raise FetchRefused(f"{host} answered HTTP {response.status}.")
        lengths = response.headers.get_all("Content-Length") or []
        coding = response.getheader("Transfer-Encoding")
        if (len(set(lengths)) > 1 or not all(re.fullmatch("[0-9]+", length.strip()) for length in lengths)
                or (coding is not None and coding.strip().lower() != "chunked")):
            # Two lengths, a length that is no number, or a transfer coding besides "chunked": the true length is
            # unknown. http.client would read to the end of the connection and call the file complete, or take
            # the chunk marks for content.
            raise http.client.HTTPException("the length of the answer is not clear")
        if (response.getheader("Content-Encoding") or "identity").strip().lower() != "identity":
            raise FetchRefused(f"{host} sent a compressed answer that was not asked for.")
        if response.length is not None and response.length > max_bytes:
            raise TooLarge()
        content = read_body(response, host, max_bytes)
    except FetchRefused:
        raise
    except ssl.SSLCertVerificationError:
        raise FetchRefused(f"The certificate of {host} could not be verified.") from None
    except TimeoutError:
        raise FetchRefused(f"{host} did not send the file within the time limit.") from None
    except (OSError, http.client.HTTPException, ValueError) as error:
        LOGGER.info("A source file was not read: %s", type(error).__name__)  # never the address or the message
        raise FetchRefused(f"The connection to {host} failed.") from None
    finally:
        if sock is not None:
            sock.close()
    if not content:
        raise FetchRefused(f"{host} sent an empty file.")
    start = content[:200].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if start.startswith((b"<!doctype html", b"<html")):
        raise FetchRefused(f"{host} sent a web page, not a file. The link may need a sign-in, or it may be a page "
                           "about the file; use the address that downloads the file itself.")
    return content


def read_body(response, host, max_bytes):
    """The body in pieces, counted as it arrives; refused when cut off before its end."""

    cut = FetchRefused(f"The file from {host} was cut off before its end.")
    body = bytearray()
    try:
        while True:
            piece = response.read(PIECE)
            if not piece:
                break
            body += piece
            if len(body) > max_bytes:
                raise TooLarge()
    except (http.client.IncompleteRead, ssl.SSLEOFError):  # a chunk cut off; no proper end of the TLS stream
        raise cut from None
    if response.length not in (0, None):  # http.client does not raise when fewer bytes came than stated
        raise cut
    return bytes(body)
