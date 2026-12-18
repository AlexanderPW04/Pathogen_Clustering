"""The reader of a study's source file (studies/fetch.py, account group D, step D1).

No test uses the network. `connect` is patched to return one end of socket.socketpair(); a thread plays the
scripted answer of the host into the other end, so the real http.client and the real CheckedReader run. The DNS
lookup is patched too; the public addresses it answers are never contacted.
"""

import hashlib
import ipaddress
import logging
import os
import socket
import ssl
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as web  # noqa: E402
from studies import fetch  # noqa: E402
from studies.config import FETCH_MAX_BYTES  # noqa: E402

PUBLIC = "93.184.215.14"  # a public address, answered by the patched lookup and never contacted
FILE = b"Specimen_ID,Snapshot_Date\nSP-1,2026-12-01\n"
TOKEN = "s3cr3tT0k3n"
# The networks that are never contacted, written out here (PLAN section 4, and two added by the repair): taken from
# fetch.BLOCKED, the test would shrink with a network that was deleted there by mistake.
NETWORKS = ("0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 192.0.0.0/24 192.0.2.0/24 "
            "192.168.0.0/16 198.18.0.0/15 198.51.100.0/24 203.0.113.0/24 224.0.0.0/4 240.0.0.0/4 ::/96 ::ffff:0:0/96 "
            "::ffff:0:0:0/96 64:ff9b::/96 64:ff9b:1::/48 2001::/32 2001:db8::/32 2002::/16 fc00::/7 fe80::/10 "
            "fec0::/10 ff00::/8 192.88.99.0/24 3fff::/20").split()


def ok(body=FILE, headers=b""):
    return (b"HTTP/1.1 200 OK\r\nContent-Type: text/csv\r\nContent-Length: " + str(len(body)).encode() + b"\r\n"
            + headers + b"Connection: close\r\n\r\n" + body)


def moved(location, status=b"302 Found"):
    return b"HTTP/1.1 " + status + b"\r\nLocation: " + location.encode() + b"\r\nContent-Length: 0\r\n\r\n"


def lookup(*ips):
    """What socket.getaddrinfo answers for these addresses."""

    return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
            for ip in ips]


def drip(data, gap):
    def play(sock):
        for index in range(len(data)):
            sock.sendall(data[index:index + 1])
            time.sleep(gap)
    return play


class Host:
    """The scripted hosts: one answer per connection, in order. Records every connection and request."""

    def __init__(self, test, *answers):
        self.answers, self.calls, self.requests, self.threads, self.sent = list(answers), [], [], [], 0
        test.addCleanup(self.close)

    def connect(self, ip, host, deadline):
        self.calls.append((ip, host))
        ours, theirs = socket.socketpair()
        thread = threading.Thread(target=self.play, args=(theirs, self.answers.pop(0)), daemon=True)
        self.threads.append(thread)
        thread.start()
        return ours

    def play(self, sock, answer):
        try:
            sock.settimeout(20)
            request = b""
            while b"\r\n\r\n" not in request:
                piece = sock.recv(65536)
                if not piece:
                    break
                request += piece
            self.requests.append(request)
            if callable(answer):
                answer(sock)
            else:
                sock.sendall(answer)
        except OSError:
            pass  # the reader closed its end: what was sent until then is what it took
        finally:
            sock.close()

    def close(self):
        for thread in self.threads:
            thread.join(30)


class ReaderCase(unittest.TestCase):
    def setUp(self):
        self.lookups = []
        self.answers = {}
        found = patch.object(fetch.socket, "getaddrinfo", side_effect=self.lookup)
        found.start()
        self.addCleanup(found.stop)

    def lookup(self, host, port, type=0):
        self.lookups.append(host)
        return lookup(*self.answers.get(host, [PUBLIC]))

    def read(self, host, address="https://lab.example.org/register.csv", seconds=10, max_bytes=FETCH_MAX_BYTES,
             allowed=()):
        """fetch() against the scripted host: the Fetched result, or the refusal's sentence."""

        with patch.object(fetch, "connect", host.connect):
            try:
                return fetch.fetch(address, max_bytes=max_bytes, deadline=time.monotonic() + seconds,
                                   allowed_hosts=allowed)
            except fetch.FetchRefused as refusal:
                return refusal.sentence


class AddressTest(ReaderCase):
    def test_addresses_that_are_refused_before_any_lookup(self):
        bad = fetch.BAD_ADDRESS
        public = "The address must name a public host, such as files.example.org."
        cases = {"http://lab.example.org/r.csv": bad,
                 "https://user:pw@lab.example.org/r.csv": bad,
                 "https://lab.example.org": bad,
                 "https://lab.example.org/a b.csv": bad,
                 "https://lab.example.org:8443/r.csv": "Only the standard https port is used; remove :8443 from the "
                                                       "address.",
                 "https://127.0.0.1/r.csv": public,
                 "https://localhost/r.csv": public,
                 "https://[::1]/r.csv": public,
                 "https://2130706433/r.csv": public,
                 "https://lab.example.org./r.csv": public,
                 "https://lab%2eexample.org/r.csv": public,
                 "https://lab.example.org/" + "x" * 480: "The address is longer than 500 characters.",
                 "https://files.other.org/r.csv": "The host files.other.org is not on this server's list of "
                                                  "allowed source hosts."}
        self.assertEqual(len("https://lab.example.org/" + "x" * 480), 504)
        with patch.object(fetch.socket, "getaddrinfo", side_effect=AssertionError("looked up")):
            for address, sentence in cases.items():
                with self.subTest(address=address):
                    self.assertEqual(self.read(Host(self), address, allowed={"lab.example.org"}), sentence)
        self.assertIsNone(fetch.address_problem("https://lab.example.org:443/r.csv", ()))
        self.assertIsNone(fetch.address_problem("https://lab.example.org/" + "x" * 476, ()))  # 500 characters

    def test_every_private_local_or_reserved_address_is_refused(self):
        named = ["::7f00:1", "192.0.0.8", "fec0::1", "224.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::1"]
        # Addresses that Python calls global although they are local, reserved or for documents only.
        reserved = ["64:ff9b:1::1", "::ffff:0:7f00:1", "ff02::1", "5f00::1", "1000::1", "4000::1", "8000::1",
                    "e000::1", "100:0:0:1::1", "3fff::1", "192.88.99.1"]
        for network in map(ipaddress.ip_network, NETWORKS):
            for ip in (network[0], network[-1]):
                with self.subTest(ip=str(ip)):
                    self.assertTrue(fetch.is_blocked(str(ip)))
        for ip in named + reserved + ["::ffff:127.0.0.1", "169.254.169.254", "::1", "fe80::1%3"]:
            with self.subTest(ip=ip):
                self.assertTrue(fetch.is_blocked(ip))
        for ip in (PUBLIC, "8.8.8.8", "2606:4700:4700::1111"):
            self.assertFalse(fetch.is_blocked(ip))
        sentence = ("The host lab.example.org has a private, local or reserved network address, so it is not "
                    "contacted.")
        for ip in named + ["10.0.0.7"]:
            with self.subTest(among_public=ip):
                self.answers["lab.example.org"] = [PUBLIC, ip]  # one blocked answer among public ones
                host = Host(self, ok())
                self.assertEqual(self.read(host), sentence)
                self.assertEqual(host.calls, [])

    def test_the_connection_goes_to_the_checked_address(self):
        # The second lookup would answer 127.0.0.1 (DNS rebinding): there must be no second lookup.
        answers = iter([lookup(PUBLIC), lookup("127.0.0.1")])
        opened = []

        def refuse(address, timeout=None):
            opened.append(address)
            raise ConnectionRefusedError

        with patch.object(fetch.socket, "getaddrinfo", side_effect=lambda *args, **kwargs: next(answers)) as found, \
                patch.object(fetch.socket, "create_connection", side_effect=refuse):
            with self.assertRaises(fetch.FetchRefused) as refused:
                fetch.fetch("https://lab.example.org/r.csv", max_bytes=100, deadline=time.monotonic() + 10)
        self.assertEqual(refused.exception.sentence, "The connection to lab.example.org failed.")
        self.assertEqual(opened, [(PUBLIC, 443)])
        self.assertEqual(found.call_count, 1)

    def test_the_certificate_is_checked_against_the_host_name(self):
        seen = {}
        real = ssl.create_default_context

        def context(*args, **kwargs):
            seen["cafile"] = kwargs.get("cafile")
            return real(*args, **kwargs)

        def wrap(self_, sock, server_hostname=None, **kwargs):
            seen.update(host=server_hostname, check=self_.check_hostname, mode=self_.verify_mode, **kwargs)
            raise ssl.SSLCertVerificationError("certificate verify failed")

        ours, theirs = socket.socketpair()
        self.addCleanup(theirs.close)
        with patch.object(fetch.socket, "create_connection", return_value=ours), \
                patch.object(fetch.ssl, "create_default_context", side_effect=context), \
                patch.object(ssl.SSLContext, "wrap_socket", wrap):
            try:
                fetch.fetch("https://lab.example.org/r.csv", max_bytes=100, deadline=time.monotonic() + 10)
            except fetch.FetchRefused as refusal:
                sentence = refusal.sentence
        self.assertEqual(sentence, "The certificate of lab.example.org could not be verified.")
        self.assertEqual((seen["host"], seen["check"], seen["mode"], seen["suppress_ragged_eofs"]),
                         ("lab.example.org", True, ssl.CERT_REQUIRED, False))
        self.assertTrue(seen["cafile"].endswith("cacert.pem"))
        self.assertEqual(ours.fileno(), -1)  # the socket was closed


class RedirectTest(ReaderCase):
    def test_each_redirect_is_checked_again(self):
        start = "lab.example.org redirected to an address that is not accepted. "
        self.answers["inner.example.org"] = ["10.1.2.3"]
        cases = {"http://lab.example.org/b.csv": start + fetch.BAD_ADDRESS,
                 "https://inner.example.org/b.csv": start + "The host inner.example.org has a private, local or "
                                                            "reserved network address, so it is not contacted.",
                 "https://127.0.0.1/b.csv": start + "The address must name a public host, such as files.example.org.",
                 "https://[::1/b.csv": start + fetch.BAD_ADDRESS,  # no address at all: urljoin refuses it
                 "https://lab.example.org]/b.csv": start + fetch.BAD_ADDRESS,
                 "https://files.other.org/b.csv": start + "The host files.other.org is not on this server's list "
                                                          "of allowed source hosts."}
        for location, sentence in cases.items():
            with self.subTest(location=location):
                host = Host(self, moved(location), ok())
                self.assertEqual(self.read(host, allowed={"lab.example.org", "inner.example.org"}), sentence)
                self.assertEqual(len(host.calls), 1)
        host = Host(self, moved("/b.csv#part", b"301 Moved Permanently"), ok())  # relative, with a fragment
        self.assertEqual(self.read(host).content, FILE)
        self.assertTrue(host.requests[1].startswith(b"GET /b.csv HTTP/1.1\r\n"))
        self.lookups.clear()
        host = Host(self, *[moved(f"https://lab.example.org/{n}.csv", b"307 Temporary Redirect") for n in range(4)],
                    ok())
        self.assertEqual(self.read(host), "lab.example.org redirected more than 3 times.")
        self.assertEqual((len(host.calls), len(self.lookups)), (4, 4))  # one lookup per hop

    def test_a_long_signed_redirect_is_followed(self):
        signed = "https://cdn.example.org/f?" + "X-Signature=" + "a" * 975
        self.assertEqual(len(signed), 1013)
        host = Host(self, moved(signed), ok())
        self.assertEqual(self.read(host).content, FILE)
        self.assertEqual(host.calls[1], (PUBLIC, "cdn.example.org"))
        too_long = "https://cdn.example.org/f?" + "a" * (8001 - 26)
        self.assertEqual(len(too_long), 8001)
        host = Host(self, moved(too_long), ok())
        self.assertEqual(self.read(host), "lab.example.org redirected to an address that is not accepted. The "
                                          "address is longer than 8,000 characters.")


class TimeAndSizeTest(ReaderCase):
    def test_slow_headers_slow_body_and_endless_100_continue_end_at_the_deadline(self):
        endless = drip(b"HTTP/1.1 100 Continue\r\n\r\n" * 400, 0.005)
        cases = {"headers": drip(b"HTTP/1.1 200 OK\r\nX-Slow: " + b"a" * 400, 0.05),
                 "body": lambda sock: (sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 400\r\n\r\n"),
                                       drip(b"a" * 400, 0.05)(sock)),
                 "100 Continue": endless}
        for name, answer in cases.items():
            with self.subTest(name):
                started = time.monotonic()
                sentence = self.read(Host(self, answer), seconds=1)
                took = time.monotonic() - started
                self.assertEqual(sentence, "lab.example.org did not send the file within the time limit.")
                self.assertLess(took, 3, name)  # 1 s limit; the margin is for a busy computer

    def test_a_deadline_already_used_up_is_said_as_too_slow(self):
        for seconds in (0, -5):
            with self.subTest(seconds=seconds):
                self.assertEqual(self.read(Host(self, ok()), seconds=seconds),
                                 "lab.example.org did not send the file within the time limit.")
        self.assertRaises(TimeoutError, fetch.time_left, time.monotonic(), 20)
        self.assertLessEqual(fetch.time_left(time.monotonic() + 100, 20), 20)

    def test_a_body_over_the_limit_stops_early(self):
        host = Host(self, None)

        def endless(sock):
            sock.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            for _ in range(800):  # 50 MB at most
                sock.sendall(b"a" * 65536)
                host.sent += 65536

        host.answers = [endless]
        self.assertEqual(self.read(host, max_bytes=100_000), fetch.TOO_LARGE)
        host.close()
        self.assertLess(host.sent, 20 * 1024 * 1024)  # far from all 50 MB: the reader stopped taking bytes
        stated = Host(self, b"HTTP/1.1 200 OK\r\nContent-Length: 100001\r\n\r\n")  # refused by its stated length
        self.assertEqual(self.read(stated, max_bytes=100_000), fetch.TOO_LARGE)
        self.assertEqual(self.read(Host(self, ok(b"a" * 100_000)), max_bytes=100_000).content, b"a" * 100_000)
        unstated = Host(self, b"HTTP/1.1 200 OK\r\n\r\n" + b"a" * 100_001)  # one byte over, no length stated
        self.assertEqual(self.read(unstated, max_bytes=100_000), fetch.TOO_LARGE)

    def test_a_cut_off_body_is_refused(self):
        cut = "The file from lab.example.org was cut off before its end."
        cases = {"short": b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\nhello",
                 "chunk": b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n"}
        for name, answer in cases.items():
            with self.subTest(name):
                self.assertEqual(self.read(Host(self, answer)), cut)
        whole = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n"
        self.assertEqual(self.read(Host(self, whole)).content, b"hello")
        two = b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nContent-Length: 50\r\n\r\nhello"
        self.assertEqual(self.read(Host(self, two)), "The connection to lab.example.org failed.")

    def test_a_length_that_is_no_number_and_another_transfer_coding_are_refused(self):
        """http.client would read such an answer to the end of the connection and call it complete, or take the
        chunk marks for content."""

        body = b"a" * 42
        cases = {"two numbers": b"Content-Length: 100, 100\r\n\r\n" + body,
                 "no number": b"Content-Length: abc\r\n\r\n" + body,
                 "gzip, chunked": b"Transfer-Encoding: gzip, chunked\r\n\r\n2a\r\n" + body + b"\r\n0\r\n\r\n"}
        for name, answer in cases.items():
            with self.subTest(name):
                self.assertEqual(self.read(Host(self, b"HTTP/1.1 200 OK\r\n" + answer)),
                                 "The connection to lab.example.org failed.")
        spaced = b"HTTP/1.1 200 OK\r\nContent-Length:  42 \r\nTransfer-Encoding: Chunked\r\n\r\n2a\r\n"
        self.assertEqual(self.read(Host(self, spaced + body + b"\r\n0\r\n\r\n")).content, body)

    def test_a_compressed_answer_is_refused(self):
        for encoding in (b"gzip", b"br", b"deflate"):
            with self.subTest(encoding):
                self.assertEqual(self.read(Host(self, ok(headers=b"Content-Encoding: " + encoding + b"\r\n"))),
                                 "lab.example.org sent a compressed answer that was not asked for.")

    def test_a_web_page_and_an_empty_file_are_refused(self):
        page = ("lab.example.org sent a web page, not a file. The link may need a sign-in, or it may be a page "
                "about the file; use the address that downloads the file itself.")
        for body in (b"<!DOCTYPE html><title>Sign in</title>", b"\xef\xbb\xbf\r\n  <html lang=en>"):
            with self.subTest(body):
                self.assertEqual(self.read(Host(self, ok(body))), page)
        self.assertEqual(self.read(Host(self, ok(b""))), "lab.example.org sent an empty file.")
        self.assertEqual(self.read(Host(self, b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")),
                         "lab.example.org answered HTTP 404.")
        self.assertEqual(self.read(Host(self, b"SSH-2.0-x\r\n")), "The connection to lab.example.org failed.")
        found = self.read(Host(self, ok()))
        self.assertEqual((found.content, found.sha256), (FILE, hashlib.sha256(FILE).hexdigest()))

    def test_the_limit_equals_the_upload_limit(self):
        self.assertEqual(FETCH_MAX_BYTES, web.app.config["MAX_CONTENT_LENGTH"])
        self.assertEqual(fetch.TOO_LARGE, "This source is larger than 10 MB in total, so it was not read.")


class PrivacyTest(ReaderCase):
    def test_the_request_is_generic(self):
        host = Host(self, ok())
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.example.org:3128", "HTTP_PROXY": "x"}):
            self.read(host, "https://lab.example.org/señal/r.csv?sig=a%2Fb&x=1")
        request = host.requests[0].decode("ascii")
        lines = request.split("\r\n")
        self.assertEqual(lines[0], "GET /se%C3%B1al/r.csv?sig=a%2Fb&x=1 HTTP/1.1")
        headers = {line.split(":", 1)[0].lower(): line.split(":", 1)[1].strip() for line in lines[1:] if line}
        self.assertEqual(headers, {"host": "lab.example.org", "accept-encoding": "identity", "accept": "*/*",
                                   "connection": "close", "user-agent": "study-source-reader/1.0"})
        self.assertEqual(host.calls, [(PUBLIC, "lab.example.org")])  # straight to the host, never to a proxy

    def test_no_sentence_and_no_log_line_holds_the_address(self):
        records = []
        handler = logging.Handler(logging.DEBUG)
        handler.emit = records.append
        root = logging.getLogger()
        old_level = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        self.addCleanup(root.setLevel, old_level)
        self.addCleanup(root.removeHandler, handler)
        address = f"https://lab.example.org/{TOKEN}/r-{TOKEN}.csv?key={TOKEN}"
        answers = [ok(b""), ok(b"<html>"), b"HTTP/1.1 500 Oops\r\n\r\n", b"garbage\r\n\r\n",
                   b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\nhello", ok(headers=b"Content-Encoding: gzip\r\n"),
                   moved(f"http://lab.example.org/{TOKEN}?k={TOKEN}"),
                   moved(f"https://127.0.0.1/{TOKEN}"), drip(b"HTTP/1.1 200", 0.2)]
        sentences = []
        for answer in answers:
            sentences.append(self.read(Host(self, answer, ok()), address, seconds=1))
        sentences.append(self.read(Host(self), address.replace("https", "http")))
        sentences.append(self.read(Host(self), address, allowed={"other.example.org"}))
        self.assertEqual(len(set(sentences)), len(sentences))  # each case gave its own sentence
        for sentence in sentences:
            self.assertIsInstance(sentence, str)
        logged = [record.getMessage() for record in records]
        for text in sentences + logged:
            self.assertNotIn(TOKEN, text)
            self.assertNotIn("r.csv", text)


if __name__ == "__main__":
    unittest.main()
