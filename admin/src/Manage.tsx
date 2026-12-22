import { useState, ReactNode } from "react";
import {
  Building2,
  Plus,
  ChevronRight,
  KeyRound,
  UserRoundPen,
  ShieldCheck,
  LogOut,
  Download,
  RefreshCw,
} from "lucide-react";
import {
  post,
  patch,
  download,
  Staff,
  StaffActivity,
  PermissionRow,
  Block,
  AuditEntry,
  SecuritySummary,
  DeviceRequest,
} from "./api";
import {
  Title,
  Field,
  Modal,
  useDesk,
  Password,
  PasswordForm,
  Pager,
  values,
  SearchBox,
  nameOf,
  date,
  initials,
  useData,
  Empty,
  Building,
} from "./ui";

export function HostelForm({ h }: { h?: Building }) {
  const { done } = useDesk();
  return (
    <Modal
      title={h ? "Edit hostel" : "Add hostel"}
      sub={h ? h.code : "Use a unique code for student imports."}
      action={h ? "Save changes" : "Add hostel"}
      submit={async (f) => {
        if (h) await patch("/hostels/" + h.id, values(f));
        else await post("/hostels", values(f));
        done(h ? "Hostel updated." : "Hostel added.");
      }}
    >
      <Field name="name" label="Hostel name" value={h?.name} required />
      {!h && <Field label="Hostel code" name="code" required max={20} />}
      <label>
        Hostel category
        <select name="category" required defaultValue={h?.category ?? ""}>
          <option value="" disabled>
            Select category
          </option>
          <option value="boys">Boys</option>
          <option value="girls">Girls</option>
        </select>
      </label>
      {h?.students && h.category ? (
        <p>Move current residents before changing the category.</p>
      ) : null}
    </Modal>
  );
}

function PermissionsModal() {
  const { data, error } = useData<PermissionRow[]>("/staff/permissions");
  return (
    <Modal
      wide
      title="Role permissions matrix"
      sub="Server-enforced access levels across the hostel administration system."
    >
      {error ? (
        <p className="error">{error}</p>
      ) : !data ? (
        <Empty text="Loading permissions…" />
      ) : (
        <div className="table compactTable">
          <table>
            <thead>
              <tr>
                <th>Area</th>
                <th>Super admin</th>
                <th>Chief warden</th>
                <th>Warden</th>
              </tr>
            </thead>
            <tbody>
              {data.map((row) => (
                <tr key={row.area}>
                  <td>
                    <strong>{row.area}</strong>
                  </td>
                  <td>{row.super_admin}</td>
                  <td>{row.chief_warden}</td>
                  <td>{row.warden}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}

type BlockOption = {
  id: string;
  hostel_id: string;
  name: string;
  code: string;
  active: boolean;
};

function sameIds(a: string[], b: string[]) {
  const ids = new Set(b);
  return a.length === b.length && a.every((id) => ids.has(id));
}

function staffScopeLabel(p: Staff, hostels: Building[]) {
  if (p.role === "super_admin") return "All hostels (full access)";
  if (p.role === "chief_warden") {
    if (!p.categories?.length) return "No categories assigned";
    const labels = p.categories.map((c) => (c === "boys" ? "Boys" : "Girls"));
    return labels.join(" & ") + " hostels · Read only";
  }
  const whole = hostels
    .filter((h) => p.hostel_ids.includes(h.id))
    .map((h) => h.name + " (whole hostel)");
  const blocks = p.block_names ?? [];
  return [...whole, ...blocks].join(", ") || "Unassigned";
}

function StaffForm({
  person: p,
  isSelf = false,
}: {
  person?: Staff;
  isSelf?: boolean;
}) {
  const { hostels, done } = useDesk();
  const { data: blockOptions, error: blockError } = useData<BlockOption[]>(
    "/staff/block-options",
  );
  const [role, setRole] = useState(p?.role ?? "warden");
  const [selectedHostels, setSelectedHostels] = useState<string[]>(
    p?.hostel_ids ?? [],
  );
  const [selectedBlocks, setSelectedBlocks] = useState<string[]>(
    p?.block_ids ?? [],
  );
  const [selectedCategories, setSelectedCategories] = useState<string[]>(
    p?.categories ?? [],
  );

  function toggleHostel(id: string) {
    if (!selectedHostels.includes(id)) {
      const blocksInHostel = new Set(
        (blockOptions ?? []).filter((b) => b.hostel_id === id).map((b) => b.id),
      );
      setSelectedBlocks((cur) => cur.filter((bid) => !blocksInHostel.has(bid)));
    }
    setSelectedHostels((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  }

  function toggleBlock(id: string) {
    setSelectedBlocks((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  }

  function toggleCategory(cat: string) {
    setSelectedCategories((prev) =>
      prev.includes(cat) ? prev.filter((x) => x !== cat) : [...prev, cat],
    );
  }

  return (
    <Modal
      wide
      title={p ? "Edit staff member" : "Add staff member"}
      sub={
        p
          ? p.email + " · " + nameOf(role)
          : "Staff use email, password and a verification code to sign in."
      }
      action={p ? "Save changes" : "Add staff member"}
      submit={async (f) => {
        const data = values(f);
        if (role === "warden" && !blockOptions)
          throw new Error(blockError || "Wait for block assignments to load.");
        if (role === "chief_warden" && selectedCategories.length === 0) {
          throw new Error("Choose Boys, Girls or both for the Chief Warden.");
        }
        const nextHostels = role === "warden" ? selectedHostels : [];
        const nextBlocks = role === "warden" ? selectedBlocks : [];
        const nextCategories =
          role === "chief_warden" ? selectedCategories : [];

        const roleChanged = !!p && role !== p.role;
        const hostelsChanged = !p || !sameIds(p.hostel_ids ?? [], nextHostels);
        const blocksChanged = !p || !sameIds(p.block_ids ?? [], nextBlocks);
        const categoriesChanged =
          !p || !sameIds(p.categories ?? [], nextCategories);
        const scopeChanged =
          roleChanged || hostelsChanged || blocksChanged || categoriesChanged;

        const body = p
          ? {
              ...data,
              ...(roleChanged ? { role } : {}),
              ...(hostelsChanged ? { hostel_ids: nextHostels } : {}),
              ...(blocksChanged ? { block_ids: nextBlocks } : {}),
              ...(categoriesChanged ? { categories: nextCategories } : {}),
              ...(scopeChanged ? { access_revision: p.access_revision } : {}),
            }
          : {
              ...data,
              role,
              password: f.get("password"),
              hostel_ids: nextHostels,
              block_ids: nextBlocks,
              categories: nextCategories,
            };
        if (p) await patch("/staff/" + p.id, body);
        else await post("/staff", body);
        done(p ? "Staff details saved." : "Staff member added.");
      }}
    >
      <Field label="Full name" name="name" required value={p?.name} />
      <Field label="Phone" name="phone" value={p?.phone} type="tel" max={20} />
      {!p && (
        <>
          <Field
            label="University email"
            name="email"
            type="email"
            required
            max={254}
          />
          <Password label="Initial password" />
        </>
      )}
      {!isSelf && (
        <label>
          Role
          <select
            aria-label="Role"
            value={role}
            onChange={(e) => setRole(e.target.value)}
          >
            {["warden", "chief_warden", "super_admin", "gate_security"].map((r) => (
              <option key={r} value={r}>
                {nameOf(r)}
              </option>
            ))}
          </select>
          {p && role !== p.role && (
            <small>
              Changing role clears previous assignments and signs this staff
              member out immediately.
            </small>
          )}
        </label>
      )}
      {role === "chief_warden" && (
        <fieldset>
          <legend>Assigned categories</legend>
          {(
            [
              ["boys", "Boys hostels"],
              ["girls", "Girls hostels"],
            ] as const
          ).map(([val, label]) => (
            <label className="check" key={val}>
              <input
                type="checkbox"
                checked={selectedCategories.includes(val)}
                onChange={() => toggleCategory(val)}
              />
              {label}
            </label>
          ))}
          <small>
            Chief wardens have read-only access to the selected hostel
            categories. Select both for a single Chief Warden. Unclassified
            hostels stay hidden.
          </small>
        </fieldset>
      )}
      {role === "warden" && (
        <fieldset>
          <legend>Assigned hostels (whole hostel)</legend>
          {blockError && <p role="alert">{blockError}</p>}
          <small>
            Whole-hostel access covers current and future blocks, surveys and
            location rules.
          </small>
          {hostels.map((h) => (
            <label className="check" key={h.id}>
              <input
                type="checkbox"
                checked={selectedHostels.includes(h.id)}
                disabled={!blockOptions || (!h.active && !selectedHostels.includes(h.id))}
                onChange={() => toggleHostel(h.id)}
              />
              {h.name}
              {!h.active && " (Inactive)"}
            </label>
          ))}
          {blockOptions && blockOptions.length > 0 && (
            <>
              <h3 style={{ marginTop: 14 }}>Or assign individual blocks</h3>
              {hostels.map((h) => {
                const hBlocks = blockOptions.filter(
                  (b) => b.hostel_id === h.id,
                );
                if (!hBlocks.length) return null;
                const wholeSelected = selectedHostels.includes(h.id);
                return (
                  <div key={h.id} className="staffScope">
                    <small>
                      <strong>{h.name}</strong>
                      {wholeSelected ? " — covered by whole hostel" : ""}
                    </small>
                    {hBlocks.map((b) => (
                      <label className="check" key={b.id}>
                        <input
                          type="checkbox"
                          disabled={wholeSelected || ((!h.active || !b.active) && !selectedBlocks.includes(b.id))}
                          checked={
                            wholeSelected || selectedBlocks.includes(b.id)
                          }
                          onChange={() => toggleBlock(b.id)}
                        />
                        {b.name} ({b.code}){!b.active && " (Inactive)"}
                      </label>
                    ))}
                  </div>
                );
              })}
            </>
          )}
          {!selectedHostels.length && !selectedBlocks.length && (
            <small>Unassigned wardens cannot access residents.</small>
          )}
        </fieldset>
      )}
      {p && !isSelf && (
        <small>Changing assignments signs this staff member out.</small>
      )}
    </Modal>
  );
}

export function StaffResult({ id }: { id: string }) {
  const { session } = useDesk();
  const { data, error } = useData<Staff[]>("/staff");
  const person = data?.find((s) => s.id === id);
  return person ? (
    <StaffProfileModal person={person} mine={session.user_id === id} />
  ) : (
    <Modal title="Staff details">
      {error || (data ? "Staff member unavailable" : "Loading staff…")}
    </Modal>
  );
}

function StaffProfileModal({
  person: p,
  mine,
}: {
  person: Staff;
  mine: boolean;
}) {
  const { hostels, open, done } = useDesk();
  const [tab, setTab] = useState<"overview" | "activity">("overview");
  const [page, setPage] = useState(0);
  const { data: activity, error: activityError } = useData<StaffActivity>(
    `/staff/${p.id}/activity?limit=10&offset=${page * 10}`,
  );
  const active = p.status === "active";
  const action = active ? "Disable" : "Enable";
  const locations = staffScopeLabel(p, hostels);

  return (
    <Modal
      wide
      title={p.name + (mine ? " (you)" : "")}
      sub={p.email + " · " + nameOf(p.role)}
    >
      <div className="profileHead">
        <span className="avatar">{initials(p.name)}</span>
        <div className="profileMeta">
          <div className="row">
            <span className={"tag " + (active ? "green" : "")}>
              {active ? "Active" : "Disabled"}
            </span>
            <span className="tag">{nameOf(p.role)}</span>
            <span className="tag">
              {p.active_sessions ?? 0}{" "}
              {(p.active_sessions ?? 0) === 1 ? "session" : "sessions"}
            </span>
          </div>
          {p.created_at && <small>Added {date(p.created_at)}</small>}
        </div>
      </div>

      <div className="tabs" role="tablist" aria-label="Staff profile sections">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "overview"}
          onClick={() => setTab("overview")}
        >
          Overview
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "activity"}
          onClick={() => setTab("activity")}
        >
          Activity {activity ? `(${activity.total})` : ""}
        </button>
      </div>

      {tab === "overview" && (
        <>
          <dl>
            {Object.entries({
              Email: p.email,
              Phone: p.phone,
              Role: nameOf(p.role),
              Scope: locations,
              Status: active ? "Active" : "Disabled",
              "Active sessions": String(p.active_sessions ?? 0),
              "Last activity": p.last_activity_at
                ? date(p.last_activity_at)
                : null,
            }).map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v || "—"}</dd>
              </div>
            ))}
          </dl>
          <div className="row">
            <button
              type="button"
              className="primary"
              onClick={() => open(<StaffForm person={p} isSelf={mine} />)}
            >
              <UserRoundPen />
              Edit details{p.role === "warden" ? " and hostels" : " and role"}
            </button>
            <button
              type="button"
              onClick={() =>
                open(
                  <PasswordForm id={mine ? undefined : p.id} name={p.name} />,
                )
              }
            >
              <KeyRound />
              {mine ? "Change password" : "Reset password"}
            </button>
            {!mine && (p.active_sessions ?? 0) > 0 && (
              <button
                type="button"
                onClick={() =>
                  open(
                    <Modal
                      title="Sign out all sessions?"
                      sub={`End all active sign-ins for ${p.name} across all devices?`}
                      action="Sign out sessions"
                      submit={async () => {
                        await post("/staff/" + p.id + "/sessions/revoke", {});
                        done("Staff sessions revoked.");
                      }}
                    />,
                  )
                }
              >
                <LogOut />
                Revoke sessions
              </button>
            )}
            {!mine && (
              <button
                type="button"
                className={active ? "red" : ""}
                onClick={() =>
                  open(
                    <Modal
                      title={action + " account?"}
                      sub={
                        p.name +
                        (active
                          ? " will immediately lose access."
                          : " will be able to sign in again.")
                      }
                      action={action}
                      danger={active}
                      submit={async () => {
                        await patch("/staff/" + p.id, {
                          status: active ? "disabled" : "active",
                        });
                        done("Account status updated.");
                      }}
                    />,
                  )
                }
              >
                {action} account
              </button>
            )}
          </div>
        </>
      )}

      {tab === "activity" && (
        <div className="stack">
          {activityError ? (
            <p className="error">{activityError}</p>
          ) : !activity ? (
            <Empty text="Loading activity…" />
          ) : !activity.items.length ? (
            <Empty text="No recorded activity" />
          ) : (
            <>
              <ol className="timeline">
                {activity.items.map((ev) => (
                  <li key={ev.id}>
                    <div className="timelineHead">
                      <strong>{ev.action.replace(/[._]/g, " ")}</strong>
                      <small>{date(ev.at)}</small>
                    </div>
                    <small className="timelineActor">
                      {ev.actor_name ?? "System"} · {ev.entity}
                      {ev.entity_id ? ` (${ev.entity_id.slice(0, 8)}…)` : ""}
                    </small>
                  </li>
                ))}
              </ol>
              {activity.total > 10 && (
                <Pager
                  page={page}
                  size={10}
                  total={activity.total}
                  set={setPage}
                />
              )}
            </>
          )}
        </div>
      )}
    </Modal>
  );
}

function Directory({
  title,
  sub,
  add,
  heads,
  rows,
  placeholder,
  filter,
}: {
  title: string;
  sub: string;
  add?: ReactNode;
  heads: string[];
  rows: { id: string; text: string; content: ReactNode }[];
  placeholder: string;
  filter?: ReactNode;
}) {
  const [q, setQuery] = useState(""),
    [page, setPage] = useState(0);
  const results = rows.filter((r) =>
    r.text.toLowerCase().includes(q.toLowerCase().trim()),
  );
  const current = Math.min(
    page,
    Math.max(0, Math.ceil(results.length / 10) - 1),
  );
  return (
    <>
      <Title title={title} sub={sub}>
        {add}
      </Title>
      <section className="card flush">
        <div className="toolbar">
          <SearchBox
            value={q}
            set={(s) => {
              setQuery(s);
              setPage(0);
            }}
            placeholder={placeholder}
          />
          {filter}
        </div>
        <div className="table directory">
          <table>
            <thead>
              <tr>
                {heads.map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {results.slice(current * 10, current * 10 + 10).map((r) => (
                <tr key={r.id}>{r.content}</tr>
              ))}
            </tbody>
          </table>
        </div>
        {!results.length && (
          <Empty text={"No matching " + title.toLowerCase()} />
        )}
        <Pager total={results.length} page={current} set={setPage} />
      </section>
    </>
  );
}

const categoryName = (h: Building) =>
  h.category === "boys"
    ? "Boys"
    : h.category === "girls"
      ? "Girls"
      : "Unclassified";

export function Hostels() {
  const { hostels, admin, done, open, navigate } = useDesk();
  const [category, setCategory] = useState("");
  return (
    <Directory
      title="Hostels"
      sub="Select a hostel to view its students."
      placeholder="Search name or code"
      add={
        admin && (
          <button className="primary" onClick={() => open(<HostelForm />)}>
            <Plus />
            Add hostel
          </button>
        )
      }
      filter={
        <select
          aria-label="Filter category"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
        >
          <option value="">All categories</option>
          {["Boys", "Girls", "Unclassified"].map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      }
      heads={["Hostel", "Code", "Category", "Students", "Status", ""]}
      rows={hostels
        .filter((h) => !category || categoryName(h) === category)
        .map((h) => {
          const action = h.active ? "Deactivate" : "Activate";
          return {
            id: h.id,
            text: h.name + " " + h.code,
            content: (
              <>
                <td>
                  <button
                    className="person"
                    onClick={() => navigate("Students", h.id)}
                  >
                    <Building2 />
                    {h.name}
                  </button>
                </td>
                <td data-label="Hostel code">{h.code}</td>
                <td data-label="Category">
                  {categoryName(h)}
                  {!h.whole_hostel && " · Assigned blocks only"}
                </td>
                <td data-label="Students">{h.students}</td>
                <td>
                  <span className={"tag " + (h.active ? "green" : "")}>
                    {h.active ? "Active" : "Inactive"}
                  </span>
                </td>
                <td>
                  <div className="row end">
                    <button
                      aria-label={"View blocks for " + h.name}
                      onClick={() => navigate("Blocks", h.id)}
                    >
                      Blocks
                    </button>
                    <button onClick={() => navigate("Rooms & beds", h.id)}>
                      Rooms
                    </button>
                    {admin && (
                      <>
                        <button onClick={() => open(<HostelForm h={h} />)}>
                          Edit
                        </button>
                        <button
                          onClick={() =>
                            open(
                              <Modal
                                title={action + " " + h.name + "?"}
                                action={action}
                                danger={h.active}
                                sub="Existing students and their accounts will remain in place."
                                submit={async () => {
                                  await patch("/hostels/" + h.id, {
                                    active: !h.active,
                                  });
                                  done("Hostel status saved.");
                                }}
                              />,
                            )
                          }
                        >
                          {action}
                        </button>
                      </>
                    )}
                  </div>
                </td>
              </>
            ),
          };
        })}
    />
  );
}

function BlockForm({ h, b }: { h: Building; b?: Block }) {
  const { done } = useDesk();
  const url = "/hostels/" + h.id + "/blocks";
  return (
    <Modal
      title={b ? "Rename block" : "Add block"}
      sub={h.name}
      action={b ? "Save changes" : "Add block"}
      submit={async (f) => {
        if (b)
          await patch(url + "/" + b.id, { ...values(f), revision: b.revision });
        else await post(url, values(f));
        done(b ? "Block renamed." : "Block added.");
      }}
    >
      <Field
        label="Block name"
        name="name"
        value={b?.name}
        max={120}
        required
      />
      {!b && <Field label="Block code" name="code" max={20} required />}
      <p>
        {b
          ? "The block code " +
            b.code +
            " stays the same for existing rooms and imports."
          : "Choose a permanent code for room assignments and Excel imports. For example, use K for Krishna Block."}
      </p>
    </Modal>
  );
}

export function Blocks() {
  const { filter, hostels, navigate } = useDesk();
  const [id, select] = useState(filter);
  const h = hostels.find((x) => x.id === id) ?? hostels[0];
  if (!h)
    return (
      <>
        <Title title="Blocks" sub="Blocks belong to a hostel complex." />
        <button onClick={() => navigate("Hostels")}>View hostels</button>
      </>
    );
  return <BlockDirectory key={h.id} h={h} select={select} />;
}

function BlockDirectory({
  h,
  select,
}: {
  h: Building;
  select: (id: string) => void;
}) {
  const { hostels, admin, open, done, navigate } = useDesk();
  const url = "/hostels/" + h.id + "/blocks";
  const { data, error } = useData<Block[]>(url);
  const edit = admin && h.active;
  return (
    <>
      <Directory
        title="Blocks"
        sub={
          categoryName(h) +
          " · " +
          h.name +
          (h.active ? "" : " · Hostel inactive")
        }
        placeholder="Search block name or code"
        filter={
          <select
            aria-label="Block inventory hostel"
            value={h.id}
            onChange={(e) => select(e.target.value)}
          >
            {hostels.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </select>
        }
        add={
          edit && (
            <button
              className="primary"
              onClick={() => open(<BlockForm h={h} />)}
            >
              <Plus />
              Add block
            </button>
          )
        }
        heads={["Block", "Code", "Rooms", "Status", ""]}
        rows={(data ?? []).map((b) => {
          const action = b.active ? "Deactivate" : "Activate";
          return {
            id: b.id,
            text: b.name + " " + b.code,
            content: (
              <>
                <td>
                  <strong>{b.name}</strong>
                </td>
                <td data-label="Code">{b.code}</td>
                <td data-label="Rooms">{b.rooms}</td>
                <td>
                  <span className={"tag " + (b.active ? "green" : "")}>
                    {b.active ? "Active" : "Inactive"}
                  </span>
                </td>
                <td>
                  <div className="row end">
                    <button onClick={() => navigate("Rooms & beds", h.id)}>
                      Hostel rooms
                    </button>
                    {edit && (
                      <>
                        <button onClick={() => open(<BlockForm h={h} b={b} />)}>
                          Rename
                        </button>
                        <button
                          onClick={() =>
                            open(
                              <Modal
                                title={action + " " + b.name + "?"}
                                action={action}
                                danger={b.active}
                                sub={
                                  b.active
                                    ? "Only blocks without rooms or current residents can be deactivated."
                                    : h.name
                                }
                                submit={async () => {
                                  await patch(url + "/" + b.id, {
                                    active: !b.active,
                                    revision: b.revision,
                                  });
                                  done("Block status saved.");
                                }}
                              />,
                            )
                          }
                        >
                          {action}
                        </button>
                      </>
                    )}
                  </div>
                </td>
              </>
            ),
          };
        })}
      />
      {error && <p role="alert">{error}</p>}
    </>
  );
}

export function StaffPage() {
  const { session, hostels, open } = useDesk();
  const { data, error } = useData<Staff[]>("/staff");
  const { filter } = useDesk();
  const [role, setRole] = useState(filter);
  const [status, setStatus] = useState("");
  if (!data) return <Empty text={error || "Loading staff…"} />;
  return (
    <Directory
      title="Staff"
      sub="Manage wardens, administrators, permissions and hostel access."
      placeholder="Search staff or hostel"
      add={
        <>
          <button onClick={() => open(<PermissionsModal />)}>
            <ShieldCheck />
            Permissions matrix
          </button>
          <button className="primary" onClick={() => open(<StaffForm />)}>
            <Plus />
            Add staff member
          </button>
        </>
      }
      filter={
        <>
          <select
            aria-label="Filter by role"
            value={role}
            onChange={(e) => setRole(e.target.value)}
          >
            <option value="">All roles</option>
            {["super_admin", "chief_warden", "warden", "gate_security"].map((r) => (
              <option key={r} value={r}>
                {nameOf(r)}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="disabled">Disabled</option>
          </select>
        </>
      }
      heads={["Staff member", "Role", "Scope", "Sessions", "Status", ""]}
      rows={data
        .filter(
          (p) => (!role || role === p.role) && (!status || status === p.status),
        )
        .map((p) => {
          const active = p.status === "active",
            mine = p.id === session.user_id;
          const locations = staffScopeLabel(p, hostels);
          return {
            id: p.id,
            text: [p.name, p.email, locations].join(" "),
            content: (
              <>
                <td>
                  <div className="person">
                    <span className="avatar">{initials(p.name)}</span>
                    <div>
                      {p.name}
                      {mine ? " (you)" : ""}
                      <small>{p.email}</small>
                    </div>
                  </div>
                </td>
                <td>{nameOf(p.role)}</td>
                <td className="wrap" data-label="Scope">
                  {locations}
                </td>
                <td data-label="Sessions">{p.active_sessions ?? 0}</td>
                <td>
                  <span className={"tag " + (active ? "green" : "")}>
                    {active ? "Active" : "Disabled"}
                  </span>
                </td>
                <td>
                  <button
                    onClick={() =>
                      open(<StaffProfileModal person={p} mine={mine} />)
                    }
                  >
                    Manage
                    <ChevronRight />
                  </button>
                </td>
              </>
            ),
          };
        })}
    />
  );
}

export function Requests() {
  const { write, open, done } = useDesk();
  const [status, setStatus] = useState("pending");
  const { data, error } = useData<DeviceRequest[]>(
    "/device-change-requests?status=" + status,
  );
  const decide = (r: DeviceRequest, approve: boolean) =>
    open(
      <Modal
        title={(approve ? "Approve" : "Reject") + " phone change?"}
        sub={
          r.student_name +
          " · " +
          r.roll_number +
          " · " +
          (r.model || r.platform)
        }
        danger={!approve}
        action={approve ? "Approve change" : "Reject change"}
        submit={async (f) => {
          await post("/device-change-requests/" + r.id + "/decision", {
            approve,
            note: f.get("note"),
          });
          done(approve ? "Phone approved." : "Request rejected.");
        }}
      >
        <p>
          {approve
            ? "Confirm the student’s identity in person. Approval unlinks their previous phone."
            : "The existing phone will stay linked."}
        </p>
        <Field name="note" label="Decision note" max={300} />
      </Modal>,
    );
  return (
    <Directory
      title="Phone changes"
      sub={
        error ||
        (data
          ? "Requests expire 24 hours after submission."
          : "Loading requests…")
      }
      placeholder="Search student or roll number"
      heads={["Student", "New phone", "Requested", "Status", ""]}
      filter={
        <select
          aria-label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          {["pending", "approved", "rejected", "cancelled"].map((x) => (
            <option key={x} value={x}>
              {x[0].toUpperCase() + x.slice(1)}
            </option>
          ))}
        </select>
      }
      rows={(data || []).map((r) => ({
        id: r.id,
        text: r.student_name + " " + r.roll_number,
        content: (
          <>
            <td>
              <strong>{r.student_name}</strong>
              <small>{r.roll_number}</small>
            </td>
            <td data-label="Phone">{r.model || r.platform}</td>
            <td data-label="Requested">{date(r.created_at)}</td>
            <td>
              <span className="tag">{r.status}</span>
            </td>
            <td>
              {write && r.status === "pending" && (
                <div className="row end">
                  <button onClick={() => decide(r, false)}>Reject</button>
                  <button className="primary" onClick={() => decide(r, true)}>
                    Approve
                  </button>
                </div>
              )}
            </td>
          </>
        ),
      }))}
    />
  );
}
export function Audit() {
  const { filter, open, refresh, navigate } = useDesk();
  const [tab, setTab] = useState<"audit" | "security">("audit");
  const [q, setQuery] = useState(filter);
  const [entity, setEntity] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(0);
  const [exportError, setExportError] = useState("");

  const { data: security, error: securityError } = useData<SecuritySummary>(
    "/audit-log/security",
  );
  const params = new URLSearchParams({
    limit: "10",
    offset: String(page * 10),
  });
  if (q.trim()) params.set("action", q.trim());
  if (entity) params.set("entity", entity);
  if (dateFrom) params.set("date_from", dateFrom);
  if (dateTo) params.set("date_to", dateTo);
  const exportParams = new URLSearchParams(params);
  exportParams.delete("limit");
  exportParams.delete("offset");

  const { data, error } = useData<{ total: number; items: AuditEntry[] }>(
    "/audit-log/search?" + params,
  );
  const hasFilters = !!(q.trim() || entity || dateFrom || dateTo);
  const maxAction = Math.max(
    1,
    ...(security?.top_actions_7d.map((a) => a.count) ?? [1]),
  );

  return (
    <>
      <Title
        title="Security & audit log"
        sub="Monitor active sessions, security signals and immutable university records."
      >
        <button onClick={refresh}>
          <RefreshCw />
          Refresh
        </button>
        <button
          onClick={() => {
            setExportError("");
            download(
              "/audit-log/export?" + exportParams,
              "audit_log.csv",
            ).catch((e) =>
              setExportError(e instanceof Error ? e.message : "Export failed"),
            );
          }}
        >
          <Download />
          Export CSV
        </button>
      </Title>

      {exportError && <div className="error">{exportError}</div>}
      {securityError && <div className="error">{securityError}</div>}

      {security && (
        <section
          className="card flush roomSummary deviceSummary"
          aria-label="Security summary"
        >
          <div>
            Active sessions
            <strong>{security.active_sessions.toLocaleString("en-IN")}</strong>
          </div>
          <div>
            Events (24h)
            <strong>{security.events_24h.toLocaleString("en-IN")}</strong>
          </div>
          <div>
            Revoked phones (7d)
            <strong>
              {security.device_revocations_7d.toLocaleString("en-IN")}
            </strong>
          </div>
          <div>
            Disabled staff
            <strong>{security.disabled_staff.toLocaleString("en-IN")}</strong>
          </div>
          <div>
            Pending checks
            <strong>
              {(
                security.pending_device_requests +
                security.pending_email_changes
              ).toLocaleString("en-IN")}
            </strong>
          </div>
        </section>
      )}

      <div className="tabs" role="tablist" aria-label="Security sections">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "audit"}
          onClick={() => setTab("audit")}
        >
          Audit log {data ? `(${data.total})` : ""}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "security"}
          onClick={() => setTab("security")}
        >
          Security center
        </button>
      </div>

      {tab === "audit" && (
        <section className="card flush">
          <div className="toolbar">
            <SearchBox
              value={q}
              set={(s) => {
                setQuery(s);
                setPage(0);
              }}
              placeholder="Filter by action, e.g. student."
            />
            <select
              aria-label="Filter by record type"
              value={entity}
              onChange={(e) => {
                setEntity(e.target.value);
                setPage(0);
              }}
            >
              <option value="">All records</option>
              <option value="student">Students</option>
              <option value="user">Staff / users</option>
              <option value="hostel">Hostels</option>
              <option value="block">Blocks</option>
              <option value="floor">Floors</option>
              <option value="room">Rooms</option>
              <option value="device_change_request">Phone requests</option>
            </select>
            <input
              type="date"
              aria-label="From date"
              value={dateFrom}
              onChange={(e) => {
                setDateFrom(e.target.value);
                setPage(0);
              }}
            />
            <input
              type="date"
              aria-label="To date"
              value={dateTo}
              onChange={(e) => {
                setDateTo(e.target.value);
                setPage(0);
              }}
            />
            {hasFilters && (
              <button
                onClick={() => {
                  setQuery("");
                  setEntity("");
                  setDateFrom("");
                  setDateTo("");
                  setPage(0);
                }}
              >
                Clear
              </button>
            )}
          </div>
          <div className="table directory">
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Action</th>
                  <th>Actor</th>
                  <th>Record</th>
                  <th>IP address</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data?.items.map((a) => (
                  <tr key={a.id}>
                    <td>{date(a.at)}</td>
                    <td>{a.action}</td>
                    <td data-label="Actor">
                      {a.actor_name || "System"}
                      {a.actor_role && <small>{nameOf(a.actor_role)}</small>}
                    </td>
                    <td data-label="Record">{a.entity}</td>
                    <td data-label="IP">{a.ip || "—"}</td>
                    <td>
                      <button
                        onClick={() =>
                          open(
                            <Modal title={a.action} sub={date(a.at)}>
                              <dl>
                                <div>
                                  <dt>Actor</dt>
                                  <dd>
                                    {a.actor_name
                                      ? `${a.actor_name}${a.actor_role ? ` (${nameOf(a.actor_role)})` : ""}`
                                      : a.actor_id || "System"}
                                  </dd>
                                </div>
                                <div>
                                  <dt>Record</dt>
                                  <dd>
                                    {a.entity}
                                    {a.entity_id ? ` · ${a.entity_id}` : ""}
                                  </dd>
                                </div>
                                <div>
                                  <dt>IP address</dt>
                                  <dd>{a.ip || "—"}</dd>
                                </div>
                              </dl>
                              <pre>
                                {JSON.stringify(
                                  { before: a.before, after: a.after },
                                  null,
                                  2,
                                )}
                              </pre>
                            </Modal>,
                          )
                        }
                      >
                        Details
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!data?.items.length && (
            <Empty
              text={error || (data ? "No matching actions" : "Loading…")}
            />
          )}
          {data && <Pager page={page} total={data.total} set={setPage} />}
        </section>
      )}

      {tab === "security" && security && (
        <div className="overview">
          <section className="card flush">
            <div className="sectionTitle">
              <h2>Top actions (7 days)</h2>
              <small>{security.events_7d} total</small>
            </div>
            {security.top_actions_7d.length ? (
              security.top_actions_7d.map((item) => (
                <button
                  key={item.action}
                  className="distribution"
                  onClick={() => {
                    setQuery(item.action);
                    setTab("audit");
                    setPage(0);
                  }}
                >
                  <div>
                    <strong>{item.action}</strong>
                    <div className="bar">
                      <b
                        style={{
                          width: (item.count / maxAction) * 100 + "%",
                        }}
                      />
                    </div>
                  </div>
                  <strong>{item.count}</strong>
                  <ChevronRight />
                </button>
              ))
            ) : (
              <Empty text="No activity in the last 7 days" />
            )}
          </section>
          <section className="card flush">
            <div className="sectionTitle">
              <h2>Access &amp; controls</h2>
              <small>Live snapshot</small>
            </div>
            <div className="request">
              <div>
                Staff sessions
                <small>Active unexpired staff sign-ins</small>
              </div>
              <strong>{security.staff_sessions}</strong>
            </div>
            <div className="request">
              <div>
                Student sessions
                <small>Active unexpired student sign-ins</small>
              </div>
              <strong>{security.student_sessions}</strong>
            </div>
            <button
              className="request"
              onClick={() => navigate("Phone changes")}
            >
              <div>
                Pending phone changes
                <small>Requests awaiting approval (last 24h)</small>
              </div>
              <strong>{security.pending_device_requests}</strong>
              <ChevronRight />
            </button>
            <div className="request">
              <div>
                Pending email verifications
                <small>Unexpired dual-mailbox verification flows</small>
              </div>
              <strong>{security.pending_email_changes}</strong>
            </div>
            <div className="request">
              <div>
                Active rate-limit buckets
                <small>
                  Authentication counters in the current 15-minute window
                </small>
              </div>
              <strong>{security.active_rate_limits}</strong>
            </div>
          </section>
        </div>
      )}
    </>
  );
}
