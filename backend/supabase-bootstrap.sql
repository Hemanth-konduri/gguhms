-- Empty dedicated Supabase project only. No student records or login credentials included.
BEGIN;
SET LOCAL search_path=public,extensions,pg_catalog;
DO $$ BEGIN
 IF EXISTS (SELECT FROM pg_tables WHERE schemaname='public' AND tablename <> 'spatial_ref_sys') OR EXISTS (SELECT FROM pg_roles WHERE rolname='hostel_runtime') THEN
  RAISE EXCEPTION 'Use a fresh dedicated Supabase project only';
 END IF;
END $$;
CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA extensions;
SET LOCAL check_function_bodies = off;
CREATE FUNCTION public.check_placement() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
        DECLARE sid uuid;
        BEGIN
          IF TG_TABLE_NAME='rooms' THEN
            IF (NEW.block,NEW.number,NEW.floor) IS DISTINCT FROM (OLD.block,OLD.number,OLD.floor)
               AND EXISTS (SELECT FROM public.bed_allocations WHERE room_id=NEW.id) THEN
              RAISE EXCEPTION 'Occupied room cannot move' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
          END IF;
          IF TG_TABLE_NAME='students' THEN sid:=NEW.user_id; ELSE sid:=NEW.student_id; END IF;
          IF EXISTS (SELECT FROM public.bed_allocations a JOIN public.rooms r ON r.id=a.room_id
             JOIN public.students s ON s.user_id=a.student_id WHERE a.student_id=sid AND
             (s.left_on IS NOT NULL OR s.block IS DISTINCT FROM r.block OR s.room IS DISTINCT FROM r.number))
          THEN RAISE EXCEPTION 'Inconsistent placement' USING ERRCODE='23514'; END IF;
          RETURN NULL;
        END $$;
CREATE FUNCTION public.record_placement() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
        DECLARE a public.bed_allocations%ROWTYPE;
        BEGIN
          IF TG_OP='UPDATE' THEN
            IF NEW.student_id<>OLD.student_id THEN
              RAISE EXCEPTION 'Cannot reassign a bed record to another student' USING ERRCODE='23514';
            END IF;
            IF (NEW.room_id,NEW.bed,NEW.assignment_id)=(OLD.room_id,OLD.bed,OLD.assignment_id)
              THEN RETURN NULL; END IF;
            IF NEW.assignment_id=OLD.assignment_id THEN
              RAISE EXCEPTION 'Move requires a fresh assignment' USING ERRCODE='23514';
            END IF;
          END IF;
          IF TG_OP='DELETE' THEN a:=OLD; ELSE a:=NEW; END IF;
          INSERT INTO public.placement_events
            (student_id,assignment_id,kind,hostel_id,hostel,room_id,block,floor,room,bed)
          SELECT a.student_id,a.assignment_id,
            CASE TG_OP WHEN 'INSERT' THEN 'assigned' WHEN 'UPDATE' THEN 'moved' ELSE 'released' END,
            a.hostel_id,h.name,r.id,r.block,r.floor,r.number,a.bed
          FROM public.rooms r JOIN public.hostels h ON h.id=r.hostel_id WHERE r.id=a.room_id;
          IF NOT FOUND THEN RAISE EXCEPTION 'Missing room' USING ERRCODE='23514'; END IF;
          RETURN NULL;
        END $$;
SET default_tablespace = '';

SET default_table_access_method = heap;
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.audit_log (
    id bigint NOT NULL,
    actor_id uuid,
    action character varying(60) NOT NULL,
    entity character varying(40) NOT NULL,
    entity_id character varying(60),
    before jsonb,
    after jsonb,
    ip character varying(45),
    at timestamp with time zone NOT NULL
);
CREATE SEQUENCE public.audit_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.audit_log_id_seq OWNED BY public.audit_log.id;
CREATE TABLE public.auth_limits (
    key character varying(64) NOT NULL,
    started timestamp with time zone NOT NULL,
    count integer NOT NULL
);
CREATE TABLE public.bed_allocations (
    student_id uuid NOT NULL,
    hostel_id uuid NOT NULL,
    room_id uuid NOT NULL,
    capacity integer NOT NULL,
    bed integer NOT NULL,
    assignment_id uuid NOT NULL,
    CONSTRAINT ck_bed_range CHECK (((bed >= 1) AND (bed <= capacity)))
);
CREATE TABLE public.block_location_rules (
    block_id uuid NOT NULL,
    version integer NOT NULL,
    enabled boolean NOT NULL,
    polygon jsonb NOT NULL,
    bssids jsonb NOT NULL,
    max_accuracy_m integer NOT NULL,
    max_age_s integer NOT NULL,
    approved_by uuid NOT NULL,
    approved_at timestamp with time zone NOT NULL
);
CREATE TABLE public.blocks (
    id uuid NOT NULL,
    hostel_id uuid NOT NULL,
    code character varying(20) NOT NULL,
    name character varying(120) NOT NULL,
    active boolean NOT NULL,
    revision integer NOT NULL,
    CONSTRAINT ck_block_labels CHECK (((btrim((code)::text) <> ''::text) AND (btrim((name)::text) <> ''::text))),
    CONSTRAINT ck_block_revision CHECK ((revision > 0))
);
CREATE TABLE public.chief_categories (
    chief_id uuid NOT NULL,
    category character varying(5) NOT NULL,
    CONSTRAINT ck_chief_category CHECK (((category)::text = ANY ((ARRAY['boys'::character varying, 'girls'::character varying])::text[])))
);
CREATE TABLE public.coverage_cancellations (
    coverage_id uuid NOT NULL,
    cancelled_by uuid NOT NULL,
    cancelled_at timestamp with time zone NOT NULL,
    reason character varying(240) NOT NULL,
    CONSTRAINT ck_cover_cancel_reason CHECK ((btrim((reason)::text) <> ''::text))
);
CREATE TABLE public.device_change_requests (
    id uuid NOT NULL,
    student_id uuid NOT NULL,
    device_uid character varying(100) NOT NULL,
    platform character varying(10) NOT NULL,
    model character varying(100),
    key_alg character varying(10) NOT NULL,
    public_key text NOT NULL,
    status character varying(10) NOT NULL,
    decided_by uuid,
    decided_at timestamp with time zone,
    decision_note character varying(300),
    created_at timestamp with time zone NOT NULL
);
CREATE TABLE public.devices (
    id uuid NOT NULL,
    student_id uuid NOT NULL,
    device_uid character varying(100) NOT NULL,
    platform character varying(10) NOT NULL,
    model character varying(100),
    key_alg character varying(10) NOT NULL,
    public_key text NOT NULL,
    status character varying(10) NOT NULL,
    bound_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone
);
CREATE TABLE public.email_changes (
    user_id uuid NOT NULL,
    email character varying(254) NOT NULL,
    old_hash character varying(64) NOT NULL,
    new_hash character varying(64) NOT NULL,
    expires timestamp with time zone NOT NULL,
    attempts integer NOT NULL
);
CREATE TABLE public.face_challenges (
    student_id uuid NOT NULL,
    consent_id bigint NOT NULL,
    nonce uuid NOT NULL,
    session_id uuid NOT NULL,
    purpose character varying(8) NOT NULL,
    poses character varying(40) NOT NULL,
    issued_at timestamp with time zone NOT NULL
);
CREATE TABLE public.face_consents (
    id bigint NOT NULL,
    student_id uuid NOT NULL,
    decision character varying(12) NOT NULL,
    consent_version character varying(20) NOT NULL,
    channel character varying(20) NOT NULL,
    recorded_by uuid NOT NULL,
    note character varying(240),
    ip character varying(45),
    created_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_face_consent_channel CHECK (((channel)::text = ANY ((ARRAY['mobile'::character varying, 'admin_recorded'::character varying])::text[]))),
    CONSTRAINT ck_face_consent_decision CHECK (((decision)::text = ANY ((ARRAY['granted'::character varying, 'withdrawn'::character varying])::text[]))),
    CONSTRAINT ck_face_consent_version CHECK ((btrim((consent_version)::text) <> ''::text))
);
CREATE SEQUENCE public.face_consents_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.face_consents_id_seq OWNED BY public.face_consents.id;
CREATE TABLE public.face_templates (
    student_id uuid NOT NULL,
    consent_id bigint NOT NULL,
    review_id uuid NOT NULL,
    ciphertext bytea NOT NULL
);
CREATE TABLE public.floors (
    id uuid NOT NULL,
    hostel_id uuid NOT NULL,
    block character varying(20) NOT NULL,
    level integer NOT NULL,
    name character varying(80) NOT NULL,
    active boolean NOT NULL,
    revision integer NOT NULL,
    CONSTRAINT ck_floor_details CHECK (((btrim((name)::text) <> ''::text) AND (revision > 0))),
    CONSTRAINT ck_floor_level CHECK (((level >= '-10'::integer) AND (level <= 200)))
);
CREATE TABLE public.hostels (
    id uuid NOT NULL,
    code character varying(20) NOT NULL,
    name character varying(120) NOT NULL,
    active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    category character varying(5),
    CONSTRAINT ck_hostel_category CHECK (((category)::text = ANY ((ARRAY['boys'::character varying, 'girls'::character varying])::text[])))
);
CREATE TABLE public.identity_reviews (
    id uuid NOT NULL,
    student_id uuid NOT NULL,
    kind character varying(12) NOT NULL,
    status character varying(12) NOT NULL,
    submitted_at timestamp with time zone NOT NULL,
    decided_at timestamp with time zone,
    decided_by uuid,
    outcome character varying(240),
    CONSTRAINT ck_review_kind CHECK (((kind)::text = ANY ((ARRAY['manual'::character varying, 'appeal'::character varying, 'enrollment'::character varying])::text[]))),
    CONSTRAINT ck_review_status CHECK (((status)::text = ANY ((ARRAY['pending'::character varying, 'confirmed'::character varying, 'declined'::character varying, 'cancelled'::character varying])::text[])))
);
CREATE TABLE public.location_challenges (
    student_id uuid NOT NULL,
    nonce uuid NOT NULL,
    device_id uuid NOT NULL,
    hostel_id uuid NOT NULL,
    version integer NOT NULL,
    issued_at timestamp with time zone NOT NULL,
    block_id uuid
);
CREATE TABLE public.location_rules (
    hostel_id uuid NOT NULL,
    version integer NOT NULL,
    enabled boolean NOT NULL,
    polygon jsonb NOT NULL,
    bssids jsonb NOT NULL,
    max_accuracy_m integer NOT NULL,
    max_age_s integer NOT NULL,
    approved_by uuid NOT NULL,
    approved_at timestamp with time zone NOT NULL
);
CREATE TABLE public.otp_codes (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    code_hash character varying(64) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    attempts integer NOT NULL,
    used_at timestamp with time zone,
    created_at timestamp with time zone NOT NULL
);
CREATE TABLE public.placement_events (
    id bigint NOT NULL,
    student_id uuid NOT NULL,
    assignment_id uuid NOT NULL,
    kind character varying(12) NOT NULL,
    hostel_id uuid NOT NULL,
    hostel character varying(160) NOT NULL,
    room_id uuid NOT NULL,
    block character varying(20) NOT NULL,
    floor integer NOT NULL,
    room character varying(20) NOT NULL,
    bed integer NOT NULL,
    at timestamp with time zone DEFAULT clock_timestamp() NOT NULL
);
CREATE SEQUENCE public.placement_events_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.placement_events_id_seq OWNED BY public.placement_events.id;
CREATE TABLE public.refresh_tokens (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    device_id uuid,
    token_hash character varying(64) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone
);
CREATE TABLE public.rooms (
    id uuid NOT NULL,
    hostel_id uuid NOT NULL,
    block character varying(20) NOT NULL,
    floor integer NOT NULL,
    number character varying(20) NOT NULL,
    capacity integer NOT NULL,
    revision integer NOT NULL,
    CONSTRAINT ck_room_capacity CHECK (((capacity >= 0) AND (capacity <= 500))),
    CONSTRAINT ck_room_floor CHECK (((floor >= '-10'::integer) AND (floor <= 200)))
);
CREATE TABLE public.students (
    user_id uuid NOT NULL,
    roll_number character varying(30) NOT NULL,
    hostel_id uuid NOT NULL,
    block character varying(20),
    room character varying(20),
    date_of_birth date,
    parent_name character varying(120),
    parent_phone character varying(20),
    marking_mode character varying(12) NOT NULL,
    joined_on date NOT NULL,
    left_on date
);
CREATE TABLE public.survey_samples (
    id uuid NOT NULL,
    hostel_id uuid NOT NULL,
    recorded_by uuid NOT NULL,
    place_type character varying(20) NOT NULL,
    corner_no integer,
    floor integer,
    note character varying(200),
    platform character varying(10),
    model character varying(100),
    wifi_connected boolean NOT NULL,
    wifi_ssid character varying(64),
    wifi_bssid character varying(17),
    readings jsonb NOT NULL,
    lat double precision,
    lng double precision,
    median_accuracy_m double precision,
    worst_accuracy_m double precision,
    first_fix_ms integer,
    created_at timestamp with time zone NOT NULL,
    wifi_unknown boolean DEFAULT false NOT NULL
);
CREATE TABLE public.users (
    id uuid NOT NULL,
    role character varying(20) NOT NULL,
    name character varying(120) NOT NULL,
    email character varying(254),
    phone character varying(20),
    password_hash character varying(200),
    status character varying(12) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    access_revision integer DEFAULT 1 NOT NULL
);
CREATE TABLE public.warden_blocks (
    warden_id uuid NOT NULL,
    block_id uuid NOT NULL
);
CREATE TABLE public.warden_coverage (
    id uuid NOT NULL,
    warden_id uuid NOT NULL,
    regular_id uuid,
    hostel_id uuid NOT NULL,
    block character varying(20),
    starts_at timestamp with time zone NOT NULL,
    ends_at timestamp with time zone NOT NULL,
    reason character varying(240) NOT NULL,
    created_by uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_cover_period CHECK (((ends_at > starts_at) AND (starts_at >= created_at))),
    CONSTRAINT ck_cover_reason CHECK ((btrim((reason)::text) <> ''::text)),
    CONSTRAINT ck_cover_regular CHECK (((regular_id IS NULL) OR (regular_id <> warden_id)))
);
CREATE TABLE public.warden_hostels (
    warden_id uuid NOT NULL,
    hostel_id uuid NOT NULL
);
ALTER TABLE ONLY public.audit_log ALTER COLUMN id SET DEFAULT nextval('public.audit_log_id_seq'::regclass);
ALTER TABLE ONLY public.face_consents ALTER COLUMN id SET DEFAULT nextval('public.face_consents_id_seq'::regclass);
ALTER TABLE ONLY public.placement_events ALTER COLUMN id SET DEFAULT nextval('public.placement_events_id_seq'::regclass);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.audit_log
    ADD CONSTRAINT audit_log_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.auth_limits
    ADD CONSTRAINT auth_limits_pkey PRIMARY KEY (key);
ALTER TABLE ONLY public.bed_allocations
    ADD CONSTRAINT bed_allocations_pkey PRIMARY KEY (student_id);
ALTER TABLE ONLY public.block_location_rules
    ADD CONSTRAINT block_location_rules_pkey PRIMARY KEY (block_id, version);
ALTER TABLE ONLY public.blocks
    ADD CONSTRAINT blocks_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.chief_categories
    ADD CONSTRAINT chief_categories_pkey PRIMARY KEY (chief_id, category);
ALTER TABLE ONLY public.coverage_cancellations
    ADD CONSTRAINT coverage_cancellations_pkey PRIMARY KEY (coverage_id);
ALTER TABLE ONLY public.device_change_requests
    ADD CONSTRAINT device_change_requests_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.devices
    ADD CONSTRAINT devices_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.email_changes
    ADD CONSTRAINT email_changes_pkey PRIMARY KEY (user_id);
ALTER TABLE ONLY public.face_challenges
    ADD CONSTRAINT face_challenges_pkey PRIMARY KEY (student_id);
ALTER TABLE ONLY public.face_consents
    ADD CONSTRAINT face_consents_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.face_templates
    ADD CONSTRAINT face_templates_pkey PRIMARY KEY (student_id);
ALTER TABLE ONLY public.floors
    ADD CONSTRAINT floors_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.hostels
    ADD CONSTRAINT hostels_code_key UNIQUE (code);
ALTER TABLE ONLY public.hostels
    ADD CONSTRAINT hostels_name_key UNIQUE (name);
ALTER TABLE ONLY public.hostels
    ADD CONSTRAINT hostels_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.identity_reviews
    ADD CONSTRAINT identity_reviews_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.location_challenges
    ADD CONSTRAINT location_challenges_pkey PRIMARY KEY (student_id);
ALTER TABLE ONLY public.location_rules
    ADD CONSTRAINT location_rules_pkey PRIMARY KEY (hostel_id, version);
ALTER TABLE ONLY public.otp_codes
    ADD CONSTRAINT otp_codes_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.placement_events
    ADD CONSTRAINT placement_events_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.refresh_tokens
    ADD CONSTRAINT refresh_tokens_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.refresh_tokens
    ADD CONSTRAINT refresh_tokens_token_hash_key UNIQUE (token_hash);
ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT rooms_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_pkey PRIMARY KEY (user_id);
ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_roll_number_key UNIQUE (roll_number);
ALTER TABLE ONLY public.survey_samples
    ADD CONSTRAINT survey_samples_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.blocks
    ADD CONSTRAINT uq_block_code UNIQUE (hostel_id, code);
ALTER TABLE ONLY public.floors
    ADD CONSTRAINT uq_floor_level UNIQUE (hostel_id, block, level);
ALTER TABLE ONLY public.bed_allocations
    ADD CONSTRAINT uq_room_bed UNIQUE (room_id, bed);
ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT uq_room_capacity UNIQUE (id, hostel_id, capacity);
ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT uq_room_label UNIQUE (hostel_id, block, number);
ALTER TABLE ONLY public.students
    ADD CONSTRAINT uq_student_hostel UNIQUE (user_id, hostel_id);
ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_email_key UNIQUE (email);
ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.warden_blocks
    ADD CONSTRAINT warden_blocks_pkey PRIMARY KEY (warden_id, block_id);
ALTER TABLE ONLY public.warden_coverage
    ADD CONSTRAINT warden_coverage_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.warden_hostels
    ADD CONSTRAINT warden_hostels_pkey PRIMARY KEY (warden_id, hostel_id);
CREATE INDEX ix_audit_log_action ON public.audit_log USING btree (action);
CREATE INDEX ix_audit_log_at ON public.audit_log USING btree (at);
CREATE INDEX ix_auth_limits_started ON public.auth_limits USING btree (started);
CREATE INDEX ix_bed_allocations_hostel_id ON public.bed_allocations USING btree (hostel_id);
CREATE INDEX ix_cover_hostel_end ON public.warden_coverage USING btree (hostel_id, ends_at);
CREATE INDEX ix_cover_warden_end ON public.warden_coverage USING btree (warden_id, ends_at);
CREATE INDEX ix_device_change_requests_status ON public.device_change_requests USING btree (status);
CREATE INDEX ix_device_change_requests_student_id ON public.device_change_requests USING btree (student_id);
CREATE INDEX ix_devices_student_id ON public.devices USING btree (student_id);
CREATE INDEX ix_face_consent_student_id ON public.face_consents USING btree (student_id, id);
CREATE INDEX ix_face_consents_created_at ON public.face_consents USING btree (created_at);
CREATE INDEX ix_otp_codes_user_id ON public.otp_codes USING btree (user_id);
CREATE INDEX ix_placement_student ON public.placement_events USING btree (student_id, id);
CREATE INDEX ix_refresh_tokens_user_id ON public.refresh_tokens USING btree (user_id);
CREATE INDEX ix_students_hostel_id ON public.students USING btree (hostel_id);
CREATE INDEX ix_survey_samples_created_at ON public.survey_samples USING btree (created_at);
CREATE INDEX ix_survey_samples_hostel_id ON public.survey_samples USING btree (hostel_id);
CREATE INDEX ix_survey_samples_place_type ON public.survey_samples USING btree (place_type);
CREATE INDEX ix_users_role ON public.users USING btree (role);
CREATE UNIQUE INDEX uq_block_name ON public.blocks USING btree (hostel_id, lower(btrim((name)::text)));
CREATE UNIQUE INDEX uq_floor_name ON public.floors USING btree (hostel_id, block, lower(btrim((name)::text)));
CREATE UNIQUE INDEX uq_one_active_device ON public.devices USING btree (student_id) WHERE ((status)::text = 'active'::text);
CREATE UNIQUE INDEX uq_pending_device ON public.device_change_requests USING btree (student_id) WHERE ((status)::text = 'pending'::text);
CREATE UNIQUE INDEX uq_review_pending ON public.identity_reviews USING btree (student_id) WHERE ((status)::text = 'pending'::text);
CREATE TRIGGER occupied_location BEFORE UPDATE OF block, number, floor ON public.rooms FOR EACH ROW EXECUTE FUNCTION public.check_placement();
CREATE CONSTRAINT TRIGGER placement_consistency AFTER INSERT OR UPDATE ON public.bed_allocations DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.check_placement();
CREATE CONSTRAINT TRIGGER placement_consistency AFTER UPDATE OF block, room, left_on ON public.students DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.check_placement();
CREATE TRIGGER record_placement AFTER INSERT OR DELETE OR UPDATE ON public.bed_allocations FOR EACH ROW EXECUTE FUNCTION public.record_placement();
ALTER TABLE ONLY public.audit_log
    ADD CONSTRAINT audit_log_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES public.users(id);
ALTER TABLE ONLY public.block_location_rules
    ADD CONSTRAINT block_location_rules_approved_by_fkey FOREIGN KEY (approved_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.block_location_rules
    ADD CONSTRAINT block_location_rules_block_id_fkey FOREIGN KEY (block_id) REFERENCES public.blocks(id);
ALTER TABLE ONLY public.blocks
    ADD CONSTRAINT blocks_hostel_id_fkey FOREIGN KEY (hostel_id) REFERENCES public.hostels(id);
ALTER TABLE ONLY public.chief_categories
    ADD CONSTRAINT chief_categories_chief_id_fkey FOREIGN KEY (chief_id) REFERENCES public.users(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.coverage_cancellations
    ADD CONSTRAINT coverage_cancellations_cancelled_by_fkey FOREIGN KEY (cancelled_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.coverage_cancellations
    ADD CONSTRAINT coverage_cancellations_coverage_id_fkey FOREIGN KEY (coverage_id) REFERENCES public.warden_coverage(id);
ALTER TABLE ONLY public.device_change_requests
    ADD CONSTRAINT device_change_requests_decided_by_fkey FOREIGN KEY (decided_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.device_change_requests
    ADD CONSTRAINT device_change_requests_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(user_id) ON DELETE CASCADE;
ALTER TABLE ONLY public.devices
    ADD CONSTRAINT devices_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(user_id) ON DELETE CASCADE;
ALTER TABLE ONLY public.email_changes
    ADD CONSTRAINT email_changes_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.face_challenges
    ADD CONSTRAINT face_challenges_consent_id_fkey FOREIGN KEY (consent_id) REFERENCES public.face_consents(id);
ALTER TABLE ONLY public.face_challenges
    ADD CONSTRAINT face_challenges_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(user_id);
ALTER TABLE ONLY public.face_consents
    ADD CONSTRAINT face_consents_recorded_by_fkey FOREIGN KEY (recorded_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.face_consents
    ADD CONSTRAINT face_consents_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(user_id) ON DELETE CASCADE;
ALTER TABLE ONLY public.face_templates
    ADD CONSTRAINT face_templates_consent_id_fkey FOREIGN KEY (consent_id) REFERENCES public.face_consents(id);
ALTER TABLE ONLY public.face_templates
    ADD CONSTRAINT face_templates_review_id_fkey FOREIGN KEY (review_id) REFERENCES public.identity_reviews(id);
ALTER TABLE ONLY public.face_templates
    ADD CONSTRAINT face_templates_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(user_id);
ALTER TABLE ONLY public.location_challenges
    ADD CONSTRAINT fk_challenge_block FOREIGN KEY (block_id) REFERENCES public.blocks(id);
ALTER TABLE ONLY public.warden_coverage
    ADD CONSTRAINT fk_cover_block FOREIGN KEY (hostel_id, block) REFERENCES public.blocks(hostel_id, code);
ALTER TABLE ONLY public.floors
    ADD CONSTRAINT fk_floor_block FOREIGN KEY (hostel_id, block) REFERENCES public.blocks(hostel_id, code);
ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT fk_room_block FOREIGN KEY (hostel_id, block) REFERENCES public.blocks(hostel_id, code);
ALTER TABLE ONLY public.bed_allocations
    ADD CONSTRAINT fk_room_capacity FOREIGN KEY (room_id, hostel_id, capacity) REFERENCES public.rooms(id, hostel_id, capacity) ON UPDATE CASCADE;
ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT fk_room_floor FOREIGN KEY (hostel_id, block, floor) REFERENCES public.floors(hostel_id, block, level);
ALTER TABLE ONLY public.bed_allocations
    ADD CONSTRAINT fk_student_hostel FOREIGN KEY (student_id, hostel_id) REFERENCES public.students(user_id, hostel_id);
ALTER TABLE ONLY public.identity_reviews
    ADD CONSTRAINT identity_reviews_decided_by_fkey FOREIGN KEY (decided_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.identity_reviews
    ADD CONSTRAINT identity_reviews_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(user_id);
ALTER TABLE ONLY public.location_challenges
    ADD CONSTRAINT location_challenges_device_id_fkey FOREIGN KEY (device_id) REFERENCES public.devices(id);
ALTER TABLE ONLY public.location_challenges
    ADD CONSTRAINT location_challenges_hostel_id_fkey FOREIGN KEY (hostel_id) REFERENCES public.hostels(id);
ALTER TABLE ONLY public.location_challenges
    ADD CONSTRAINT location_challenges_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(user_id);
ALTER TABLE ONLY public.location_rules
    ADD CONSTRAINT location_rules_approved_by_fkey FOREIGN KEY (approved_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.location_rules
    ADD CONSTRAINT location_rules_hostel_id_fkey FOREIGN KEY (hostel_id) REFERENCES public.hostels(id);
ALTER TABLE ONLY public.otp_codes
    ADD CONSTRAINT otp_codes_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.refresh_tokens
    ADD CONSTRAINT refresh_tokens_device_id_fkey FOREIGN KEY (device_id) REFERENCES public.devices(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.refresh_tokens
    ADD CONSTRAINT refresh_tokens_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT rooms_hostel_id_fkey FOREIGN KEY (hostel_id) REFERENCES public.hostels(id);
ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_hostel_id_fkey FOREIGN KEY (hostel_id) REFERENCES public.hostels(id);
ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.survey_samples
    ADD CONSTRAINT survey_samples_hostel_id_fkey FOREIGN KEY (hostel_id) REFERENCES public.hostels(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.survey_samples
    ADD CONSTRAINT survey_samples_recorded_by_fkey FOREIGN KEY (recorded_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.warden_blocks
    ADD CONSTRAINT warden_blocks_block_id_fkey FOREIGN KEY (block_id) REFERENCES public.blocks(id);
ALTER TABLE ONLY public.warden_blocks
    ADD CONSTRAINT warden_blocks_warden_id_fkey FOREIGN KEY (warden_id) REFERENCES public.users(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.warden_coverage
    ADD CONSTRAINT warden_coverage_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.warden_coverage
    ADD CONSTRAINT warden_coverage_hostel_id_fkey FOREIGN KEY (hostel_id) REFERENCES public.hostels(id);
ALTER TABLE ONLY public.warden_coverage
    ADD CONSTRAINT warden_coverage_regular_id_fkey FOREIGN KEY (regular_id) REFERENCES public.users(id);
ALTER TABLE ONLY public.warden_coverage
    ADD CONSTRAINT warden_coverage_warden_id_fkey FOREIGN KEY (warden_id) REFERENCES public.users(id);
ALTER TABLE ONLY public.warden_hostels
    ADD CONSTRAINT warden_hostels_hostel_id_fkey FOREIGN KEY (hostel_id) REFERENCES public.hostels(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.warden_hostels
    ADD CONSTRAINT warden_hostels_warden_id_fkey FOREIGN KEY (warden_id) REFERENCES public.users(id) ON DELETE CASCADE;

INSERT INTO public.alembic_version VALUES ('0013');
-- Run as the schema owner in the dedicated application database after migrations.
-- Grant membership to a separate non-owner LOGIN provisioned by the operator.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='hostel_runtime') THEN
        CREATE ROLE hostel_runtime NOLOGIN;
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
    IF to_regclass('public.identity_reviews') IS NOT NULL THEN
        GRANT SELECT, INSERT, UPDATE (status, decided_at, decided_by, outcome) ON public.identity_reviews TO hostel_runtime;
        GRANT SELECT, INSERT, DELETE ON public.face_templates, public.face_challenges TO hostel_runtime;
    END IF;
    IF to_regclass('public.face_consents') IS NOT NULL THEN
        GRANT SELECT, INSERT ON public.face_consents TO hostel_runtime;
        GRANT USAGE ON SEQUENCE public.face_consents_id_seq TO hostel_runtime;
    END IF;
END $$;
GRANT USAGE ON SEQUENCE audit_log_id_seq TO hostel_runtime;

REVOKE ALL ON FUNCTION public.record_placement(), public.check_placement() FROM PUBLIC, anon, authenticated, service_role;
GRANT USAGE ON SCHEMA extensions TO hostel_runtime;
REVOKE ALL ON public.alembic_version FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.alembic_version FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.audit_log FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.audit_log ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.audit_log FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.auth_limits FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.auth_limits ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.auth_limits FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.bed_allocations FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.bed_allocations ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.bed_allocations FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.block_location_rules FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.block_location_rules ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.block_location_rules FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.blocks FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.blocks ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.blocks FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.chief_categories FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.chief_categories ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.chief_categories FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.coverage_cancellations FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.coverage_cancellations ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.coverage_cancellations FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.device_change_requests FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.device_change_requests ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.device_change_requests FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.devices FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.devices ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.devices FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.email_changes FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.email_changes ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.email_changes FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.face_challenges FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.face_challenges ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.face_challenges FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.face_consents FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.face_consents ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.face_consents FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.face_templates FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.face_templates ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.face_templates FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.floors FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.floors ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.floors FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.hostels FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.hostels ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.hostels FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.identity_reviews FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.identity_reviews ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.identity_reviews FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.location_challenges FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.location_challenges ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.location_challenges FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.location_rules FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.location_rules ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.location_rules FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.otp_codes FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.otp_codes ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.otp_codes FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.placement_events FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.placement_events ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.placement_events FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.refresh_tokens FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.refresh_tokens ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.refresh_tokens FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.rooms FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.rooms ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.rooms FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.students FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.students ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.students FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.survey_samples FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.survey_samples ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.survey_samples FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.users FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.users FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.warden_blocks FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.warden_blocks ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.warden_blocks FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.warden_coverage FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.warden_coverage ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.warden_coverage FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON public.warden_hostels FROM PUBLIC, anon, authenticated, service_role;
ALTER TABLE public.warden_hostels ENABLE ROW LEVEL SECURITY;
CREATE POLICY api_only ON public.warden_hostels FOR ALL TO hostel_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON SEQUENCE public.audit_log_id_seq, public.face_consents_id_seq, public.placement_events_id_seq FROM PUBLIC,anon,authenticated,service_role;
DO $$ BEGIN
 IF has_table_privilege('anon','public.users','SELECT') OR has_table_privilege('authenticated','public.users','SELECT')
 OR NOT has_table_privilege('hostel_runtime','public.users','SELECT') THEN
  RAISE EXCEPTION 'Unexpected access grants';
 END IF;
END $$;
COMMIT;
