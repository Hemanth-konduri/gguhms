"""Print a transactional SQL Editor upgrade. Does not connect to any database."""

import argparse
from pathlib import Path

FILES = {
    "0017": "0018_student_calendar.sql",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", choices=FILES)
    revision = parser.parse_args().revision
    folder = Path(__file__).parent / "migrations" / "versions"
    changes = "\n".join(
        (folder / name).read_text(encoding="utf-8") for start, name in FILES.items() if start >= revision
    )
    print(f"""BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL search_path = public, extensions;
LOCK TABLE public.alembic_version IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
    IF (SELECT array_agg(version_num::text) FROM public.alembic_version)
          IS DISTINCT FROM ARRAY['{revision}']::text[]
       OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname='hostel_runtime') THEN
        RAISE EXCEPTION 'Expected GGU schema {revision} and hostel_runtime role';
    END IF;
END $$;
{changes}
UPDATE public.alembic_version SET version_num='0018' WHERE version_num='{revision}';
COMMIT;
SELECT version_num FROM public.alembic_version;""")


if __name__ == "__main__":
    main()
