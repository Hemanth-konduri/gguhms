# Hostel Attendance System: Implementation Guide

This repository covers the pilot survey, hostel management, block location checks, identity review and supervised roll calls with attendance receipts and corrections. See [readiness](READINESS.md) before using real data.

| Folder | What it is | Status |
| --- | --- | --- |
| `backend/` | REST API (Python, FastAPI, PostgreSQL) | Survey and management APIs with Phase 1A controls. See [verification](READINESS.md) |
| `admin/` | Admin web panel (React + TypeScript) | Survey, management and location rules |
| `mobile/` | Student and warden app (Flutter) | Android and iOS projects included. See READINESS.md for test coverage. |

## 1. What you need installed

- Docker Desktop (runs the database and the API)
- Node.js 22 (admin panel)
- Flutter 3.41.5, with Android Studio; Xcode on a Mac for iPhone builds
- Python 3.13 (only if you want to run the backend tests without Docker)

## 2. Start the backend

```bash
cd backend
cp .env.example .env
# open .env and set POSTGRES_PASSWORD, JWT_SECRET and OTP_SECRET separately with:
#   python -c "import secrets; print(secrets.token_urlsafe(48))"
cd ..
docker compose --env-file backend/.env up -d --build
```

This development stack binds the API to loopback and runs migrations against a private PostgreSQL service with PostGIS. Redis is unused and omitted. Use synthetic data only. Existing persistent volumes retain their original database passwords. Back them up and rotate credentials through PostgreSQL before switching configuration.
Check it: open http://localhost:8000/health (shows `{"status":"ok"}`) and
http://localhost:8000/docs (every endpoint, testable in the browser).

Create the first super admin:

```bash
docker compose --env-file backend/.env exec api python -m app.cli create-admin \
  --name "Your Name" --email you@ggu.edu.in
```

Enter the initial password interactively.

**Login codes (OTP).** With `DEV_MODE=true` the code is shown on the login
screen, so you can test without email. For staging follow [SECURITY.md](SECURITY.md), set `APP_ENV=production`, `DEV_MODE=false` and
fill in the `SMTP_*` lines in `.env`; codes are then emailed. Students log in
with their roll number and receive the code at the email in their record. SMS
is not used because OTP SMS in India needs DLT registration.

## 3. Start the admin panel

```bash
cd admin
cp .env.example .env        # points to http://localhost:8000/api/v1
npm ci --ignore-scripts
npm run dev
```

Open http://localhost:5173 and sign in as the super admin. Then:

1. In **Hostels**, create one record per complex. For example, choose Boys, enter APJ Abdul Kalam Hostel and give it a unique code. Filter for Unclassified to review older records. Confirm each category before saving.
2. Select **Blocks** beside the complex. Add each block with its display name and a permanent short code. For example, use A for A Block or K for Krishna Block. Use this code in room records and imports. Different complexes can reuse the same block code.
3. In **Staff**, select whole hostels or individual blocks for each Warden. Assign Chief Wardens to Boys, Girls or both for read-only access.
4. Configure **Rooms & beds** before admitting residents where possible. In **Students**, add a student manually or use the Excel template. Review rejected rows after importing.

The overview counts current residents and linked devices. Select a hostel to open its student list. Select a student name for profile editing, transfers and account actions. Super admins manage staff under **Staff → Manage**. All staff can change their own password in the sidebar. Password changes end all active sessions.

For the optional Chrome workflow test, use a fresh empty migrated local database named `hostel_test` and activate the backend Python environment. Set `TEST_DATABASE_URL` with host 127.0.0.1 and provide separate generated `JWT_SECRET` and `OTP_SECRET` environment variables. From `admin`, run `npx playwright test` with Chrome installed. The test launches dedicated servers on ports 5187 and 8107. It writes fictional records and saves screenshots in `admin/test-results`. Use a different disposable database instance from the backend suite.

### Super Admin overview

The overview refreshes every minute while visible. Select active wardens to open the warden list, students without a phone to review missing links, or an activity to filter the audit log. Session counts include unexpired, unrevoked sessions across roles. A person can have several sessions.

Open **Devices** to search by student, roll number or phone model. Filter by current hostel and linked or revoked status. Unlinking a lost phone signs the student out and cancels pending codes and change requests. A replacement needs approval in **Phone changes**. The confirmation checks that the selected phone is still current.

Use **Ctrl+K** to find a page or hostel. Super Admin can also open specific student, staff and phone records. The student profile includes device history and a registration timeline. Staff profiles include activity and session revocation. **Audit log** includes the security center and filtered CSV exports of up to 5,000 events. **System** displays health checks and read-only policy settings. Manage policy values through the server configuration.

### Phase 2B.7 — Dashboard and local access

Use **Overview** to check occupancy and category totals for assigned active hostels and blocks. Super Admin can review location rule readiness, staffing gaps and scheduled coverage. Deactivation suspends permanent staff access. Review existing grants before reactivation.

The local API uses `DATABASE_URL` in `backend/.env`. Keep the owner connection in `backend/.env.migrations` under `MIGRATION_DATABASE_URL`. Run the housing helper from a fresh shell without a database URL override. It targets 0011. Full test environments migrate to the repository head.

### Phase 2B.5 — Student allocation and placement history

1. In **Students**, choose a hostel and filter by block. The roster and profile show the confirmed floor and bed. A room label by itself is provisional. Open **Rooms & beds → Review students** to resolve missing beds.
2. Use **Assign bed** or **Move bed** from the student profile. A Warden needs access to both blocks. Only Super Admin can transfer across hostels. If another operator changes a bed before a move, transfer or exit, reopen the profile before retrying.
3. To register students in bulk, download the Excel template. The optional `bed` column accepts one whole bed number within the selected room's capacity. A blank or omitted column selects the lowest free bed in managed rooms. Invalid, occupied and out-of-range choices fail that row. Leave the column blank where room inventory has not been configured.
4. Super Admin can open **Students → student name → Placements** to review confirmed assignments, moves and releases in India time. An existing assignment recorded during upgrade only confirms occupancy at migration time. Check **History** for older staff actions. Unconfirmed labels are excluded.
5. Students can refresh the home screen to see their own current hostel, block, floor, room and bed. A transfer ends the existing session. Sign in again to load the new hostel.

### Phase 2B.4 — Temporary Warden coverage

1. Sign in as Super Admin and open **Coverage → Schedule coverage**. Select the hostel, then a specific block or explicitly choose **Entire hostel**.
2. Choose the covering Warden. If none are available, check **Staff** for another active Warden who does not already have permanent access to that area. Optionally link the permanently assigned Warden who is away. Both retain their usual access. Disable an account separately if access must be suspended.
3. Enter dates in India Standard Time. Leave the start blank for immediate access. Enter a future end and a short operational reason. Avoid personal leave details.
4. Refresh Coverage to check the current status. Use **Cancel coverage** with a reason to stop an active assignment or withdraw a scheduled one. Expired and cancelled entries remain in history. To correct an entry, cancel and reschedule.
5. On mobile, tap refresh on the Warden home screen after a new assignment or early cancellation. The web dashboard checks for changes every 30 seconds. Neither requires a new sign-in. The server checks access on each request. A block assignment excludes hostel-wide surveys and location rules. An entire-hostel assignment includes future blocks and residents without a block.

### Phase 2B.3 — Staff assignments

1. Sign in as Super Admin. Open **Staff** and select **Add staff member** or **Manage → Edit details** for an existing account.
2. Select **Chief warden** and choose Boys, Girls or both. Separate chiefs can cover each category. A single chief covering both sees all classified complexes. Review unclassified hostels in **Hostels** before expecting them to appear.
3. Select **Warden** to grant individual blocks or an entire hostel. Whole-hostel access includes future blocks, residents without a block, surveys and hostel location rules. For a block-only assignment, leave its parent hostel unchecked. Several wardens can cover the same block. An unassigned warden sees no residents.
4. Save and have the staff member sign in again. Role and assignment changes end existing sessions. A stale edit requires a refresh. Review the access summary and activity in the staff profile. The overview lists active hostels or blocks without a covering active warden.

These assignments remain until changed. Block-only staff cannot operate the hostel-wide pilot survey or view hostel-wide location rules. Reports and exports reflect only their assigned blocks. An authorized warden needs access to both the current and destination block to move a bed assignment within a hostel.

### Phase 2B.2 — Floors, rooms and beds

For an existing Windows development database at revision 0003 through 0010, back up the database, verify restoration and use the terminal configured with its local migration-owner `DATABASE_URL`. The helper reads the separate migration file first when the shell has no URL override. Older installations can use the owner URL from `backend/.env` until credentials are separated. Run this from the project root.

```powershell
.\.venv\Scripts\python.exe .\backend\upgrade_rooms.py
```

The helper accepts a loopback PostgreSQL connection with the psycopg driver and database name `hostel_attendance` or `hostel_test`. It verifies revision 0011 and can be rerun. Use the deployment process in SECURITY.md for staging. Restart older API processes and refresh the admin tab.

1. Open **Rooms & beds** and select a hostel. Choose **Add floor** under **Blocks & floors**. Pick an active block, enter a permanent floor number (0 for ground, negative for basements) and a display name. Existing room levels are registered automatically during upgrade. Use **Add room** to select a registered block and floor and enter a room number and capacity. Room numbers are unique across floors within a block. Beds are numbered from 1 through capacity.
2. Creating the first room enables managed allocation for that hostel. Existing students keep their original labels. Choose **Review students**, open each student and select **Assign bed**. Registration and inbound transfers pause until current residents have beds. Other hostels retain the existing registration flow until their first room is added.
3. For a move, open a resident and choose **Move bed**. Choose **Transfer** to change hostels as Super Admin. Additions and transfers to managed hostels require a configured room. Excel imports use the requested bed or take the lowest free bed when blank. Review any rejected rows before resubmitting. Exit releases the bed.
4. Use **Beds** to inspect available numbers and residents. In **Edit room**, remove only unused bed numbers from the high end. Set capacity to zero to close an empty room and increase it to reopen. Occupied rooms cannot be renamed or moved. Filter by block, floor and status, or export all accessible hostels or a selected hostel to Excel. Assignment counts represent registered housing, not attendance.
5. Expand a block to compare occupied and free beds by floor. **Show rooms** filters the inventory to one floor. The summary at the top stays hostel-wide. **Export Excel** includes Hostels, Blocks, Floors and Rooms for the selected hostel or all accessible hostels. Move residents and close or relocate open rooms before deactivating a floor. Reactivating a floor leaves its closed rooms at zero capacity.

## 4. Run the mobile app

The native projects are included. Keep the backend running on port 8000. Start an Android emulator in Android Studio's Device Manager. From the repository root in PowerShell run

```powershell
cd mobile
flutter pub get --enforce-lockfile
flutter analyze --no-pub
flutter test --no-pub
.\build-debug.ps1
flutter devices
# Replace emulator-5554 with the emulator ID listed above.
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" -s emulator-5554 install -r .\build\app\outputs\flutter-apk\app-debug.apk
```

Open **GGU Hostels** on the emulator. Use **Student** with a test roll number or **Warden** with a test staff account. The default debug API is `http://10.0.2.2:8000/api/v1`, which reaches the development computer from an Android emulator. Use test data only.

The helper stages the build in a temporary directory to avoid Windows path issues with Gradle. It requires Flutter on PATH and the Android SDK with licenses accepted. The first build may download additional SDK platforms. On an ASCII-only local checkout you can also use `flutter run` from `mobile`.

For a physical phone, replace the example URL with your trusted HTTPS staging API. Release builds require HTTPS and separate signing credentials. Android debug builds use a separate application ID. Local HTTP is limited to debug builds and the hosts `localhost`, `127.0.0.1` and `10.0.2.2`.

```bash
flutter run --dart-define=API_URL=https://staging.example.edu/api/v1
```

Android requires API 26 or newer. For iOS 15 or newer use a Mac with Flutter, Xcode and CocoaPods. Run `flutter pub get` in `mobile`, then `flutter build ios --debug --no-codesign` to check compilation. Open `ios/Runner.xcworkspace`, select your team and confirm the bundle identifier and Access WiFi Information capability before signing for a device. Use the HTTPS staging command above to run. Verify foreground location consent and Wi-Fi availability in the warden survey on physical devices.

## 5. Phase 0: run the pilot survey

The survey measures, in each hostel, how well GPS and Wi-Fi can tell "inside"
from "outside". Its report sets each hostel's location policy and thresholds
for Phase 2, so those are based on measurements instead of guesses.

**Set-up.** Create the hostels and wardens (section 3). To see samples on a
satellite map, create a Google Maps JavaScript API key in Google Cloud Console,
restrict it to your admin panel address, and put it in `admin/.env` as
`VITE_GOOGLE_MAPS_KEY`. The survey works without the key; only the map is hidden.

**In the app.** A warden signs in, taps the compass icon, and for each spot
chooses the hostel and the kind of spot, then taps **Record this spot** and
holds still. The app takes 5 fresh readings of the phone's current location
(up to 45 seconds), notes the Wi-Fi access point the phone is connected to, and
uploads them.

**What to record in each hostel** (about one hour per hostel, repeat on 2 or 3
different phones and at both roll-call times if possible):

| Kind of spot | How many | Notes |
| --- | --- | --- |
| Building corner | Every outside corner | Number them 1, 2, 3 ... in order walking around the building. These current-location coordinates become the provisional boundary. Re-record a corner to replace it. |
| Room | 20 or more | Every floor; rooms on the outer wall and inner rooms; near the window and away from it |
| Corridor | 10 | Every floor |
| Courtyard, terrace, common area | 3 to 5 each | Candidates for attendance spots |
| Outside, about 5 m / 10 m / 20 m from the wall | 4 or more each | On every side of the building; stay connected to hostel Wi-Fi if the phone allows |

Connect the phone to the hostel Wi-Fi before starting, and leave it to roam
between access points as you walk.

**Reading the report** (admin panel, Pilot survey page; also downloadable as Excel):

- *Any Wi-Fi or GPS* is a simulation using observed access points. Only approved access points can be considered in Phase 2. Missing metadata is unknown. Map colors reflect GPS alone.
- Compare strict and standard GPS results against both indoor and outdoor samples before choosing policy.
- *All outside, GPS Standard* and *On Wi-Fi*: compare outdoor GPS passes and observed connectivity separately. Simulated samples are excluded from summaries.
- Change **Margin** and **Accuracy limit** at the top to see how other thresholds would have performed on the same samples.
- *Wi-Fi access points seen*: candidates to verify with campus IT in Phase 2. Access points seen mostly from outside are poor evidence.
- *Median first fix*: how long GPS takes to start; this decides whether the 30-second target is realistic on GPS.

Phone GPS corners are approximate. Satellite counts are unavailable.

### Phase 2 pilot

1. Start with synthetic accounts. Upgrade the database to 0011 and apply runtime grants. Production requires PostGIS. Plain PostgreSQL in development or test uses an approximate local distance calculation.
2. In **Location rules**, select the hostel and then the block. Enter the ordered corners measured for that block. Hostel-wide survey imports remain available for pilots in hostels without registered blocks. With `VITE_GOOGLE_MAPS_KEY` configured, enter a starting point and click the satellite map to add points. Drag markers to adjust them. Without a key, use the numbered sketch. Avoid self-crossing boundaries and boundaries that touch or overlap another approved area.
3. Confirm access point BSSIDs with campus IT. Enter one access point identifier per line. Use only radios approved for that block. One BSSID cannot be active in two separately approved areas. Choose the uncertainty and age limits from measurements. Initial values are examples. Only Super Admin can approve. Approval takes effect immediately. **Suspend checks** disables verification. Loading a historical version requires fresh approval to activate it.
4. Sign in on the student's linked phone, connect to the registered Wi-Fi, tap **Check location** and grant precise location while using the app. A pass requires the entire accuracy circle inside the assigned block or the pilot hostel boundary and a matching connected radio. Retry transient errors. Refer disputed results to a warden. No attendance is recorded.
5. For a hostel with registered blocks, verification requires a current roster block and an approved policy for that active block. A suspend applies only to the selected policy. Earlier hostel versions remain available in **Legacy hostel rules**. A hostel with zero registered blocks can still use its hostel-wide pilot rules.
6. Validate inside, outside and neighboring buildings on real devices with independent samples. Record false accepts, false rejects and inconclusive readings by device and location before approving operational thresholds.

## 6. Test Phase 1

Run only on a disposable PostgreSQL cluster. Tests truncate application tables. Supply an owner connection to a new local database named `hostel_test`. The owner needs permission to create the runtime role. Use a secret store for credentials.

```bash
cd backend
pip install -r requirements.txt
# Set TEST_DATABASE_URL to postgresql+psycopg://...@127.0.0.1:5432/hostel_test
export DATABASE_URL="$TEST_DATABASE_URL"
python -m alembic upgrade head
python -m alembic check
psql "${TEST_DATABASE_URL/postgresql+psycopg/postgresql}" -v ON_ERROR_STOP=1 -f runtime-grants.sql
python -m pytest -q
cd ../admin
npm ci --ignore-scripts
npm test
npm run build
```

Manual checks, including the cheating attempts that belong to this phase:

| # | Do this | Expected |
| --- | --- | --- |
| 1 | Sign in to the admin panel with a wrong password | Refused; no code is sent |
| 2 | Sign in as warden of hostel A and open Students | Only hostel A students; adding a student to hostel B is refused |
| 3 | Sign in as chief warden | Read-only in selected categories. Staff and audit lists are restricted to super admins |
| 4 | Student signs in on the app with roll number + code | Home screen; admin panel shows "Phone linked: Yes" |
| 5 | **Another student's phone:** sign in to the same student account on a second phone | Refused with "linked to another phone"; a request appears under Phone changes |
| 6 | Warden rejects that request | First phone keeps working, second stays refused |
| 7 | Warden approves a request | Second phone works; first phone is signed out and refused |
| 8 | Click Exit on a student | Their app is signed out at once and cannot sign in again |
| 9 | Enter a wrong code 5 times | Locked; a new code must be requested |
| 10 | Open Audit log as super admin | Check management actions, login and device events. Sensitive fields should be redacted |

## 7. How the phone binding works

- On first login the app creates a key pair and sends the public key with a
  signature over the login code. The server stores it as the student's one
  active device; a database rule makes a second active device impossible.
- A login from any other phone carries a different key, so it is refused and
  queued for the warden.
- Fresh Android bindings require a hardware-backed Android Keystore P-256
  key. Existing software bindings and iOS use Ed25519 in secure storage.
  Students sign roll-call proofs. Staff confirm identity before recording
  attendance. Remote device attestation remains pending.

## 8. Staging and production controls

The supplied Compose stack is for development. Follow [SECURITY.md](SECURITY.md) for the restricted database login, TLS, SMTP, migration, retention, recovery and release checks. Review [READINESS.md](READINESS.md) before planning a pilot.

## 9. API summary

All paths start with `/api/v1`. Full details at `/docs`.

| Area | Endpoints |
| --- | --- |
| Login | `POST /auth/otp/request`, `POST /auth/otp/verify`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me` |
| Hostels | `GET /hostels`, `POST /hostels`, `PATCH /hostels/{id}` |
| Rooms | `GET /rooms`, `GET /rooms/export.xlsx`, `POST /rooms/{hostel_id}`, `PATCH /rooms/{hostel_id}/{room_id}`, `POST /rooms/{hostel_id}/assign/{student_id}` |
| Staff | `GET /staff`, `POST /staff`, `PATCH /staff/{id}` |
| Students | `GET /students`, `POST /students`, `GET/PATCH /students/{id}`, `POST /students/import`, `GET /students/import/template`, `POST /students/{id}/transfer`, `/exit`, `/device/revoke`, `/email-change`, `/email-change/confirm` |
| Phone changes | `GET /device-change-requests`, `POST /device-change-requests/{id}/decision` |
| Super Admin | `GET /administration/overview`, `GET /administration/devices` |
| Audit | `GET /audit-log` |
| Survey | `POST /survey/samples`, `GET /survey/samples`, `DELETE /survey/samples/{id}`, `GET /survey/report`, `GET /survey/export.xlsx` |

## 10. What comes next

| Phase | Adds | Needs from the university first |
| --- | --- | --- |
| 1B.3. Device acceptance | Verify physical phones, real OTP delivery and HTTPS staging | Test devices and staging access |
| 1C. Super Admin | Overview, room inventory, student history, staff permissions, devices, audit, system health and search implemented | Confirm hostel layout, capacities and policy settings |
| 2. Boundary and location | Local pilot implemented | Field measurements, IT-approved BSSIDs, PostGIS validation and satellite map acceptance |
| 2B. Hostel hierarchy | Categories, blocks, floors, occupancy and staff access, placements and block location rules and dashboards through 2B.7 | Review campus inventory, staff scope and block-specific rules before rollout |
| 3. Identity | [Consent, in-person review, appeals, local face pilot](PHASE3.md) | Face collection disabled pending approval, independent liveness evaluation and field validation |
| 4. Roll calls and marking | Schedules, marking flow, Play Integrity / App Attest, hardware key | Google Play Console and Apple Developer accounts |
| 5A. Attendance reports | Operations → Reports, daily attendance, absence review, Excel and browser print to PDF | Confirm how late arrivals and leave affect the rate |
| 5B. Absentee email | [Super Admin recipient choices, delayed notices and delivery history](DEPLOYMENT.md#phase-5b-manual-rollout) | Verify authorized contacts, approve groups and test delivery before enabling |
| 6. Student access | [Calendar, finalized monthly totals, correction review, student language picker and optional reminders](DEPLOYMENT.md#phase-6-manual-rollout) | Schema 0018, device acceptance, Firebase and APNs for live push |
