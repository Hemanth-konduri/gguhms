# Hostel security operations

## Migration and deployment

1. Work in a dedicated PostgreSQL database. Back up and rehearse restore before upgrading. Stop older API workers and coordinate client upgrades. Run `alembic upgrade head` and `alembic check` with the migration owner. Revision 0003 cancels old pending phone decisions and invalidates login codes and sessions. Existing active device bindings remain. Downgrading drops rate limits and email-change records and cannot restore old credentials.
2. Have a database administrator run [runtime-grants.sql](backend/runtime-grants.sql) after migration. Provision a fresh, separate login with only inherited membership of `hostel_runtime`. Use that login for the API. Never grant owner, role administration or schema creation rights to this login. Keep the migration credential outside the API container. Use verified PostgreSQL TLS on remote connections.
3. Set `APP_ENV=production`, `DEV_MODE=false`, the restricted `DATABASE_URL`, independent random `JWT_SECRET` and `OTP_SECRET` values and exact HTTPS `CORS_ORIGINS` in a secret manager. Generate each secret with `secrets.token_urlsafe(48)`. Configure `SMTP_HOST`, port, sender address and matching credentials where required. SMTP uses verified STARTTLS. Test issuer, receipt and failure handling using dedicated staging inboxes. Never send an OTP to support staff.
4. Serve the admin build and API on the same HTTPS site. Set `VITE_API_URL` to the HTTPS API including `/api/v1`. Restrict the Maps key by origin and API. Only allow a trusted TLS proxy to reach Uvicorn. Set `FORWARDED_ALLOW_IPS` to the proxy's exact source address and overwrite forwarded client and scheme headers there. Verify distinct source addresses in staging, especially on shared hostel networks. Limit requests at the proxy, set upload limits, and exclude bodies, credentials, cookies and query strings from logs. Enable framing restrictions and test a restrictive content security policy with the Maps integration.
5. Run the API as a non-root user with a read-only image and bounded temporary storage. Use `python -m app.cli create-admin --name "Admin" --email you@example.edu` with the interactive password prompt. See the retention section before scheduling any manual cleanup. Keep production databases on private networks. The local Compose template intentionally runs in development mode with a shared local database owner. Redis has no current consumers and is absent. Introduce it with private networking and authentication when required.
6. Before accepting real data, verify the container build, actual public HTTPS endpoint, trusted proxy headers, browser cookie behavior, real email arrival, native devices and backup restoration. The workflow in `.github/workflows/security.yml` runs on GitHub pushes and pull requests once the project is hosted and Actions enabled.

### Revision 0011 and block location rules

Back up and restore-test the database, stop old workers, migrate with the owner and apply runtime grants. Old workers use hostel-wide verification. The restricted runtime login can only read and insert block policy versions. Downgrade refuses to remove block policy history.

Student checks resolve the target from the current roster and registered block directory. A challenge binds the hostel, block, policy version and linked device. Changes to the student's placement invalidate outstanding challenges. Block rules and hostel-wide pilot rules cannot overlap or share an approved BSSID across distinct locations. Within the same hostel, block policies supersede the legacy hostel policy when registered blocks exist. Suspend retired policies to release reserved boundaries and BSSIDs for other locations.

Protect block boundaries and radio identifiers as internal infrastructure data. Block policy history is scoped to authorized staff. Only Super Admin can publish or suspend. Location audits store the result and policy context. Physical phone tests are required to evaluate GPS accuracy and Wi-Fi behavior at the campus.

### Revision 0010 and student placements

Stop old writers, back up and test restoration before upgrading to 0010 as the migration owner. The migration rejects occupied beds that conflict with student labels or exit dates. Reconcile these using verified campus records before retrying. Run backend/runtime-grants.sql and deploy API, admin and mobile clients together. Keep the owner separate from the API role. Production startup rejects a login that can write placement history directly.

The database records assignments, moves and releases in the allocation transaction. The recording function executes with the owner's privileges, fixed search path and schema-qualified tables. PUBLIC has no execute grant. The application role has SELECT only on placement_events. A capacity-only change creates no housing event. The migration timestamps existing allocations as baseline snapshots and refuses to downgrade after new events. Protect this history under the same retention rules as student records and include it in backups.

Only Super Admin can retrieve the full timeline, because an earlier assignment may be outside current staff scope. Transfer and exit requests for a currently allocated resident must send the assignment UUID from the latest student record in `expected_assignment`. A conflict requires a fresh read. Revision 0011 adds location policies for registered blocks.

### Revision 0009 and temporary assignments

Before upgrading, stop old workers, take a backup and test restoring it. Upgrade to 0009 with the migration owner, apply backend/runtime-grants.sql and deploy compatible clients and API together. Verify that the API login has only SELECT and INSERT on warden_coverage and coverage_cancellations, with no owner membership. Downgrade refuses to erase coverage history. Protect backups and restrict history, which includes operational reasons, to authorized administrators.

Synchronize API server clocks. Access begins at the later of the requested start or creation time and ends at the exact end instant. No scheduler or token renewal is required. A change to either Warden's permanent scope or role, account disabling, hostel deactivation or reclassification cancels related scheduled and active grants. Deactivating a block cancels grants specific to it. Review upcoming shifts after these operations. Expiry and cancellation prevent subsequent authorized retrieval but cannot retrieve downloaded copies. Follow campus data handling rules on shared devices.

### Revision 0008 and staff access

Back up the database and verify a restore before migration. Stop older API workers. They ignore the new category restrictions. When deploying this revision alone, upgrade to 0008, run the runtime grants and deploy the API and dashboard together. Keep the migration owner separate from the application login. The runtime role needs SELECT, INSERT and DELETE on chief_categories and warden_blocks. The migration preserves whole-hostel assignments and converts existing campus-wide Chief Wardens to explicit Boys and Girls grants. Review these grants before admitting users. The old API would give chiefs unrestricted visibility. Downgrade is blocked when chiefs or block grants exist.

Only Super Admin manages assignments. Staff changes to role or access must include the current access_revision from the staff directory. On conflict, reload and review the current assignments before retrying. A role change discards previous role grants. An empty warden assignment grants no access. Assignment and role changes invalidate current sessions and pending sign-in codes and record the previous and new assignments in the audit log.

Block permissions use the hostel ID together with the registered block code. Only active block grants contribute to block access. Reactivating a block restores its existing grants. Category changes affect Chief Warden visibility immediately on subsequent requests. Unclassified hostels are excluded from Chief Warden access. Review the staff list when reclassifying a hostel or reactivating blocks. Staff members without whole-hostel grants cannot use hostel-wide surveys or view location policies for that hostel.

### Revision 0007 and floors

Back up, test restoration, stop older API writers and migrate with the owner. Reapply runtime grants before starting the updated API and dashboard. The restricted role can read and insert floors and update only their names, active flags and revisions. Downgrading removes floor names, empty floors and activation history from the inventory. Room levels and bed allocations remain. Use a tested backup to recover the complete directory.

Each existing hostel, block and room level combination creates one floor. No floor is inferred from student text or survey readings. A composite foreign key keeps rooms on a registered floor in their own block. Only Super Admin can create, rename or change the status of a floor. Edits require a matching revision and serialize on the hostel row. The API audits changes and rejects closure while any room still has beds. Closed rooms remain closed when a floor reopens. Staff access to occupancy data and Excel exports follows existing hostel permissions.

### Revision 0006 and hostel blocks

Back up and verify restoration before migration. Stop older writers, upgrade to 0006 and reapply runtime grants before deploying the new API and dashboard together. The runtime role needs SELECT and INSERT on blocks and UPDATE only on name, active and revision. A composite foreign key binds room codes to their own hostel. Downgrade removes categories and the block directory, including any blocks without rooms. Keep the backup for recovery.

Only Super Admin manages categories and blocks. A hostel with current residents can receive its first classification but cannot switch between boys and girls until residents move. Block writes serialize on the parent hostel and edits require the current revision. Deactivation requires no rooms or current residents. Audit events record creation and edits. Use the Blocks audit filter to review changes.

Only existing room labels create blocks during upgrade. Check inherited names, review unclassified hostels and reconcile legacy student labels before rollout. Before the first registered block, student labels remain provisional. Hostel category alone does not enforce student eligibility. Staff permissions and location rules still operate at hostel level.

### Revision 0005 and location checks

Provision PostGIS in the application database with an administrator before production acceptance. Verify `SELECT PostGIS_Full_Version()` using the runtime connection. Apply migrations and runtime grants as above. The migration creates two empty tables. Downgrading discards rule history and challenges. The runtime role can read and insert rule versions. It can replace and consume challenges.

Only Super Admin publishes or suspends a policy. Verify the physical boundary and each radio identifier with campus IT. A new version invalidates prior challenges. The API accepts one signed reading per challenge within 90 seconds, subject to the shorter fix age limit and a three-second clock tolerance. A new challenge replaces the previous one. Keep phone and server time synchronized.

Do not log requests or response bodies. Approved polygons and radio identifiers are sensitive infrastructure data. Survey samples are stored separately. Student location audit events contain the outcome, reason and version alongside ordinary audit metadata. Restrict access and agree on retention before a pilot. Device signatures authenticate submissions. GPS and Wi-Fi can still be falsified on a compromised phone. Review flags require human assessment and must never automatically create attendance or disciplinary records.

### Revision 0004

Migrate with the owner and reapply runtime grants before enabling inventory. Never run older writers alongside managed housing. The revision preserves free-text labels and adds two tables plus a student-hostel unique constraint. Downgrade removes all room and bed records. Back up before upgrading and use tested restoration procedures for recovery. There is no room deletion endpoint. Empty rooms close at zero capacity.

The API serializes inventory changes and allocations by locking hostel rows in a consistent order. PostgreSQL constrains the student and room to the same hostel and enforces a single valid bed per student, a single occupant per bed and capacity bounds. Shared report locks keep occupancy counts consistent during moves. Room changes and allocations are audited. Occupancy workbooks contain counts and room labels without student names. Treat them as internal university data.

## Access and recovery

| Actor | Permitted operations |
|---|---|
| Super admin | Manage staff, assignments, hostels, room inventory, bed assignments and students, transfer students, initiate email changes, review audit logs and phone requests. |
| Chief warden | Read student, hostel, room occupancy, phone request and survey data in assigned categories only. No management writes, staff list or audit log. |
| Warden | Manage students, bed assignments and phone decisions in assigned hostels or blocks. Export scoped occupancy reports. Surveys require whole-hostel access. No room inventory edits, email edits or inter-hostel transfers. |
| Student | Access own profile and confirm own email change using both inboxes from an authenticated device. |

- In Students, a super admin initiates **Change email**. The old inbox receives the proposed address and a code. The new inbox receives a different code. The student checks the address and enters both codes under **Confirm email change**. Completion revokes existing sessions. Development OTP mode disables recovery. If the original inbox is inaccessible, stop automated recovery and use an institution-approved identity process. No single-operator override exists.
- A first successful student login binds a key. All replacements require a new request and approval even after unlinking. Verify student identity in person and confirm the latest request before deciding. A subsequent submission supersedes the previous ID. Decisions expire after 24 hours. Exit, transfer, email change and revocation cancel pending requests.
- Requests are limited by source and normalized account in PostgreSQL across workers. Default request limit is five per account per 15 minutes. Verification has a separate 25-attempt account ceiling and five wrong attempts per code. Each action has a source ceiling of 120 per 15 minutes. Measure shared-network impact before rollout. Access expires after 15 minutes by default. Refresh rotation preserves the original 30-day absolute expiry. Online logout revokes the session. Offline mobile sign-out can clear only the local copy.
- Browser refresh uses a host-only Secure HttpOnly SameSite Strict cookie in production. A custom header and exact origin are required for cookie operations. Browser access tokens remain in memory. Mobile uses secure storage for tokens. Fresh Android bindings check Keystore hardware support locally. Existing software bindings and iOS still use software keys. Without remote attestation a compromised client can misrepresent its key and sensor inputs. Require supervised ID checks.

## Data retention and incidents

- Production API workers remove expired email changes, OTPs, refresh records, rate counters past 15 minutes and expired 90-second location and face challenges on startup and hourly while awake. Session expiry is checked on access independently of cleanup. A sleeping service can delay removal. Watch for cleanup failures. The separate `python -m app.cli purge-expired` command also deletes device change requests older than 30 days. Use that command only under an approved retention policy.
- Session invalidation removes push registrations, queued notifications and pending challenges for the account. New audit entries redact additional device, radio, location and credential fields. Names, IPs, placement details and operational reasons can still identify people. Never enter credentials or medical details in reasons. Restrict audit exports and dispose of copies under university policy.
- Proposed institutional policy pending approval: restrict survey data to the pilot, delete raw samples within 30 days after acceptance, remove family contacts and birth dates within 30 days after exit unless a documented hold applies, and review audit retention annually. No automatic deletion of student records, surveys or audit history is enabled. Address historical logs, database copies and backup expiry separately. New redaction does not rewrite old records.
- Assign the university IT security lead as incident owner and a named deputy before enabling real accounts. Disable affected credentials, revoke sessions, preserve restricted audit evidence, investigate exposure and coordinate notifications with the privacy office. Rehearse key rotation, database restoration and rollback before launch. Rotate both signing secrets and invalidate session and OTP rows after a suspected signing-key disclosure.

## Identity pilot

See [Phase 3](PHASE3.md) for the consent, deletion and release checklist. Production rejects face enablement. Never forward capture bodies to request logging, tracing, crash reporting or analytics. Enforce HTTPS and request size limits at the proxy, disable disk buffering for captures and restrict access to encrypted database backups. Treat vectors as sensitive even when encrypted. Keep the template key outside database backups and use a dedicated key per environment. Test the supervised alternative before rollout. Pose prompts alone do not establish liveness.
