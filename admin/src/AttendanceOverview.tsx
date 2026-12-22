import { useState } from "react";
import { ArrowRight, ChevronRight } from "lucide-react";
import { useData, useDesk } from "./ui";
import "./attendanceOverview.css";

type Counts = {
  present: number;
  late: number;
  absent: number;
  leave: number;
  rate: number | null;
};
type Progress = { finalized: number; unfinished: number; pending_beds: number };
type Block = Counts &
  Progress & {
    hostel: string;
    hostel_id: string;
    block: string;
    block_id: string;
  };
type Summary = Progress & {
  start: string;
  end: string;
  generated: string;
  blocks: Block[];
  totals: Counts;
  corrections: number | null;
};
const percent = (n: number | null) => (n === null ? "—" : n.toFixed(1) + "%");

export function AttendanceOverview() {
  const { navigate, admin, session, refresh, revision } = useDesk();
  const [days, range] = useState(1);
  return (
    <section
      className="card attendanceSummary"
      aria-label="Attendance overview"
    >
      <div className="attendanceTop">
        <div>
          <h2>Attendance overview</h2>
          <small>
            {admin
              ? "University-wide"
              : session.role === "chief_warden"
                ? "Assigned categories · Read only"
                : "Assigned areas"}{" "}
            · IST
          </small>
        </div>
        <div
          className="attendanceRange"
          role="group"
          aria-label="Attendance period"
        >
          {[1, 7, 30].map((n) => (
            <button key={n} aria-pressed={days === n} onClick={() => range(n)}>
              {n === 1 ? "Today" : n + " days"}
            </button>
          ))}
        </div>
      </div>
      <Figures
        key={days + "-" + revision}
        days={days}
        retry={refresh}
        reports={() => navigate("Reports")}
      />
    </section>
  );
}

function Figures({
  days,
  retry,
  reports,
}: {
  days: number;
  retry: () => void;
  reports: () => void;
}) {
  const { data, error } = useData<Summary>("/reports/overview?days=" + days);
  const { navigate, admin } = useDesk();
  const [expanded, expand] = useState(false);
  if (error)
    return (
      <div role="alert">
        {error} <button onClick={retry}>Retry</button>{" "}
        <button onClick={reports}>Filter reports</button>
      </div>
    );
  if (!data) return <p role="status">Checking roll calls…</p>;
  const report = (b?: Block) => {
    const params = new URLSearchParams({ start: data.start, end: data.end });
    if (b) {
      params.set("hostel", b.hostel_id);
      params.set("block", b.block_id);
    }
    if ((b ?? data).unfinished) params.set("all", "1");
    navigate("Reports", params.toString());
  };
  const t = data.totals;
  return (
    <>
      {data.blocks.length === 0 ? (
        <p>No roll calls opened in this period.</p>
      ) : (
        <>
          <div className="attendanceCounts">
            <div>
              <small>Final attendance</small>
              <strong>{percent(t.rate)}</strong>
            </div>
            <div>
              <small>Present</small>
              <strong>{t.present}</strong>
            </div>
            <div>
              <small>Late</small>
              <strong>{t.late}</strong>
            </div>
            <div>
              <small>Absent</small>
              <strong>{t.absent}</strong>
            </div>
            <div>
              <small>On leave</small>
              <strong>{t.leave}</strong>
            </div>
          </div>
          <p>
            {data.finalized} finalized · {data.unfinished} unfinished ·{" "}
            {data.pending_beds} pending entries
          </p>
          <small>
            Finalized entries only. Late counts as attended. Leave is excluded.
          </small>
          {data.blocks.slice(0, expanded ? undefined : 4).map((b) => (
            <button
              className="attendanceBlock"
              key={b.block_id}
              onClick={() => report(b)}
            >
              <span>
                <strong>
                  {b.hostel} · {b.block}
                </strong>
                <small>
                  {b.unfinished
                    ? b.unfinished +
                      " unfinished · " +
                      b.pending_beds +
                      " pending"
                    : "All finalized"}{" "}
                  · {b.absent} confirmed absent
                </small>
              </span>
              <b>{percent(b.rate)}</b>
              <ChevronRight size={17} />
            </button>
          ))}
          {data.blocks.length > 4 && (
            <button
              className="link"
              aria-expanded={expanded}
              onClick={() => expand(!expanded)}
            >
              {expanded
                ? "Show fewer"
                : "All " + data.blocks.length + " blocks"}
            </button>
          )}
        </>
      )}
      <div className="attendanceActions">
        <button className="link" onClick={() => report()}>
          View attendance report <ArrowRight size={16} />
        </button>
        <button className="link" onClick={() => navigate("Roll calls")}>
          View roll calls
        </button>
        {admin && (
          <button className="link" onClick={() => navigate("Corrections")}>
            All pending corrections ({data.corrections})
          </button>
        )}
        <small>
          Updated{" "}
          {new Date(data.generated).toLocaleTimeString("en-IN", {
            timeZone: "Asia/Kolkata",
            hour: "2-digit",
            minute: "2-digit",
          })}{" "}
          IST
        </small>
      </div>
    </>
  );
}
