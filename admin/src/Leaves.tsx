import { useState } from "react";
import { CalendarDays, Lock, Plus, RefreshCw } from "lucide-react";
import { patch, post } from "./api";
import {
  date,
  Empty,
  Field,
  Modal,
  nameOf,
  message,
  Pager,
  SearchBox,
  Title,
  useData,
  useDesk,
} from "./ui";

type OutingStats = {
  total_requests: number;
  pending: number;
  approved: number;
  out: number;
  returned: number;
  late_returns: number;
  overdue: number;
  rejected: number;
  cancelled: number;
};

type OutingWindow = {
  id: string;
  category: "boys" | "girls" | null;
  hostel_id: string | null;
  block: string | null;
  outing_date: string;
  starts_at: string;
  ends_at: string;
  release_at: string;
  released: boolean;
  repeat_weekly: boolean;
  status: "scheduled" | "cancelled";
  created_by_role: string;
  locked_for_warden: boolean;
  note: string | null;
  revision: number;
  stats?: OutingStats;
};

type LeaveRow = {
  id: string;
  pass_code: string;
  student_id: string;
  student_name: string | null;
  hostel_member_id: string | null;
  roll_number: string;
  hostel_id: string;
  block: string | null;
  kind: "home_leave" | "outing";
  outing_window_id: string | null;
  departure_at: string;
  expected_return_at: string;
  destination: string;
  reason: string;
  status: string;
  overdue: boolean;
  parent_verified: boolean | null;
  parent_phone: string | null;
  parent_verified_at: string | null;
  decided_at: string | null;
  decision_note: string | null;
  checked_out_at: string | null;
  checked_in_at: string | null;
  late_return: boolean;
  revision: number;
  created_at: string;
};

type ChangeReq = {
  id: string;
  window_id: string;
  requester_name: string;
  request_type: "edit" | "cancel";
  proposed_changes?: { starts_at?: string; ends_at?: string; release_at?: string };
  reason: string;
  status: "pending" | "approved" | "rejected";
  decision_note: string | null;
  created_at: string;
};

function statusTag(r: LeaveRow) {
  if (r.overdue) return { label: "Overdue", cls: "red" };
  if (r.status === "returned" && r.late_return)
    return { label: "Returned late", cls: "red" };
  if (r.status === "approved" || r.status === "returned")
    return { label: r.status, cls: "green" };
  if (r.status === "rejected") return { label: "Rejected", cls: "red" };
  return { label: r.status, cls: "" };
}

function toIsoLocal(dateStr: string, timeStr: string) {
  return new Date(`${dateStr}T${timeStr}:00+05:30`).toISOString();
}

function CreateOutingModal() {
  const { session, hostels, done } = useDesk();
  const isWarden = session.role === "warden";
  const [scopeKind, setScopeKind] = useState<"category" | "hostel">(
    isWarden ? "hostel" : "category",
  );
  const [repeatWeekly, setRepeatWeekly] = useState(false);

  return (
    <Modal
      wide
      title="Schedule outing window"
      sub="Students only see the outing slip on mobile once the release time is reached."
      action="Schedule outing"
      submit={async (f) => {
        const outingDate = String(f.get("outing_date"));
        const startTime = String(f.get("start_time"));
        const endTime = String(f.get("end_time"));
        const releaseDate = String(f.get("release_date") || outingDate);
        const releaseTime = String(f.get("release_time") || "00:00");
        const body: Record<string, unknown> = {
          outing_date: outingDate,
          starts_at: toIsoLocal(outingDate, startTime),
          ends_at: toIsoLocal(outingDate, endTime),
          release_at: toIsoLocal(releaseDate, releaseTime),
          repeat_weekly: repeatWeekly,
          note: String(f.get("note") || "").trim() || null,
        };
        if (scopeKind === "category") {
          body.category = String(f.get("category"));
        } else {
          body.hostel_id = String(f.get("hostel_id"));
          const blk = String(f.get("block") || "").trim();
          if (blk) body.block = blk;
        }
        await post("/leaves/outings", body);
        done("Outing window scheduled.");
      }}
    >
      <div className="fields">
        {!isWarden && (
          <label>
            Scope type
            <select
              value={scopeKind}
              onChange={(e) =>
                setScopeKind(e.target.value as "category" | "hostel")
              }
            >
              <option value="category">Hostel category (Boys / Girls)</option>
              <option value="hostel">Specific hostel</option>
            </select>
          </label>
        )}
        {scopeKind === "category" ? (
          <label>
            Category
            <select name="category" required defaultValue="boys">
              <option value="boys">Boys hostels</option>
              <option value="girls">Girls hostels</option>
            </select>
          </label>
        ) : (
          <>
            <label>
              Hostel
              <select name="hostel_id" required defaultValue="">
                <option value="" disabled>
                  Select hostel
                </option>
                {hostels
                  .filter((h) => h.active)
                  .map((h) => (
                    <option key={h.id} value={h.id}>
                      {h.name}
                    </option>
                  ))}
              </select>
            </label>
            <Field label="Block code (optional)" name="block" max={20} />
          </>
        )}
        <Field label="Outing date" name="outing_date" type="date" required />
        <Field
          label="Departure opens"
          name="start_time"
          type="time"
          required
          value="09:00"
        />
        <Field
          label="Return curfew"
          name="end_time"
          type="time"
          required
          value="18:00"
        />
        <Field label="Release date (visible on mobile)" name="release_date" type="date" />
        <Field
          label="Release time"
          name="release_time"
          type="time"
          value="06:00"
        />
        <Field label="Note (optional)" name="note" max={240} />
      </div>
      <label className="check">
        <input
          type="checkbox"
          checked={repeatWeekly}
          onChange={(e) => setRepeatWeekly(e.target.checked)}
        />
        Repeat weekly for four dates, including this one. Each date can be cancelled separately. Times are IST.
      </label>
    </Modal>
  );
}

function ReviewLeaveModal({ row: r }: { row: LeaveRow }) {
  const { hostels, done } = useDesk();
  const [note, setNote] = useState("");
  const hostelName = hostels.find((h) => h.id === r.hostel_id)?.name ?? "—";
  const st = statusTag(r);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  async function record(verify: boolean, yes: boolean) {
    const action = verify ? (yes ? "Record guardian consent" : "Record guardian refusal") : (yes ? "Approve leave" : "Reject leave");
    if (busy || !window.confirm(action + " for " + r.student_name + " (" + r.roll_number + ")?")) return;
    setBusy(true);
    setFailure("");
    try {
      await post(`/leaves/requests/${r.id}/${verify ? "parent-verify" : "decision"}`, {
        expected_revision: r.revision, [verify ? "verified" : "approve"]: yes, note: note.trim() || null,
      });
      done(verify ? "Guardian call recorded." : yes ? "Pass approved." : "Request rejected.");
    } catch (e) {
      setFailure(message(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal wide title={`${r.student_name ?? "Student"} · ${r.pass_code}`}>
      <div className="row" style={{ gap: 8 }}>
        <span className={"tag " + st.cls}>{st.label}</span>
        <span className="tag">
          {r.kind === "home_leave" ? "Home Leave" : "Outing"}
        </span>
        <span className={"tag " + (r.parent_verified === true ? "green" : r.parent_verified === false ? "red" : "")}>
          Parent:{" "}
          {r.parent_verified === true
            ? "Verified YES"
            : r.parent_verified === false
              ? "Verified NO"
              : "Pending call"}
        </span>
      </div>
      {r.status==="pending" && <p>Registered guardian phone · {r.parent_phone || "Missing — verify with hostel staff"}</p>}
      <dl>
        <div>
          <dt>Hostel ID</dt>
          <dd>
            <strong>{r.hostel_member_id || "Not assigned"}</strong>
          </dd>
        </div>
        <div>
          <dt>Roll number</dt>
          <dd>{r.roll_number}</dd>
        </div>
        <div>
          <dt>Hostel / Block</dt>
          <dd>
            {hostelName}
            {r.block ? ` / Block ${r.block}` : ""}
          </dd>
        </div>
        <div>
          <dt>Departure</dt>
          <dd>{date(r.departure_at)}</dd>
        </div>
        <div>
          <dt>Expected return</dt>
          <dd>{date(r.expected_return_at)}</dd>
        </div>
        <div>
          <dt>Destination</dt>
          <dd>{r.destination}</dd>
        </div>
        <div>
          <dt>Reason</dt>
          <dd>{r.reason}</dd>
        </div>
        {r.checked_out_at && (
          <div>
            <dt>Gate OUT</dt>
            <dd>{date(r.checked_out_at)}</dd>
          </div>
        )}
        {r.checked_in_at && (
          <div>
            <dt>Gate IN</dt>
            <dd>
              {date(r.checked_in_at)}
              {r.late_return ? " (Late return)" : ""}
            </dd>
          </div>
        )}
      </dl>

      {r.status === "pending" && (
        <>
          <label>
            Call / decision note (optional)
            <input
              type="text"
              maxLength={240}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="e.g. Father confirmed by phone"
            />
          </label>
          {failure && <p role="alert">{failure}</p>}
          <div className="row" style={{ flexWrap: "wrap" }}>
            <button type="button" disabled={busy} onClick={()=>record(true,true)}>Parent said YES</button>
            <button type="button" disabled={busy} className="red" onClick={()=>record(true,false)}>Parent said NO</button>
            <button type="button" className="primary" disabled={busy || r.parent_verified!==true} onClick={()=>record(false,true)}>Approve &amp; issue QR</button>
            <button type="button" disabled={busy} className="red" onClick={()=>record(false,false)}>Reject</button>
          </div>
          {r.parent_verified !== true && (
            <small>
              Parent call verification (YES) is required before approving home
              leave or outings.
            </small>
          )}
        </>
      )}
    </Modal>
  );
}

export default function Leaves() {
  const { session, hostels, open, done, refresh } = useDesk();
  const [tab, setTab] = useState<"requests" | "outings" | "changes">("requests");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [windowFilter, setWindowFilter] = useState("");
  const [page, setPage] = useState(0);

  const params = new URLSearchParams({
    limit: "25",
    offset: String(page * 25),
  });
  if (q.trim()) params.set("q", q.trim());
  if (kind) params.set("kind", kind);
  if (status) params.set("status", status);
  if (windowFilter) params.set("outing_window_id", windowFilter);

  const { data: reqData, error: reqError } = useData<{
    total: number;
    items: LeaveRow[];
  }>("/leaves/requests?" + params);
  const { data: outings, error: outingError } = useData<OutingWindow[]>("/leaves/outings");
  const { data: changes, error: changeError } = useData<ChangeReq[]>(
    "/leaves/outings/change-requests?status=pending",
  );

  async function decideChange(c: ChangeReq, approve: boolean) {
    if (!window.confirm((approve ? "Approve" : "Reject") + " this outing change?")) return;
    try {
      await post(`/leaves/outings/change-requests/${c.id}/decision`, { approve });
      done(approve ? "Change request approved." : "Change request rejected.");
    } catch(e) {
      window.alert(message(e));
    }
  }
  const canDecideChanges =
    session.role === "super_admin" || session.role === "chief_warden";

  return (
    <>
      <Title
        title="Leaves & outings"
        sub="Manage home leave slips, scheduled outings, parent call verification and gate status."
      >
        <button onClick={refresh}>
          <RefreshCw />
          Refresh
        </button>
        <button
          className="primary"
          onClick={() => open(<CreateOutingModal />)}
        >
          <Plus />
          Schedule outing
        </button>
      </Title>

      <div className="tabs" role="tablist" aria-label="Leave sections">
        <button
          role="tab"
          aria-selected={tab === "requests"}
          onClick={() => setTab("requests")}
        >
          Requests {reqData ? `(${reqData.total})` : ""}
        </button>
        <button
          role="tab"
          aria-selected={tab === "outings"}
          onClick={() => setTab("outings")}
        >
          Outing windows ({outings?.length ?? 0})
        </button>
        <button
          role="tab"
          aria-selected={tab === "changes"}
          onClick={() => setTab("changes")}
        >
          Change requests ({changes?.length ?? 0})
        </button>
      </div>

      {tab === "requests" && (
        <section className="card flush">
          <div className="toolbar">
            <SearchBox
              value={q}
              set={(v) => {
                setQ(v);
                setPage(0);
              }}
              placeholder="Search Hostel ID, roll number, pass code or name"
            />
            <select
              aria-label="Filter by type"
              value={kind}
              onChange={(e) => {
                setKind(e.target.value);
                setPage(0);
              }}
            >
              <option value="">All types</option>
              <option value="home_leave">Home leave</option>
              <option value="outing">Outing</option>
            </select>
            <select
              aria-label="Filter by status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(0);
              }}
            >
              <option value="">All statuses</option>
              <option value="pending">Pending</option>
              <option value="approved">Approved</option>
              <option value="out">Out</option>
              <option value="overdue">Overdue</option>
              <option value="returned">Returned</option>
              <option value="rejected">Rejected</option>
              <option value="cancelled">Cancelled</option>
            </select>
            {windowFilter && (
              <button onClick={() => setWindowFilter("")}>Clear outing</button>
            )}
          </div>
          <div className="table directory">
            <table>
              <thead>
                <tr>
                  <th>Hostel ID / Student</th>
                  <th>Type</th>
                  <th>Window</th>
                  <th>Parent</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {reqData?.items.map((r) => {
                  const st = statusTag(r);
                  return (
                    <tr key={r.id}>
                      <td>
                        <strong>{r.hostel_member_id || r.roll_number}</strong>
                        <small>
                          {r.student_name} · {r.roll_number} · {r.pass_code}
                        </small>
                      </td>
                      <td>{r.kind === "home_leave" ? "Home Leave" : "Outing"}</td>
                      <td>
                        <small>
                          {date(r.departure_at)} → {date(r.expected_return_at)}
                        </small>
                      </td>
                      <td>
                        <span
                          className={
                            "tag " +
                            (r.parent_verified === true
                              ? "green"
                              : r.parent_verified === false
                                ? "red"
                                : "")
                          }
                        >
                          {r.parent_verified === true
                            ? "Yes"
                            : r.parent_verified === false
                              ? "No"
                              : "Pending"}
                        </span>
                      </td>
                      <td>
                        <span className={"tag " + st.cls}>{st.label}</span>
                      </td>
                      <td>
                        <button onClick={() => open(<ReviewLeaveModal row={r} />)}>
                          Review
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {!reqData?.items.length && (
            <Empty
              text={reqError || (reqData ? "No matching requests" : "Loading…")}
            />
          )}
          {reqData && (
            <Pager page={page} size={25} total={reqData.total} set={setPage} />
          )}
        </section>
      )}

      {tab === "outings" && (
        <div className="stack">
          {!outings?.length ? (
            <Empty text={outingError || (outings ? "No outing windows scheduled yet." : "Loading…")} />
          ) : (
            outings.map((w) => {
              const scopeLabel = w.hostel_id
                ? (hostels.find((h) => h.id === w.hostel_id)?.name ?? "Hostel") +
                  (w.block ? ` / Block ${w.block}` : "")
                : w.category === "boys"
                  ? "Boys hostels"
                  : "Girls hostels";
              return (
                <section key={w.id} className="card" style={{ display: "grid", gap: 12 }}>
                  <div
                    className="row"
                    style={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap" }}
                  >
                    <div>
                      <strong style={{ fontSize: 16 }}>
                        <CalendarDays style={{ width: 16, height: 16, marginRight: 6 }} />
                        {scopeLabel} — {w.outing_date}
                      </strong>
                      <small style={{ display: "block" }}>
                        {date(w.starts_at)} → {date(w.ends_at)} · Created by{" "}
                        {nameOf(w.created_by_role)}
                      </small>
                    </div>
                    <div className="row" style={{ gap: 8 }}>
                      {w.repeat_weekly && <span className="tag">Weekly</span>}
                      <span className={"tag " + (w.released ? "green" : "")}>
                        {w.released ? "Released" : `Releases ${date(w.release_at)}`}
                      </span>
                      <span className={"tag " + (w.status === "scheduled" ? "green" : "red")}>
                        {w.status}
                      </span>
                      {w.locked_for_warden && (
                        <span className="tag">
                          <Lock style={{ width: 12, height: 12 }} /> Chief locked
                        </span>
                      )}
                    </div>
                  </div>
                  {w.stats && (
                    <div className="row" style={{ gap: 16, flexWrap: "wrap", fontSize: 13 }}>
                      <span>Total: <strong>{w.stats.total_requests}</strong></span>
                      <span>Pending: <strong>{w.stats.pending}</strong></span>
                      <span>Approved: <strong>{w.stats.approved}</strong></span>
                      <span>OUT: <strong>{w.stats.out}</strong></span>
                      <span>Returned: <strong>{w.stats.returned}</strong></span>
                      <span>Late: <strong>{w.stats.late_returns}</strong></span>
                      <span>Overdue: <strong>{w.stats.overdue}</strong></span>
                      <span>Rejected: <strong>{w.stats.rejected}</strong></span>
                    </div>
                  )}
                  <div className="row">
                    <button
                      onClick={() => {
                        setWindowFilter(w.id);
                        setTab("requests");
                      }}
                    >
                      View requests
                    </button>
                    {w.status === "scheduled" && !w.locked_for_warden && (
                      <button
                        className="red"
                        onClick={() =>
                          open(
                            <Modal
                              title="Cancel outing window?"
                              sub={`${scopeLabel} on ${w.outing_date} will be cancelled.`}
                              action="Cancel outing"
                              danger
                              submit={async () => {
                                await patch(`/leaves/outings/${w.id}`, {
                                  expected_revision: w.revision,
                                  status: "cancelled",
                                });
                                done("Outing window cancelled.");
                              }}
                            />,
                          )
                        }
                      >
                        Cancel outing
                      </button>
                    )}
                    {w.status === "scheduled" && w.locked_for_warden && (
                      <button
                        onClick={() =>
                          open(
                            <Modal
                              title="Request outing change"
                              sub="This outing was created by a Chief Warden. Submit a request to change or cancel it."
                              action="Send request"
                              submit={async (f) => {
                                await post(
                                  `/leaves/outings/${w.id}/change-requests`,
                                  {
                                    request_type: String(f.get("request_type")),
                                    reason: String(f.get("reason")),
                                    proposed_changes: f.get("request_type")==="edit" ? {
                                      starts_at:toIsoLocal(w.outing_date,String(f.get("start"))),
                                      ends_at:toIsoLocal(w.outing_date,String(f.get("end"))),
                                      release_at:toIsoLocal(w.outing_date,String(f.get("release"))),
                                    }:null,
                                  },
                                );
                                done("Change request sent to Chief Warden.");
                              }}
                            >
                              <label>
                                Request type
                                <select name="request_type" defaultValue="cancel">
                                  <option value="cancel">Cancel outing</option>
                                  <option value="edit">Edit timing/release</option>
                                </select>
                              </label>
                              <p>For edits only, enter times on {w.outing_date} in IST.</p>
                              <Field label="Release" name="release" type="time" value="06:00" />
                              <Field label="Start" name="start" type="time" value="09:00" />
                              <Field label="Return" name="end" type="time" value="17:00" />
                              <Field label="Reason" name="reason" required max={240} />
                            </Modal>,
                          )
                        }
                      >
                        Request change
                      </button>
                    )}
                  </div>
                </section>
              );
            })
          )}
        </div>
      )}

      {tab === "changes" && (
        <section className="card flush">
          {!changes?.length ? (
            <Empty text={changeError || (changes ? "No pending outing change requests." : "Loading…")} />
          ) : (
            <div className="table directory">
              <table>
                <thead>
                  <tr>
                    <th>Requested by</th>
                    <th>Type</th>
                    <th>Reason</th>
                    <th>When</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {changes.map((c) => (
                    <tr key={c.id}>
                      <td>{c.requester_name}</td>
                      <td>{c.request_type} · {outings?.find(w=>w.id===c.window_id)?.outing_date}
                       {c.proposed_changes?.starts_at && <div>Release {date(c.proposed_changes.release_at!)} · {date(c.proposed_changes.starts_at)} – {date(c.proposed_changes.ends_at!)}</div>}</td>
                      <td>{c.reason}</td>
                      <td>{date(c.created_at)}</td>
                      <td>
                        {canDecideChanges && (
                          <div className="row end">
                            <button onClick={()=>decideChange(c,false)}>Reject</button>
                            <button className="primary" onClick={()=>decideChange(c,true)}>Approve</button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </>
  );
}
