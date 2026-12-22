CREATE TABLE public.absence_policies (
    revision integer PRIMARY KEY CHECK (revision > 0),
    recipients jsonb NOT NULL CHECK (jsonb_typeof(recipients)='array'),
    delay integer NOT NULL CHECK (delay BETWEEN 0 AND 1440),
    changed_by uuid NOT NULL REFERENCES public.users(id),
    changed_at timestamptz NOT NULL
);
CREATE TABLE public.absence_guardians (
    student_id uuid PRIMARY KEY REFERENCES public.students(user_id),
    email varchar(254),
    revision integer NOT NULL CHECK (revision > 0)
);
CREATE TABLE public.absence_mail (
    id uuid PRIMARY KEY,
    call_id uuid NOT NULL REFERENCES public.roll_calls(id),
    recipient_id uuid NOT NULL REFERENCES public.users(id),
    kind varchar(16) NOT NULL CHECK (kind IN ('student','guardian','warden','chief_warden','super_admin')),
    fingerprint varchar(64) NOT NULL,
    policy integer NOT NULL REFERENCES public.absence_policies(revision),
    due timestamptz NOT NULL,
    updated timestamptz NOT NULL,
    state varchar(16) NOT NULL CHECK (state IN ('queued','sending','accepted','skipped','rejected','unknown','cancelled')),
    attempts integer NOT NULL CHECK (attempts BETWEEN 0 AND 3),
    CONSTRAINT uq_absence_recipient UNIQUE(call_id,recipient_id,kind)
);
CREATE INDEX ix_absence_due ON public.absence_mail(state,due);
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['absence_policies','absence_guardians','absence_mail'] LOOP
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
        GRANT SELECT, INSERT ON public.absence_policies TO hostel_runtime;
        GRANT SELECT, INSERT, UPDATE (email, revision) ON public.absence_guardians TO hostel_runtime;
        GRANT SELECT, INSERT, UPDATE (due, updated, state, attempts) ON public.absence_mail TO hostel_runtime;
    END IF;
END $$;
