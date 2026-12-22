import { Rooms } from "./Rooms";
import { BedDouble } from "lucide-react";
import { Operations, Devices, SystemPage } from "./Administration";
import { ReactNode, useEffect, useRef, useState } from "react";
import {
  LayoutDashboard,
  Users,
  Building2,
  Building as BlockIcon,
  ContactRound,
  Smartphone,
  MapPinned,
  LocateFixed,
  ScrollText,
  Settings2,
  Search,
  LogOut,
  KeyRound,
  Menu,
  X,
  CalendarDays,
  ChartColumn,
  Mail,
  ArrowRight,
  ChevronRight,
  Plus,
  Check,
  Upload,
  SmartphoneNfc,
  RefreshCw,
  CheckCircle2,
} from "lucide-react";
import {
  api,
  DeviceRequest,
  getSession,
  renew,
  Session,
  setSession,
  signOut,
} from "./api";
import {
  Building,
  Workspace,
  useDesk,
  useData,
  Page,
  Title,
  PasswordForm,
  Modal,
  message,
  nameOf,
  initials,
  date,
} from "./ui";
import Students, { StudentForm, ImportForm, Profile } from "./Students";
import { Identity } from "./Identity";
import { RollCalls } from "./RollCalls";
import { AbsenceMail } from "./AbsenceMail";
import { Corrections } from "./Corrections";
import { Reports } from "./Reports";
import { AttendanceOverview } from "./AttendanceOverview";
import { BadgeCheck } from "lucide-react";
import { Coverage, indiaTime } from "./Coverage";
import { CalendarClock } from "lucide-react";
import { StaffResult } from "./Manage";
import {
  Hostels,
  Blocks,
  StaffPage,
  Requests,
  Audit,
  HostelForm,
} from "./Manage";
import Survey from "./Survey";
import Location from "./Location";
import Login from "./Login";
import GateConsole from "./Gate";
import Leaves from "./Leaves";

const icons = {
  Overview: LayoutDashboard,
  Students: Users,
  Hostels: Building2,
  Blocks: BlockIcon,
  Staff: ContactRound,
  Coverage: CalendarClock,
  "Rooms & beds": BedDouble,
  Devices: SmartphoneNfc,
  Identity: BadgeCheck,
  "Roll calls": CalendarDays,
  "Leaves & outings": CalendarClock,
  Reports: ChartColumn,
  Corrections: ScrollText,
  "Absentee emails": Mail,
  "Phone changes": Smartphone,
  "Pilot survey": MapPinned,
  "Location rules": LocateFixed,
  "Audit log": ScrollText,
  System: Settings2,
};

type HostelDashboard = {
  blocks_count: number;
  rooms_count: number;
  capacity_total: number;
  occupied_beds: number;
  unassigned_students: number;
  by_category: Record<
    string,
    { hostels: number; students: number; capacity: number; occupied: number }
  >;
  active_coverage: {
    id: string;
    hostel_name: string;
    block: string | null;
    ends_at: string;
  }[];
};

function ScopedSummary() {
  const { navigate } = useDesk();
  const { data } = useData<HostelDashboard>("/hostels/dashboard");
  if (!data) return null;
  const vacant = Math.max(0, data.capacity_total - data.occupied_beds);
  const pct = data.capacity_total
    ? Math.round((data.occupied_beds / data.capacity_total) * 100)
    : 0;
  const cats = Object.entries(data.by_category);
  return (
    <>
      {data.active_coverage.length > 0 && (
        <section className="roomNote row" aria-label="Temporary coverage">
          <div>
            <strong>Temporary coverage active</strong>
            <p>
              {data.active_coverage
                .map(
                  (c) =>
                    `${c.hostel_name}${c.block ? " / " + c.block : " (whole hostel)"} until ${indiaTime(c.ends_at)}`,
                )
                .join(" · ")}
            </p>
          </div>
        </section>
      )}
      <div className="overview">
        <section className="card flush">
          <div className="sectionTitle">
            <h2>Rooms &amp; bed occupancy</h2>
            <button className="link" onClick={() => navigate("Rooms & beds")}>
              Open rooms
              <ArrowRight />
            </button>
          </div>
          <button
            className="distribution"
            onClick={() => navigate("Rooms & beds")}
          >
            <div>
              <strong>
                {data.occupied_beds.toLocaleString("en-IN")} /{" "}
                {data.capacity_total.toLocaleString("en-IN")} beds occupied (
                {pct}
                %)
              </strong>
              <div className="bar">
                <b style={{ width: pct + "%" }} />
              </div>
              <small>
                {data.blocks_count} blocks · {data.rooms_count} rooms ·{" "}
                {vacant.toLocaleString("en-IN")} vacant beds
                {data.unassigned_students > 0
                  ? ` · ${data.unassigned_students} awaiting beds`
                  : ""}
              </small>
            </div>
            <strong>{pct}%</strong>
            <ChevronRight />
          </button>
        </section>
        {cats.length > 0 && (
          <section className="card flush">
            <div className="sectionTitle">
              <h2>By category</h2>
              <button className="link" onClick={() => navigate("Hostels")}>
                Hostels
                <ArrowRight />
              </button>
            </div>
            {cats.map(([cat, info]) => (
              <div key={cat} className="request">
                <div>
                  <strong>
                    {cat === "boys" ? "Boys hostels" : "Girls hostels"}
                  </strong>
                  <small>
                    {info.hostels} active · {info.occupied}/{info.capacity} beds
                  </small>
                </div>
                <strong>{info.students}</strong>
              </div>
            ))}
          </section>
        )}
      </div>
    </>
  );
}

function Overview() {
  const { session, write, hostels, requests, navigate, open, admin, refresh } =
    useDesk();
  const total = hostels.reduce((n, h) => n + h.students, 0),
    linked = hostels.reduce((n, h) => n + h.linked, 0);
  const stats = [
    { icon: Users, title: "Current students", n: total, page: "Students" },
    {
      icon: Building2,
      title: "Active hostels",
      n: hostels.filter((h) => h.active).length,
      page: "Hostels",
    },
    {
      icon: SmartphoneNfc,
      title: "Linked phones",
      n: linked,
      page: admin ? "Devices" : "Students",
    },
    {
      icon: Smartphone,
      title: "Pending requests",
      n: requests.length,
      page: "Phone changes",
    },
  ] as const;
  return (
    <>
      <Title
        title="Hostel overview"
        sub={"Welcome back, " + session.name.split(" ")[0] + "."}
      >
          <button onClick={refresh}>
            <RefreshCw />
            Refresh
          </button>
        {write && (
          <>
            <button onClick={() => open(<ImportForm />)}>
              <Upload />
              Import Excel
            </button>
            <button className="primary" onClick={() => open(<StudentForm />)}>
              <Plus />
              Add student
            </button>
          </>
        )}
      </Title>
      <AttendanceOverview />
      <div className="stats card flush">
        {stats.map(({ icon: Icon, title, n, page }) => (
          <button
            key={title}
            onClick={() =>
              navigate(page, title === "Linked phones" ? "linked" : "")
            }
          >
            <i>
              <Icon />
            </i>
            <div>
              {title}
              <strong>{n.toLocaleString("en-IN")}</strong>
            </div>
          </button>
        ))}
      </div>
      <div className="overview">
        <section className="card flush">
          <div className="sectionTitle">
            <h2>Students by hostel</h2>
            <button className="link" onClick={() => navigate("Hostels")}>
              All hostels
              <ArrowRight />
            </button>
          </div>
          {!hostels.length ? (
            <div className="empty">
              No hostels to display
              {admin && (
                <button onClick={() => open(<HostelForm />)}>Add hostel</button>
              )}
            </div>
          ) : (
            hostels.map((h) => (
              <button
                key={h.id}
                className="distribution"
                onClick={() => navigate("Students", h.id)}
              >
                <span className="code">{h.code}</span>
                <div>
                  <strong>
                    {h.name}
                    {!h.whole_hostel && " · Assigned blocks"}
                    {!h.active ? " (Inactive)" : ""}
                  </strong>
                  <div className="bar">
                    <b
                      style={{
                        width: (total ? (h.students / total) * 100 : 0) + "%",
                      }}
                    />
                  </div>
                </div>
                <strong>{h.students}</strong>
                <ChevronRight />
              </button>
            ))
          )}
        </section>
        <section className="card flush">
          <div className="sectionTitle">
            <h2>Phone changes</h2>
            <button className="link" onClick={() => navigate("Phone changes")}>
              View all
              <ArrowRight />
            </button>
          </div>
          {requests.length ? (
            requests.slice(0, 5).map((r) => (
              <button
                key={r.id}
                className="request"
                onClick={() => navigate("Phone changes")}
              >
                <span className="avatar">{initials(r.student_name)}</span>
                <div>
                  {r.student_name}
                  <small>
                    {r.roll_number} · {date(r.created_at)}
                  </small>
                </div>
                <ChevronRight />
              </button>
            ))
          ) : (
            <div className="empty">
              <CheckCircle2 />
              No pending phone changes
            </div>
          )}
        </section>
      </div>
      <ScopedSummary />
      {admin && <Operations />}
    </>
  );
}

type SearchResults = {
  students: {
    id: string;
    name: string;
    roll_number: string;
    hostel_code: string;
    left_on: string | null;
  }[];
  hostels: { id: string; name: string; code: string; active: boolean }[];
  staff: {
    id: string;
    name: string;
    email: string | null;
    role: string;
    status: string;
  }[];
  devices: {
    id: string;
    student_id: string;
    student_name: string;
    roll_number: string;
    model: string | null;
    platform: string;
    status: string;
  }[];
};

function GlobalSearch({ pages }: { pages: Page[] }) {
  const { admin, hostels, navigate, close, open } = useDesk();
  const [failure, setFailure] = useState("");
  const [q, setQ] = useState("");
  const [results, setResults] = useState<SearchResults | null>(null);
  const [busy, setBusy] = useState(false);

  const term = q.trim().toLowerCase();
  const matchedPages = pages.filter(
    (p) =>
      (admin ||
        ![
          "Staff",
          "Coverage",
          "Devices",
          "Audit log",
          "System",
          "Absentee emails",
          "Corrections",
        ].includes(p)) &&
      (!term || p.toLowerCase().includes(term)),
  );
  const matchedHostels = term
    ? hostels
        .filter(
          (h) =>
            h.name.toLowerCase().includes(term) ||
            h.code.toLowerCase().includes(term),
        )
        .slice(0, 5)
    : [];

  useEffect(() => {
    setFailure("");
    setResults(null);
    if (!admin || term.length < 2) {
      setResults(null);
      setBusy(false);
      return;
    }
    let active = true;
    setBusy(true);
    const id = setTimeout(() => {
      api<SearchResults>("/administration/search?q=" + encodeURIComponent(term))
        .then((r) => {
          if (active) setResults(r);
        })
        .catch((e) => {
          if (active) setFailure(message(e));
        })
        .finally(() => {
          if (active) setBusy(false);
        });
    }, 200);
    return () => {
      active = false;
      clearTimeout(id);
    };
  }, [admin, term]);

  return (
    <Modal
      wide
      title="Quick search"
      sub="Jump to pages, hostels, students, staff or devices."
    >
      <div className="search">
        <Search />
        <input
          type="search"
          autoFocus
          aria-label="Global search"
          maxLength={100}
          placeholder="Search pages, roll numbers, names, hostels or models…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      <div className="globalResults">
        {matchedPages.length > 0 && (
          <section>
            <h3>Pages</h3>
            {matchedPages.map((p) => {
              const Icon = icons[p];
              return (
                <button
                  key={p}
                  type="button"
                  className="globalItem"
                  onClick={() => navigate(p)}
                >
                  <Icon />
                  <span>{p}</span>
                  <ChevronRight />
                </button>
              );
            })}
          </section>
        )}
        {matchedHostels.length > 0 && (
          <section>
            <h3>Hostels</h3>
            {matchedHostels.map((h) => (
              <button
                key={h.id}
                type="button"
                className="globalItem"
                onClick={() => navigate("Students", h.id)}
              >
                <Building2 />
                <span>
                  {h.name} <small>{h.code}</small>
                </span>
                <ChevronRight />
              </button>
            ))}
          </section>
        )}
        {busy && <small>Searching records…</small>}
        {failure && <p className="error">{failure}</p>}
        {results && results.students.length > 0 && (
          <section>
            <h3>Students</h3>
            {results.students.map((s) => (
              <button
                key={s.id}
                type="button"
                className="globalItem"
                onClick={() => open(<Profile id={s.id} />)}
              >
                <Users />
                <span>
                  {s.name}{" "}
                  <small>
                    {s.roll_number} · {s.hostel_code}
                    {s.left_on ? " · Exited" : ""}
                  </small>
                </span>
                <ChevronRight />
              </button>
            ))}
          </section>
        )}
        {results && results.staff.length > 0 && (
          <section>
            <h3>Staff</h3>
            {results.staff.map((st) => (
              <button
                key={st.id}
                type="button"
                className="globalItem"
                onClick={() => open(<StaffResult id={st.id} />)}
              >
                <ContactRound />
                <span>
                  {st.name}{" "}
                  <small>
                    {nameOf(st.role)} · {st.email}
                  </small>
                </span>
                <ChevronRight />
              </button>
            ))}
          </section>
        )}
        {results && results.devices.length > 0 && (
          <section>
            <h3>Devices</h3>
            {results.devices.map((d) => (
              <button
                key={d.id}
                type="button"
                className="globalItem"
                onClick={() =>
                  open(<Profile id={d.student_id} deviceId={d.id} />)
                }
              >
                <SmartphoneNfc />
                <span>
                  {d.model || d.platform}{" "}
                  <small>
                    {d.student_name} · {d.roll_number} · {d.status}
                  </small>
                </span>
                <ChevronRight />
              </button>
            ))}
          </section>
        )}
        {term &&
          !failure &&
          !busy &&
          matchedPages.length === 0 &&
          matchedHostels.length === 0 &&
          (!results ||
            (!results.students.length &&
              !results.staff.length &&
              !results.devices.length)) && (
            <small>No matching results for “{q}”.</small>
          )}
        <div className="row end">
          <button type="button" onClick={close}>
            Close
          </button>
        </div>
      </div>
    </Modal>
  );
}

function Dashboard({
  session,
  logout,
}: {
  session: Session;
  logout: (changed: boolean) => void;
}) {
  const admin = session.role === "super_admin",
    write = admin || session.role === "warden";
  const [page, setPage] = useState<Page>("Overview"),
    [filter, setFilter] = useState(""),
    [revision, setRevision] = useState(0);
  const [modal, setModal] = useState<ReactNode>(),
    [menu, setMenu] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [records, setRecords] = useState<{
    hostels: Building[];
    requests: DeviceRequest[];
  }>();
  const refresh = () => setRevision((n) => n + 1);
  const close = () => setModal(null);
  const open = (node: ReactNode) => {
    setMenu(false);
    setModal(node);
  };
  const done = (text: string) => {
    close();
    setNotice(text);
    refresh();
  };
  const navigate = (p: Page, id = "") => {
    setPage(p);
    setNotice("");
    setFilter(id);
    setMenu(false);
    close();
    window.scrollTo(0, 0);
  };
  useEffect(() => {
    if (notice) {
      const id = setTimeout(() => setNotice(""), 3800);
      return () => clearTimeout(id);
    }
  }, [notice]);
  useEffect(() => {
    let current = true;
    Promise.all([
      api<Building[]>("/hostels"),
      api<DeviceRequest[]>("/device-change-requests?status=pending"),
    ])
      .then(([hostels, requests]) => {
        if (current) {
          setRecords({ hostels, requests });
          setError("");
        }
      })
      .catch((e) => {
        if (current) setError(message(e));
      });
    return () => {
      current = false;
    };
  }, [revision, page]);
  type Active = {
    id: string;
    hostel_id: string;
    block: string | null;
    ends_at: string;
  };
  const [temporary, setTemporary] = useState<Active[]>([]);
  useEffect(() => {
    if (session.role !== "warden") return;
    let current = true,
      timer: number;
    let seen: string | undefined;
    async function check() {
      const start = performance.now();
      let delay = 30000;
      try {
        const result = await api<{
          temporary_coverage: Active[];
          server_time: string;
        }>("/auth/me");
        if (!current) return;
        const list = result.temporary_coverage;
        const ids = list
          .map((c) => c.id)
          .sort()
          .join(",");
        if (
          (seen !== undefined && ids !== seen) ||
          (seen === undefined && ids)
        ) {
          setRecords(undefined);
          close();
          refresh();
        }
        seen = ids;
        setTemporary(list);
        for (const c of list)
          delay = Math.min(
            delay,
            Math.max(
              250,
              Date.parse(c.ends_at) -
                Date.parse(result.server_time) -
                (performance.now() - start),
            ),
          );
      } catch {
        if (current && seen) {
          setTemporary([]);
          setRecords(undefined);
          close();
          refresh();
          seen = undefined;
        }
      }
      if (current) timer = window.setTimeout(check, delay);
    }
    check();
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [session.user_id, session.role]);
  const pages = Object.keys(icons) as Page[];
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (document.querySelector("dialog[open]")) return;
        open(<GlobalSearch pages={pages} />);
      }
      if (e.key === "Escape") setMenu(false);
    };
    document.addEventListener("keydown", shortcut);
    return () => document.removeEventListener("keydown", shortcut);
  }, [admin]);
  useEffect(() => {
    if (page !== "Overview") return;
    const timer = window.setInterval(() => {
      if (!document.hidden) setRevision((n) => n + 1);
    }, 60000);
    return () => window.clearInterval(timer);
  }, [page, admin]);
  const contents = {
    Overview: <Overview />,
    Students: <Students key={filter} />,
    Devices: admin && <Devices />,
    Coverage: admin && <Coverage />,
    Staff: admin && <StaffPage key={filter} />,
    Hostels: <Hostels />,
    Blocks: <Blocks key={filter} />,
    "Rooms & beds": <Rooms key={filter} />,
    Identity: <Identity />,
    "Roll calls": <RollCalls key={revision} />,
    "Leaves & outings": <Leaves key={revision} />,
    Reports: <Reports key={filter} />,
    Corrections: admin && <Corrections />,
    "Absentee emails": admin && <AbsenceMail />,
    "Phone changes": <Requests />,
    "Audit log": admin && <Audit key={filter} />,
    "Pilot survey": <Survey key={revision} />,
    "Location rules": <Location />,
    System: admin && <SystemPage />,
  };
  return (
    <Workspace.Provider
      value={{
        session,
        admin,
        write,
        hostels: records?.hostels ?? [],
        requests: records?.requests ?? [],
        revision,
        refresh,
        open,
        close,
        done,
        navigate,
        filter,
        reset: () => logout(true),
      }}
    >
      <div className="shell">
        {menu && (
          <button
            className="overlay"
            aria-label="Close menu"
            onClick={() => setMenu(false)}
          />
        )}
        <aside className={menu ? "expanded" : ""}>
          <button className="brand" onClick={() => navigate("Overview")}>
            <img
              className="logo"
              src="/ggu.png"
              alt="Godavari Global University"
            />
          </button>
          <nav>
            {["Management", "Operations"].map((label, i) => (
              <div key={label}>
                <small>{label}</small>
                {pages
                  .slice(i ? 7 : 0, i ? pages.length : 7)
                  .filter(
                    (p) =>
                      admin ||
                      ![
                        "Staff",
                        "Coverage",
                        "Devices",
                        "Audit log",
                        "System",
                        "Absentee emails",
                        "Corrections",
                      ].includes(p),
                  )
                  .map((p) => {
                    const Icon = icons[p];
                    return (
                      <button
                        key={p}
                        aria-current={page === p ? "page" : undefined}
                        onClick={() => navigate(p)}
                      >
                        <Icon />
                        {p}
                        {p === "Phone changes" &&
                          !!records?.requests.length && (
                            <b>{records.requests.length}</b>
                          )}
                      </button>
                    );
                  })}
              </div>
            ))}
          </nav>
          <div className="account">
            <button onClick={() => open(<PasswordForm />)}>
              <KeyRound />
              Change password
            </button>
            <button
              onClick={() =>
                open(
                  <Modal
                    title="Sign out?"
                    sub={"End your session as " + session.name + "?"}
                    action="Sign out"
                    submit={async () => {
                      await signOut();
                      logout(false);
                    }}
                  />,
                )
              }
            >
              <LogOut />
              Sign out
            </button>
          </div>
        </aside>
        <div className="workspace">
          <div className="top">
            <button
              className="icon menu"
              aria-label="Open navigation"
              onClick={() => setMenu(true)}
            >
              <Menu />
            </button>
            <strong className="crumb">
              <span className="crumbRoot">Hostel Administration</span>
              <ChevronRight />
              <span>{page}</span>
            </strong>
            <button
              type="button"
              className="globalTrigger"
              aria-label="Global search"
              onClick={() => open(<GlobalSearch pages={pages} />)}
            >
              <Search />
              <span>Search…</span>
              <kbd>Ctrl K</kbd>
            </button>
            <span className="calendar">
              <CalendarDays />
              {new Date().toLocaleDateString("en-IN", {
                weekday: "short",
                day: "numeric",
                month: "short",
                year: "numeric",
              })}
            </span>
            <div className="person">
              <span className="avatar">{initials(session.name)}</span>
              <div>
                {session.name}
                <small>{nameOf(session.role)}</small>
              </div>
            </div>
          </div>
          <main>
            {temporary.map((c) => (
              <div className="coverNotice" key={c.id}>
                Temporary access ·{" "}
                {records?.hostels.find((h) => h.id === c.hostel_id)?.name} /{" "}
                {c.block ? "Block " + c.block : "Entire hostel"} · Until{" "}
                {indiaTime(c.ends_at)} IST
              </div>
            ))}
            {error && (
              <div className="error">
                {error}{" "}
                <button onClick={refresh}>
                  <RefreshCw />
                  Retry
                </button>
              </div>
            )}
            {records ? contents[page] : !error && "Loading records…"}
          </main>
        </div>
      </div>
      {notice && (
        <div className="toast" role="status">
          <Check />
          {notice}
          <button
            className="icon"
            aria-label="Dismiss"
            onClick={() => setNotice("")}
          >
            <X />
          </button>
        </div>
      )}
      {modal}
    </Workspace.Provider>
  );
}
export default function App() {
  const sessionChannel = useRef<BroadcastChannel | null>(null);
  const [session, set] = useState<Session | null>(),
    [changed, setChanged] = useState(false);
  useEffect(() => {
    // A shared refresh cookie can change in another tab. Never send credentials over this channel.
    const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("ggu-session");
    sessionChannel.current = channel;
    const clear = () => {
      setSession(null);
      setChanged(false);
      set(null);
    };
    const restored = (event: PageTransitionEvent) => {
      if (event.persisted) clear();
    };
    if (channel) channel.onmessage = clear;
    window.addEventListener("ggu-session-ended", clear);
    window.addEventListener("pageshow", restored);
    renew()
      .catch(() => false)
      .finally(() => set(getSession()));
    return () => {
      channel?.close();
      sessionChannel.current = null;
      window.removeEventListener("ggu-session-ended", clear);
      window.removeEventListener("pageshow", restored);
    };
  }, []);
  function notifyTabs() {
    sessionChannel.current?.postMessage("changed");
  }
  if (session === undefined)
    return <div className="empty">Checking session…</div>;
  if (!session)
    return (
      <Login
        changed={changed}
        login={(s) => {
          setSession(s);
          set(s);
          notifyTabs();
        }}
      />
    );
  if (session.role === "gate_security")
    return (
      <GateConsole
        session={session}
        logout={() => {
          setSession(null);
          set(null);
          setChanged(false);
          notifyTabs();
        }}
      />
    );
  return (
    <Dashboard
      session={session}
      logout={(changed) => {
        setSession(null);
        set(null);
        setChanged(changed);
        notifyTabs();
      }}
    />
  );
}
