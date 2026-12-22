import { GuardianContact } from "./AbsenceMail";
import { RoomFields, Assignment } from "./Rooms";
import { useEffect, useState } from "react";
import {
  Plus,
  Upload,
  Download,
  ChevronRight,
  ArrowLeftRight,
  UserRoundPen,
  Smartphone,
  Mail,
  UserMinus,
} from "lucide-react";
import {
  api,
  post,
  patch,
  download,
  Student,
  StudentHistory,
  StudentEventHistory,
} from "./api";
import {
  Building,
  Empty,
  Field,
  Modal,
  Pager,
  SearchBox,
  Title,
  date,
  nameOf,
  useData,
  useDesk,
  values,
  initials,
  message,
} from "./ui";

function SelectHostel({
  change,
  exclude,
  value,
}: {
  change: (id: string) => void;
  exclude?: string;
  value?: string;
}) {
  const { hostels } = useDesk();
  return (
    <label>
      Hostel
      <select
        onChange={(e) => change(e.target.value)}
        name="hostel_id"
        required
        defaultValue={value ?? ""}
      >
        <option value="" disabled>
          Choose a hostel
        </option>
        {hostels
          .filter((h) => h.active && h.id !== exclude)
          .map((h) => (
            <option key={h.id} value={h.id}>
              {h.name}
            </option>
          ))}
      </select>
    </label>
  );
}
function Destination({ exclude }: { exclude: string }) {
  const [hid, set] = useState("");
  return (
    <>
      <SelectHostel exclude={exclude} change={set} />
      {hid && (
        <div className="fields">
          <RoomFields key={hid} hid={hid} />
        </div>
      )}
    </>
  );
}
export function StudentForm({
  student: s,
  hostel,
}: {
  student?: Student;
  hostel?: string;
}) {
  const { done } = useDesk();
  const [hid, set] = useState(s?.hostel_id ?? hostel ?? "");
  return (
    <Modal
      wide
      title={s ? "Edit student" : "Add student"}
      sub={
        s
          ? s.roll_number + " · " + s.email
          : "A student signs in with their roll number and university email."
      }
      action={s ? "Save changes" : "Add student"}
      submit={async (f) => {
        const data = values(f);
        if (s)
          await patch(
            "/students/" + s.id,
            Object.fromEntries(
              Object.entries(data).filter(
                ([k, v]) => v !== s[k as keyof Student],
              ),
            ),
          );
        else await post("/students", data);
        done(s ? "Student updated." : "Student added.");
      }}
    >
      <div className="fields">
        <Field label="Full name" name="name" required value={s?.name} />
        <Field label="Hostel ID" name="hostel_member_id" value={s?.hostel_member_id} max={30} />
        {!s && (
          <>
            <Field label="Roll number" name="roll_number" required max={30} />
            <Field
              label="University email"
              name="email"
              type="email"
              max={254}
              required
            />
            <SelectHostel value={hostel} change={set} />
          </>
        )}
        <Field
          label="Phone"
          name="phone"
          type="tel"
          value={s?.phone}
          max={20}
        />
        {hid && <RoomFields key={hid} hid={hid} student={s} />}
        <Field
          label="Date of birth"
          type="date"
          name="date_of_birth"
          value={s?.date_of_birth}
        />
        <Field label="Parent name" name="parent_name" value={s?.parent_name} />
        <Field
          label="Parent phone"
          type="tel"
          name="parent_phone"
          value={s?.parent_phone}
          max={20}
        />
      </div>
      {s && (
        <small>
          Use Transfer to change hostels. Email changes require verification.
        </small>
      )}
    </Modal>
  );
}
export function ImportForm() {
  const { open, refresh } = useDesk();
  const [error, set] = useState("");
  return (
    <Modal
      title="Import students"
      sub="Use the Excel template. Upload a single sheet with up to 2,000 students, no formulas and a maximum size of 10 MB. For managed rooms, enter a bed number or leave it blank for the first free bed. Valid rows are saved immediately."
      action="Import students"
      submit={async (f) => {
        const result = await api<{
          created: number;
          errors: { row: number; error: string }[];
        }>("/students/import", { method: "POST", body: f });
        refresh();
        open(
          <Modal
            title="Import results"
            sub={
              result.created + " added · " + result.errors.length + " skipped"
            }
          >
            {result.errors.map((e) => (
              <p key={e.row}>
                Row {e.row} — {e.error}
              </p>
            ))}
          </Modal>,
        );
      }}
    >
      <button
        type="button"
        onClick={() =>
          download("/students/import/template", "students_template.xlsx").catch(
            (e) => set(message(e)),
          )
        }
      >
        <Download />
        Download template
      </button>
      {error && <p className="error">{error}</p>}
      <label>
        Student workbook
        <input type="file" name="file" required accept=".xlsx" />
      </label>
    </Modal>
  );
}
const ACTION_LABELS: Record<string, string> = {
  "student.created": "Student registered",
  "student.updated": "Profile updated",
  "student.transferred": "Transferred hostel",
  "student.exited": "Marked as exited",
  "bed.assigned": "Bed assigned",
  "bed.moved": "Bed moved",
  "bed.released": "Bed released",
  "device.bound": "Phone linked",
  "device.revoked": "Phone unlinked",
  "device.change_requested": "Phone change requested",
  "device.change_approved": "Phone change approved",
  "device.change_rejected": "Phone change rejected",
  "email.requested": "Email change requested",
  "email.changed": "Email address changed",
};

const FIELD_LABELS: Record<string, string> = {
  hostel_id: "Hostel",
  roll_number: "Roll number",
  block: "Block",
  room: "Room",
  bed: "Bed",
  name: "Name",
  phone: "Phone",
  date_of_birth: "Date of birth",
  parent_name: "Parent",
  parent_phone: "Parent phone",
  left_on: "Exited on",
  marking_mode: "Marking mode",
};

function formatChangeValue(key: string, val: unknown, hostels: Building[]) {
  if (val === null || val === undefined || val === "") return "—";
  if (key === "hostel_id") {
    const match = hostels.find((h) => h.id === String(val));
    return match ? match.name : String(val);
  }
  return String(val);
}

function EventChanges({
  event,
  hostels,
}: {
  event: StudentEventHistory;
  hostels: Building[];
}) {
  const before = event.before ?? {};
  const after = event.after ?? {};
  const keys = Array.from(
    new Set([...Object.keys(before), ...Object.keys(after)]),
  ).filter((k) => k !== "assignment_id" && k !== "room_id");
  if (!keys.length) return null;
  return (
    <ul className="timelineChanges">
      {keys.map((k) => {
        const hasBefore = k in before;
        const hasAfter = k in after;
        const label = FIELD_LABELS[k] ?? k.replace(/_/g, " ");
        const prev = formatChangeValue(k, before[k], hostels);
        const next = formatChangeValue(k, after[k], hostels);
        return (
          <li key={k}>
            <span>{label}:</span>{" "}
            {hasBefore && hasAfter && prev !== next ? (
              <>
                {prev} → <strong>{next}</strong>
              </>
            ) : (
              <strong>{hasAfter ? next : prev}</strong>
            )}
          </li>
        );
      })}
    </ul>
  );
}

type Placement = {
  id: number;
  kind: "assigned" | "moved" | "released" | "baseline";
  hostel: string;
  block: string;
  room: string;
  floor: number;
  bed: number;
  at: string;
};
const placementLabels = {
  assigned: "Bed assigned",
  moved: "Moved to bed",
  released: "Bed released",
  baseline: "Existing assignment",
};
function Placements({ path }: { path: string }) {
  const [page, set] = useState(0);
  const { data, error } = useData<{ total: number; items: Placement[] }>(
    path + "/placements?limit=6&offset=" + page * 6,
  );
  if (error) return <p className="error">{error}</p>;
  if (!data) return <Empty text="Loading placements…" />;
  if (!data.total)
    return <Empty text="No confirmed bed assignments recorded." />;
  return (
    <section aria-label="Bed history">
      <p>Newest first · India Standard Time</p>
      {data.items.map((e) => (
        <article key={e.id} className="placementEntry">
          <div>
            <strong>{placementLabels[e.kind]}</strong>
            <small>
              {new Date(e.at).toLocaleString("en-IN", {
                timeZone: "Asia/Kolkata",
                dateStyle: "medium",
                timeStyle: "short",
              })}
            </small>
          </div>
          <div>
            {e.hostel}
            <small>
              Block {e.block} · Floor {e.floor} · Room {e.room} · Bed {e.bed}
            </small>
          </div>
          {e.kind === "baseline" && (
            <small>
              Recorded during migration. Original move-in date unknown.
            </small>
          )}
        </article>
      ))}
      {data.total > 6 && (
        <Pager page={page} size={6} total={data.total} set={set} />
      )}
    </section>
  );
}

import { Consent } from "./Identity";
export function Profile({ id, deviceId }: { id: string; deviceId?: string }) {
  const { admin, write, hostels, open, done } = useDesk();
  const [tab, setTab] = useState<
    "profile" | "devices" | "history" | "placements"
  >(deviceId ? "devices" : "profile");
  const [eventPage, setEventPage] = useState(0);
  const path = "/students/" + id;
  const { data: s, error } = useData<Student>(path);
  const { data: history, error: historyError } = useData<StudentHistory>(
    path + "/history?limit=10&offset=" + eventPage * 10,
  );
  const { data: rooms } =
    useData<{ id: string; rooms: unknown[]; active: boolean }[]>("/rooms");
  if (!s)
    return (
      <Modal title="Student details">
        <p>{error || "Loading…"}</p>
      </Modal>
    );
  const building = hostels.find((h) => h.id === s.hostel_id)?.name;
  const activeDevice = history?.devices.find((d) => d.status === "active");
  const act = (title: string, sub: string, endpoint: string) =>
    open(
      <Modal
        title={title}
        sub={sub}
        action={title}
        danger
        submit={async () => {
          await post(
            path + endpoint,
            endpoint === "/exit"
              ? { expected_assignment: s.assignment_id }
              : {},
          );
          done("Student record updated.");
        }}
      />,
    );
  return (
    <Modal wide title={s.name} sub={s.roll_number + " · " + (building ?? "—")}>
      <div className="profileHead">
        <span className="avatar">{initials(s.name)}</span>
        <div className="profileMeta">
          <div className="row">
            <span className={"tag " + (!s.left_on ? "green" : "")}>
              {s.left_on ? "Exited" : "Active resident"}
            </span>
            <span
              className={"tag " + (!s.left_on && s.device_bound ? "green" : "")}
            >
              {s.device_bound ? "Phone linked" : "No phone linked"}
            </span>
            {history && (
              <span className="tag">
                {history.active_sessions}{" "}
                {history.active_sessions === 1 ? "session" : "sessions"}
              </span>
            )}
          </div>
          {history && (
            <small>
              Registered {date(history.registered_at)} · Account{" "}
              {history.account_status}
            </small>
          )}
        </div>
      </div>

      <div
        className="tabs"
        role="tablist"
        aria-label="Student profile sections"
      >
        {(
          [
            ["profile", "Profile"],
            ["placements", "Placements"],
            [
              "devices",
              history ? `Devices (${history.devices.length})` : "Devices",
            ],
            [
              "history",
              history ? `History (${history.total_events})` : "History",
            ],
          ] as const
        )
          .filter(([key]) => admin || key !== "placements")
          .map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
            >
              {label}
            </button>
          ))}
      </div>

      {admin && tab === "placements" && <Placements path={path} />}
      {tab === "profile" && (
        <>
          <div className="profileSections">
            <section>
              <h3>Housing &amp; enrolment</h3>
              {!s.left_on && <Consent id={id} />}
              <dl>
                {Object.entries({
                  "Roll number": s.roll_number,
                  Hostel: building,
                  Block: s.block,
                  Floor: s.floor,
                  Room: s.room,
                  Bed: s.bed ?? (s.left_on ? "Released" : "Unassigned"),
                  "Marking mode": s.marking_mode,
                  Joined: s.joined_on,
                  Exited: s.left_on,
                }).map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v ?? "—"}</dd>
                  </div>
                ))}
              </dl>
            </section>
            <section>
              <h3>Contact &amp; family</h3>
              {admin && <GuardianContact key={id} id={id} />}
              <dl>
                {Object.entries({
                  Email: s.email,
                  Phone: s.phone,
                  "Date of birth": s.date_of_birth,
                  Parent: s.parent_name,
                  "Parent phone": s.parent_phone,
                  "Active phone": activeDevice
                    ? `${activeDevice.model || "Unknown model"} (${activeDevice.platform === "ios" ? "iOS" : "Android"})`
                    : s.device_bound
                      ? "Linked"
                      : "Unlinked",
                  "Linked on": activeDevice
                    ? date(activeDevice.bound_at)
                    : null,
                }).map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v ?? "—"}</dd>
                  </div>
                ))}
              </dl>
            </section>
          </div>
          {write && !s.left_on && (
            <div className="row">
              <button
                className="primary"
                onClick={() => open(<StudentForm student={s} />)}
                type="button"
              >
                <UserRoundPen />
                Edit student
              </button>
              {rooms?.some(
                (h) => h.id === s.hostel_id && h.active && h.rooms.length > 0,
              ) && (
                <button
                  type="button"
                  onClick={() => open(<Assignment student={s} />)}
                >
                  {s.bed ? "Move bed" : "Assign bed"}
                </button>
              )}
              {admin && (
                <>
                  <button
                    type="button"
                    onClick={() =>
                      open(
                        <Modal
                          title="Transfer student"
                          sub={
                            s.name +
                            " will move from " +
                            building +
                            " and be signed out. Pending phone and email changes will be cancelled."
                          }
                          action="Confirm transfer"
                          submit={async (f) => {
                            await post(path + "/transfer", {
                              ...values(f),
                              expected_assignment: s.assignment_id,
                            });
                            done("Student transferred.");
                          }}
                        >
                          <Destination exclude={s.hostel_id} />
                        </Modal>,
                      )
                    }
                  >
                    <ArrowLeftRight />
                    Transfer
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      open(
                        <Modal
                          title="Change email"
                          sub={
                            "Send codes to " +
                            s.email +
                            " and the new address. " +
                            s.name +
                            " must confirm both in the mobile app. Requires SMTP."
                          }
                          action="Send verification codes"
                          submit={async (f) => {
                            await post(path + "/email-change", values(f));
                            done(
                              "Codes sent. The student must confirm both in the app.",
                            );
                          }}
                        >
                          <Field
                            label="New email"
                            name="email"
                            type="email"
                            required
                            max={254}
                          />
                        </Modal>,
                      )
                    }
                  >
                    <Mail />
                    Change email
                  </button>
                </>
              )}
              {s.device_bound && activeDevice && (
                <button
                  type="button"
                  onClick={() =>
                    act(
                      "Unlink phone",
                      "Sign " +
                        s.name +
                        " out and revoke this phone? Linking another phone will require approval.",
                      "/device/revoke?expected_device_id=" + activeDevice.id,
                    )
                  }
                >
                  <Smartphone />
                  Unlink phone
                </button>
              )}
              <button
                className="red"
                type="button"
                onClick={() =>
                  act(
                    "Mark as exited",
                    "Remove " +
                      s.name +
                      " from the current roster and end their access? This cannot be undone here.",
                    "/exit",
                  )
                }
              >
                <UserMinus />
                Mark as exited
              </button>
            </div>
          )}
        </>
      )}

      {tab === "devices" && (
        <div className="stack">
          {historyError ? (
            <p className="error">{historyError}</p>
          ) : !history ? (
            <Empty text="Loading device history…" />
          ) : (
            <>
              <section>
                <h3>Phone history</h3>
                {history.devices.length ? (
                  <div className="table compactTable">
                    <table>
                      <thead>
                        <tr>
                          <th>Phone</th>
                          <th>Status</th>
                          <th>Linked</th>
                          <th>Revoked</th>
                        </tr>
                      </thead>
                      <tbody>
                        {[...history.devices]
                          .sort(
                            (a, b) =>
                              Number(b.id === deviceId) -
                              Number(a.id === deviceId),
                          )
                          .map((d) => (
                            <tr key={d.id}>
                              <td>
                                <strong>{d.model || "Unknown model"}</strong>
                                {deviceId === d.id && (
                                  <small>Search match</small>
                                )}
                                <small>
                                  {d.platform === "ios" ? "iOS" : "Android"}
                                </small>
                              </td>
                              <td>
                                <span
                                  className={
                                    "tag " +
                                    (d.status === "active" ? "green" : "")
                                  }
                                >
                                  {d.status === "active" ? "Linked" : "Revoked"}
                                </span>
                              </td>
                              <td>{date(d.bound_at)}</td>
                              <td>{d.revoked_at ? date(d.revoked_at) : "—"}</td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <Empty text="No phones linked yet" />
                )}
              </section>
              <section>
                <h3>Phone change requests</h3>
                {history.device_requests.length ? (
                  <div className="table compactTable">
                    <table>
                      <thead>
                        <tr>
                          <th>Requested phone</th>
                          <th>Status</th>
                          <th>Requested</th>
                          <th>Decision</th>
                        </tr>
                      </thead>
                      <tbody>
                        {history.device_requests.map((r) => (
                          <tr key={r.id}>
                            <td>
                              <strong>{r.model || "Unknown model"}</strong>
                              <small>
                                {r.platform === "ios" ? "iOS" : "Android"}
                              </small>
                            </td>
                            <td>
                              <span
                                className={
                                  "tag " +
                                  (r.status === "approved" ? "green" : "")
                                }
                              >
                                {r.status}
                              </span>
                            </td>
                            <td>{date(r.created_at)}</td>
                            <td>
                              {r.decided_at ? (
                                <>
                                  {r.decided_by_name || "Staff"} ·{" "}
                                  {date(r.decided_at)}
                                  {r.decision_note && (
                                    <small>{r.decision_note}</small>
                                  )}
                                </>
                              ) : r.status === "expired" ? (
                                "Expired"
                              ) : (
                                "Pending"
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <Empty text="No phone change requests" />
                )}
              </section>
            </>
          )}
        </div>
      )}

      {tab === "history" && (
        <div className="stack">
          {historyError ? (
            <p className="error">{historyError}</p>
          ) : !history ? (
            <Empty text="Loading registration history…" />
          ) : !history.events.length ? (
            <Empty text="No recorded history" />
          ) : (
            <>
              <ol className="timeline">
                {history.events.map((ev) => (
                  <li key={ev.id}>
                    <div className="timelineHead">
                      <strong>
                        {ACTION_LABELS[ev.action] ??
                          ev.action.replace(/[._]/g, " ")}
                      </strong>
                      <small>{date(ev.at)}</small>
                    </div>
                    <small className="timelineActor">
                      {ev.actor_name
                        ? `${ev.actor_name}${ev.actor_role ? ` (${nameOf(ev.actor_role)})` : ""}`
                        : "System"}
                    </small>
                    <EventChanges event={ev} hostels={hostels} />
                  </li>
                ))}
              </ol>
              {history.total_events > 10 && (
                <Pager
                  page={eventPage}
                  size={10}
                  total={history.total_events}
                  set={setEventPage}
                />
              )}
            </>
          )}
        </div>
      )}
    </Modal>
  );
}

function BlockFilter({
  hostel,
  value,
  onChange,
}: {
  hostel: string;
  value: string;
  onChange: (code: string) => void;
}) {
  const { data, error } = useData<{ id: string; code: string; name: string }[]>(
    "/hostels/" + hostel + "/blocks",
  );
  if (error) return <span className="error">{error}</span>;
  if (!data?.length && !value) return null;
  return (
    <select
      aria-label="Filter by block"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      <option value="">All blocks</option>
      {data?.map((b) => (
        <option key={b.id} value={b.code}>
          {b.name} ({b.code})
        </option>
      ))}
    </select>
  );
}
export default function Students() {
  const { filter, hostels, write, open, navigate } = useDesk();
  const pending = filter.startsWith("unassigned:");
  const room: string[] | null = filter.startsWith("room:")
    ? JSON.parse(filter.slice(5))
    : null;
  const [link, setPhoneFilter] = useState(
    filter === "linked" ? "yes" : filter === "unlinked" ? "no" : "",
  );
  const [hostel, setHostel] = useState(
      link ? "" : pending ? filter.slice(11) : room ? room[0] : filter,
    ),
    [block, setBlock] = useState(""),
    [query, setQuery] = useState(""),
    [q, apply] = useState(""),
    [page, setPage] = useState(0),
    [left, setIncludeExited] = useState(false);
  useEffect(() => {
    const id = setTimeout(() => {
      apply(query);
      setPage(0);
    }, 230);
    return () => clearTimeout(id);
  }, [query]);
  const params = new URLSearchParams({
    limit: "10",
    offset: String(page * 10),
    q,
    include_left: String(left),
  });
  if (hostel && block) params.set("block", block);
  if (pending) params.set("unassigned", "true");
  if (room) params.set("room_id", room[1]);
  if (link) params.set("linked", String(link === "yes"));
  if (hostel) params.set("hostel_id", hostel);
  const { data, error } = useData<{ items: Student[]; total: number }>(
    "/students?" + params,
  );
  useEffect(() => {
    if (data && page && data.items.length === 0) setPage(page - 1);
  }, [data, page]);
  return (
    <>
      <Title
        title="Students"
        sub="Manage student records, room assignments and linked phones."
      >
        {write && (
          <>
            <button onClick={() => open(<ImportForm />)}>
              <Upload />
              Import Excel
            </button>
            <button
              className="primary"
              onClick={() =>
                open(
                  <StudentForm
                    hostel={
                      hostels.find((h) => h.id === hostel && h.active)?.id
                    }
                  />,
                )
              }
            >
              <Plus />
              Add student
            </button>
          </>
        )}
      </Title>
      {(pending || room) && (
        <div className="roomNote row">
          <strong>
            {pending ? "Awaiting bed assignment" : room?.slice(2).join(" / ")}
          </strong>
          <button onClick={() => navigate("Rooms & beds", hostel)}>
            Back to rooms
          </button>
          <button onClick={() => navigate("Students")}>Clear filter</button>
        </div>
      )}
      <section className="card flush">
        <div className="toolbar">
          <SearchBox
            placeholder="Search name, roll number or room"
            value={query}
            set={setQuery}
          />
          <select
            aria-label="Filter by hostel"
            disabled={!!room || pending}
            value={hostel}
            onChange={(e) => {
              setHostel(e.target.value);
              setBlock("");
              setPage(0);
            }}
          >
            <option value="">All hostels</option>
            {hostels.map((h) => (
              <option value={h.id} key={h.id}>
                {h.name}
              </option>
            ))}
          </select>
          {hostel && !room && (
            <BlockFilter
              key={hostel}
              hostel={hostel}
              value={block}
              onChange={(code) => {
                setBlock(code);
                setPage(0);
              }}
            />
          )}
          <select
            aria-label="Filter by phone"
            value={link}
            onChange={(e) => {
              setPhoneFilter(e.target.value);
              setPage(0);
            }}
          >
            <option value="">All phones</option>
            <option value="yes">Linked</option>
            <option value="no">Unlinked</option>
          </select>
          <label className="check">
            <input
              type="checkbox"
              checked={left}
              disabled={!!room || pending}
              onChange={(e) => {
                setIncludeExited(e.target.checked);
                setPage(0);
              }}
            />
            Include exited
          </label>
        </div>
        <div className="table roster">
          <table>
            <thead>
              <tr>
                {[
                  "Student",
                  "Roll number",
                  "Hostel",
                  "Block / Room",
                  "Phone",
                  "",
                ].map((n) => (
                  <th key={n}>{n}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data?.items.map((s) => (
                <tr
                  className="selectable"
                  key={s.id}
                  onClick={() => open(<Profile id={s.id} />)}
                >
                  <td>
                    <button className="person" aria-label={s.name}>
                      <span className="avatar">{initials(s.name)}</span>
                      <span>
                        {s.name}
                        <small className="compact">{s.roll_number}</small>
                      </span>
                    </button>
                  </td>
                  <td>{s.roll_number}</td>
                  <td>{hostels.find((h) => h.id === s.hostel_id)?.name}</td>
                  <td>
                    <span className="compact">Block / Room </span>
                    {s.block || "—"} / {s.room || "—"}
                    {s.bed ? (
                      <small>
                        Floor {s.floor} · Bed {s.bed}
                      </small>
                    ) : (
                      !s.left_on && <small>Unassigned</small>
                    )}
                  </td>
                  <td>
                    <span
                      className={
                        "tag " + (!s.left_on && s.device_bound ? "green" : "")
                      }
                    >
                      {s.left_on
                        ? "Exited"
                        : s.device_bound
                          ? "Linked"
                          : "Unlinked"}
                    </span>
                  </td>
                  <td>
                    <ChevronRight />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!data?.items.length && (
          <Empty
            text={error || (data ? "No students found" : "Loading students…")}
          />
        )}
        {data && <Pager page={page} set={setPage} total={data.total} />}
      </section>
    </>
  );
}
