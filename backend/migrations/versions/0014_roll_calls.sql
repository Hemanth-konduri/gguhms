CREATE TABLE public.roll_calls (
    id uuid PRIMARY KEY,
    block_id uuid NOT NULL REFERENCES public.blocks(id),
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    created_by uuid NOT NULL REFERENCES public.users(id),
    opened_at timestamptz,
    closed_at timestamptz,
    cancelled_at timestamptz,
    CHECK (ends_at > starts_at AND ends_at <= starts_at + interval '24 hours'),
    CHECK (opened_at IS NULL OR (opened_at >= starts_at AND opened_at < ends_at AND cancelled_at IS NULL)),
    CHECK (closed_at IS NULL OR (opened_at IS NOT NULL AND closed_at >= opened_at AND closed_at <= ends_at))
);
CREATE INDEX ix_roll_calls_block_start ON public.roll_calls(block_id, starts_at);
CREATE TABLE public.roll_members (
    call_id uuid REFERENCES public.roll_calls(id),
    student_id uuid REFERENCES public.students(user_id),
    assignment_id uuid,
    room varchar(20),
    bed integer,
    PRIMARY KEY (call_id, student_id)
);
ALTER TABLE public.roll_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.roll_members ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.roll_calls, public.roll_members FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN
        REVOKE ALL ON public.roll_calls, public.roll_members FROM anon, authenticated, service_role;
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname='hostel_runtime') THEN
        CREATE POLICY api_only ON public.roll_calls FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        CREATE POLICY api_only ON public.roll_members FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
        GRANT SELECT, INSERT ON public.roll_members, public.roll_calls TO hostel_runtime;
        GRANT UPDATE (opened_at, closed_at, cancelled_at) ON public.roll_calls TO hostel_runtime;
    END IF;
END $$;
