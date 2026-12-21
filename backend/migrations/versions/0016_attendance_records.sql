CREATE TABLE public.attendance_records (
    call_id uuid NOT NULL,
    student_id uuid NOT NULL,
    status varchar(12) NOT NULL,
    revision integer NOT NULL,
    recorded_by uuid NOT NULL REFERENCES public.users(id),
    recorded_at timestamptz NOT NULL,
    reason varchar(240),
    PRIMARY KEY (call_id, student_id),
    FOREIGN KEY (call_id, student_id) REFERENCES public.roll_members(call_id, student_id),
    CHECK (status IN ('present','late','leave','absent') AND revision > 0)
);
ALTER TABLE public.attendance_records ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.attendance_records FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN
        REVOKE ALL ON public.attendance_records FROM anon, authenticated, service_role;
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname='hostel_runtime') THEN
        CREATE POLICY api_only ON public.attendance_records FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        GRANT SELECT, INSERT, UPDATE (status, revision, recorded_at, recorded_by, reason)
            ON public.attendance_records TO hostel_runtime;
    END IF;
END $$;
