-- L1: Digital Home Leave & Scheduled Outing Management
-- Primary student identifier: students.hostel_member_id (unique Hostel ID).
-- Enforces:
--   1. Mandatory parent verification before any approval/departure/return.
--   2. No duplicate active outing windows for the same scope + date.
--   3. Append-only immutable leave/gate register (leave_events).
--   4. Row-Level Security enabled on all new tables.

ALTER TABLE public.students
    ADD COLUMN IF NOT EXISTS hostel_member_id VARCHAR(30);

ALTER TABLE public.students
    ADD CONSTRAINT uq_students_hostel_member_id UNIQUE (hostel_member_id);

ALTER TABLE public.students
    ADD CONSTRAINT ck_students_hostel_member_id_nonempty
    CHECK (hostel_member_id IS NULL OR btrim(hostel_member_id) <> '');

CREATE TABLE public.outing_windows (
    id UUID PRIMARY KEY,
    category VARCHAR(5),
    hostel_id UUID REFERENCES public.hostels(id),
    block VARCHAR(20),
    outing_date DATE NOT NULL,
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    release_at TIMESTAMPTZ NOT NULL,
    repeat_weekly BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(12) NOT NULL DEFAULT 'scheduled',
    created_by UUID NOT NULL REFERENCES public.users(id),
    created_by_role VARCHAR(20) NOT NULL,
    note VARCHAR(240),
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT ck_outing_cat CHECK (category IS NULL OR category IN ('boys','girls')),
    CONSTRAINT ck_outing_scope CHECK (category IS NOT NULL OR hostel_id IS NOT NULL),
    CONSTRAINT ck_outing_block_parent CHECK (block IS NULL OR hostel_id IS NOT NULL),
    CONSTRAINT ck_outing_time CHECK (ends_at > starts_at AND release_at <= starts_at),
    CONSTRAINT ck_outing_status CHECK (status IN ('scheduled','cancelled')),
    CONSTRAINT ck_outing_creator_role CHECK (created_by_role IN ('super_admin','chief_warden','warden')),
    CONSTRAINT fk_outing_block FOREIGN KEY (hostel_id, block) REFERENCES public.blocks(hostel_id, code)
);

CREATE UNIQUE INDEX uq_outing_window_category_date
    ON public.outing_windows (category, outing_date)
    WHERE status = 'scheduled' AND category IS NOT NULL AND hostel_id IS NULL;

CREATE UNIQUE INDEX uq_outing_window_hostel_block_date
    ON public.outing_windows (hostel_id, COALESCE(block, ''), outing_date)
    WHERE status = 'scheduled' AND hostel_id IS NOT NULL;

CREATE INDEX ix_outing_windows_date_status ON public.outing_windows (outing_date, status);

CREATE TABLE public.outing_change_requests (
    id UUID PRIMARY KEY,
    window_id UUID NOT NULL REFERENCES public.outing_windows(id),
    requested_by UUID NOT NULL REFERENCES public.users(id),
    request_type VARCHAR(12) NOT NULL,
    reason VARCHAR(240) NOT NULL,
    proposed_changes JSONB,
    status VARCHAR(12) NOT NULL DEFAULT 'pending',
    decided_by UUID REFERENCES public.users(id),
    decided_at TIMESTAMPTZ,
    decision_note VARCHAR(240),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT ck_outing_req_type CHECK (request_type IN ('edit','cancel')),
    CONSTRAINT ck_outing_req_reason CHECK (btrim(reason) <> ''),
    CONSTRAINT ck_outing_req_status CHECK (status IN ('pending','approved','rejected'))
);

CREATE INDEX ix_outing_change_status ON public.outing_change_requests (status, created_at);

CREATE TABLE public.leave_requests (
    id UUID PRIMARY KEY,
    pass_code VARCHAR(24) NOT NULL UNIQUE,
    pass_hash VARCHAR(64) UNIQUE,
    student_id UUID NOT NULL REFERENCES public.students(user_id),
    hostel_member_id VARCHAR(30),
    roll_number VARCHAR(30) NOT NULL,
    hostel_id UUID NOT NULL REFERENCES public.hostels(id),
    block VARCHAR(20),
    kind VARCHAR(12) NOT NULL,
    outing_window_id UUID REFERENCES public.outing_windows(id),
    departure_at TIMESTAMPTZ NOT NULL,
    expected_return_at TIMESTAMPTZ NOT NULL,
    destination VARCHAR(160) NOT NULL,
    reason VARCHAR(240) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    parent_verified BOOLEAN,
    parent_verified_by UUID REFERENCES public.users(id),
    parent_verified_at TIMESTAMPTZ,
    decided_by UUID REFERENCES public.users(id),
    decided_at TIMESTAMPTZ,
    decision_note VARCHAR(240),
    checked_out_at TIMESTAMPTZ,
    checked_out_by UUID REFERENCES public.users(id),
    checked_in_at TIMESTAMPTZ,
    checked_in_by UUID REFERENCES public.users(id),
    late_return BOOLEAN NOT NULL DEFAULT FALSE,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT ck_leave_kind CHECK (kind IN ('home_leave','outing')),
    CONSTRAINT ck_leave_outing_window CHECK ((kind = 'outing') = (outing_window_id IS NOT NULL)),
    CONSTRAINT ck_leave_period CHECK (expected_return_at > departure_at),
    CONSTRAINT ck_leave_dest CHECK (btrim(destination) <> ''),
    CONSTRAINT ck_leave_reason CHECK (btrim(reason) <> ''),
    CONSTRAINT ck_leave_status CHECK (status IN ('pending','approved','rejected','cancelled','out','returned')),
    CONSTRAINT ck_leave_parent_required CHECK (
        status NOT IN ('approved','out','returned') OR parent_verified IS TRUE
    )
);

CREATE INDEX ix_leave_hostel_status ON public.leave_requests (hostel_id, status, departure_at);
CREATE INDEX ix_leave_student ON public.leave_requests (student_id, created_at DESC);
CREATE INDEX ix_leave_member_id ON public.leave_requests (hostel_member_id);
CREATE INDEX ix_leave_outing_window ON public.leave_requests (outing_window_id);

CREATE TABLE public.leave_events (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES public.leave_requests(id),
    event VARCHAR(24) NOT NULL,
    actor_id UUID NOT NULL REFERENCES public.users(id),
    actor_role VARCHAR(20) NOT NULL,
    note VARCHAR(240),
    at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT ck_leave_event CHECK (
        event IN (
            'submitted','parent_verified_yes','parent_verified_no',
            'approved','rejected','cancelled','checked_out','checked_in','late_return'
        )
    )
);

CREATE INDEX ix_leave_events_request ON public.leave_events (request_id, id);

ALTER TABLE public.outing_windows ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.outing_change_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.leave_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.leave_events ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.outing_windows, public.outing_change_requests, public.leave_requests, public.leave_events FROM PUBLIC;
