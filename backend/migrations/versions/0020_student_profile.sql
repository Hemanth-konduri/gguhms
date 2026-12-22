-- Migration 0020: Extended student academic & personal profile fields for mobile onboarding.

ALTER TABLE public.students
    ADD COLUMN IF NOT EXISTS personal_email VARCHAR(254),
    ADD COLUMN IF NOT EXISTS academic_year VARCHAR(20),
    ADD COLUMN IF NOT EXISTS department VARCHAR(80),
    ADD COLUMN IF NOT EXISTS branch VARCHAR(80),
    ADD COLUMN IF NOT EXISTS section VARCHAR(20);
