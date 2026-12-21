# Phase 3 · Identity verification

A review or face check establishes no attendance. Phase 4 must implement roll calls, time windows and authorization separately. Never accept a screenshot or a mobile success flag as proof.

## 3A · Consent and fallback

From **Identity checks** in the student app, request an in-person check and bring a university ID to the assigned warden. No camera permission or biometric consent is required. **Request an appeal** routes disputed cases to a Super Admin. The student sees the decision and message after refreshing. There is one open request per student. If enrollment is pending the student can withdraw to cancel it and request a manual check.

In **Identity** on the admin site, review requests in your assigned area. Check the ID in person. Give a short, student-visible decision and next step. Keep sensitive details and ID numbers out of the message. Chief Wardens have read-only access. A confirmed appeal or in-person check sets manual mode. An appeal never enrolls a student or marks them present.

## 3B · Supervised enrollment

Face collection is off by default. Keep it off until university approval. The authenticated policy and consent endpoints are under `/api/v1/biometrics`. Version changes invalidate grants for future checks. Withdrawal is available even with the feature disabled. Staff can record a student's withdrawal under **Students → Profile**. Consent decisions are append-only for the API login.

For an approved pilot, a staff member checks the physical ID, observes the entire capture on the student's linked phone and confirms the corresponding pending enrollment in **Identity**. Decline any enrollment you did not personally witness. Declining deletes the pending template. Withdrawal, hostel transfer and hostel exit delete the active or pending template and outstanding challenge in the same transaction. Transfer and exit close pending reviews. Decisions, consent history and audit records remain. A backup taken before deletion can retain encrypted data. Define retention, backup expiry and deletion replay on restore before collecting real data.

## 3C · Local matching pilot

The client requires HTTPS for capture. Three front-camera JPEGs are held for one submission. The camera plugin creates temporary files and the app deletes each after reading it. Abrupt process termination can interrupt cleanup. The API processes images in memory, verifies a linked-device signature and checks a session-bound 90-second challenge. A signed attempt consumes the challenge even on a failed comparison. Server-side YuNet detection requires one face per frame. SFace compares normalized features only against this student's template. The database stores an AES-GCM encrypted vector bound to the student, consent, review and model version. No gallery search or third-party face service is used.

The center pose and two randomized turns check movement only. The ordering has two possibilities. Recorded frames, manipulated cameras and synthetic media remain risks. Signing binds the submission to a device key but cannot prove its camera source. The provisional 0.50 cosine threshold and image quality limits are uncalibrated. A failed result must allow manual review.

### Local developer setup

1. Back up and test a restore before upgrades. From `backend` install `requirements.txt` with Python 3.13. For a local 0011 or 0012 database run `python upgrade_identity.py` with the migration owner. This upgrades to 0013, checks metadata and applies `runtime-grants.sql`. Keep the API on its separate restricted login. Do not downgrade a database containing review history.
2. Leave `BIOMETRICS_ENABLED=false` for normal use. The manual workflow requires no models. Run the automated tests only on a dedicated migrated `hostel_test` database with runtime grants. Tests use synthetic vectors and simulated student phones.
3. For isolated model tests, use the OpenCV Zoo [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) and [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) binaries. Filenames and required SHA-256 values are pinned in `backend/app/face.py`. Point `FACE_MODEL_DIR` at the read-only directory. Check licensing and distribution terms before deployment.
4. A development pilot requires an independent random 32-byte key encoded as standard Base64 in `FACE_TEMPLATE_KEY`, a current `BIOMETRIC_CONSENT_VERSION`, and explicit enablement. Keep secrets outside version control, sync folders and database backups. Changing the key without a migration makes existing templates unreadable. Production startup rejects enablement. Do not use development mode as a production workaround.

## 3D · Acceptance still required

- Approve the notice, purpose, data access, supervised alternative, retention periods, incident process and key management. Add automatic expiry of unreviewed templates and test removal after backup restoration.
- Validate camera orientation, temporary-file cleanup, permissions, backgrounding, unstable networks and accessibility on actual Android and iOS phones. Verify the requester is present at enrollment and test staff handoffs.
- Evaluate independently tested presentation attack detection before any reliance on face results. Test printed photos, screen replays, recorded turns and injected media with authorized test data.
- With approved participants, measure false accepts, false rejects and failed captures by device, lighting, glasses and relevant cohorts. Separate threshold tuning from validation. Record sample sizes and uncertainty. Obtain university acceptance of the results before production use.
