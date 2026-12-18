# Setting up saved studies on Render (free trial) and Google sign-in

This guide is for the owner of the project. It explains how to create a new Render project named "Unified
Genomic Surveillance" from the Blueprint file `render.yaml`, register the site with Google, and sign in for the
first time.

Nothing in this guide has been tried on Render itself. On the developer's computer, the application was tried
with PostgreSQL 18.7: the migrations; 888 tests of saved studies, sign-in, sources and the overview (872 passed;
the other 16 open the SQLite file themselves or test commands that work only with SQLite); and one walk through
the pages with Flask's test client, configured as on Render. Linux, Docker and gunicorn were not part of that
trial. Google sign-in was tried only with the simulated Google of the tests.

The Render and Google pages may look different from what this guide describes. Button and field names are taken
from the official help pages as read on 2026-12-18. A step marked "(not confirmed)" could not be checked on an
official page.

Never put a secret (the Google client secret, a password, the database address, `SECRET_KEY`) into a chat, an
e-mail, a file, a screenshot or the repository. It goes only into Render's Environment page. Do not share a
screenshot of that page.

## 1. What you get and what it costs

1. One new Render project, "Unified Genomic Surveillance", with one environment, "Staging". It holds two free
   things:
   - a web service, `unified-genomic-surveillance`, built from the repository's `Dockerfile` (free plan, region
     Oregon);
   - a PostgreSQL 18 database, `genomic-surveillance-db` (free plan, region Oregon), which only services on
     Render's private network can reach (the file blocks every connection from outside).
2. Both use Render's free plans, so the trial should cost nothing. `render.yaml` writes `plan: free` for both.
   Without that line Render would give each one a default plan that is not the free one (Render's Blueprint
   reference).
3. The three limits of free:
   - The web service sleeps after 15 minutes without visitors. The next visit wakes it, which takes about one
     minute. All free web services in your workspace share 750 free hours per month; this new one shares them
     with your existing staging service (Render's "Free" page).
   - The web service's own disk is emptied at every deploy, restart and sleep, and Render may restart a free
     service at any time. A free service cannot have a persistent disk (Render's "Free" page).
   - The free database has 1 GB, no backups, and only one may be active per workspace. It expires 30 days after
     it is created: from then on it cannot be used, so saved studies stop working. After 14 more days Render
     deletes it and all its data unless you upgrade it to a paid plan (Render's "Free" page).
4. What is NOT kept: the files uploaded into a study, the results of its detailed analyses and its retained
   reports. They live in the folder `/tmp/study-files` on the web service's disk, which is emptied as described
   above. The free setup is a trial, not a place to keep data.

## 2. Before you start

1. The file `render.yaml` is at the root of the repository on the GitHub branch `Nextstrain` (the branch your
   existing staging site already builds from). Check this on GitHub. When this guide was written, the file was
   not on that branch yet. If it is not there, stop: it reaches that branch only after you approve it.
2. You are signed in to the Render dashboard, in the workspace that holds your existing staging service.
3. You are signed in to GitHub, and Render can read the repository. Your staging site already builds from it,
   so this should already be true.
4. No other free PostgreSQL database is active in this workspace. Only one may be active (Render's "Free" page).
5. You have a Google account to use for the Google Cloud console and to sign in to the site.

## 3. Create the project from the Blueprint

1. In the Render dashboard, click **New**, then **Blueprint** (Render's "Infrastructure as code" page).
2. Click **Connect** next to the repository that holds `render.yaml`.
3. In the form, give the Blueprint a name, for example `Unified Genomic Surveillance`. Choose the branch
   `Nextstrain`. Leave the **Blueprint Path** field empty: the file is at the root.
4. Read the list of changes that Render will apply. It should list the web service
   `unified-genomic-surveillance` and the database `genomic-surveillance-db`. Whether it also lists the project
   "Unified Genomic Surveillance" and the environment "Staging" is not stated (not confirmed).
   If the file has an error, the page shows the error instead. Stop and report it.
   Whether the list also shows the plans or prices is not stated (not confirmed). If you see anything other
   than free, stop.
5. If a notice says that the Blueprint matches existing resources, read it before going on. If it names your
   existing staging service, stop and do not deploy: the Blueprint must not change that service. If it only says
   that a suffix will be added to a new name, you may go on (see section 8).
6. You type no value here. The five values you type yourself are not in `render.yaml`; you add them in section
   5, after the service exists.
7. Click **Deploy Blueprint**.
8. Check afterwards:
   1. The workspace home page lists the project "Unified Genomic Surveillance" at the top (Render's "Projects"
      page). Open it. It has one environment section, "Staging".
   2. The database `genomic-surveillance-db` shows the status "Available" (Render's page on creating and
      connecting to Render Postgres).
   3. The web service `unified-genomic-surveillance` has finished its first deploy. Its Deploys page shows a
      live deploy (the exact status word is not confirmed). The first build of the Docker image takes some
      minutes.
   4. Find the service's public address on its page, near its name (not confirmed). It ends in `.onrender.com`.
      Write it down without `https://` and without a path. This guide calls it PUBLIC-ADDRESS, for example
      `unified-genomic-surveillance.onrender.com`, or that name with a suffix.
   5. Your existing staging service is unchanged: same name, same address.
9. Open `https://PUBLIC-ADDRESS/studies/login`. It should show the "Sign in" page with the sentence "Sign-in
   with a password is switched off on this server.", no user-name or password form, and no Google link yet.
   That is expected: `render.yaml` switches the password form off, and the Google link appears after section 5.
   If the page says "Saved studies are not available" and "Saved studies are not set up on this server.", see
   section 8. This page does not use the database yet: the server sets up the database tables at the first
   sign-in (section 6), which can make that sign-in slower.

## 4. Register the site at Google

Google calls this the Google Auth Platform. The site asks Google for the scopes `openid` and `email` only.

1. Open the Google Cloud console. If no project is selected, the console asks you to create one (Google's
   "Manage OAuth clients" help page). Create a project for the site, or pick one; the exact steps are not
   described on the pages read (not confirmed).
2. Open the Google Auth Platform overview page (`console.developers.google.com/auth/overview`) and click
   **GET STARTED** (Google's "Get started" help page).
3. **App Information**: type an **App name**, for example `Unified Genomic Surveillance`, and choose your own
   address as **User support email**.
4. **Audience**: choose **External**. Do not choose Personal: that choice cannot be changed later. Internal
   works only for a project inside a Google Cloud Organization.
5. **Contact Information**: type the address where Google should send notices about the project.
6. If the console asks you to agree to a policy, read it and agree; then finish (the exact steps and button
   name are not confirmed).
7. Open the **Audience** page. The publishing status should be **Testing**; leave it there.
   - Test users: for an app that asks only for name, e-mail address and profile (this one asks only for
     `openid` and `email`), people do not need to be on the test-user list, see no warning, and their consent
     does not expire after 7 days (Google's "Audience" help page). You may still add yourself and each invited
     person as test users (up to 100); it does no harm.
   - The real gate is the site's own invited list (`SSO_INVITED_EMAILS`, section 5). Any Google account can
     reach the site's Google step, but only invited addresses get an account.
8. Open the **Branding** page. Under the authorized domains, add the domain of PUBLIC-ADDRESS before you add the
   redirect address (Google's "Branding" help page). Whether Google wants the full `NAME.onrender.com` or only
   part of it is not stated (not confirmed). Try PUBLIC-ADDRESS as written; if the console refuses it, note the
   console's message and ask for help. Add no logo: it is not needed, and a logo makes Google check the brand
   before it shows it.
9. Open the **Clients** page and click **Create Client** (Google's web-server guide).
10. Choose the type **Web application**. If there is a name field, give it a name, for example `Render staging`
    (not confirmed).
11. Under **Authorized redirect URIs**, add exactly one address (the button may be called "Add URI"; not
    confirmed):

    ```
    https://PUBLIC-ADDRESS/studies/sso/google/callback
    ```

    Replace PUBLIC-ADDRESS with the address from section 3, step 8.4, in small letters. The scheme, the letter
    case and the missing `/` at the end must match exactly, or Google answers `redirect_uri_mismatch`.
12. Leave **Authorized JavaScript origins** empty. The site does not need one.
13. Click **Create**.
14. Google now shows the **Client ID** and the **Client secret**. You can see and download the full secret only
    once, at this moment (Google's "Manage OAuth clients" help page). Later the console shows only its last four
    characters.
    - Keep this window open, or keep the secret in your password manager.
    - If you download the JSON file, it holds the secret. Never save it in the repository folder, and delete it
      once the secret is in Render.
    - The secret goes ONLY into Render's Environment page (section 5). Never into a chat, an e-mail, a file, an
      issue, a screenshot or the repository.
    - If you lose it, open the client on the Clients page and click **Add Secret**, or create a new client.
15. Changes at Google can take from 5 minutes to a few hours to take effect (Google's "Manage OAuth clients"
    help page).

## 5. Add the values on Render

1. In the Render dashboard, open the web service `unified-genomic-surveillance`.
2. In the left pane, click **Environment** (Render's "Environment variables" page).
3. Under **Environment Variables**, click **Edit** if it appears, then **Add variable** for each name below.

   | Key                        | Value                                                                  |
   | -------------------------- | ---------------------------------------------------------------------- |
   | `SSO_GOOGLE_CLIENT_ID`     | the Client ID from Google                                              |
   | `SSO_GOOGLE_CLIENT_SECRET` | the Client secret from Google                                          |
   | `SSO_REDIRECT_BASE`        | `https://PUBLIC-ADDRESS`, without a path and without `/` at the end    |
   | `SSO_INVITED_EMAILS`       | the invited addresses, separated by commas, including your own         |

   Example for the last one, with placeholder addresses: `NAME@example.org, OTHER@example.org`.
4. Optional: add `GEONAMES_USERNAME`, your GeoNames user name.
5. Do not change `STUDY_DATABASE_URL`, `SECRET_KEY`, `STUDY_ARTIFACT_DIR` or `PASSWORD_SIGN_IN`, and do not copy
   their values anywhere. Render filled them in from `render.yaml`. A hand change that conflicts with the file
   would be overwritten at the next sync of the Blueprint (Render's "Infrastructure as code" page).
6. Open the save menu and choose **Save and deploy** (or **Save, rebuild, and deploy**). **Save only** keeps the
   values but the service uses them only after its next deploy.
7. Wait until the new deploy has finished.
8. Later changes (for example a new invited address) are made the same way. A later sync of the Blueprint keeps
   the variables you added: Render keeps a variable that was added by hand and is not in the file (Render's
   Blueprint reference).

Google sign-in turns on only when the Client ID, the Client secret and a valid `SSO_REDIRECT_BASE` are all set.
If one is missing, or `SSO_REDIRECT_BASE` is not valid, the sign-in page simply has no Google link. A wrong
Client ID or Client secret still shows the link, but the sign-in then fails at Google or on the way back.

## 6. First sign-in

1. Open `https://PUBLIC-ADDRESS/studies/login`. If the service was asleep, the first page takes about a minute.
   The page now shows the link **Sign in with Google (invited addresses only)**, and still the sentence
   "Sign-in with a password is switched off on this server." There is no password form.
2. Click **Sign in with Google (invited addresses only)**.
3. Choose your Google account and agree on Google's page. Finish within 10 minutes, or the site asks you to
   start again.
4. Google sends you back to the site. Your first sign-in creates your account. Its user name is your e-mail
   address in small letters. Other members of your studies will see this address.
5. You land on **My studies**. It says that you are not a member of any study yet.
6. Under **Create a study**, type a **Name** (and a description if you like). Tick the box for simulated
   (synthetic) records only if the study holds simulated records; that label cannot be removed later. Click
   **Create and add the first batch**. You are now the owner of that study.
7. To add a member: the person must first sign in once with Google (their address must be in
   `SSO_INVITED_EMAILS`). Then open your study, click **History and reports**, and in **Members** type their
   e-mail address (in small letters) as **User name**, choose a **Role** (viewer, uploader or owner), and click
   **Add or change member**. If the site answers "Unknown user name or role. Accounts are created by the server
   administrator.", that person has not signed in yet, or the address is written differently.
8. Any signed-in person can also create studies of their own.
9. Sign out with the button **Sign out** followed by your address, in the page header. Signing out of the site
   does not sign you out of Google.

## 7. What to expect on the free plan

1. The first page after 15 minutes without visitors takes about one minute, while the service wakes up.
2. After a sleep, a restart or a deploy, the uploaded files, the past analysis results and the retained reports
   of every study are gone, because they were in `/tmp/study-files`. The rest is in the database and stays until
   the database expires (item 4).
   This was seen on the developer's computer after the files folder was emptied (not yet tried on Render): the
   study page still opened with its overview; History and the batch page opened; a download of a retained file
   answered 410 with "This retained file is missing or damaged in the artifact store; restore it from a
   backup."; staging the register again was accepted. The free plan has no backup to restore from.
3. Every push to the branch `Nextstrain` deploys the new service. Your existing staging service builds from the
   same branch, so it deploys too if its own automatic deploys are on. Each deploy empties the file folder.
4. The free database expires 30 days after it was created; from then on saved studies stop working. Render
   deletes it and all its data 14 days later unless you upgrade it to a paid plan. There are no backups. Note
   the creation date.
5. Sign-ins survive restarts, because `SECRET_KEY` is fixed (Render generated it once).
6. The free plan has no shell and no one-off jobs (Render's "Free" page), so `manage_studies.py` cannot be run
   on the host. That means:
   - accounts come only from the first Google sign-in of an address listed in `SSO_INVITED_EMAILS`;
   - no password account can be created, and no password can be reset. So `render.yaml` sets
     `PASSWORD_SIGN_IN` to "off", which hides the password form. Once a paid plan gives a command line for
     making password accounts, that line can be set to "on" in `render.yaml`;
   - an account cannot be switched off from the host. Removing an address from `SSO_INVITED_EMAILS` stops a
     first sign-in, but it does not end an account that already exists.
   The server itself brings the database tables up to date the first time it uses the database after a start
   (for example at a sign-in).
7. If the 750 free hours of the month run out, Render suspends all free web services in the workspace, including
   the existing staging site, until the next month (Render's "Free" page). Two services awake all month would
   need about 1,490 hours.

## 8. If something does not work

**"Saved studies are not set up on this server."** One of the three values from `render.yaml` is missing on the
service. On the Environment page, check that `STUDY_DATABASE_URL`, `STUDY_ARTIFACT_DIR` and `SECRET_KEY` are
listed (do not copy their values).

**No Google link on the sign-in page.** The sentence "Sign-in with a password is switched off on this server."
is expected; the Google link is missing. All three of `SSO_GOOGLE_CLIENT_ID`, `SSO_GOOGLE_CLIENT_SECRET` and
`SSO_REDIRECT_BASE` must be set. `SSO_REDIRECT_BASE` must start with `https://` and have no path and no space.
After a change, choose **Save and deploy**; **Save only** waits for the next deploy. If one or two of the three
are set, or `SSO_REDIRECT_BASE` is not valid, the server log says "Google sign-in stays off" with the reason,
without values, each time the sign-in page is opened (where the log is shown in the dashboard is not
confirmed). If none of the three is set, the log says nothing about it.

**Google says `redirect_uri_mismatch`.** The redirect address at Google must be exactly
`https://PUBLIC-ADDRESS/studies/sso/google/callback`, and `SSO_REDIRECT_BASE` exactly `https://PUBLIC-ADDRESS`.
Compare both with the address in your browser. Google may need some minutes to hours after a change.

**Google says access is blocked.** The exact wording of Google's message is not confirmed. Check that the
Audience is **External** and the status **Testing**. An app that asks only for name and e-mail should not need
test users (Google's "Audience" help page); if Google still refuses, add the person on the Audience page as a
test user.

**"This Google account cannot be used to sign in here. ..."** The address is not invited, or Google has not
confirmed it. Add the exact address to `SSO_INVITED_EMAILS`, then **Save and deploy**.

**"Open this site at its public address, then sign in with Google again."** The site sent your browser once to
the address in `SSO_REDIRECT_BASE` and still did not see that address. Check that `SSO_REDIRECT_BASE` is exactly
`https://PUBLIC-ADDRESS`, open the site at that address, and try again.

**"This sign-in link expired or did not start on this page. ..."** Go back to the sign-in page and click the
Google link again; finish within 10 minutes.

**"Sign-in with Google was cancelled or refused. Nothing was changed."** You cancelled on Google's page, or
Google refused the sign-in. Click the Google link again; if Google shows a message, see "Google says access is
blocked" above.

**"Google sign-in cannot be reached just now." or "Google could not confirm the sign-in just now."** Try again
in a minute. If it keeps happening after a change of the Client ID or secret, check those two values.

**The Blueprint asks for payment details.** Render's "Free" page does not say whether a payment method is
needed to create free services (not confirmed). First check the review list: both resources must be on the free
plan. If Render still asks, adding a payment method is your own decision; this guide does not ask you to.
Without a payment method, Render suspends free services when the free bandwidth runs out (Render's "Free" page).

**The web service name got a suffix.** Render adds a suffix to the names of new resources when the Blueprint
matches existing resources in the workspace (Render's "Infrastructure as code" page). What happens when the
address is taken by someone else is not stated (not confirmed). Use the address Render shows as PUBLIC-ADDRESS,
at Google and in `SSO_REDIRECT_BASE`.

**The database is not "Available".** Read the error on the Blueprint page. If another free database is already
active in the workspace, this one cannot be used: only one may be active (Render's "Free" page); what Render
then shows is not stated (not confirmed).

## 9. Later: moving to a plan that keeps data

A paid setup changes three things in `render.yaml`, as the comment at the top of that file lists them:

1. The web service: a paid plan instead of `plan: free`.
2. The web service: a disk (a paid web service can have a persistent disk), and `STUDY_ARTIFACT_DIR` set to a
   folder on the disk's `mountPath`, so the study files are kept.
3. The database: a paid plan instead of `plan: free`. Upgrade it while it can still be used (section 7, item 4).
   Whether a Blueprint sync upgrades the existing free database in place is not stated (not confirmed). In the
   dashboard, the database's **Plan** page has a **Compute** section: **Edit**, choose a plan, **Save**, then
   **Update compute** (Render's page on creating and connecting to Render Postgres).

See Render's pricing page (`render.com/pricing`) for the plans and prices. A paid plan costs money. Decide it
yourself, and change nothing in `render.yaml` before you have decided.
