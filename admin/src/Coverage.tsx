import { useEffect, useState } from "react";
import { CalendarPlus, RefreshCw } from "lucide-react";
import { Block, Staff, post } from "./api";
import {
  Empty,
  Field,
  Modal,
  Pager,
  Title,
  useData,
  useDesk,
  values,
} from "./ui";

type Entry = {
  coverage_id: string;
  warden_id: string;
  regular_id: string | null;
  hostel_id: string;
  hostel: string;
  block: string | null;
  status: string;
  starts_at: string;
  ends_at: string;
  created_at: string;
  created_by: string;
  reason: string;
  cancelled_at: string | null;
  cancelled_by: string | null;
  cancel_reason: string | null;
};
type Area = Omit<Block, "revision" | "rooms">;
const format = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  dateStyle: "medium",
  timeStyle: "short",
});
export const indiaTime = (s: string) => format.format(new Date(s));
const local = (s: string | null) => (s ? s + ":00+05:30" : null);

function Schedule({ wardens, blocks }: { wardens: Staff[]; blocks: Area[] }) {
  const { hostels, done } = useDesk();
  const [hid, hostel] = useState(""),
    [area, choose] = useState(""),
    [uid, warden] = useState("");
  const assigned = (w: Staff) =>
    w.hostel_ids.includes(hid) || w.block_ids.includes(area);
  const active = wardens.filter((w) => w.status === "active");
  const options = (list: Staff[]) =>
    list.map((w) => (
      <option value={w.id} key={w.id}>
        {w.name} · {w.email}
      </option>
    ));
  return (
    <Modal
      title="Schedule coverage"
      sub="All times are in India Standard Time. Both wardens keep their permanent assignments."
      action="Schedule coverage"
      submit={async (form) => {
        const v = values(form);
        await post("/coverage", {
          ...v,
          block_id: area === "whole" ? null : area,
          starts_at: local(v.starts_at),
          ends_at: local(v.ends_at),
        });
        done("Coverage scheduled");
      }}
    >
      <label>
        Hostel
        <select
          required
          name="hostel_id"
          value={hid}
          onChange={(e) => {
            hostel(e.target.value);
            choose("");
            warden("");
          }}
        >
          <option value="">Select hostel</option>
          {hostels
            .filter((h) => h.active)
            .map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
        </select>
      </label>
      <label>
        Area
        <select
          required
          disabled={!hid}
          value={area}
          onChange={(e) => {
            choose(e.target.value);
            warden("");
          }}
        >
          <option value="">Select block or entire hostel</option>
          {blocks
            .filter((b) => b.active && b.hostel_id === hid)
            .map((b) => (
              <option key={b.id} value={b.id}>
                {b.name} ({b.code})
              </option>
            ))}
          <option value="whole">Entire hostel</option>
        </select>
      </label>
      {area === "whole" && (
        <small>
          Includes all blocks, residents without a block and hostel-wide survey
          access.
        </small>
      )}
      <label>
        Covering Warden
        <select
          required
          disabled={!area}
          name="warden_id"
          value={uid}
          onChange={(e) => warden(e.target.value)}
        >
          <option value="">Select Warden</option>
          {options(active.filter((w) => !assigned(w)))}
        </select>
      </label>
      <label>
        Regular Warden (optional)
        <select key={hid + area + uid} name="regular_id" disabled={!area}>
          <option value="">Additional cover</option>
          {options(active.filter((w) => assigned(w) && w.id !== uid))}
        </select>
      </label>
      <Field
        label="Start (leave blank for now)"
        type="datetime-local"
        name="starts_at"
      />
      <Field label="End (IST)" type="datetime-local" name="ends_at" required />
      <Field label="Reason" name="reason" required max={240} />
      <small>Use a short operational reason. Omit private leave details.</small>
    </Modal>
  );
}

export function Coverage() {
  const { open, done, refresh } = useDesk();
  const [status, filter] = useState("all"),
    [warden, select] = useState(""),
    [page, set] = useState(0);
  const people = useData<Staff[]>("/staff"),
    areas = useData<Area[]>("/staff/block-options");
  const { data, error } = useData<{
    items: Entry[];
    total: number;
    as_of: string;
  }>(
    "/coverage?limit=10&offset=" +
      page * 10 +
      "&status=" +
      status +
      (warden ? "&warden_id=" + warden : ""),
  );
  useEffect(() => {
    if (data && page && page * 10 >= data.total) set(0);
  }, [data, page]);
  const wardens = people.data?.filter((w) => w.role === "warden") ?? [];
  const name = (id: string | null) =>
    people.data?.find((p) => p.id === id)?.name ?? id;
  const problem = error || people.error || areas.error;
  return (
    <>
      <Title
        title="Temporary coverage"
        sub="Assign a Warden to a block or hostel for a fixed period. Times shown in IST."
      >
        <button
          className="primary"
          disabled={!people.data || !areas.data}
          onClick={() =>
            open(<Schedule wardens={wardens} blocks={areas.data!} />)
          }
        >
          <CalendarPlus />
          Schedule coverage
        </button>
      </Title>
      <section className="card flush">
        <div className="coverTools">
          <select
            aria-label="Coverage status"
            value={status}
            onChange={(e) => {
              filter(e.target.value);
              set(0);
            }}
          >
            <option value="all">All statuses</option>
            {["Scheduled", "Active", "Expired", "Cancelled"].map((s) => (
              <option key={s} value={s.toLowerCase()}>
                {s}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by Warden"
            value={warden}
            onChange={(e) => {
              select(e.target.value);
              set(0);
            }}
          >
            <option value="">All covering Wardens</option>
            {wardens.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name} · {w.email}
              </option>
            ))}
          </select>
          <button onClick={refresh}>
            <RefreshCw />
            Refresh
          </button>
        </div>
        {problem ? (
          <div className="error">{problem}</div>
        ) : !data ? (
          <Empty text="Loading coverage…" />
        ) : (
          <>
            {!data.total && <Empty text="No matching coverage assignments." />}
            {data.items.map((c) => {
              const block = areas.data?.find(
                (b) => b.hostel_id === c.hostel_id && b.code === c.block,
              );
              const target =
                c.hostel +
                " / " +
                (c.block ? (block?.name ?? c.block) : "Entire hostel");
              return (
                <article className="coverRow" key={c.coverage_id}>
                  <div>
                    <strong>{name(c.warden_id)}</strong>
                    <p>{target}</p>
                    {c.regular_id && (
                      <small>Covering for {name(c.regular_id)}</small>
                    )}
                  </div>
                  <div>
                    <strong>{indiaTime(c.starts_at)}</strong>
                    <p>Until {indiaTime(c.ends_at)}</p>
                  </div>
                  <div>
                    <span className={"coverState " + c.status}>{c.status}</span>
                    {["active", "scheduled"].includes(c.status) && (
                      <button
                        onClick={() =>
                          open(
                            <Modal
                              danger
                              title="Cancel coverage"
                              sub={name(c.warden_id) + " · " + target}
                              action="Confirm cancellation"
                              submit={async (f) => {
                                await post(
                                  "/coverage/" + c.coverage_id + "/cancel",
                                  values(f),
                                );
                                done("Coverage cancelled");
                              }}
                            >
                              <Field
                                name="reason"
                                label="Cancellation reason"
                                required
                                max={240}
                              />
                            </Modal>,
                          )
                        }
                      >
                        Cancel coverage
                      </button>
                    )}
                  </div>
                  <div className="coverDetail">
                    {c.reason}
                    <small>
                      Created by {name(c.created_by)} ·{" "}
                      {indiaTime(c.created_at)}
                    </small>
                    {c.cancelled_at && (
                      <p>
                        Cancelled by {name(c.cancelled_by)} ·{" "}
                        {indiaTime(c.cancelled_at)} — {c.cancel_reason}
                      </p>
                    )}
                  </div>
                </article>
              );
            })}
            <Pager total={data.total} page={page} set={set} />
            <small className="coverStamp">
              Status as of {indiaTime(data.as_of)} IST
            </small>
          </>
        )}
      </section>
    </>
  );
}
