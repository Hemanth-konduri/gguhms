CREATE TABLE public.attendance_corrections (
 id uuid PRIMARY KEY, call_id uuid NOT NULL, student_id uuid NOT NULL, revision integer NOT NULL CHECK (revision>0),
 reason varchar(300) NOT NULL CHECK (btrim(reason)<>''), status varchar(12) NOT NULL CHECK (status IN ('pending','approved','rejected','superseded')),
 submitted timestamptz NOT NULL, reviewed timestamptz, reviewer uuid REFERENCES public.users(id), decision varchar(240),
 FOREIGN KEY (call_id,student_id) REFERENCES public.attendance_records(call_id,student_id),
 CONSTRAINT uq_correction_revision UNIQUE(call_id,student_id,revision),
 CHECK ((status='pending' AND reviewed IS NULL AND reviewer IS NULL AND decision IS NULL)
 OR (status<>'pending' AND reviewed IS NOT NULL AND reviewer IS NOT NULL AND decision IS NOT NULL))
);
CREATE INDEX ix_correction_review ON public.attendance_corrections(status,submitted);
CREATE TABLE public.push_targets (
 session_id uuid PRIMARY KEY REFERENCES public.refresh_tokens(id) ON DELETE CASCADE,
 digest varchar(64) NOT NULL UNIQUE, ciphertext text NOT NULL, language varchar(2) NOT NULL CHECK(language IN ('en','hi','te')),
 reminders boolean NOT NULL, results boolean NOT NULL, CHECK(reminders OR results)
);
CREATE TABLE public.push_jobs (
 session_id uuid REFERENCES public.push_targets(session_id) ON DELETE CASCADE,
 call_id uuid REFERENCES public.roll_calls(id), event varchar(32), due timestamptz NOT NULL,
 attempts integer NOT NULL CHECK(attempts BETWEEN 0 AND 3), PRIMARY KEY(session_id,call_id,event)
);
CREATE INDEX ix_push_due ON public.push_jobs(due);
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['attendance_corrections','push_targets','push_jobs'] LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
        EXECUTE format('REVOKE ALL ON public.%I FROM PUBLIC',t);
        IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN
            EXECUTE format('REVOKE ALL ON public.%I FROM anon, authenticated, service_role',t);
        END IF;
        IF EXISTS (SELECT FROM pg_roles WHERE rolname='hostel_runtime') THEN
            EXECUTE format('CREATE POLICY api_only ON public.%I FOR ALL TO hostel_runtime USING (true) WITH CHECK (true)',t);
        END IF;
    END LOOP;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname='hostel_runtime') THEN
        GRANT SELECT, INSERT, UPDATE (status,reviewed,reviewer,decision) ON public.attendance_corrections TO hostel_runtime;
        GRANT SELECT, INSERT, DELETE, UPDATE (digest,ciphertext,language,reminders,results) ON public.push_targets TO hostel_runtime;
        GRANT SELECT, INSERT, DELETE, UPDATE (due,attempts) ON public.push_jobs TO hostel_runtime;
    END IF;
END $$;
