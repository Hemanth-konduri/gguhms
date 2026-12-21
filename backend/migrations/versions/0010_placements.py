"""Preserve verified bed placements independently of mutable roster labels."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("LOCK TABLE public.rooms, public.students, public.bed_allocations IN SHARE ROW EXCLUSIVE MODE")
    if op.get_bind().scalar(
        sa.text("""
        SELECT EXISTS (
          SELECT FROM public.bed_allocations a JOIN public.rooms r ON r.id=a.room_id
          JOIN public.students s ON s.user_id=a.student_id
          WHERE s.left_on IS NOT NULL OR s.block IS DISTINCT FROM r.block OR s.room IS DISTINCT FROM r.number)
    """)
    ):
        raise RuntimeError("Reconcile inconsistent bed assignments before migrating.")
    op.create_table(
        "placement_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("hostel_id", sa.Uuid(), nullable=False),
        sa.Column("hostel", sa.String(160), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("block", sa.String(20), nullable=False),
        sa.Column("floor", sa.Integer(), nullable=False),
        sa.Column("room", sa.String(20), nullable=False),
        sa.Column("bed", sa.Integer(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("clock_timestamp()")
        ),
    )
    op.create_index("ix_placement_student", "placement_events", ["student_id", "id"])
    op.execute("""
        INSERT INTO public.placement_events
          (student_id,assignment_id,kind,hostel_id,hostel,room_id,block,floor,room,bed)
        SELECT a.student_id,a.assignment_id,'baseline',a.hostel_id,h.name,r.id,r.block,r.floor,r.number,a.bed
        FROM public.bed_allocations a JOIN public.rooms r ON a.room_id=r.id
        JOIN public.hostels h ON h.id=a.hostel_id
    """)
    op.execute("""
        CREATE FUNCTION public.record_placement() RETURNS trigger LANGUAGE plpgsql
        SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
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
    """)
    op.execute("REVOKE ALL ON FUNCTION public.record_placement() FROM PUBLIC")
    op.execute("""CREATE TRIGGER record_placement AFTER INSERT OR UPDATE OR DELETE ON public.bed_allocations
                  FOR EACH ROW EXECUTE FUNCTION public.record_placement()""")
    # During a move the student and bed are written in separate statements.
    op.execute("""
        CREATE FUNCTION public.check_placement() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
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
    """)
    op.execute("""CREATE TRIGGER occupied_location BEFORE UPDATE OF block,number,floor ON public.rooms
                  FOR EACH ROW EXECUTE FUNCTION public.check_placement()""")
    for table, operation in (
        ("students", "UPDATE OF block, room, left_on"),
        ("bed_allocations", "INSERT OR UPDATE"),
    ):
        op.execute(f"""CREATE CONSTRAINT TRIGGER placement_consistency AFTER {operation} ON public.{table}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.check_placement()""")


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS(SELECT FROM public.placement_events WHERE kind <> 'baseline')")
    ):
        raise RuntimeError("Cannot discard placement history. Restore a reviewed backup.")
    for table in ("students", "bed_allocations"):
        op.execute(f"DROP TRIGGER placement_consistency ON public.{table}")
    op.execute("DROP TRIGGER occupied_location ON public.rooms")
    op.execute("DROP TRIGGER record_placement ON public.bed_allocations")
    op.execute("DROP FUNCTION public.check_placement()")
    op.execute("DROP FUNCTION public.record_placement()")
    op.drop_table("placement_events")
