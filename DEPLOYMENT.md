# GGU hosted deployment

[Admin site](https://ggu-hostels.onrender.com/) · [Source branch](https://github.com/Hemanth-konduri/gguhms/tree/deploy/ggu-hostels)

Render builds the root Dockerfile in Singapore. The React admin site and FastAPI service share an origin so the existing strict refresh cookie works. Deploys are manual from `deploy/ggu-hostels`. The local checkout remains on main. Check the deployed commit before making changes. No Vercel deployment is required for this layout.

## Setup mode

If DATABASE_URL is absent, the server loads the admin assets and a setup handler only. Health reports `setup`. Sign-in stays disabled and business routes return 503. To activate the API, provision a fresh dedicated database, migrate to 0018 with PostGIS and restrict the runtime login. Prevent Supabase anonymous and authenticated Data API roles from accessing application tables. Confirm access with role tests. Never use the owner login in the hosted API.

Set these values under **Render → ggu-hostels → Environment**.

- Keep APP_ENV=production, DEV_MODE=false and BIOMETRICS_ENABLED=false.
- **Before deploying Phase 7B**, verify the Docker service's `FORWARDED_ALLOW_IPS`. The command now honors the environment instead of forcing trust in all peers. Use verified ingress proxy IPs or CIDRs. Without an override the pinned Uvicorn trusts loopback only, so TLS termination on a remote proxy can cause HTTP 400. Never enter a database address or a public outbound IP list here. Use wildcard trust only if the service is reachable exclusively through trusted ingress that overwrites forwarded headers. Recheck the boundary before enabling private inbound traffic. Confirm HTTPS health and correct source addresses before reopening access.
- Set DATABASE_URL to the restricted postgresql+psycopg connection with TLS. Set JWT_SECRET and OTP_SECRET to independent random secrets of at least 48 bytes each. Keep them outside Git.
- The Render external URL supplies the allowed origin by default. For a custom domain, set CORS_ORIGINS to the precise HTTPS origin.
- Keep MAIL_PROVIDER=disabled until the database, first administrator and email provider are ready. Use the backend administrator CLI with the hosted database securely configured in a trusted terminal. Do not copy local user or device tables.
- After deployment check /health for ok, /api/v1/sign-in-status for availability and /api/v1/students for HTTP 401 without credentials. An empty database will require its own Super Admin. Verify a real OTP and logout before inviting staff.

## Choose one email provider

**Brevo on free Render**. Verify a sender in Brevo. Set MAIL_PROVIDER=brevo, SMTP_FROM to the verified sender address and BREVO_API_KEY to a transactional API key. Save and deploy. This uses [Brevo over HTTPS](https://developers.brevo.com/docs/send-a-transactional-email).

**Google app password on an SMTP-capable host**. Set MAIL_PROVIDER=gmail, SMTP_FROM and SMTP_USER to the Gmail or Workspace address, and SMTP_PASSWORD to a dedicated Google app password. Delivery uses smtp.gmail.com with STARTTLS on 587. [Free Render web services restrict SMTP ports](https://render.com/docs/free). Avoid saving a personal account password.

Remove unused credentials when switching. Never put secrets in VITE_* variables, chat or source control. If delivery fails, switch MAIL_PROVIDER back to disabled and redeploy.

## Phase 6 manual rollout

The local API now requires **0018**. Wait until the matching source is on the deployment branch before migrating a live database. The previous hosted release expects 0017. Use a maintenance window and keep the prior release and recovery materials available.

1. Pause app writes. Check `SELECT version_num FROM public.alembic_version;` in Supabase. Proceed from exactly one row at 0017. If already at 0018 skip the migration. Stop on an unexpected version.
2. From a fresh PowerShell in `backend`, run `..\.venv\Scripts\python.exe cloud_backup.py`. Follow the encrypted backup procedure below. Stop unless the snapshot verifies and save a separate encrypted copy.
3. Run `..\.venv\Scripts\python.exe phase6_upgrade.py 0017 | Set-Clipboard`. Review the complete SQL in a fresh SQL Editor query on the same project. Execute the transaction once as owner. Alternatively run Alembic upgrade 0018 with the owner login. Use only one method. Confirm 0018 and check row security on attendance_corrections, push_targets and push_jobs. Never manually edit the version.
4. Deploy the matching API and admin portal together on Render with the existing restricted runtime login. Verify health, sign-in, the Corrections page and a test student's calendar before resuming use. Keep Firebase settings unset for the first non-push pilot. Calendar and review do not require Firebase.
5. Install the matching APK over the existing pilot and test a finalized and a provisional call, a correction, rejection, duplicate submission, private staff notes, another account after logout and all three languages. An approved change does not resend or retract absentee emails. Staff must reconcile any earlier notices.

### Optional Firebase delivery

- Use a dedicated Firebase project and a server service account authorized only for Cloud Messaging delivery. Store its JSON as a private Render secret file outside the repository. Set `FCM_SERVICE_ACCOUNT_FILE` to its mounted path and `FCM_TOKEN_KEY` to an independent Fernet key from a secure secret store. Both values are required together. Keep server credentials and the encryption key out of the app and chat. Leave both blank to disable push.
- The Android debug package is `in.edu.ggu.hostel_attendance.debug`. Use its Firebase app registration. Put only its public client settings in a local ignored `firebase-client.json` with keys `FCM_API_KEY`, `FCM_APP_ID`, `FCM_SENDER_ID` and `FCM_PROJECT_ID`. From the project root run `.\mobile\build-debug.ps1 -HostedPilot -FirebaseClient .\firebase-client.json`. The default APK built without this file cannot receive Firebase push.
- For iOS register `in.edu.ggu.hostelAttendance`, provision the Push Notifications entitlement and APNs credentials for Firebase, then build on a Mac with that platform's four matching client defines. Verify the signed APNs environment for the target build. iOS has not been built in this workspace.
- Use synthetic accounts to test a denied permission, opt-in, opt-out, token rotation, a locked phone, closed calls, active coverage, logout and reassignment. Notifications are generic and contain no attendance or personal details. Only trust the authenticated calendar. The production API polls while awake, so sleeping instances may delay alerts. Failed attempts are bounded and delivery is best effort. Keep outbound mail and push disabled during recovery. Do not replay restored device subscriptions without reviewing consent, expiry and current ownership.

## Phase 5B manual rollout

1. Confirm that the deployment branch contains the matching portal, API, migration and backup utility before changing the database. Schedule downtime, stop new writes and check the current revision in Supabase SQL Editor with `SELECT version_num FROM public.alembic_version;`.
2. In a fresh PowerShell in `backend`, run `..\.venv\Scripts\python.exe cloud_backup.py`. Follow the encrypted backup procedure below. Stop on failure. Keep the verified archive, passphrase and prior release separately. If still on 0013 through 0015, first follow the earlier migration procedure to 0016 with the service offline and take another verified backup.
3. Only from 0016, run `..\.venv\Scripts\python.exe phase5_upgrade.py 0016 | Set-Clipboard`. Paste the generated SQL into a new query in the same project and review it. Run the whole transaction once as the schema owner. Alternatively use Alembic with the owner connection and `python -m alembic upgrade 0017`. Use one method. Confirm 0017. The script sets up row security and grants for the existing restricted runtime role. Never edit the revision manually. If already at 0017 skip this step.
4. Deploy the matching revision of the service manually in Render. The old service expects 0016 and may fail its health check after migration. Keep the restricted login and existing Brevo or SMTP credentials. Verify /health and sign-in. If startup fails, keep writes paused and inspect the schema and grants. A downgrade refuses to erase saved mail data.
5. In the web portal, open **Operations → Absentee emails** as a Super Admin. Sending starts off. Use an isolated pilot with only approved test addresses before enabling any group. The selection applies to every newly finalized roll call across all hostels. Changing the selection or delay cancels queued notices. It cannot recall messages already being processed. Clearing all groups and saving stops future notices without disabling OTPs.
6. For guardian delivery, open **Students → student profile → Contact & family**. Verify the address and authorization independently before saving it. Leave it blank to revoke. A change to the recorded parent name or phone, or a student exit, clears the saved address. No guardian address is inferred from the login address.
7. Verify one synthetic absence, one present entry and a correction before the delay expires. Compare **Delivery history** with provider logs. A provider acceptance is not proof of inbox arrival. Inspect unknown outcomes before any separate contact. Never replay restored jobs without reconciling provider logs. Keep outbound mail disabled during a recovery drill.

The production API checks the database queue about every 30 seconds while running and handles up to 25 notices per batch per process. There is no separate scheduling service. A sleeping or stopped instance delays delivery until it resumes. Jobs over 24 hours past their scheduled attempt are cancelled. Each retry checks current authorization, contact, residence, assignment and attendance. An explicit refusal gets at most two further attempts after 5 and 10 minutes. Uncertain outcomes and interrupted handoffs are not retried automatically. Staff notices omit student names. Individual notices use one recipient per message. A later attendance correction cannot retract an accepted email or create a new mailing for a previously finalized call.

## Phase 4E manual rollout

1. Schedule downtime, close open calls and stop app use. In the GGU Supabase SQL Editor run `SELECT version_num FROM public.alembic_version;`. Expect exactly one row. For 0016 skip the migration. For 0013, 0014 or 0015 follow the steps below. Stop on any other result.
2. Open a fresh PowerShell in the project root. Run `Set-Location backend`, then `..\.venv\Scripts\python.exe cloud_backup.py`. Follow the recovery instructions below. Wait for **Verified encrypted snapshot** and secure a second copy before proceeding.
3. Run `..\.venv\Scripts\python.exe phase4_upgrade.py 0013 | Set-Clipboard` using the actual starting revision. The helper only prints SQL. Paste into a new SQL Editor query on the same project as the schema owner. Check the BEGIN and final SELECT, then run the whole query once. It checks the revision and runtime role, applies the same SQL as Alembic and updates the version in one transaction. Do not run the bootstrap on this project. Stop on error and recheck the revision. Never edit the version manually.
4. Confirm 0016. The old API may report unhealthy until updated. In Render open ggu-hostels, check the branch is deploy/ggu-hostels, then select Manual Deploy → Deploy latest commit. Keep the restricted database login and existing mail settings. Confirm /health returns `{"status":"ok"}`, sign in and open Operations → Roll calls. If health fails, pause use and review logs and database grants before reopening. Do not downgrade a live database with records.
5. Install the matching Android pilot update over the old app. Also test a fresh install on a separate supported phone with a test account. Confirm a bed assignment and active block GPS and Wi-Fi policy. Schedule and open a test call. Check outside first, then inside on the registered Wi-Fi. Require an outside rejection and an inside check pending ID. Confirm ID as the assigned warden, refresh the student receipt and verify one present record even after a retry.
6. With test accounts only, check simultaneous confirmations, an expired check, approved device replacement and a transfer before confirmation. Stale checks must never create a mark. Close the call, correct a test entry, verify the receipt and compare each outcome with the paper register. Record phone models, OS versions, expected and observed outcomes and any differences without student identifiers. Keep the official register in use.

## Phase 4D upgrade

Close active pilot calls and pause writes. Create and verify a fresh encrypted backup using the recovery procedure below. In a separate owner shell in `backend`, verify the target with `python -m alembic current`. From revisions 0013 through 0015, run `python -m alembic upgrade 0016` and `python -m alembic check`. Include each companion SQL file. Check row security on attendance_records, runtime access and absence of public client grants. New local clusters require runtime-grants.sql after migration.

Deploy the matching API and portal with the restricted runtime login. Verify health, sign-in, a supervised test mark and its receipt before distributing the Android pilot. Earlier pilot evidence remains available for review. Staff must reconcile any historical pending entries explicitly. Keep the backup and prior service for recovery. Downgrade is guarded once records exist.

## Phase 4C upgrade

Use a maintenance window and a fresh, verified encrypted backup before migrating any persistent data. Check the starting revision with `python -m alembic current`. From 0013 or 0014 use the migration owner in a separate shell in `backend` and run `python -m alembic upgrade 0015`, then `python -m alembic check`. Include the .sql files alongside both migration modules. For a new local cluster apply runtime-grants.sql after migration. On Supabase verify row security and the restricted runtime policy on attendance_proofs and both roll-call tables. Deploy the matching server and staff portal with the restricted API login, then check health before distributing the matching pilot app. Retain the prior service and snapshot for rollback. The downgrade guard blocks dropping saved evidence.

## Phase 4B upgrade

1. Prepare a maintenance window. Restrict writes, then take and verify a fresh encrypted 0013 snapshot using the recovery procedure below. Keep the matching restore materials and prior service release.
2. From `backend`, use a separate migration shell with the schema owner's verified TLS connection in `DATABASE_URL`. Check `python -m alembic current` reports 0013. Run `python -m alembic upgrade 0014` and `python -m alembic check`. The migration uses the adjacent `0014_roll_calls.sql` file. Keep both files together. The original Supabase bootstrap creates the 0013 baseline for fresh projects only.
3. Verify both roll-call tables have row security and only the runtime policy, with no anonymous, authenticated or service-role grants. The runtime account needs select and insert on both tables, plus update of the three lifecycle timestamps on roll_calls. For a new local cluster, run runtime-grants.sql after migration.
4. Deploy the matching API and portal using the restricted login. Check health, sign-in and the Operations → Roll calls workflow with synthetic data. The previous API expects 0013. A downgrade to 0013 is guarded against loss of saved roll calls. Once data exists, use a reviewed recovery plan.

## Mobile

The cloud API base is `https://ggu-hostels.onrender.com/api/v1`. Use it only after database and email activation. Existing local debug builds continue to use their original endpoint. No mobile store release was made.

## Phase 3E local recovery procedure

In a fresh PowerShell terminal in backend, run ..\.venv\Scripts\python.exe cloud_backup.py. Keep the local Supabase public certificate in backend/supabase.crt. Choose a unique passphrase of 16 or more characters and save it separately. If prompted, copy the current restricted DATABASE_URL from Render and press Enter without pasting. The tool replaces the current clipboard text. Clear clipboard history if enabled. Never send a database URL or backup passphrase through chat.

The tool validates the expected project and login, enforces TLS verification and uses a repeatable-read, read-only transaction. It saves an encrypted .ggu file under %LOCALAPPDATA%\GGU Hostels\Backups and reopens it to verify authentication, archive integrity and row counts. To recheck later, run the same command with the quoted archive path as its argument. Keep a second encrypted copy on approved storage. Store the passphrase separately.

Each snapshot includes bootstrap SQL and the full table set for its revision (29 tables for 0013, 31 for 0014, 32 for 0015, 33 for 0016, 36 for 0017 or 39 for 0018, including alembic_version). It is intended for the small pilot and fits the database in memory. It excludes Supabase platform configuration, storage buckets, managed authentication, database login secrets and Render settings. It is not a managed full-instance backup or point-in-time recovery service. Keep the local backup utility and SQL with the recovery materials.

For a recovery drill use a fresh, isolated PostgreSQL cluster and empty restore_test database at 127.0.0.1. Provision the prerequisite roles and schema from the reviewed archive bootstrap, then call cloud_backup.restore_local with a local privileged psycopg connection, archive Path and passphrase. This helper refuses cloud destinations. Check row counts, references, sequences and policies before planning recovery. Do not restore active credentials or sessions to production without a revocation and deletion review.
