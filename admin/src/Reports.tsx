import { useState } from "react";
import { Download, Printer, RefreshCw } from "lucide-react";
import { Block, download } from "./api";
import { Title, Modal, useData, useDesk, message, Empty } from "./ui";
import "./reports.css";

type Counts = {
  entries: number;
  present: number;
  late: number;
  absent: number;
  leave: number;
  pending: number;
  rate: number | null;
};
type Call = Counts & {
  id: string;
  starts_at: string;
  hostel: string;
  block: string;
  finalized: boolean;
};
type Report = {
  totals: Counts;
  calls: Call[];
  generated: string;
  start: string;
  end: string;
  final_only: boolean;
};
const day = (ago: number) =>
  new Date(Date.now() + 330 * 60000 - ago * 86400000)
    .toISOString()
    .slice(0, 10);
const pct = (n: number | null) => (n === null ? "N/A" : n.toFixed(1) + "%");
const statuses = ["present", "late", "absent", "leave", "pending"] as const;
const pageSize = 25;

export function Reports() {
  const { hostels, filter } = useDesk();
  const initial = new URLSearchParams(filter);
  const [start, from] = useState(() => initial.get("start") || day(6)),
    [end, to] = useState(() => initial.get("end") || day(0));
  const [hostel, select] = useState(initial.get("hostel") || ""),
    [block, choose] = useState(initial.get("block") || ""),
    [finalOnly, mode] = useState(initial.get("all") !== "1");
  const [tick, reload] = useState(0);
  const { data: blocks, error } = useData<Block[]>(
    hostel ? "/hostels/" + hostel + "/blocks" : null,
  );
  const params = new URLSearchParams({
    start,
    end,
    final_only: String(finalOnly),
  });
  if (hostel) params.set("hostel_id", hostel);
  if (block) params.set("block_id", block);
  const invalid =
    !start ||
    !end ||
    end < start ||
    Date.parse(end) - Date.parse(start) > 92 * 86400000;
  const scope = [
    hostels.find((h) => h.id === hostel)?.name ?? "All assigned hostels",
    blocks?.find((b) => b.id === block)?.name ?? "All assigned blocks",
  ].join(" / ");
  return (
    <div className="reports">
      <Title
        title="Attendance reports"
        sub="Review attendance by roll call. Dates use Indian Standard Time."
      />
      <section className="card reportFilters">
        <label>
          Hostel
          <select
            value={hostel}
            onChange={(e) => {
              select(e.target.value);
              choose("");
            }}
          >
            <option value="">All assigned hostels</option>
            {hostels.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Block
          <select
            disabled={!hostel || !blocks}
            value={block}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">All assigned blocks</option>
            {blocks
              ?.filter((b) => b.hostel_id === hostel)
              .map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
          </select>
        </label>
        <label>
          From
          <input
            type="date"
            value={start}
            min="2000-01-01"
            onChange={(e) => from(e.target.value)}
          />
        </label>
        <label>
          Through
          <input
            type="date"
            value={end}
            min={start}
            onChange={(e) => to(e.target.value)}
          />
        </label>
        <label>
          Roll calls
          <select
            value={String(finalOnly)}
            onChange={(e) => mode(e.target.value === "true")}
          >
            <option value="true">Finalized only</option>
            <option value="false">Include provisional</option>
          </select>
        </label>
        <button type="button" onClick={() => reload(tick + 1)}>
          <RefreshCw size={16} /> Refresh
        </button>
      </section>
      {error && <p role="alert">{error}</p>}
      {invalid ? (
        <p role="alert">Choose a date range of 1 to 93 days.</p>
      ) : (
        <Results
          key={params.toString() + ":" + tick}
          query={params.toString()}
          scope={scope}
        />
      )}
    </div>
  );
}

function Results({ query, scope }: { query: string; scope: string }) {
  const { open } = useDesk();
  const { data, error } = useData<Report>("/reports/attendance?" + query);
  const [busy, save] = useState(false),
    [failure, fail] = useState(""),
    [page, go] = useState(0);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Loading attendance...</p>;
  if (!data.calls.length)
    return (
      <Empty
        text={
          data.final_only
            ? "No finalized calls here. Include provisional calls to see unfinished rounds."
            : "No roll calls opened for this selection."
        }
      />
    );
  const { totals, calls } = data;
  const days = new Map<string, { attended: number; eligible: number }>();
  for (const row of calls) {
    const date = row.starts_at.slice(0, 10);
    const daily = days.get(date) ?? { attended: 0, eligible: 0 };
    daily.attended += row.present + row.late;
    daily.eligible += row.present + row.late + row.absent;
    days.set(date, daily);
  }
  const pages = Math.ceil(calls.length / pageSize);
  const current = Math.min(page, pages - 1);
  return (
    <>
      <div className="sectionTitle">
        <div>
          <h2>{scope}</h2>
          <small>
            {data.start} to {data.end} /{" "}
            {data.final_only ? "Finalized only" : "Includes provisional calls"}{" "}
            / {calls.length} roll calls
          </small>
        </div>
        <div className="row">
          <button
            disabled={busy}
            onClick={async () => {
              save(true);
              fail("");
              try {
                await download(
                  "/reports/attendance.xlsx?" + query,
                  "attendance-" + data.start + "-" + data.end + ".xlsx",
                );
              } catch (e) {
                fail(message(e));
              } finally {
                save(false);
              }
            }}
          >
            <Download size={16} />
            {busy ? "Preparing..." : "Excel"}
          </button>
          <button className="primary" onClick={() => window.print()}>
            <Printer size={16} /> Print / Save PDF
          </button>
        </div>
      </div>
      {failure && <p role="alert">{failure}</p>}
      <div className="reportMetrics">
        <div>
          <span>Attendance</span>
          <strong>{pct(totals.rate)}</strong>
        </div>
        {statuses.map((s) => (
          <div key={s}>
            <span>{s}</span>
            <strong>{totals[s].toLocaleString("en-IN")}</strong>
          </div>
        ))}
      </div>
      <p>
        {totals.entries.toLocaleString("en-IN")} entries. Each resident counts
        once per call. Late arrivals count as attended. Leave and pending
        entries are excluded from the rate.
      </p>
      <section className="card">
        <h2>Daily attendance</h2>
        <div className="reportChart">
          {[...days].reverse().map(([date, { attended, eligible }]) => {
            const rate = eligible ? (100 * attended) / eligible : null;
            return (
              <div className="reportDay" key={date}>
                <span>
                  {date.slice(8)} / {date.slice(5, 7)}
                </span>
                <meter aria-label={date} min={0} max={100} value={rate ?? 0} />
                <strong>{pct(rate)}</strong>
                <span>
                  {attended} / {eligible}
                </span>
              </div>
            );
          })}
        </div>
      </section>
      <section className="card">
        <div className="sectionTitle">
          <h2>Roll-call details</h2>
          <small>
            Updated{" "}
            {new Date(data.generated).toLocaleString("en-IN", {
              timeZone: "Asia/Kolkata",
            })}{" "}
            IST
          </small>
        </div>
        <div className="table">
          <table>
            <thead>
              <tr>
                <th>Start (IST)</th>
                <th>Hostel / Block</th>
                <th>State</th>
                {statuses.map((s) => (
                  <th key={s}>{s}</th>
                ))}
                <th>Rate</th>
              </tr>
            </thead>
            <tbody>
              {calls.map((c, i) => (
                <tr
                  key={c.id}
                  className={
                    Math.floor(i / pageSize) === current ? "" : "printRow"
                  }
                >
                  <td>
                    {c.starts_at.slice(0, 10)}
                    <br />
                    {c.starts_at.slice(11, 16)}
                  </td>
                  <td>
                    {c.hostel}
                    <br />
                    <strong>{c.block}</strong>
                  </td>
                  <td>{c.finalized ? "Finalized" : "Provisional"}</td>
                  {statuses.map((s) => (
                    <td key={s}>
                      {s === "absent" && c.absent > 0 ? (
                        <>
                          <button
                            type="button"
                            className="link"
                            aria-label={
                              "View " +
                              c.absent +
                              " absent in " +
                              c.block +
                              " at " +
                              c.starts_at
                            }
                            onClick={() => open(<Absent call={c} />)}
                          >
                            {c.absent}
                          </button>
                          <span className="printCount">{c.absent}</span>
                        </>
                      ) : (
                        c[s]
                      )}
                    </td>
                  ))}
                  <td>
                    <strong>{pct(c.rate)}</strong>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {pages > 1 && (
          <div className="row">
            <button disabled={current === 0} onClick={() => go(current - 1)}>
              Previous
            </button>
            Page {current + 1} of {pages}
            <button
              disabled={current === pages - 1}
              onClick={() => go(current + 1)}
            >
              Next
            </button>
          </div>
        )}
      </section>
    </>
  );
}

function Absent({ call }: { call: Call }) {
  const { data, error } = useData<{
    items: { name: string; roll_number: string | null; status: string }[];
  }>("/attendance/" + call.id + "/roster");
  const people = data?.items.filter((item) => item.status === "absent");
  return (
    <Modal
      wide
      title="Absent residents"
      sub={[
        call.hostel,
        call.block,
        call.starts_at.slice(0, 16).replace("T", " ") + " IST",
      ].join(" / ")}
    >
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">Loading roster...</p>}
      {people && (
        <>
          <p>
            Current decisions for this call. Refresh the report after any
            corrections.
          </p>
          {!people.length ? (
            <Empty text="No absences remain." />
          ) : (
            <ul>
              {people.map((person, index) => (
                <li key={index}>
                  {person.name} {person.roll_number}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Modal>
  );
}
