# Hostel attendance readiness

## Leave, outings and mobile review

**Verified locally against schema `0020`. Hosted rollout and real-device acceptance remain open.** The API, portal and Android pilot must be upgraded together. Gate lookup now uses POST with the search term in the body. Old gate clients need the matching update.

- Student onboarding accepts personal and academic fields. Hostel staff manage the Hostel ID and guardian details. Excel imports accept an optional hostel_member_id column. Changes to guardian details, Hostel ID or block cancel unused passes. Check previously self-entered IDs and phone numbers against university records before pilot use.
- Staff can review only their assigned scope. Verification requires a registered guardian number before recording consent. The warden remains responsible for calling and confirming identity. Overlapping applications are serialized per student. Cancellation of an outing invalidates unspent passes while retaining the ability to record returns. Weekly scheduling is opt-in and creates four independent dates. The portal uses IST.
- The Super Admin manages guard accounts separately from hostel permissions. The gate mobile app displays a scanner, and the student app displays the signed QR. A guard may instead confirm a physical university ID. The audit records the method. Checkout rechecks the time window, current resident assignment, approval, revision and outstanding departures. The signed QR is a reusable credential until return or cancellation. Always compare the individual with the university ID.
- Active passes now appear in the roster and room rounds. Bulk marking excludes residents with approved overlapping leave. A warden reviews these beds individually. Absentee mail checks the block and overlapping leave times. The attendance, placement and leave history remain separate.
- Fixed small-screen layouts, restored bed assignment feedback, added guardian and gate confirmation dialogs, and paginated mobile pending reviews. Database metadata, deployment checks, runtime grants, backup reading and restore sequencing now include revisions 0019 and 0020.

### Local evidence

- PostgreSQL 18 migration round trip, Alembic metadata check and restricted-role suite passed. The full run passed 166 tests. A separate run of 56 overlapping leave, gate, access and absence tests included the subsequently added missing-guardian regression. Ruff and pip check passed.
- The isolated attendance benchmark passed with 128 signed flows and 468 room saves. Seven duplicate saves were rejected. Median and p95 times were 2,607 and 2,753 ms for a signed flow including simulated confirmation, and 1,001 and 1,139 ms for a room save. These timings are machine-dependent and do not establish hosted capacity.
- Flutter analysis, 18 Flutter tests, one Flutter-to-API integration, six portal tests, the production portal build and the local headless Chrome workflow passed. Android debug pilot v2 signature verified. SHA-256 `b85010a9f7c6e586fd012e26aaf2b6c8fffa916cf5b42ea814e90dc01e8eaa72`.
- The encrypted synthetic recovery drill passed at 0020. Local PostgreSQL lacks PostGIS. The drill omitted only extension creation from a temporary bootstrap copy. Repeat with PostGIS and an authorized current backup before production sign-off.

### Before rollout

1. Pause deployment and writes. Verify an encrypted backup using [RECOVERY.md](RECOVERY.md). Check the current schema revision. Apply only missing migrations in order through 0020 using the owner and run [runtime-grants.sql](backend/runtime-grants.sql). Never rerun the empty-project bootstrap on an existing project.
2. Check the restricted runtime role, row-level policies, trusted proxy configuration and hosted readiness. Deploy the matching backend, portal and mobile clients. Confirm the configured guardian contacts, audit entries and real email delivery with authorized test accounts.
3. Exercise QR scanning on two physical phones including denied camera permission, early and expired departure, the physical-ID fallback, late return, cancellation and concurrent gate actions. Compare roll calls with a manual register. iOS, release signing, scheduled cloud backup, campus capacity and actual gate hardware still require verification. Firebase and live biometrics remain off for this pilot.

## Phase 7F Backup and disaster recovery

**Verified locally.** Daily encrypted backups are opt-in and documented in [RECOVERY.md](RECOVERY.md). Shipping these scripts does not register a Windows task or contact Supabase. Snapshots use AES-256-GCM authenticated encryption, verify table counts before atomic hard-link publishing, record column metadata inside `snapshot.json`, and refuse to overwrite older copies or restore into populated, remote, or wrong-revision databases.

The repeatable recovery drill (`python backend\rehearse_recovery.py`) passed on a temporary loopback PostgreSQL 18 cluster (1/1 passed, cluster stopped and removed afterward). It built the source with `supabase-bootstrap.sql` and migrations `0014`–`0018`, restored into a separate Alembic-migrated `restore_test` database at revision `0018`, preserved attendance records, audit IDs and placement history, and rejected duplicate restores. Local PostgreSQL lacks PostGIS, so the drill omitted only its extension declaration from a temporary copy; repeat with PostGIS before signing off the hosted environment.

Passed `ruff check` on all Phase 7F Python files and 3/3 offline backup job tests (`pytest --noconftest backend/tests/test_backup_job.py`), including stale-snapshot rejection, remote-restore blocking, and Windows DPAPI + private-pipe verification. `.gitignore` now excludes `daily-backup.xml`. Enabling the scheduled Task Scheduler job, verifying an actual scheduled run, and rehearsing a real hosted recovery remain operational sign-off steps.

## Phase 7E Performance and concurrent attendance

**Verified locally.** The two signed attendance steps retain a per-account limit of 30 per 15 minutes for authenticated, device-bound students sharing Wi-Fi. Login and anonymous source limits remain in place. Room saves now lock residents in ID order and batch the reads for the selected beds.

Eight workers exercised 2,001 synthetic residents on a disposable PostgreSQL 18 database. All 128 signed flows including simulated in-person confirmation passed (median 1,703 ms, p95 1,961 ms). All 468 four-bed saves succeeded (median 561 ms, p95 746 ms). Seven competing duplicates returned conflicts. Exactly 2,000 records were present at revision one and one resident remained pending. These are in-process timings with local durability disabled. Hosted capacity and campus Wi-Fi still need a pilot.

Passed 154 backend tests, one mobile integration, six admin tests, 15 Flutter tests, one isolated Chrome workflow and the additional load test. Ruff, Flutter analysis, portal build and migration rehearsal passed. To repeat the load test from backend, use the ordinary isolated test setup with runtime-grants.sql and run `python -m pytest -qs tests/load_attendance.py`. The fixture clears the dedicated local hostel_test database. No production change.

## Phase 7D Student and staff mobile workflow

**Verified locally.** Home now shows students their roll-call state or latest receipt. A preview reads status only. A location fix still needs confirmation. Staff start with today's scoped figures and shortcuts to room rounds, students and phone changes. The Chief Warden view is read-only. Coverage expiry clears stale round data. Phone change dialogs identify the student and device.

Passed 153 backend tests, one mobile-to-API integration, 15 Flutter tests, six admin tests and one headless workflow. Analysis, portal build, database migration rehearsal and Android pilot v2 signature verification passed. The debug APK targets the hosted service and needs the 7C API for staff summaries. SHA-256 `853a63ccb583e969398226cd62331c191c6d68b5cef82c71eb63893c8ea3c571`. Physical device and iOS checks remain open.

## Phase 7C Role-scoped attendance dashboard

**Verified locally.** The overview shows today, seven days or thirty days in IST. Finalized counts and the attendance rate are separate from unfinished calls. Blocks with pending entries appear first. Opening a block carries the period and location into Reports. The API filters by current staff scope. Only Super Admins receive the university-wide pending correction count. Chief Wardens retain read-only access.

Passed 153 backend tests, the Flutter API integration, 13 Flutter tests, six portal tests and the isolated Chrome workflow. Verified restricted scope, provisional and finalized totals, report navigation and narrow layouts. Portal build, Flutter analysis, Ruff and PostgreSQL migration round trip passed. No schema change or hosted deployment.

## Phase 7B security and privacy · 22 December 2026

**Local verification passed. Deployment and campus acceptance are pending.** The local build includes Phase 7A. It still uses schema `0018` and requires no migration. No GitHub push, cloud write or live email was performed for this phase.

### Changes verified

- Protected API writes recheck the session, account status and role before the outer transaction commits. A revocation during a pending write rolls back both the change and its audit event. Intentional self-revocation checks the session before invalidation. A stale role is rejected on authenticated requests and staff portal renewal.
- Login and logout clear old staff views across tabs supporting BroadcastChannel. Only a change signal is sent. The portal discards restored history views and requests no caching or referrer transmission. The hosted shell limits scripts, frames and connections. Early API errors receive privacy headers too.
- Startup rejects additional excessive runtime grants on roll calls, attendance evidence, corrections and absentee mail. Tests temporarily granted prohibited permissions in an isolated owner transaction and rolled back each change.
- New audit writes redact more contact, credential, device and location fields. Student search treats wildcard characters literally. Historical logs and backups are unchanged. See [retention and incidents](SECURITY.md#data-retention-and-incidents) for sensitive fields that remain.
- Production workers clean up expired authentication records and location and face challenges on startup and hourly while running. Account-wide invalidation removes outstanding challenges and push registrations. The automatic job leaves device request history, attendance records and audit history intact.
- The mobile privacy cover hides the navigator and dialogs while inactive. Android 13 and newer also disable Recents screenshots. This is a privacy cover, not a device lock or a guarantee against screen capture.

### Local evidence

| Check | Result |
| --- | --- |
| PostgreSQL 18 and FastAPI | 153 tests passed using restricted runtime permissions |
| Migration rehearsal | Upgrade, downgrade to 0004, upgrade to 0018, metadata check and runtime grants passed on disposable data |
| Portal | 6 session tests, 1 local headless Chrome workflow including two-tab logout, production build passed |
| Mobile | 13 Flutter tests, 1 Flutter-to-API acceptance test and static analysis passed |
| Dependencies and lint | Ruff and pip check passed. npm audit and pip-audit reported no known vulnerabilities in the checked packages |
| Hosted setup | In-process checks passed for compiled assets, response headers and disabled business routes without a database. Docker command JSON and local trusted and untrusted Uvicorn proxy handling checked separately |
| Android | Debug pilot built without Firebase. APK v2 signature verified. SHA-256 `5e29ff6105c923e7fc032c15b2b6390732d4dd8e80debbba13c93bf6592d0b42` |

### Before deployment

1. Verify [proxy configuration](DEPLOYMENT.md#setup-mode) before deploying the root Dockerfile. The previous command forced wildcard trust. The new command honors `FORWARDED_ALLOW_IPS`. Without a trusted ingress, HTTPS requests behind a remote TLS proxy may return 400. Confirm the actual Render ingress and client address handling in staging.
2. Build and test the container, check Supabase runtime grants, row policies and PostGIS, then verify hosted login, sign-out, provider delivery, protected Maps rendering and cleanup logs. No live cloud inspection was performed for 7B.
3. Test app switching and resume on actual phones, including older Android and iOS. The Android build reported dependency deprecation warnings. iOS compilation, production signing, independent biometric validation, campus load testing and recovery from a current cloud backup remain open. Firebase and live biometrics remain disabled. Retain the manual register during the pilot.

## Phase 7A audit · 22 December 2026

**Local verification passed. Pilot use only.** Render reported Phase 6 commit `0830db3` live on `deploy/ggu-hostels`. The hosted health endpoint returned `ok` and sign-in availability returned `true`. No live OTP, authenticated cloud action or cloud write was performed. The Supabase connector returned no projects, so current grants and row security could not be independently inspected. The live API checks its expected revision at startup and on health requests. Phase 7A changes remain local and use the existing 0018 schema. No migration is required.

### Findings and fixes

| Area | Change and verification |
| --- | --- |
| Staff portal | Discard late responses after sign-out or fresh login, including a second login by the same user. Guard renewal, retries and downloads against session changes. Reject redirects on API requests. Added delayed success and 401 tests. |
| Mobile session | Serialize secure storage writes and discard stale restoration or renewal results. A delayed restore followed by logout leaves no session after restart in the storage test. |
| Attendance | A replaced or suspended location policy could leave obsolete evidence awaiting ID and block manual rounds. Student state and staff queues now check the current rule. Tested replacement and fresh verification. Roster joins check hostel as well as block. Schedule dates must fit the calendar. |
| Corrections | Recheck and lock the acting session after waiting for record locks. A simulated concurrent revocation now returns 401 without saving the request. |
| Administration | System health compares the actual schema against the API requirement and reports warnings instead of always returning OK. Updated role descriptions for identity, rounds, reports, corrections and absentee mail. |
| Regression coverage | Replaced the browser test's obsolete 0013 expectation. Added navigation and visibility checks for newer operations. The API inventory checks 105 operations across 91 paths. All declare bearer authentication except health, sign-in availability, OTP request and verification, refresh and logout. This checks declarations. Role and data isolation are exercised separately. |

### Verification evidence

- **143 backend tests passed** on a fresh PostgreSQL 18 cluster under the restricted runtime role. Coverage includes OTP limits, device changes, role and temporary block coverage, transfers, location, identity, attendance concurrency, correction privacy, report totals, exports and simulated mail and push delivery. Alembic upgrade to head, downgrade to 0004, upgrade back to 0018, metadata check and runtime grants succeeded with synthetic data. One earlier run returned an unexpected 401 in the location rule replacement test. Isolation and the complete rerun passed without relaxing authentication. The original cause is unconfirmed.
- **5 admin session tests and 1 headless Chrome workflow passed** against local fixtures. The workflow covers desktop and narrow layouts, admin, warden and chief warden access. Portal production build passed. This does not exercise every button or a real provider.
- **12 Flutter tests and 1 Flutter-to-FastAPI integration test passed**. Flutter analysis, Ruff, pip check and the portal build passed. npm audit and pip-audit reported no known vulnerabilities in the checked dependency sets.
- The Android debug pilot was rebuilt for the hosted API with Firebase disabled. APK v2 signature verified. SHA-256 `5151fa0ed73c478c13b6749b7fb9a8eb2cf343c8b1576ff2e6b2e46b07bddc8a`. This replaces the previous local pilot binary.

### Outstanding release checks

1. Publish and deploy the reviewed Phase 7A changes together. Verify the live commit, health, sign-in and test accounts. Recheck Supabase grants, row security, PostGIS and encrypted restore from a current backup with authorized access.
2. Keep the paper register authoritative until physical phone, indoor and outdoor GPS, Wi-Fi, manual rounds and register comparisons pass. Local tests used the fallback geometry engine. Docker, iOS, release signing, hardware attestation and campus-scale load were not verified here.
3. Keep Firebase deferred and live biometrics disabled. Obtain university approval and independent liveness validation before biometric use. Confirm the attendance rate policy, authorized mail recipients, translations and delivery with university staff.

## Phase 6 student access and reminders (historical)

The final 12-test calendar, attendance and reports regression run passed after separating private review notes from warden roster entries.

**Local pilot only.** [Phase 6 rollout](DEPLOYMENT.md#phase-6-manual-rollout) requires a verified backup before upgrading from 0017 to 0018. No changes were applied to the hosted database or service.

- **6A Personal calendar.** Students see only their opening roster entries by IST month, including multiple calls per day. Finalized results alone count toward the rate. Late counts as attended. Leave and pending entries are excluded.
- **6B Corrections.** Students submit one reason per finalized revision. Super Admins review the oldest pending requests under Operations → Corrections. An approval updates the register and reports. Rejection leaves the record unchanged. Concurrent changes are checked. A direct roster correction supersedes an open request.
- **6C Notifications.** Separate opt-ins for open roll calls and results or corrections. The API encrypts registration tokens, ties them to authenticated sessions and rechecks authorization before dispatch. Push is disabled without the optional Firebase configuration. The pilot APK below was built without Firebase client settings.
- **6D Language and accessibility.** English, Telugu and Hindi are selectable on sign-in and in Account. Student calendar, correction, notification and core attendance text is localized. Some legacy prompts, server messages, staff screens and optional biometric text remain English. Confirm translations with native speakers and test large fonts on physical devices.
- **6E Acceptance.** Local checks include 139 backend tests, the extended Flutter-to-API flow, 11 Flutter tests including three narrow-screen calendar scenarios, three admin session tests, production portal build, Flutter analysis and focused Python lint. The migration round trip, metadata check, manual SQL upgrade and encrypted synthetic restore at 0018 passed locally. Android apksigner verified the debug pilot v2 signature. SHA-256 `d0167a8685bbce90b256233e9383cf3748aeb3fa698313a9c6a78245d3f557d0`.

Firebase delivery was mocked. Browser, real push including permissions and lock screens, iOS compilation, hosted migration, live recovery and campus acceptance remain open. Keep the manual register authoritative.

## Phase 5B configurable absentee email

Local verification passed for the 134-test backend suite and a separate 70-test run covering the final contact revocation and transport changes. One Flutter-to-API integration test, eight Flutter tests, three admin session tests, the portal build and focused lint passed. The migration round trip, metadata check, SQL Editor upgrade from 0016 and encrypted synthetic restore at 0017 passed on isolated PostgreSQL. Mail tests used simulated delivery, including concurrent workers, correction handling and uncertain provider responses.

**Local implementation.** The current API requires schema 0017. Follow the [backup and rollout instructions](DEPLOYMENT.md#phase-5b-manual-rollout) before a persistent upgrade. No real mail was sent during verification. Live provider, browser, hosted scheduling and campus acceptance remain open.

Only a Super Admin can open **Operations → Absentee emails**, change the university-wide groups and delay, see delivery history or manage guardian addresses. All groups start off. Choose any combination of absent students, authorized guardians, assigned wardens including current coverage, category Chief Wardens and Super Admins. The default delay is 30 minutes after finalization, configurable from 0 through 1,440 minutes. Guardian authorization is a staff confirmation requiring an independent check. It does not verify ownership of the mailbox electronically.

Finalization queues notices in the attendance transaction. The worker rechecks eligibility before submission. History distinguishes accepted, skipped, cancelled, rejected and unknown outcomes. No automatic resend follows an ambiguous submission. Review corrections to already submitted mail manually. New absences added after finalization do not trigger retroactive delivery. The queue runs while the production API is awake and configured for email.

## Phase 5A attendance reports

Local checks passed for 130 backend tests, one mobile API integration test, three admin session tests, the admin production build, migration round trip, metadata check, focused lint and formatting. The focused report tests also passed with additional block-only access and Excel literal text checks.

The web portal includes **Operations → Reports** for Super Admins, Chief Wardens and wardens. The API applies current hostel and block assignments. The dashboard opens on the last seven calendar days in India and finalized calls only. Choose **Include provisional** to include unfinished rounds. Reports cover up to 93 consecutive days and 5,000 calls, grouped by scheduled start in IST. The existing 0016 schema is sufficient.

Each opening roster member contributes one entry per call, using the latest recorded decision. The proposed rate is (present + late) divided by (present + late + absent). Leave and pending entries are excluded. A zero denominator displays N/A. Confirm this rule with the university before official reporting.

Select an absent count for the current roster list. Existing roster permissions and former-resident masking apply. The summary and Excel export omit student identifiers and reasons. Excel requests recheck access and generate a fresh report with an audit event. Refresh the dashboard after corrections to compare it with a new download. **Print / Save PDF** uses the browser print dialog and the displayed snapshot. There is no server-generated PDF or automatic email.

Before release, check the portal with scoped staff accounts and synthetic data. Verify the date bounds, a provisional call, a corrected decision, multiple pages in print preview and the downloaded workbook. Browser and hosted acceptance remain open. Phase 5B will address absentee email after recipient and delivery rules are agreed.

## Phase 4F room rounds

Android debug pilot APK built and verified with apksigner v2. SHA-256 `f13b656475ac08a27c88b3c82d83d0d943926efbee01b02168a5fc8b6f4a19ea`.

**Local pilot implementation.** Uses the existing 0016 schema. Deploy the matching API and portal together before installing the matching mobile pilot. Keep the paper register authoritative. No cloud migration is needed for this change on 0016.

1. In the staff portal, choose Operations → Roll calls, select the hostel and block, then open a scheduled call. The roster freezes at opening. Check bed assignments beforehand.
2. Choose Room rounds on the web or Attendance → open block on mobile. Search by room, student or roll number, or choose a floor and filter to pending rooms. Bed positions are schematic. A slot without a roster entry does not prove physical vacancy.
3. Green means present, red absent, grey pending and amber Check ID requires in-person confirmation. Check later leaves the bed pending. Tap a pending bed to record an in-person decision. Room bulk marking lists only pending students without active ID checks. Review all names before confirming. Chief Wardens have read-only access.
4. Both clients refresh every 15 seconds while active. Refresh immediately if another warden is working. After a network error, reload before retrying. No offline writes. To reverse a mistake, select the marked bed and give a correction reason. A correction preserves the earlier audit trail.
5. Closing stops live marking. Reconcile missing, transferred or unplaced students from the closed web roster. Finalizing requires a decision for every opening member and ends the call. Only Super Admins may change finalized records. Preserve the immutable attendance.finalized audit event during retention or recovery. All API instances must enforce this rule.

Local checks passed for 127 backend tests, then all five attendance tests including an additional two-bed bulk case. The mobile API acceptance test, eight Flutter tests, Flutter analysis, three admin session tests, admin production build, focused Python lint and isolated migration round trip passed. Browser, real phone, cross-device and hosted acceptance remain open. Test two wardens on the same room, a student awaiting ID, a stale bed assignment, loss of connectivity, finalization and the student receipt against the paper register using synthetic accounts.

## Phase 4E supervised pilot

**Local verification passed. Cloud rollout and campus acceptance are pending.** Use test accounts and keep the paper register authoritative. Live face collection remains disabled. Recovery of the actual cloud snapshot and university-wide production approval remain open.

The pending confirmation queue now excludes checks invalidated by changes to a student's placement, device or session. Regression coverage includes P-256 proofs, transfer after location verification, replay rejection and former-warden privacy. Mobile API acceptance covers phone replacement, a new signed check, confirmation, closure, correction and the updated student receipt.

Local results include 126 backend tests, one Flutter-to-API test, seven Flutter tests, three admin session tests, Flutter analysis, targeted Python lint, the admin production build and Android pilot build. The database round trip, SQL Editor upgrade from 0013 to 0016, Alembic metadata check and encrypted restore with synthetic data passed locally. Android apksigner verified the debug APK v2 signature. SHA-256 `3c8641e75ec60aadd22ab0133ee8a8f8f1a86299a3797b6bcb083a5440fec764`.

Follow the [manual rollout and field checks](DEPLOYMENT.md#phase-4e-manual-rollout). Verify fresh Android hardware signing and existing bindings on real phones. The server cannot independently verify device integrity. Play Integrity, App Attest and iOS hardware signing remain open. Record field results before closing 4E.

## Phase 4D — Attendance records and corrections

Local checks passed with 125 backend tests, one Flutter-to-API acceptance test, seven Flutter tests, three admin session tests, Flutter analysis, Python lint and the portal production build. Android apksigner verified the debug pilot APK v2 signature. The 160,637,267-byte build has SHA-256 `034e1ccdb5470b1a115841aef56a587ca76c16093360e479f809052faa5c49e8`.

Implemented locally for the supervised pilot. Each frozen roster entry can have one attendance record. The server saves **present** in the same transaction as the warden's in-person ID confirmation and audit entries. An incomplete check stays pending. The university has yet to specify an automatic late threshold or absence policy, so staff make these decisions explicitly.

- **Students** select **Check roll call** on Home. Complete the signed location check, show your student ID and check again for confirmation. After closure the app shows your latest roll call in IST and its current outcome. Staff reasons remain private.
- **Assigned wardens and Super Admins** use **Operations → Roll calls → Roster**. After closure, search the frozen roster by roll number, name or status. Select **Record** or **Correct**, choose present, late, leave or absent and give a reason. Refresh after competing edits. The audit log retains the actor, time, student, roll call, prior and new status, revision and reason.
- **Chief Wardens** can read the roster in their assigned scope. Former residents appear anonymously to wardens and chiefs. Super Admins handle former-resident decisions.

Revision 0016 preserves earlier pilot proofs as evidence. Older checks need explicit reconciliation before they count as attendance. Local migration round trip, metadata checks and encrypted synthetic restore passed. Browser and physical-device acceptance, hardware integrity checks and cloud rollout remain pending. Take and verify a fresh cloud backup before applying the [0016 deployment steps](DEPLOYMENT.md#phase-4d-upgrade).

## Phase 4C — Supervised roll-call verification

124 backend tests passed. The Android debug pilot build produced `ggu-hostels-pilot.apk` (160,635,879 bytes). Android apksigner verified its v2 signature. SHA-256: `49a4da9ab8ede62455c9e9dea356da13e1e1a837bc086633a3735e823cf5fef0`.

The student selects **Check roll call** on Home and confirms collection of one GPS reading and the connected Wi-Fi access point ID. The server checks the active block, confirmed bed assignment against the opening roster, current session, linked device and block policy. The signed message includes the roll-call ID and a single-use nonce. The challenge lasts at most 90 seconds and ends with the roll call. A signed failed location check consumes the challenge. The proof table stores the policy version and outcome without raw coordinates, Wi-Fi identifiers or photos.

After location verification, the student shows their ID to an assigned warden or Super Admin. In **Operations → Roll calls**, staff compare the person and ID to the listed name and roll number before selecting **Confirm ID**. Confirmation expires after five minutes or at roll-call closure, whichever comes first. Students can check their status again from Home. This supervised pilot records verification evidence only. Continue using the existing attendance register.

The pilot uses the linked software key and staff inspection. Hardware-backed key assurance and platform integrity attestation remain open. A compromised phone can falsify sensor input. Biometric capture remains disabled on the hosted service. Phase 4D will add attendance records and corrections.

The local 0015 migration round trip, metadata comparison and encrypted synthetic restore passed. The Flutter-to-FastAPI test exercised a signed submission and rejected confirmation following phone replacement. All seven Flutter tests, Flutter analysis, the admin build, three session tests and Python lint checks passed. Physical device and browser acceptance are pending. A fresh verified cloud backup and the matching 0015 server release are required before using this pilot against the hosted API. See [deployment steps](DEPLOYMENT.md#phase-4c-upgrade).

## Phase 4B — Scheduled block roll calls

Local verification passed with 123 backend tests, one separate Flutter-to-API acceptance test, seven Flutter tests, three admin session tests, Ruff checks on the changed Python modules and the production portal build. The lifecycle test covers concurrent scheduling and opening, assignment isolation, early closure, cancellation, empty rosters, expiry and automatic closure.

Implemented locally for the staff portal and API. In **Operations → Roll calls**, select the hostel and block, preview the window and select **Save schedule**. The default duration is 30 minutes. Super Admins and assigned wardens can save, open, cancel and close calls. Chief Wardens can inspect schedules in their assigned categories.

Staff open a saved call during its IST window. The API checks server time and serializes competing changes per block. Adjacent windows are allowed. Cancelling an unopened call releases the slot. Closing early preserves the original reservation. At the deadline, the API reports an opened call as closed and an unopened call as expired. Automatic expiry is calculated from the deadline. Staff actions are audited.

Opening saves the current active residents and their placement details in one transaction. Empty rosters cannot open. Residents awaiting placement remain visible in the totals. The runtime role has no edit or delete access to snapshot rows. Later room changes leave the opening roster intact. Student attendance submission remains a future phase.

Revision 0014 adds roll_calls and roll_members. Local Alembic upgrade, downgrade, re-upgrade and metadata checks passed. Encrypted export and restore drills passed on isolated 0013 and 0014 databases, including synthetic roll-call data at 0014. Cloud release requires a fresh verified backup, the owner migration and the matching API release. See [deployment steps](DEPLOYMENT.md#phase-4b-upgrade). Browser acceptance and cloud rollout are pending.

## Phase 4A — Roll-call planning preview

Implemented and tested locally. In the staff portal, open **Operations → Roll calls**, select an active hostel and block, enter the Indian date and start time, then choose **Preview roll call**. The default duration is 30 minutes. The planner accepts 1–1,440 minutes and displays the end date when a window crosses midnight.

The API checks staff scope and returns aggregate counts for current active residents, confirmed beds and pending placements. The selected date determines the proposed time window. Counts reflect the current roster at preview time. Previewing creates no schedule or attendance record.

Local verification passed with 122 backend tests, one mobile API acceptance test, seven Flutter tests, three admin session tests and the production portal build. The expanded planner test also passed separately with block-only and chief warden coverage. Alembic upgrade, downgrade, re-upgrade and metadata checks ran on an isolated PostgreSQL test database. Phase 4A requires no schema change. Browser acceptance and hosted deployment are pending.

| Remaining phase | Deliverable |
|---|---|
| 4C follow-up | Verify hardware-backed keys and platform integrity on supported devices before automated acceptance. |
| 4E | Validate concurrency, device replacement, transfers, expiry and recovery in a supervised pilot alongside the manual register. |

## Phase 3F — Android pilot

The operator reported Phase 3F complete. Per-device field observations were not supplied. The following records what was independently verified during the build.

The hosted pilot build uses `mobile/build-debug.ps1 -HostedPilot` and targets `https://ggu-hostels.onrender.com/api/v1`. The sign-in screen guides students and wardens through their respective email-code flows. Recording a survey locks the record button during permission checks and stops before upload if the screen was closed during sensor collection.

The refreshed student pilot separates Home and Account. Seven Flutter tests passed, including narrow-screen navigation and the location prompt. Static analysis of the app passed. The tests use simulated sessions. The Android debug build produced `ggu-hostels-pilot.apk` (160,632,215 bytes). Android's apksigner verified its v2 signature. SHA-256: `bc2b475aaa9e8832492f872c9f99ab82ae6fa69d10c706c5deeb468c0af39289`.

The hosted health and sign-in status endpoints initially returned HTTP 502. Both recovered on retry, reporting `status: ok` and `available: true`. ADB found no attached Android device during build verification. The field checklist below can be repeated with a synthetic student and an assigned pilot warden.

1. Sign in on phone A with the student's email code. Restart the app and check the linked student and placement.
2. Attempt student sign-in on phone B. Confirm that access requires approval. As the assigned warden, approve the request, then sign in again on B and verify that A loses access to protected data.
3. With a whole-hostel warden assignment, deny location permission and retry after granting it. Record one approved survey spot on hostel Wi-Fi and confirm the GPS readings and access point in the survey report.
4. Record device models, Android versions and results here before closing field acceptance. Use test accounts and omit OTPs and identifying student details.

## Phase 3E — Cloud verification and recovery

**Release verification completed on 21 December 2026 at 10:20 UTC.** The operator confirmed manual deployment and a successful Super Admin sign-in after deployment. The release required no cloud migration.

### Post-deployment checks

| Check | Evidence |
|---|---|
| Source | GitHub branch `deploy/ggu-hostels` points to [5e263c0](https://github.com/Hemanth-konduri/gguhms/commit/5e263c05651ef07ccd493d24912eff7ca3ec4e8b). All 55 checked build inputs matched the local workspace after text line-ending normalization. Main remains at `10a9aaa`. |
| Live site | [GGU Hostels](https://ggu-hostels.onrender.com/) returned HTTP 200. Both served bundles, `index-nRpeWp71.js` and `index-BzpymL_a.css`, matched the local production build byte for byte. |
| API | [Health](https://ggu-hostels.onrender.com/health) returned HTTP 200 and `{"status":"ok"}`. [Sign-in status](https://ggu-hostels.onrender.com/api/v1/sign-in-status) returned HTTP 200 and `{"available":true}`. |
| Access control | Anonymous GETs to `/auth/me`, `/students`, `/administration/system-health`, `/audit-log` and `/biometrics/reviews` under `/api/v1` all returned HTTP 401. |
| Response protections | All eight page and API checks returned `Cache-Control: no-store` and `Permissions-Policy: camera=(), microphone=()`. The root page also returned HSTS, nosniff, no-referrer and a policy blocking framing. |

Verification used read-only HTTPS requests without browser automation. Live headers match the Phase 3E backend changes. The API does not expose its commit ID, so the exact running backend SHA was not independently confirmed. The authenticated login is operator-confirmed. The previous audit inspection predates this deployment.

### Earlier verification and recovery evidence

- Before this release, verified a signed-in- Verified a signed-in Super Admin dashboard, production mode, development OTP disabled, configured sender and a login audit event. The operator confirmed Brevo login and rotation of the exposed database credential in Supabase and Render. The old secret was not reused to test it.
- A read-only Supabase check found revision 0013, PostGIS 3.3.7, row security on all 29 application tables, 29 runtime policies, zero direct grants detected for anon and authenticated in the tested operations, a restricted API role without audit edit/delete privileges and zero face templates. Role workflows for the remaining roles were tested locally with synthetic data.
- The release checks verified TLS settings for Supabase, schema revision, database permissions and runtime policies at startup. Health returns 503 on database failure or schema mismatch. Password changes recheck session validity after locking. Audit redaction covers nested sensitive fields.
- Passed 121 backend tests and one Flutter API integration test, three admin session tests, TypeScript/Vite build, Chrome workflow, Flutter analysis and six Flutter tests. Ruff, pip check, pinned Python advisory checks and npm audit passed. No fresh iOS or Docker build was verified locally.
- Tested PostgreSQL dump/restore and a separate encrypted application snapshot restore on disposable PostgreSQL 18 using simulated Supabase roles. Compared all 29 tables. Invalid passphrases were rejected. The Windows rehearsal lacked PostGIS, which was verified separately on Supabase.
- The operator reported successful encrypted cloud backup. File cloud-0013-20261221-101457.ggu was present locally with 10,082 bytes and the GGU-0013-v1 header. The real snapshot has not been independently decrypted or restored. Take a fresh verified backup before future migrations. See [local recovery procedure](DEPLOYMENT.md). Keep the previous working deployment available for rollback.

## Phase 3 — Identity verification

- **3A — Consent and supervised checks.** Students can request an in-person check or appeal without a camera. Staff review requests in Identity. Chief Wardens have read-only access and only Super Admin decides appeals. Students see outcomes and can withdraw consent. Staff can record withdrawal in the student profile.
- **3B — Enrollment.** A linked phone signs a session-bound challenge. Staff confirm supervised enrollment after checking ID. The API stores an encrypted template. Tests covered rejection, withdrawal, exit, signature failure, reuse of a consumed challenge, template tampering and access outside the assigned hostel.
- **3C — Local comparison pilot.** YuNet and SFace passed digest checks and blank-image inference. Matching tests used synthetic vectors. No real faces were collected. Two randomized turn sequences provide a movement check with limited spoof protection. No identity result marks attendance.
- **3D — Open.** University approval, retention controls, independent presentation attack testing, false accept and rejection measurements, threshold calibration, iOS and physical device testing are pending. Production refuses biometric enablement. See [Phase 3 instructions and acceptance criteria](PHASE3.md).
- Restored `%LOCALAPPDATA%\GGU Hostels\Backups\hostel_attendance_0011_20261221_134525.dump` in isolation. Rehearsed upgrade, rollback and re-upgrade. The local upgrade to 0013 preserved all 24 prior application tables. Verified restricted role permissions, zero rows in all four new tables, health HTTP 200 and anonymous policy and review HTTP 401. Earlier entries describe previous milestones.

## Phase 2B.7 — Dashboard and access review

- Verified hostel categories, block and floor inventory, bed allocation, permanent and temporary staff access, placement history, block GPS and Wi-Fi rules, and the scoped dashboards. The dashboard shows capacity, occupancy, unassigned residents and category summaries. Super Admin can also see staffing gaps, coverage periods and block policy readiness.
- Permanent Warden and Chief Warden access now excludes deactivated hostels. New grants require active targets. Deactivation suspends permanent access until reactivation and cancels affected temporary coverage. Review permanent assignments before reactivating an area. Dashboard totals exclude inactive hostels. Tests compare whole-hostel, block-only and category views before and after deactivation.
- Verified backup `%LOCALAPPDATA%\GGU Hostels\Backups\hostel_attendance_0011_20261221_132120.dump` in isolation. Both runs of the Phase 2B helper and the runtime grants preserved the data in all 24 application tables. The local database stays at 0011. The complete test suite also exercised the repository's newer revision 0012 on disposable PostgreSQL.
- Provisioned the restricted local login `ggu_hostel_api` with membership in `hostel_runtime`. Verified the running API's connection through PostgreSQL and the local worker port. The API can read placement history and append audit, coverage and location policy records. Permission checks confirmed protection against direct history edits and deletion. Both dashboard queries agreed under this login. Health returned 200 and anonymous dashboard requests returned 401.
- The API loads `backend/.env`. The separate owner URL is stored in `backend/.env.migrations` for the migration helper. Both files are excluded from version control and the Docker build. Earlier deployment notes below describe the state at each previous milestone.
- The local database had one active block, zero block policies and zero survey samples at review. Campus acceptance requires measured block boundaries, campus IT verification of BSSIDs, coverage and placement reconciliation, and on-site checks on physical phones. PostGIS, Docker deployment and iOS verification remain open. A successful location check alone does not record attendance.

## Phase 2B.6 — Block-specific location verification

- In **Location rules**, Super Admin selects a hostel and block, approves a measured GPS boundary and registered Wi-Fi BSSIDs, and can suspend that policy independently. Wardens and Chief Wardens can view policies within their existing assignments. Existing hostel-wide versions remain available. Hostels without registered blocks can still use hostel-wide pilot rules.
- For hostels with registered blocks, the server looks up the student's active roster block and uses only that block's current policy. Unassigned students and blocks without enabled rules receive an unavailable result. Each challenge is bound to the student, linked phone, hostel, block and policy version. Placement changes invalidate outstanding challenges. Policy versions are append-only for the restricted API role.
- The revision 0010 backup at `%LOCALAPPDATA%\GGU Hostels\Backups\hostel_attendance_0010_20261221_102249.dump` restored successfully. The restored database passed upgrade to 0011, downgrade to 0010 and re-upgrade. All existing data in 23 tables matched before and after the local upgrade. The challenge table gained a nullable block foreign key. Local health returned 200 and anonymous block policy access returned 401. No block policies were published to the local database.
- Local verification included cross-block GPS and Wi-Fi rejection, suspension without fallback, stale challenges after moves, policy approval restrictions, staff scope and duplicate BSSID and boundary overlap rejection. Chrome exercised publishing and suspension from the block selector. Flutter's API integration submitted a valid check against a block policy. Checks produce a location result only.
- **Campus verification remains open.** This Windows installation has no PostGIS extension or restricted runtime login. The test cluster applied the restricted role. Production PostGIS, Docker deployment, iOS and physical-device checks with campus GPS and Wi-Fi remain open.

## Phase 2B.5 — Student allocation and placement history

- The roster supports block filtering and shows floor, room and bed together. The Super Admin **Placements** tab lists confirmed assignments, moves and releases, including transfers and exits. Prior placements are restricted to Super Admin because a previous assignment can be outside current staff scope. Students can refresh their own allocation in the app. A provisional label is not a confirmed bed.
- Excel accepts an optional `bed` column. A blank or missing column preserves automatic selection of the lowest free bed in the chosen managed room. An invalid or occupied bed fails that row. Transfers and exits of allocated students now require the current assignment ID. Refresh stale profiles before retrying.
- PostgreSQL checks that assigned residents have matching block and room labels and have not exited. The database records placement history in the same transaction as the allocation. Failed moves leave no history entry. Capacity changes alone create no placement. The runtime role can read history but cannot write it directly. Existing audit entries retain staff action details.
- The pre-migration backup at `%LOCALAPPDATA%\GGU Hostels\Backups\hostel_attendance_0009_20261221_100930.dump` restored successfully. The restored copy passed upgrade to 0010, downgrade to 0009 and re-upgrade. A synthetic test confirmed downgrade refusal after new history was recorded. All 22 existing application tables matched before and after local migration. Four triggers were enabled. In-process checks returned 200 for health and 401 for an anonymous placement history request. One baseline snapshot matched the existing allocation. Its timestamp is the migration time. No historical move-in date was inferred.
- Local tests covered exact Excel beds, duplicate and invalid input, legacy imports, floor zero, cross-hostel transfers, rollback, stale exits, restricted history and database consistency. Chrome checked filtering, assignment, moves and placement history at desktop and phone widths. Flutter tested refresh from an unconfirmed label to a verified placement. Android debug APK signature verification passed.
- **Deployment remains open.** The restricted role was tested in disposable PostgreSQL. Local development still lacks the separate runtime role. Provision and verify a non-owner login before deployment. Docker, iOS and physical-device verification remain open. Block-specific location policy and attendance marking are separate roadmap work.

## Phase 2B.4 — Temporary Warden coverage

- Super Admin can schedule, review and cancel coverage for one active block or an entire active hostel. A regular Warden can be linked to a shift. Both Wardens retain permanent assignments. The dashboard displays India Standard Time. The server uses offset-aware times and checks the interval on each request. The start is inclusive and the end is exclusive.
- The dashboard includes active coverage when identifying unstaffed hostels and blocks. Block-only access excludes whole-hostel surveys and location rules. The web client checks for changed assignments every 30 seconds. Refresh mobile after a new grant or early cancellation. Expiry clears cached Warden lists on the home screen. Data already displayed or downloaded cannot be recalled.
- Changes to either Warden's role or permanent assignments, disabling either account, hostel deactivation or reclassification, and deactivation of the covered block cancel affected pending and active shifts. Scheduling and cancellation produce separate history and audit entries. Leave reasons stay out of general audit details.
- Before the local upgrade, revision 0008 was backed up to `%LOCALAPPDATA%\GGU Hostels\Backups\hostel_attendance_0008_20261221_094125.dump` and restored separately. The restored copy passed upgrade to 0009, rollback to 0008 and re-upgrade. All 20 pre-existing application tables matched after local migration. Alembic found no drift. The local database contained zero coverage grants and zero cancellations at final check. In-process development checks returned 200 for health and 401 for anonymous coverage reads and creation.
- Nine coverage tests include timing boundaries on the same session, denied cross-block edits, rollback of an edit crossing expiry, concurrent overlap rejection, role restrictions, cancellation history, staffing gaps, prevention of access revival and production rejection of mutable history. Chrome exercised scheduling and cancellation using synthetic records and checked desktop and mobile widths. A Flutter widget test verified survey visibility and expiry. Android debug APK signature verification passed.
- **Deployment remains open.** The local development database lacks the restricted `hostel_runtime` role. Isolated PostgreSQL tests exercised that role. Follow SECURITY.md before deployment. The permanent assignments and credentials were left unchanged. Docker, iOS and physical-device testing were outside this Windows verification run.

## Phase 2B.3 — Chief Warden and Warden permissions

- Super Admin assigns a Chief Warden to Boys, Girls or both. Chiefs have read-only access to classified hostels in their categories. Unclassified hostels are excluded. Multiple Wardens can cover the same block. A Warden can cover complete hostels and specific active blocks in other hostels. No assignments means no resident access. Whole-hostel assignments include future blocks and residents without a block.
- The API applies access checks to counts, rosters, search, student details and history, imports, phone requests and decisions, room and bed operations, occupancy and Excel exports. Moves require both source and destination access. Block-only staff cannot access hostel-wide surveys or location rules. Staff access edits use the current revision, reject stale changes, revoke sessions and record audit entries. The dashboard identifies uncovered blocks.
- A revision 0007 archive was created and restored before the live database was observed at 0008. The live upgrade occurred between checks and was not rerun. A second archive of 0008 restored with three accounts, one hostel and one block. An isolated upgrade of the actual 0007 archive preserved the original account IDs, roles, hostel ID and code when compared to 0008. Alembic found no live schema drift. The live dashboard returned 200 and anonymous access to staff block options returned 401.
- Separate synthetic tests confirmed migration of existing Chief Wardens to both categories, retention of whole-hostel grants, and refusal to downgrade when access could widen. The regression suite tested mixed scopes, hidden and unclassified data, blocked cross-block operations, exports, concurrent access edits, and sign-out. Chrome exercised a whole-hostel to block reassignment and a Girls-only Chief Warden sign-in. Flutter analysis and API integration passed. The Android debug build passed signature verification.
- **Deployment gap** — Local PostgreSQL lacks the restricted hostel_runtime role. The isolated suite used that role. Provision a separate non-owner API login and verify its grants following SECURITY.md before production. Credentials and live assignments were left unchanged. Survey and location policies still operate at hostel level.

## Phase 2B.2 — Floors, rooms, beds and occupancy

- Super Admin manages floors under each block in **Rooms & beds**. Each floor has a permanent level, an editable name, a status and a revision. The API rejects duplicate names or levels in the same block, stale edits, invalid room locations and closure with open rooms. Floor changes appear in the audit log. Staff permissions still follow hostel assignments.
- The database enforces the hostel, block and floor relationship. Bed numbers run from 1 through room capacity. Room capacity controls, one allocation per student, unique occupied beds and assignment checks remain in force. The dashboard and workbook summarize housing by hostel, block, floor and room. The workbook omits student identities.
- Before upgrading the local database, a PostgreSQL custom archive of 0006 was read and restored into a separate temporary instance without ownership or ACL restoration. The restore confirmed two accounts, one hostel and zero blocks. The local upgrade to 0007 preserved all 13 compared tables, validated the room-to-floor foreign key and passed Alembic drift checks. There were no rooms to backfill locally. No sample inventory was added.
- A separate upgrade, downgrade to 0006 and re-upgrade rehearsal verified 12 floors across two hostels, 24 linked rooms and an occupied bed with its original assignment ID. Tests covered concurrent duplicate creation, access scopes, floor closure and reopening, invalid direct room updates, restricted database grants, occupancy totals and spreadsheet formula handling.
- Chrome tested creating, renaming, deactivating and reactivating floors, adding rooms, assigning and moving a resident between floors, updating capacity, viewing residents, filtering and downloading Excel. Desktop and narrow layouts passed. Local dashboard HTTP 200 and anonymous floor creation HTTP 401 were confirmed.
- **Still open** — Reconcile the real campus inventory and staff permissions before use. Block-specific attendance checks and student eligibility remain separate work.

## Phase 2B.1 — Hostel categories and named blocks

- New hostel complexes require Boys or Girls. Existing complexes remain unclassified until reviewed. Super Admin can create, rename, deactivate and reactivate blocks. Staff read access follows existing hostel assignments. Block codes are permanent within each complex. Room records reference the parent hostel and block code together.
- The local PostgreSQL database was backed up before the 0005 to 0006 migration. The archive was read and restored into a separate temporary cluster. Revision 0005 and both accounts were confirmed there. After the local migration, comparisons of 12 existing tables matched, the room foreign key was validated and Alembic found no drift. The local database had no hostels or rooms. No example complexes or blocks were inserted.
- On disposable PostgreSQL, two hostels sharing code A across four rooms produced two separate block records. Upgrade, downgrade and re-upgrade retained the room links and left categories unset. Automated checks cover access restrictions, duplicate creation under concurrency, stale edits, invalid labels, inactive hostels, category changes with residents and deactivation with rooms or residents.
- Chrome created categorized hostels, filtered by category, created and renamed a block, checked desktop and phone layouts and created rooms using its original code. The local dashboard returned HTTP 200 and an anonymous block request returned HTTP 401. Backend lint, pip check, the admin build and Flutter analysis passed.
- Existing student-only labels do not create blocks. Registered blocks restrict new nonempty block labels. Location rules still evaluate the entire hostel.

## Phase 2 — GPS and registered Wi-Fi

- The Super Admin can review survey candidates, edit ordered corners, approve a version, load earlier rules and suspend checks. Other staff can read rules within their scope. The student initiates a one-time signed check from the linked phone. The server uses the assigned hostel and current approved version.
- The local hostel_attendance database was backed up and the archive read with pg_restore before upgrading 0004 to 0005. Seven existing table counts matched and Alembic found no schema drift. No real rules were published. A disposable database passed upgrade, downgrade and re-upgrade. The local challenge endpoint returned 401 without authentication.
- PostgreSQL 18 tests used synthetic boundaries and the local distance calculation. Cases covered overlapping hostels, shared radios, stale rule changes, missing or incorrect Wi-Fi, mock readings, inaccurate or stale GPS, the boundary, outside positions, invalid signatures and simultaneous submissions. Audit checks verified that student result details omit raw GPS and radio identifiers.
- Chrome approved and suspended a synthetic rule. The numbered preview was checked at desktop and phone widths. Flutter signed a synthetic reading and received VERIFIED from FastAPI. The Android emulator debug build passed APK signature verification (v2). Its API address is 10.0.2.2 on port 8000.
- **Open gates** include PostGIS execution in staging, live Google satellite map editing, iOS build and permissions, physical Android and iOS readings, campus IT confirmation of radio ownership and independent inside/outside error measurements. The CI matrix includes PostGIS but has not run here. No PostGIS extension or campus survey samples were available locally. Production location checks require PostGIS. Signed readings alone cannot establish sensor integrity. Review results do not create a case queue.

## Phase 1B.1 — Admin website

The admin redesign uses the supplied GGU mark, solid university colors, local fonts and an original campus illustration. The overview uses scoped, current roster and device counts. It does not claim attendance results. Staff can use search, filters and pagination, edit student profiles and change their own passwords. Super admins can transfer students, edit staff assignments and reset other staff passwords. Transfers, assignment changes and password updates revoke affected sessions.

A local Chrome test with synthetic data covered sign-in, staff reassignment, student creation, editing and transfer, reload, sign-out, warden scope, password changes and sign-in with the new credential. It opened the survey, phone request list and audit details. Desktop and narrow mobile browser layouts were checked. The browser run used a separate empty test database with development OTP delivery. Live Maps, real email, staging HTTPS and physical phone acceptance remain open. The prior website used revision 0003. Rooms and beds require revision 0004.

## Phase 1B.2 — Mobile foundation

The Android and iOS projects are included in `mobile/`. The app uses the GGU sign-in screen, device-local secure storage and foreground location for the warden survey and voluntary student check. Android disables backups and limits debug HTTP to local development hosts. Non-debug clients require an HTTPS API URL. Android release signing remains unconfigured.

Android debug 0.1.0+1 built locally with Flutter 3.41.5, minimum API 26 and target 36. Android SDK tools verified the APK v2 signature and the packaged permissions. Installation succeeded on a read-only Android 16 API 36.1 emulator. Two cold starts exceeded the ADB wait limit. Android logged first display after 17.6 and 12.1 seconds using software rendering. Both reached sign-in. Switching to Warden displayed the masked password field. Measure startup on real phones before acceptance. Gradle emitted Java 8 source and target compatibility warnings. The initial Windows build used temporary staging. The helper was subsequently verified during Phase 1B.3.

The Android emulator reached the local API health endpoint at `10.0.2.2:8000` with HTTP 200. This network check used the emulator shell. The widget tests use a fake session. Neither test verifies real OTP delivery or device binding.

The iOS configuration targets iOS 15 and includes the Wi-Fi entitlement. Property lists and entitlements parsed on Windows. Compilation on macOS, signing and physical device tests are pending. CI now includes Android and unsigned iOS builds.

## Phase 1B.3 — Mobile acceptance in progress

The Flutter client ran against a loopback FastAPI server and migrated, disposable PostgreSQL with synthetic student and warden accounts. The integration test passed for OTP sign-in, session restore, concurrent renewal, automatic recovery after an invalid access token, logout, repeat login, replacement rejection, approval, old session invalidation and login on the replacement. This test uses development OTPs and in-memory substitutes for OS secure storage. Run `python -m pytest -q tests/mobile_acceptance.py` from backend after the disposable test database setup and Flutter package installation. This explicit test is separate from the normal backend suite.

Wardens can now page through rosters with 50 records per page. The mobile client ignores superseded roster responses and limits waits for full HTTP responses. The Windows build helper produced an updated Android debug APK and apksigner verified its v2 signature. The earlier launch check applies to the previous binary. The rebuilt binary still needs launch and device acceptance. No authorized physical Android device was connected. Real email, location consent and Wi-Fi behavior, hardware storage, large roster and network interruption tests, iOS and HTTPS staging remain open.

## Phase 1C.1 — University overview and device directory

Super Admin can see active wardens, uncovered active hostels, missing phone links, survey totals, valid session counts and recent audit activity. The visible overview refreshes every minute. Device search, current hostel filters, revocation and history are available under Devices. The directory omits hardware identifiers, public keys and tokens. Unlinking checks the selected device under the student's database lock. The overview and device directory introduced no schema changes.

Chrome verified the overview, filtered links, synthetic phone registration, search, unlinking, revoked history and warden navigation restrictions. Backend tests covered role restrictions, response fields, pagination and stale device selection. The test servers used separate databases. Attendance statistics remain unavailable until Phase 4.

## Phase 1C.2 — Rooms, beds and occupancy

**Local migration and isolated acceptance passed.** The local hostel_attendance database was backed up and upgraded from 0003 to 0004. The archive was read back with pg_restore. All 12 existing application tables matched their pre-migration contents. At migration time there were two staff accounts and no students or hostels. The room report and workbook functions returned the expected empty inventory for both roles. The local browser reached staff sign-in. Authenticated Chrome workflows ran on separate synthetic data.

- The Super Admin configures rooms by hostel, block, floor and number. Capacity is derived from numbered beds. Rooms close and reopen by changing capacity. Occupied locations and assigned bed numbers are protected. Block and floor groups come from the room inventory.
- Wardens assign and move students within their assigned hostels or blocks. Chief wardens have read-only reporting in assigned categories. Students cannot access the room management endpoints. Inter-hostel transfers require Super Admin privileges. Changes are audited.
- Existing block and room text is retained without guessing bed numbers. The first configured room enables managed allocations for a hostel. Resolve existing residents through **Review students** before admitting new students. Capacity enforcement applies to managed hostels. Verify all room counts against campus records before relying on vacancy figures.
- Chrome on disposable data created rooms across two floors, assigned and moved a resident, checked occupancy after a capacity change, filtered by floor, downloaded an Excel workbook and opened the room roster. Desktop and 390-pixel views were checked.
- Six housing test cases cover access, Excel output, existing records, room capacity, stale changes, exit, imports, concurrent allocation, failed transfer rollback, successful transfer and direct database constraints. Two concurrent admissions for the same bed returned one success and one conflict. The workbook test checked that a formula-like label remained plain text.
- Migration 0004 passed upgrade, downgrade to 0003 and re-upgrade on temporary PostgreSQL. Running the local upgrade helper twice on a separately seeded 0003 database preserved the original room label and created no inferred allocation. Downgrade drops housing data.

## Phase 1C.3–1C.8 — Administration review

- **1C.3 Student history.** Profiles show registration, housing changes, devices and phone decisions. New Excel registrations now create an individual student event. Older imports may lack that event. Expired phone requests are labeled and decision notes are withheld from the warden history response.
- **1C.4 Staff permissions.** The matrix describes fixed roles. Assignments, role changes and session revocation are available to Super Admin. Competing administrator changes lock both accounts in a consistent order and recheck authority. Assignment history records previous and resulting hostel IDs.
- **1C.5 Devices.** Platform counts, history and filters are implemented. Both the directory and the profile send the expected device ID on unlink.
- **1C.6 Security and audit.** Date ranges are checked and CSV export asks for narrower filters above 5,000 rows. Formula-like text is escaped. Counter windows follow the 15-minute authentication policy.
- **1C.7 System.** Health and settings are read-only. Deployment configuration remains server-managed. Checking the schema version no longer aborts the database transaction when the account lacks permission. Reapply runtime-grants.sql as schema owner for restricted deployments to grant read access to the version column. The local development database does not have the restricted runtime role. Production role setup and staging acceptance remain open.
- **1C.8 Navigation.** Global search opens the selected student, staff profile or matching phone. Ctrl+K preserves an already open dialog. Chrome exercised these links, role restrictions, the security center and the schema health display.

## Local verification

| Check | Result | Scope |
|---|---|---|
| Backend | **121 passed** | Python 3.13 and disposable PostgreSQL 18. Includes the inactive-hostel dashboard regression and nine temporary coverage tests. API transactions run with SET LOCAL ROLE hostel_runtime against the migrated schema. |
| Schema | Passed | Local revision 0013 confirmed. Alembic reported no drift after the upgrade. Rollback and re-upgrade were tested only on disposable databases. |
| Admin | **3 session tests and 1 Chrome workflow passed** | TypeScript and Vite production build passed. Session tests cover renewal, account separation and logout failures. |
| Dependencies | Passed within tested scope | pip check passed. npm audit and pip-audit of pinned Python requirements reported no known vulnerabilities. The Python audit excluded unlisted transitive dependencies. |
| Flutter | **6 tests and 1 integration workflow passed** | Flutter 3.41.5 analyzer clean. Android debug APK built and verified with APK Signature Scheme v2. Tested manual identity fallback, API URL policy, student OTP, Warden password plus OTP screens, temporary survey access, student allocation refresh and linked-phone integration with a block policy. |
| Static checks | Passed | Ruff checks on application and tests. Compose and workflow YAML parsed locally. Docker is unavailable on this machine. GitHub Actions has not run. |

## Findings and current controls

| Area | Implemented | Verification or limit |
|---|---|---|
| OTP and secrets | No fallback logging. Production rejects development mode, weak or reused secrets, missing mail setup and unsafe origins. Verified STARTTLS and generic delivery failures. | Simulated SMTP success and failure, redaction, request validation and rollback tests. Operator confirmed live Brevo OTP login. Delivery failures were simulated locally. |
| Login and sessions | Database counters by source and account, superseded codes invalidated, single-use refresh tokens, absolute expiry, session-backed access checks and immediate server revocation on logout or credential changes. | Concurrent OTP and refresh checks, resend, throttling, logout race, password reset and disable/re-enable tests. |
| Email changes | Direct edits blocked. A super admin initiates. A signed-in student verifies both mailboxes and all sessions end. | Role, wrong-code, successful confirmation and development-mode rejection tests. Requires SMTP and access to both addresses. |
| Phone changes | Superseding requests use new IDs. The runtime role cannot edit submitted keys, metadata or timestamps. Requests expire after 24 hours. Replacements after unlinking still need approval. | Concurrent approvals, stale IDs, transfer, revocation, exit, expiry and column privilege tests. Native key assurance remains a Phase 4 requirement. |
| Scope and privacy | Read/write rules tested across hostels. Family details omitted from roster pages. New audit entries redact sensitive fields. Runtime role cannot update, delete or truncate audit records. | Administrative, chief warden, assigned warden, other warden and student paths tested. Existing historical data needs a separate retention review. |
| Clients | Browser refresh cookie with production Secure, HttpOnly, SameSite Strict, origin and custom header checks. Access token held in memory. Clients coordinate refresh. Mobile release builds require HTTPS. | API and JS tests with simulated clients. Local Chrome workflow passed. Staging and device tests still required. |
| Spreadsheets | Import limits on bytes, expanded size, entries and rows. Reject worksheet formulas. Force exported text to literal cells. | Malformed, oversized, formula, duplicate, partial import and exported cell tests. |
| Survey | Mock samples excluded from analysis and labelled in exports. Unknown Wi-Fi metadata distinguished in the API. GPS alone determines map colors. Any-network calculations labelled as simulations. | Block policies are available. Campus measurements and physical-device validation remain open. |
| Operations | Non-root API image, explicit build inputs, verified TLS to the Supabase pooler, loopback development API, unused Redis service removed. CI, runtime grants and expiration cleanup supplied. | Live HTTPS checked. Independent image inspection, proxy trust review, scheduled purge and hosted CI remain open. Local Compose is development-only. |

## Gates before signing off Phase 1A

- [ ] Run the CI workflow in the hosting repository and inspect the built image and network exposure. Verify the deployment uses a separate restricted database login and a trusted HTTPS proxy.
- [ ] Use approved staging inboxes to verify code delivery, failures and confirmed email changes. Inspect actual proxy, application and email logs for sensitive data.
- [ ] Run browser login, refresh, sign-out and cross-origin checks over staging HTTPS. Check source throttling with the actual campus network.
- [ ] Assign the incident owner and deputy. Approve data retention, legacy log handling and the process for inaccessible inboxes. Schedule and verify cleanup.

See [SECURITY.md](SECURITY.md) for the role matrix, configuration, retention proposal and deployment instructions. **Migration 0003 requires everyone to sign in again and resubmit pending phone changes.** Apply [runtime-grants.sql](backend/runtime-grants.sql) with the deployment owner after migration.

## Recommended delivery order

Keep the original phase numbers for traceability. Finish the shared foundation first. Each row ends with evidence required to close it.

| Milestone | Deliverables | Exit evidence |
|---|---|---|
| **1A — Finish staging acceptance** | Local hardening and regression tests passed. Follow the open checklist above. | Record deployment and operational evidence before approval. |
| **1B.3 — Client acceptance** | Verify iOS build, signing, HTTPS staging endpoints, permissions and secure storage on devices. Test large rosters and network interruptions. | Real devices and browser complete login, renewal, logout, transfer, exit and phone replacement. Old hostel access ends after transfer. Verify read-only users. Record platform versions and results. |
| **1C — Expand administration** | 1C.1 through 1C.8 implemented and reviewed locally. System configuration is read-only in the portal. | Local regression and browser checks passed. Validate real room inventory, restricted deployment credentials and institutional policies before rollout. |
| **0 — Validate the survey** | Validate survey classifications. Survey corners, floors, rooms, corridors, terrace, courtyard and outside distances on multiple phone models and at different times. Test map and Excel output. | For each hostel, record sample counts, missing fixes, indoor rejection and outdoor acceptance rates by device and zone. Agree thresholds before evaluating a separate validation set. Repeat weak areas. |
| **2 — Verify location** | Local pilot implemented. Validate PostGIS, the satellite editor and physical devices before rollout. | Boundary, adjacent hostel, stale, mock, missing Wi-Fi and poor GPS cases pass automated tests. Independent field readings meet the agreed error limits. Ambiguous readings go to review. |
| **2B — Hostel hierarchy** | Categories, blocks, floors, occupancy and staff permissions passed local verification through 2B.7 including temporary coverage, student placements and dashboards. | Verify campus staff assignments, student allocation, site measurements, access point ownership and end-to-end workflows before campus use. |
| **3 — Verify identity** | Obtain institutional privacy approval before collecting faces. Define enrollment, liveness, one-to-one matching, encrypted templates, limited access, deletion and a supervised alternative. | Document false matches and rejections under varied lighting and device conditions. Demonstrate withdrawal, exit deletion, fallback and appeal handling. Keep biometrics disabled until approved. |
| **4 — Record attendance** | Add time-zone-aware schedules, roster snapshots, server-opened roll calls, short-lived single-use challenges, device signatures, integrity checks and linked location and identity results. Enforce one record per student per roll call. Add leave, late, pending review and audited corrections. | Simultaneous retries yield one record. Closed windows, stale proofs and revoked devices cannot mark. Network failure has a recoverable state. A warden can reconcile every roster entry and review correction history. |
| **5 — Report and reconcile** | Build scoped dashboards, PDF and Excel exports and approved absence email workflows with retries and duplicate suppression. | Totals match a controlled roster containing transfers, leave, corrections and unresolved cases. No cross-hostel data or premature absence emails. Verify recipients in a test mailbox. |
| **6 — Student access and reminders** | Personal calendar, monthly history, correction requests, push preferences and English, Telugu and Hindi text. | Students see only their own records. Test shared-device logout, token rotation, denied notifications, localization and accessible layouts. Sensitive details stay off lock screens. |
| **Release — supervised pilot** | Run one hostel alongside the manual register. Monitor failures, peak load and discrepancies. Rehearse restore, rollback, support escalation and manual continuity. | Reconcile every discrepancy, meet agreed service and error targets, resolve critical and high findings, and obtain operational and privacy sign-off before expanding hostel by hostel. |

**First usable milestone** — demonstrate one synthetic student and two hostel assignments through login, transfer, phone replacement and exit on staging. Then collect approved survey data. Keep the existing attendance register authoritative until the supervised pilot passes.
