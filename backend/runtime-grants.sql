-- Run as the schema owner in the dedicated application database after migrations.
-- Grant membership to a separate non-owner LOGIN provisioned by the operator.
BEGIN;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='hostel_runtime') THEN
        CREATE ROLE hostel_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
END $$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO hostel_runtime;
GRANT SELECT (version_num) ON alembic_version TO hostel_runtime;
GRANT SELECT, INSERT, UPDATE ON users, students, hostels, devices, otp_codes, refresh_tokens,
    auth_limits, email_changes TO hostel_runtime;
REVOKE UPDATE ON device_change_requests FROM hostel_runtime;
GRANT SELECT, INSERT, UPDATE (status, decided_at, decided_by, decision_note) ON device_change_requests TO hostel_runtime;
GRANT SELECT, INSERT, DELETE ON warden_hostels, survey_samples TO hostel_runtime;
GRANT SELECT, INSERT, DELETE ON chief_categories, warden_blocks TO hostel_runtime;
GRANT SELECT ON placement_events TO hostel_runtime;
GRANT SELECT, INSERT ON warden_coverage, coverage_cancellations TO hostel_runtime;
GRANT DELETE ON otp_codes, refresh_tokens, auth_limits, email_changes, device_change_requests TO hostel_runtime;
GRANT SELECT, INSERT, UPDATE ON rooms TO hostel_runtime;
GRANT SELECT, INSERT, UPDATE (name, active, revision) ON blocks TO hostel_runtime;
GRANT SELECT, INSERT, UPDATE (name, active, revision) ON floors TO hostel_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON bed_allocations TO hostel_runtime;
GRANT SELECT, INSERT ON audit_log TO hostel_runtime;
GRANT SELECT, INSERT ON location_rules, block_location_rules TO hostel_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON location_challenges TO hostel_runtime;
-- A Phase 2B database can be provisioned before the consent migration.
DO $$
BEGIN
    IF to_regclass('public.push_jobs') IS NOT NULL THEN
        GRANT SELECT, INSERT, UPDATE (status,reviewed,reviewer,decision) ON public.attendance_corrections TO hostel_runtime;
        GRANT SELECT, INSERT, DELETE, UPDATE (digest,ciphertext,language,reminders,results) ON public.push_targets TO hostel_runtime;
        GRANT SELECT, INSERT, DELETE, UPDATE (due,attempts) ON public.push_jobs TO hostel_runtime;
        DROP POLICY IF EXISTS api_only ON public.attendance_corrections;
        CREATE POLICY api_only ON public.attendance_corrections FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        DROP POLICY IF EXISTS api_only ON public.push_targets;
        CREATE POLICY api_only ON public.push_targets FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        DROP POLICY IF EXISTS api_only ON public.push_jobs;
        CREATE POLICY api_only ON public.push_jobs FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
    END IF;
    IF to_regclass('public.absence_mail') IS NOT NULL THEN
        GRANT SELECT, INSERT ON public.absence_policies TO hostel_runtime;
        GRANT SELECT, INSERT, UPDATE (email, revision) ON public.absence_guardians TO hostel_runtime;
        GRANT SELECT, INSERT, UPDATE (due, updated, state, attempts) ON public.absence_mail TO hostel_runtime;
        DROP POLICY IF EXISTS api_only ON public.absence_policies;
        DROP POLICY IF EXISTS api_only ON public.absence_guardians;
        DROP POLICY IF EXISTS api_only ON public.absence_mail;
        CREATE POLICY api_only ON public.absence_policies FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        CREATE POLICY api_only ON public.absence_guardians FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        CREATE POLICY api_only ON public.absence_mail FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
    END IF;
    IF to_regclass('public.attendance_records') IS NOT NULL THEN
        GRANT SELECT, INSERT, UPDATE (status, revision, recorded_at, recorded_by, reason)
            ON public.attendance_records TO hostel_runtime;
        DROP POLICY IF EXISTS api_only ON public.attendance_records;
        CREATE POLICY api_only ON public.attendance_records FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
    END IF;
    IF to_regclass('public.attendance_proofs') IS NOT NULL THEN
        GRANT SELECT, INSERT, UPDATE (nonce, session_id, device_id, version, issued_at, consumed_at, location_ok, verified_at, verified_by)
            ON public.attendance_proofs TO hostel_runtime;
        DROP POLICY IF EXISTS api_only ON public.attendance_proofs;
        CREATE POLICY api_only ON public.attendance_proofs FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
    END IF;
    IF to_regclass('public.roll_calls') IS NOT NULL THEN
        GRANT SELECT, INSERT ON public.roll_members, public.roll_calls TO hostel_runtime;
        GRANT UPDATE (opened_at, closed_at, cancelled_at) ON public.roll_calls TO hostel_runtime;
        DROP POLICY IF EXISTS api_only ON public.roll_calls;
        DROP POLICY IF EXISTS api_only ON public.roll_members;
        CREATE POLICY api_only ON public.roll_calls FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        CREATE POLICY api_only ON public.roll_members FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
    END IF;
    IF to_regclass('public.identity_reviews') IS NOT NULL THEN
        GRANT SELECT, INSERT, UPDATE (status, decided_at, decided_by, outcome) ON public.identity_reviews TO hostel_runtime;
        GRANT SELECT, INSERT, DELETE ON public.face_templates, public.face_challenges TO hostel_runtime;
    END IF;
    IF to_regclass('public.leave_events') IS NOT NULL THEN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN
            REVOKE ALL ON public.outing_windows, public.outing_change_requests, public.leave_requests, public.leave_events FROM anon, authenticated, service_role;
            REVOKE ALL ON SEQUENCE public.leave_events_id_seq FROM anon, authenticated, service_role;
        END IF;
        REVOKE ALL ON public.outing_windows, public.outing_change_requests, public.leave_requests, public.leave_events FROM hostel_runtime;
        GRANT SELECT, INSERT, UPDATE (starts_at, ends_at, release_at, status, note, revision) ON public.outing_windows TO hostel_runtime;
        GRANT SELECT, INSERT, UPDATE (status, decided_by, decided_at, decision_note) ON public.outing_change_requests TO hostel_runtime;
        GRANT SELECT, INSERT, UPDATE (pass_hash, status, parent_verified, parent_verified_by, parent_verified_at, decided_by, decided_at, decision_note, checked_out_at, checked_out_by, checked_in_at, checked_in_by, late_return, revision) ON public.leave_requests TO hostel_runtime;
        GRANT SELECT, INSERT ON public.leave_events TO hostel_runtime;
        GRANT USAGE ON SEQUENCE public.leave_events_id_seq TO hostel_runtime;
        DROP POLICY IF EXISTS api_only ON public.outing_windows;
        DROP POLICY IF EXISTS api_only ON public.outing_change_requests;
        DROP POLICY IF EXISTS api_only ON public.leave_requests;
        DROP POLICY IF EXISTS api_only ON public.leave_events;
        CREATE POLICY api_only ON public.outing_windows FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        CREATE POLICY api_only ON public.outing_change_requests FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        CREATE POLICY api_only ON public.leave_requests FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        CREATE POLICY api_only ON public.leave_events FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
    END IF;
    IF to_regclass('public.face_consents') IS NOT NULL THEN
        GRANT SELECT, INSERT ON public.face_consents TO hostel_runtime;
        GRANT USAGE ON SEQUENCE public.face_consents_id_seq TO hostel_runtime;
    END IF;
END $$;
GRANT USAGE ON SEQUENCE audit_log_id_seq TO hostel_runtime;
COMMIT;
