import { useEffect, useState } from "react";
import { RoomRounds } from "./RoomRounds";
import { Block, post } from "./api";
import { indiaTime } from "./Coverage";
import { Empty, Modal, Title, useData, useDesk, message } from "./ui";

type Call = {
  id: string;
  status: "scheduled" | "ready" | "open" | "closed" | "expired" | "cancelled";
  starts_at: string;
  ends_at: string;
  opened_at: string | null;
  residents: number;
  confirmed_beds: number;
};

type Check = { nonce: string; roll_number: string; name: string };

type Entry = {
  student_id: string | null;
  name: string;
  roll_number: string | null;
  active_leave?: {status:string; kind:string} | null;
  status: string;
  revision: number;
  reason: string | null;
};

const decisions = ["present", "late", "leave", "absent"];

function Roster({ call, range }: { call: string; range: string }) {
  const { write, admin } = useDesk();
  const [revision, refresh] = useState(0);
  const [query, search] = useState("");
  const [editing, edit] = useState<Entry | null>(null);
  const path = "/attendance/" + call + "/roster";
  const { data, error } = useData<{
    closed: boolean;
    finalized: boolean;
    items: Entry[];
  }>(path + "?refresh=" + revision);
  const reload = () => {
    edit(null);
    refresh((n) => n + 1);
  };
  if (editing)
    return (
      <Modal
        title="Record attendance"
        sub={range}
        action="Save decision"
        submit={async (form) => {
          await post(path + "/" + editing.student_id, {
            status: form.get("status"),
            revision: editing.revision,
            reason: form.get("reason"),
          });
          reload();
        }}
      >
        <strong>
          {editing.name} · {editing.roll_number}
        </strong>
        <p>Current status · {editing.status}</p>
        <label>
          New status
          <select required name="status" defaultValue="">
            <option disabled value="">
              Choose a status
            </option>
            {decisions
              .filter((status) => status !== editing.status)
              .map((status) => (
                <option key={status}>{status}</option>
              ))}
          </select>
        </label>
        <label>
          Reason for the attendance log
          <textarea required maxLength={240} name="reason" />
        </label>
        <button type="button" className="link" onClick={reload}>
          Back to roster
        </button>
      </Modal>
    );
  return (
    <Modal wide title="Attendance roster" sub={range}>
      <button type="button" className="link" onClick={reload}>
        Refresh roster
      </button>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">Loading roster…</p>}
      {data && (
        <>
          <p aria-live="polite">
            {["pending", ...decisions]
              .map(
                (status) =>
                  data.items.filter((item) => item.status === status).length +
                  " " +
                  status,
              )
              .join(" · ")}
          </p>
          <label>
            Find by name, roll number or status
            <input value={query} onChange={(e) => search(e.target.value)} />
          </label>
          {data.items
            .filter((item) =>
              [item.name, item.roll_number, item.status]
                .join(" ")
                .toLowerCase()
                .includes(query.trim().toLowerCase()),
            )
            .map((item, index) => (
              <div key={item.student_id ?? index} className="request">
                <div>
                  <strong>
                    {item.name} {item.roll_number} {item.active_leave && <small>Approved leave · {item.active_leave.status}</small>}
                  </strong>
                  <small>
                    {item.status}
                    {item.reason && " · " + item.reason}
                  </small>
                </div>
                {write &&
                  data.closed &&
                  (!data.finalized || admin) &&
                  item.student_id && (
                    <button type="button" onClick={() => edit(item)}>
                      {item.revision ? "Correct" : "Record"}
                    </button>
                  )}
              </div>
            ))}
        </>
      )}
    </Modal>
  );
}

function IdentityQueue({
  call,
  busy,
  run,
}: {
  call: string;
  busy: boolean;
  run: (path: string, body: unknown, confirmation: string) => void;
}) {
  const { data, error } = useData<Check[]>(`/attendance/${call}/pending`);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Loading ID checks…</p>;
  return (
    <section>
      <h3>In-person ID checks</h3>
      {!data.length && <p>No students waiting for verification.</p>}
      {data.map((item) => (
        <div key={item.nonce} className="request">
          <strong>
            {item.name} · {item.roll_number}
          </strong>
          <button
            disabled={busy}
            onClick={() =>
              run(
                `/attendance/${call}/confirm`,
                { nonce: item.nonce, checked_in_person: true },
                `Have you personally matched ${item.name} (${item.roll_number}) to their student ID for this roll call?`,
              )
            }
          >
            Confirm ID &amp; mark present
          </button>
        </div>
      ))}
    </section>
  );
}

function ScheduleList({
  block,
  run,
  busy,
}: {
  block: string;
  run: (path: string, body: unknown, confirmation: string) => void;
  busy: boolean;
}) {
  const { write, open } = useDesk();
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!document.hidden) setTick((n) => n + 1);
    }, 30000);
    return () => window.clearInterval(timer);
  }, []);
  const { data, error } = useData<Call[]>(
    `/roll-calls?block_id=${block}&refresh=${tick}`,
  );
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Loading roll calls…</p>;
  return (
    <section className="card">
      <div className="sectionTitle">
        <h2>Block schedule</h2>
        <button className="link" onClick={() => setTick((n) => n + 1)}>
          Refresh
        </button>
      </div>
      {!data.length && <Empty text="No roll calls for this block." />}
      {write &&
        data
          .filter((call) => call.status === "open")
          .map((call) => (
            <IdentityQueue key={call.id} call={call.id} busy={busy} run={run} />
          ))}
      {data.map((call) => {
        const range =
          indiaTime(call.starts_at) + " – " + indiaTime(call.ends_at) + " IST";
        const action = (verb: string) => (
          <button
            disabled={busy}
            onClick={() =>
              run(
                "/roll-calls/" + call.id + "/" + verb.toLowerCase(),
                {},
                verb + " this roll call? " + range,
              )
            }
          >
            {verb}
          </button>
        );
        return (
          <div className="request" key={call.id}>
            <div>
              <strong>{range}</strong>
              <small>
                {call.status === "ready" ? "Ready to open" : call.status}
                {call.opened_at &&
                  ` · ${call.residents} residents at opening · ${call.confirmed_beds} confirmed beds`}
              </small>
            </div>
            {call.opened_at && (
              <button
                className="primary"
                onClick={() =>
                  open(<RoomRounds call={call.id} range={range} />)
                }
              >
                Room rounds
              </button>
            )}
            {call.opened_at && (
              <button
                className="link"
                onClick={() => open(<Roster call={call.id} range={range} />)}
              >
                Roster
              </button>
            )}
            {write && (
              <div className="row">
                {call.status === "ready" && action("Open")}
                {call.status === "open" && action("Close")}
                {(call.status === "scheduled" || call.status === "ready") &&
                  action("Cancel")}
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}

type Preview = {
  block: string;
  starts_at: string;
  ends_at: string;
  residents: number;
  confirmed_beds: number;
  awaiting_placement: number;
};

function Result({
  query,
  save,
  busy,
}: {
  query: string;
  save: () => void;
  busy: boolean;
}) {
  const { write } = useDesk();
  const { data, error } = useData<Preview>("/roll-calls/preview?" + query);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Checking the current roster…</p>;
  return (
    <section className="card" aria-live="polite">
      <h2>{data.block}</h2>
      <p>
        {indiaTime(data.starts_at)} – {indiaTime(data.ends_at)} IST
      </p>
      <dl>
        <dt>Current residents</dt>
        <dd>{data.residents}</dd>
        <dt>Confirmed beds</dt>
        <dd>{data.confirmed_beds}</dd>
        <dt>Awaiting confirmed placement</dt>
        <dd>{data.awaiting_placement}</dd>
      </dl>
      {write && (
        <button className="primary" disabled={busy} onClick={save}>
          Save schedule
        </button>
      )}
    </section>
  );
}

function WindowForm({ hostel }: { hostel: string }) {
  const [choice, choose] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [revision, refresh] = useState(0);
  async function run(path: string, body: unknown, confirmation: string) {
    if (busy || !window.confirm(confirmation)) return;
    setBusy(true);
    setNotice("");
    try {
      await post(path, body);
      setNotice(
        path.startsWith("/attendance/")
          ? "Attendance recorded as present."
          : "Schedule updated.",
      );
      setPreview(null);
    } catch (error) {
      setNotice(message(error));
    } finally {
      setBusy(false);
      refresh((n) => n + 1);
    }
  }
  const { data, error } = useData<Block[]>("/hostels/" + hostel + "/blocks");
  const [preview, setPreview] = useState<{
    query: string;
    revision: number;
  } | null>(null);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Loading blocks…</p>;
  const blocks = data.filter((b) => b.active);
  const block = blocks.find((b) => b.id === choice)?.id ?? blocks[0]?.id;
  if (!blocks.length)
    return (
      <Empty text="No active blocks in your assignment for this hostel." />
    );
  return (
    <>
      <form
        className="card"
        onChange={() => setPreview(null)}
        onSubmit={(event) => {
          event.preventDefault();
          const params = new URLSearchParams();
          new FormData(event.currentTarget).forEach((value, key) =>
            params.set(key, String(value)),
          );
          setPreview((previous) => ({
            query: params.toString(),
            revision: (previous?.revision ?? 0) + 1,
          }));
        }}
      >
        <div className="fields">
          <label>
            Block
            <select
              name="block_id"
              required
              value={block}
              onChange={(e) => {
                choose(e.target.value);
                setNotice("");
              }}
            >
              {blocks.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Date in India
            <input type="date" name="day" required />
          </label>
          <label>
            Start time (IST)
            <input type="time" name="start" required />
          </label>
          <label>
            Duration (minutes)
            <input
              type="number"
              name="minutes"
              required
              min={1}
              max={1440}
              defaultValue={30}
            />
          </label>
        </div>
        <button className="primary" type="submit">
          Preview roll call
        </button>
      </form>
      {preview && (
        <Result
          key={preview.revision}
          query={preview.query}
          busy={busy}
          save={() => {
            const fields = new URLSearchParams(preview.query);
            run(
              "/roll-calls",
              {
                block_id: block,
                day: fields.get("day"),
                start: fields.get("start"),
                minutes: Number(fields.get("minutes")),
              },
              "Save this roll call? A warden or super admin must open it during the scheduled window.",
            );
          }}
        />
      )}
      {notice && <p role="status">{notice}</p>}
      <ScheduleList
        key={block + ":" + revision}
        block={block}
        run={run}
        busy={busy}
      />
    </>
  );
}

export function RollCalls() {
  const { hostels } = useDesk();
  const active = hostels.filter((h) => h.active);
  const [choice, setChoice] = useState("");
  const hostel = active.find((h) => h.id === choice)?.id ?? active[0]?.id;
  return (
    <>
      <Title
        title="Roll-call planner"
        sub="Preview current placements. Opening freezes the roster. Each roll call closes at its scheduled end or when staff close it early."
      />
      {hostel ? (
        <>
          <label>
            Hostel
            <select value={hostel} onChange={(e) => setChoice(e.target.value)}>
              {active.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </select>
          </label>
          <WindowForm key={hostel} hostel={hostel} />
        </>
      ) : (
        <Empty text="No active hostels available in your assignment." />
      )}
    </>
  );
}
