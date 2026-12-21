CREATE TABLE public.attendance_proofs (
    call_id uuid NOT NULL,
    student_id uuid NOT NULL,
    nonce uuid NOT NULL UNIQUE,
    session_id uuid NOT NULL,
    device_id uuid NOT NULL REFERENCES public.devices(id),
    version integer NOT NULL,
    issued_at timestamptz NOT NULL,
    consumed_at timestamptz,
    location_ok boolean NOT NULL,
    verified_at timestamptz,
    verified_by uuid REFERENCES public.users(id),
    PRIMARY KEY (call_id, student_id),
    FOREIGN KEY (call_id, student_id) REFERENCES public.roll_members(call_id, student_id),
    CHECK (NOT location_ok OR consumed_at IS NOT NULL),
    CHECK ((verified_at IS NULL) = (verified_by IS NULL)),
    CHECK (verified_at IS NULL OR (location_ok AND verified_at >= consumed_at))
);
ALTER TABLE public.attendance_proofs ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.attendance_proofs FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN
        REVOKE ALL ON public.attendance_proofs FROM anon, authenticated, service_role;
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname='hostel_runtime') THEN
        CREATE POLICY api_only ON public.attendance_proofs FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        GRANT SELECT, INSERT, UPDATE (nonce, session_id, device_id, version, issued_at, consumed_at, location_ok, verified_at, verified_by)
            ON public.attendance_proofs TO hostel_runtime;
    END IF;
END $$;
