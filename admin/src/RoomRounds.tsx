import { useState, useEffect, useRef } from "react";
import { BedDouble, ChevronRight } from "lucide-react";
import { api, post } from "./api";
import { Modal, useDesk, message } from "./ui";
import "./rounds.css";

type Bed = {
  bed: number;
  name: string;
  roll_number: string;
  approved_leave?: boolean;
  hostel_member_id?: string | null;
  student_id: string;
  status: string;
  revision: number;
  nonce: string | null;
  source: string | null;
};
type Room = {
  id: string;
  floor: string;
  number: string;
  capacity: number;
  beds: Bed[];
};
type Data = {
  rooms: Room[];
  block: string;
  totals: Record<string, number>;
  other: number;
  live: boolean;
  finalized: boolean;
};
const outstanding = (r: Room) => r.beds.filter((b) => !b.revision);
const tone = (b: Bed) => (b.nonce ? "identity" : b.status);
export function RoomRounds({ call, range }: { call: string; range: string }) {
  const { write, refresh } = useDesk();
  const base = "/attendance/" + call + "/";
  const [data, set] = useState<Data>(),
    [floor, level] = useState(""),
    [room, select] = useState(""),
    [q, search] = useState(""),
    [pending, filter] = useState(false);
  const [selected, pick] = useState<Bed>(),
    [reason, explain] = useState(""),
    [error, fail] = useState(""),
    [busy, save] = useState(false);
  const seq = useRef(0);
  async function load() {
    const id = ++seq.current;
    try {
      const value = await api<Data>(base + "rooms");
      if (id === seq.current) {
        set(value);
        fail("");
      }
    } catch (e) {
      if (id === seq.current) {
        set(undefined);
        pick(undefined);
        fail(message(e));
      }
    }
  }
  useEffect(() => {
    void load();
    const t = setInterval(() => {
      if (!document.hidden && !busy) void load();
    }, 15000);
    return () => {
      clearInterval(t);
      seq.current++;
    };
  }, [call, busy]);
  const all = data?.rooms ?? [];
  const current = all.find((r) => r.id === room);
  const active = floor || all[0]?.floor;
  const bed = current?.beds.find(
    (b) =>
      b.student_id === selected?.student_id &&
      b.revision === selected.revision &&
      b.nonce === selected.nonce,
  );
  const available = current ? outstanding(current).filter((b) => !b.nonce && !b.approved_leave) : [];
  const choose = (r: Room) => {
    level(r.floor);
    select(r.id);
    pick(undefined);
    explain("");
    search("");
  };
  const index = all.indexOf(current!);
  const next = [
    ...all.slice(index + 1),
    ...all.slice(0, Math.max(0, index)),
  ].find((r) => outstanding(r).length);
  const query = q.trim().toLowerCase();
  const shown = all.filter(
    (r) =>
      (query
        ? [r.number, ...r.beds.flatMap((b) => [b.name, b.roll_number])].some(
            (v) => v.toLowerCase().includes(query),
          )
        : r.floor === active) &&
      (!pending || outstanding(r).length),
  );
  async function send(action: string, body: unknown, question: string) {
    if (busy || !window.confirm(question)) return;
    save(true);
    seq.current++;
    pick(undefined);
    explain("");
    try {
      await post(base + action, body);
      if (action === "finalize") refresh();
    } catch (e) {
      window.alert(message(e) + " Check the refreshed room before retrying.");
    } finally {
      save(false);
    }
  }
  function mark(beds: Bed[], status: string) {
    void send(
      "manual",
      {
        room_id: current!.id,
        checked_in_person: true,
        targets: beds.map(({ student_id, revision }) => ({
          student_id,
          revision,
        })),
        status,
        reason: beds.length === 1 && beds[0].revision ? reason : "",
      },
      "Room " +
        current!.number +
        " · Mark " +
        beds.map((b) => b.name + " (" + b.roll_number + ")").join(", ") +
        " " +
        status +
        " after checking in person?",
    );
  }
  return (
    <Modal
      wide
      title={"Room rounds" + (data ? " · " + data.block : "")}
      sub={range}
    >
      {error && <p role="alert">{error}</p>}
      <div className="row">
        <button type="button" disabled={busy} onClick={load}>
          {busy ? "Saving..." : "Refresh"}
        </button>
        <strong>
          {data?.finalized
            ? "Finalized"
            : data?.live
              ? "Live"
              : data
                ? "Closed"
                : "Loading..."}
        </strong>
      </div>
      {data && (
        <fieldset className="rounds" disabled={busy}>
          <div className="roundTotals">
            {Object.entries(data.totals).map(([k, v]) => (
              <span key={k} className={k}>
                {v} {k}
              </span>
            ))}
          </div>
          {!!data.other && (
            <p>
              {data.other} outside the current bed layout. Review the roster
              after closing.
            </p>
          )}
          <div className="roundSplit">
            <section>
              <input
                aria-label="Find room or resident"
                placeholder="Room, name or roll number"
                value={q}
                onChange={(e) => search(e.target.value)}
              />
              <div className="row">
                {Array.from(new Set(all.map((r) => r.floor))).map((f) => (
                  <button
                    type="button"
                    aria-pressed={active === f && !q}
                    key={f}
                    onClick={() => {
                      level(f);
                      select("");
                      pick(undefined);
                      search("");
                    }}
                  >
                    {f}
                  </button>
                ))}
              </div>
              <button
                type="button"
                aria-pressed={pending}
                onClick={() => filter(!pending)}
              >
                Pending only
              </button>
              <div className="roundRooms">
                {shown.map((r) => (
                  <button
                    type="button"
                    key={r.id}
                    aria-pressed={room === r.id}
                    onClick={() => choose(r)}
                  >
                    <strong>{r.number}</strong>
                    <small>{r.floor}</small>
                    <span>
                      {r.beds.slice(0, 12).map((b) => (
                        <i className={tone(b)} key={b.bed} />
                      ))}
                    </span>
                    <small>{outstanding(r).length} pending</small>
                  </button>
                ))}
              </div>
              {!shown.length && <p>No matching rooms</p>}
            </section>
            <section>
              {current ? (
                <>
                  <h3>
                    {current.floor} · Room {current.number}
                  </h3>
                  <div className="roundBeds">
                    {Array.from({ length: current.capacity }, (_, i) => {
                      const b = current.beds.find((v) => v.bed === i + 1);
                      return (
                        <button
                          type="button"
                          key={i}
                          disabled={!b || !write || !data.live}
                          aria-pressed={!!b && bed === b}
                          className={b ? tone(b) : "empty"}
                          onClick={() => {
                            pick(b);
                            explain("");
                          }}
                        >
                          <BedDouble size={22} /> Bed {i + 1}
                          {b ? (
                            <>
                              <strong>{b.name}</strong>
                              <small>{b.hostel_member_id || b.roll_number}</small>
                              {b.approved_leave && !b.revision && <small>Approved leave</small>}
                              <b>{b.nonce ? "Check ID" : b.status}</b>
                              <small>{b.source}</small>
                            </>
                          ) : (
                            <small>No roster entry</small>
                          )}
                        </button>
                      );
                    })}
                  </div>
                  {write && data.live && bed && (
                    <div className="roundAction">
                      <strong>
                        {bed.name} · Bed {bed.bed}
                      </strong>
                      {bed.nonce ? (
                        <button
                          type="button"
                          className="primary"
                          onClick={() =>
                            send(
                              "confirm",
                              { nonce: bed.nonce, checked_in_person: true },
                              "Have you matched " +
                                bed.name +
                                " to their student ID in person?",
                            )
                          }
                        >
                          Confirm ID
                        </button>
                      ) : (
                        <>
                          {!!bed.revision && (
                            <input
                              placeholder="Required correction reason"
                              aria-label="Correction reason"
                              maxLength={240}
                              value={reason}
                              onChange={(e) => explain(e.target.value)}
                            />
                          )}
                          <div className="row">
                            {(bed.approved_leave ? ["present", "absent", "leave"] : ["present", "absent"])
                              .filter((s) => s !== bed.status)
                              .map((s) => (
                                <button
                                  type="button"
                                  key={s}
                                  disabled={!!bed.revision && !reason.trim()}
                                  className={s}
                                  onClick={() => mark([bed], s)}
                                >
                                  Mark {s}
                                </button>
                              ))}
                          </div>
                        </>
                      )}
                      <button type="button" onClick={() => pick(undefined)}>
                        Check later
                      </button>
                    </div>
                  )}
                  {write && data.live && !!available.length && (
                    <button
                      type="button"
                      onClick={() => mark(available, "present")}
                    >
                      Mark {available.length} pending present
                    </button>
                  )}
                </>
              ) : (
                <p>Choose a room to view its beds.</p>
              )}
              {next && (
                <button
                  type="button"
                  className="primary"
                  onClick={() => choose(next)}
                >
                  Next pending · {next.number}
                  <ChevronRight size={15} />
                </button>
              )}
            </section>
          </div>
          {write && !data.finalized && !data.totals.pending && (
            <button
              type="button"
              className="primary"
              onClick={() =>
                send(
                  "finalize",
                  {},
                  "Finalize " +
                    data.block +
                    "? This ends the call. Only a Super Admin can correct finalized records.",
                )
              }
            >
              Finalize attendance
            </button>
          )}
        </fieldset>
      )}
    </Modal>
  );
}
