# Hostel attendance readiness

**Phase 2B.2 passed local verification. Production and campus acceptance remain open.** Keep real student data and official attendance out of this build. A location result never creates an attendance record.

## Phase 2B.2 — Floors, rooms, beds and occupancy

- Super Admin manages floors under each block in **Rooms & beds**. Each floor has a permanent level, an editable name, a status and a revision. The API rejects duplicate names or levels in the same block, stale edits, invalid room locations and closure with open rooms. Floor changes appear in the audit log. Staff permissions still follow hostel assignments.
- The database enforces the hostel, block and floor relationship. Bed numbers run from 1 through room capacity. Room capacity controls, one allocation per student, unique occupied beds and assignment checks remain in force. The dashboard and workbook summarize housing by hostel, block, floor and room. The workbook omits student identities.
- Before upgrading the local database, a PostgreSQL custom archive of 0006 was read and restored into a separate temporary instance without ownership or ACL restoration. The restore confirmed two accounts, one hostel and zero blocks. The local upgrade to 0007 preserved all 13 compared tables, validated the room-to-floor foreign key and passed Alembic drift checks. There were no rooms to backfill locally. No sample inventory was added.
- A separate upgrade, downgrade to 0006 and re-upgrade rehearsal verified 12 floors across two hostels, 24 linked rooms and an occupied bed with its original assignment ID. Tests covered concurrent duplicate creation, access scopes, floor closure and reopening, invalid direct room updates, restricted database grants, occupancy totals and spreadsheet formula handling.
- Chrome tested creating, renaming, deactivating and reactivating floors, adding rooms, assigning and moving a resident between floors, updating capacity, viewing residents, filtering and downloading Excel. Desktop and narrow layouts passed. Local dashboard HTTP 200 and anonymous floor creation HTTP 401 were confirmed.
- **Still open** — Reconcile the real campus inventory and staff permissions before use. Phase 2B.3 covers Chief Warden and Warden assignments. Block-specific attendance checks and student eligibility remain separate work.

## Phase 2B.1 — Hostel categories and named blocks

- New hostel complexes require Boys or Girls. Existing complexes remain unclassified until reviewed. Super Admin can create, rename, deactivate and reactivate blocks. Staff read access follows existing hostel assignments. Block codes are permanent within each complex. Room records reference the parent hostel and block code together.
- The local PostgreSQL database was backed up before the 0005 to 0006 migration. The archive was read and restored into a separate temporary cluster. Revision 0005 and both accounts were confirmed there. After the local migration, comparisons of 12 existing tables matched, the room foreign key was validated and Alembic found no drift. The local database had no hostels or rooms. No example complexes or blocks were inserted.
- On disposable PostgreSQL, two hostels sharing code A across four rooms produced two separate block records. Upgrade, downgrade and re-upgrade retained the room links and left categories unset. Automated checks cover access restrictions, duplicate creation under concurrency, stale edits, invalid labels, inactive hostels, category changes with residents and deactivation with rooms or residents.
- Chrome created categorized hostels, filtered by category, created and renamed a block, checked desktop and phone layouts and created rooms using its original code. The local dashboard returned HTTP 200 and an anonymous block request returned HTTP 401. Backend lint, pip check, the admin build and Flutter analysis passed.
- Chief wardens still see all hostels. Existing student-only labels do not create blocks. Registered blocks restrict new nonempty block labels. Location rules still evaluate the entire hostel.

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
- Wardens assign and move students within assigned hostels. Chief wardens have read-only reporting across hostels. Students cannot access the room management endpoints. Inter-hostel transfers require Super Admin privileges. Changes are audited.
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
| Backend | **82 passed** | Python 3.13 and disposable PostgreSQL 18. Includes four new floor and occupancy tests. API transactions run with SET LOCAL ROLE hostel_runtime against the migrated schema. |
| Schema | Passed | Local revision 0007 confirmed with no Alembic drift. Rollback and re-upgrade were tested only on a disposable database. |
| Admin | **3 session tests and 1 Chrome workflow passed** | TypeScript and Vite production build passed. Session tests cover renewal, account separation and logout failures. |
| Dependencies | Passed at review time | npm audit returned zero findings including development tools. pip-audit reported no known vulnerabilities in the review environment. Pinned backend requirements installed in a fresh environment and pip check passed. |
| Flutter | **3 tests and 1 integration workflow passed** | Flutter 3.41.5 analyzer clean. Tested API URL policy, student OTP and warden password plus OTP screens. |
| Static checks | Passed | Ruff checks on application and tests. Compose and workflow YAML parsed locally. Docker is unavailable on this machine. GitHub Actions has not run. |

## Findings and current controls

| Area | Implemented | Verification or limit |
|---|---|---|
| OTP and secrets | No fallback logging. Production rejects development mode, weak or reused secrets, missing mail setup and unsafe origins. Verified STARTTLS and generic delivery failures. | Simulated SMTP success and failure, redaction, request validation and rollback tests. Live inbox pending. |
| Login and sessions | Database counters by source and account, superseded codes invalidated, single-use refresh tokens, absolute expiry, session-backed access checks and immediate server revocation on logout or credential changes. | Concurrent OTP and refresh checks, resend, throttling, logout race, password reset and disable/re-enable tests. |
| Email changes | Direct edits blocked. A super admin initiates. A signed-in student verifies both mailboxes and all sessions end. | Role, wrong-code, successful confirmation and development-mode rejection tests. Requires SMTP and access to both addresses. |
| Phone changes | Superseding requests use new IDs. The runtime role cannot edit submitted keys, metadata or timestamps. Requests expire after 24 hours. Replacements after unlinking still need approval. | Concurrent approvals, stale IDs, transfer, revocation, exit, expiry and column privilege tests. Native key assurance remains a Phase 4 requirement. |
| Scope and privacy | Read/write rules tested across hostels. Family details omitted from roster pages. New audit entries redact sensitive fields. Runtime role cannot update, delete or truncate audit records. | Administrative, chief warden, assigned warden, other warden and student paths tested. Existing historical data needs a separate retention review. |
| Clients | Browser refresh cookie with production Secure, HttpOnly, SameSite Strict, origin and custom header checks. Access token held in memory. Clients coordinate refresh. Mobile release builds require HTTPS. | API and JS tests with simulated clients. Local Chrome workflow passed. Staging and device tests still required. |
| Spreadsheets | Import limits on bytes, expanded size, entries and rows. Reject worksheet formulas. Force exported text to literal cells. | Malformed, oversized, formula, duplicate, partial import and exported cell tests. |
| Survey | Mock samples excluded from analysis and labelled in exports. Unknown Wi-Fi metadata distinguished in the API. GPS alone determines map colors. Any-network calculations labelled as simulations. | No access point approval or location enforcement until Phase 2. Verify on site before selecting thresholds. |
| Operations | Non-root API image, explicit build inputs, private database network, loopback development API, unused Redis service removed. CI, runtime grants and expiration cleanup supplied. | Container build, real proxy, scheduled purge and hosted CI require deployment checks. Local Compose is development-only. |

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
| **2B — Hostel hierarchy** | Categories, blocks, floors and occupancy passed local verification through 2B.2. Next is 2B.3 staff permissions. | Verify delegated access, student allocation, block-specific location rules and end-to-end workflows before campus use. |
| **3 — Verify identity** | Obtain institutional privacy approval before collecting faces. Define enrollment, liveness, one-to-one matching, encrypted templates, limited access, deletion and a supervised alternative. | Document false matches and rejections under varied lighting and device conditions. Demonstrate withdrawal, exit deletion, fallback and appeal handling. Keep biometrics disabled until approved. |
| **4 — Record attendance** | Add time-zone-aware schedules, roster snapshots, server-opened roll calls, short-lived single-use challenges, device signatures, integrity checks and linked location and identity results. Enforce one record per student per roll call. Add leave, late, pending review and audited corrections. | Simultaneous retries yield one record. Closed windows, stale proofs and revoked devices cannot mark. Network failure has a recoverable state. A warden can reconcile every roster entry and review correction history. |
| **5 — Report and reconcile** | Build scoped dashboards, PDF and Excel exports and approved absence email workflows with retries and duplicate suppression. | Totals match a controlled roster containing transfers, leave, corrections and unresolved cases. No cross-hostel data or premature absence emails. Verify recipients in a test mailbox. |
| **6 — Student access and reminders** | Personal calendar, monthly history, correction requests, push preferences and English, Telugu and Hindi text. | Students see only their own records. Test shared-device logout, token rotation, denied notifications, localization and accessible layouts. Sensitive details stay off lock screens. |
| **Release — supervised pilot** | Run one hostel alongside the manual register. Monitor failures, peak load and discrepancies. Rehearse restore, rollback, support escalation and manual continuity. | Reconcile every discrepancy, meet agreed service and error targets, resolve critical and high findings, and obtain operational and privacy sign-off before expanding hostel by hostel. |

**First usable milestone** — demonstrate one synthetic student and two hostel assignments through login, transfer, phone replacement and exit on staging. Then collect approved survey data. Keep the existing attendance register authoritative until the supervised pilot passes.
