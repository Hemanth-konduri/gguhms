"""Read-only checks for the schema and Supabase deployment boundary."""

from sqlalchemy import text
from sqlalchemy.engine import make_url

from .db import Base

REVISION = "0013"


def check_hosted_url(raw):
    url = make_url(raw)
    host = (url.host or "").lower()
    if not host.endswith((".supabase.com", ".supabase.co")):
        return False
    if (
        url.drivername != "postgresql+psycopg"
        or url.query.get("sslmode") != "verify-full"
        or not url.query.get("sslrootcert")
        or not url.password
        or not url.username
        or url.username.split(".")[0] != "ggu_hostel_api"
        or set(url.query) - {"sslmode", "sslrootcert", "connect_timeout", "application_name"}
    ):
        raise RuntimeError("Supabase requires the restricted API account and verified TLS")
    return True


def database_ready(conn):
    return conn.scalars(text("SELECT version_num FROM public.alembic_version")).all() == [REVISION]


def check_cloud_grants(conn):
    tables = sorted([*Base.metadata.tables, "alembic_version"])
    valid = conn.scalar(
        text("""
        SELECT current_user='ggu_hostel_api'
          AND EXISTS (SELECT FROM pg_extension WHERE extname='postgis')
          AND EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND NOT
              (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls OR rolreplication))
          AND pg_has_role(current_user,'hostel_runtime','USAGE')
          AND NOT EXISTS (
              SELECT FROM unnest(CAST(:tables AS text[])) AS t(name)
              LEFT JOIN pg_tables p ON p.schemaname='public' AND p.tablename=t.name
              WHERE p.rowsecurity IS NOT TRUE OR p.tableowner=current_user
                 OR NOT has_any_column_privilege(format('public.%I',t.name),'SELECT')
                 OR EXISTS (
                    SELECT FROM (VALUES ('anon'),('authenticated'),('service_role')) AS a(role_name)
                    WHERE has_any_column_privilege(a.role_name,format('public.%I',t.name),'SELECT,INSERT,UPDATE,REFERENCES')
                       OR has_table_privilege(a.role_name,format('public.%I',t.name),'DELETE,TRUNCATE,TRIGGER')
                 )
                 OR NOT EXISTS (
                    SELECT FROM pg_policies pol WHERE pol.schemaname='public' AND pol.tablename=t.name
                    AND pol.cmd='ALL' AND pol.roles=ARRAY['hostel_runtime']::name[]
                    AND pol.qual='true' AND pol.with_check='true'
                 )
                 OR EXISTS (
                    SELECT FROM pg_policies pol WHERE pol.schemaname='public' AND pol.tablename=t.name
                    AND pol.roles<>ARRAY['hostel_runtime']::name[]
                 )
          )
    """),
        {"tables": tables},
    )
    if not valid:
        raise RuntimeError("Cloud database policy verification failed")
