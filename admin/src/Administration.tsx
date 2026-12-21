import { useState } from "react";
import {
  ArrowRight,
  BedDouble,
  CalendarClock,
  ChevronRight,
  LocateFixed,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  Users,
  MapPinned,
} from "lucide-react";
import { post } from "./api";
import {
  date,
  Empty,
  Modal,
  Pager,
  SearchBox,
  Title,
  useData,
  useDesk,
} from "./ui";

type Summary = {
  as_of: string;
  wardens: number;
  unassigned: string[];
  sessions: number;
  samples: number;
  boys_hostels: number;
  girls_hostels: number;
  blocks_active: number;
  floors_active: number;
  rooms_total: number;
  capacity_total: number;
  occupied_beds: number;
  unassigned_students: number;
  active_coverage: number;
  scheduled_coverage: number;
  location_ready_blocks: number;
  location_total_blocks: number;
  activity: { id: number; actor: string | null; action: string; at: string }[];
};

export function Operations() {
  const { hostels, navigate, refresh } = useDesk();
  const { data, error } = useData<Summary>("/administration/overview");
  const unlinked = hostels.reduce((n, h) => n + h.students - h.linked, 0);
  if (error)
    return (
      <div className="error">
        {error} <button onClick={refresh}>Retry</button>
      </div>
    );
  if (!data) return <p role="status">Loading university records…</p>;
  return (
    <div className="overview operations">
      <section className="card flush">
        <div className="sectionTitle">
          <h2>University operations</h2>
          <small>
            As of{" "}
            {new Date(data.as_of).toLocaleTimeString("en-IN", {
              hour: "numeric",
              minute: "2-digit",
            })}
          </small>
        </div>
        <button className="request" onClick={() => navigate("Staff", "warden")}>
          <Users />
          <div>
            Active wardens
            <small>
              {data.unassigned.length
                ? "No active warden · " + data.unassigned.join(", ")
                : hostels.some((h) => h.active)
                  ? "All active hostels covered"
                  : "No active hostels"}
            </small>
          </div>
          <strong>{data.wardens}</strong>
          <ChevronRight />
        </button>
        <button
          className="request"
          onClick={() => navigate("Students", "unlinked")}
        >
          <Smartphone />
          <div>
            Students without a linked phone
            <small>Review unlinked student records</small>
          </div>
          <strong>{unlinked}</strong>
          <ChevronRight />
        </button>
        <button
          className="request"
          onClick={() => navigate("Rooms & beds")}
        >
          <BedDouble />
          <div>
            Blocks, floors &amp; rooms
            <small>
              {data.blocks_active} blocks · {data.floors_active} floors ·{" "}
              {data.rooms_total} rooms
              {data.unassigned_students > 0
                ? ` · ${data.unassigned_students} awaiting beds`
                : ""}
            </small>
          </div>
          <strong>
            {data.occupied_beds}/{data.capacity_total}
          </strong>
          <ChevronRight />
        </button>
        <button
          className="request"
          onClick={() => navigate("Coverage")}
        >
          <CalendarClock />
          <div>
            Temporary coverage
            <small>
              {data.active_coverage} active now · {data.scheduled_coverage}{" "}
              scheduled
            </small>
          </div>
          <strong>{data.active_coverage}</strong>
          <ChevronRight />
        </button>
        <button
          className="request"
          onClick={() => navigate("Location rules")}
        >
          <LocateFixed />
          <div>
            Block location rules
            <small>
              {data.location_total_blocks
                ? `${data.location_ready_blocks} of ${data.location_total_blocks} active blocks enabled`
                : "No active blocks yet"}
            </small>
          </div>
          <strong>
            {data.location_ready_blocks}/{data.location_total_blocks}
          </strong>
          <ChevronRight />
        </button>
        <button className="request" onClick={() => navigate("Pilot survey")}>
          <MapPinned />
          <div>
            Survey samples<small>GPS and Wi-Fi observations</small>
          </div>
          <strong>{data.samples}</strong>
          <ChevronRight />
        </button>
        <div className="request">
          <ShieldCheck />
          <div>
            Valid sessions<small>Unexpired sign-ins across all roles</small>
          </div>
          <strong>{data.sessions}</strong>
        </div>
      </section>
      <section className="card flush">
        <div className="sectionTitle">
          <h2>Recent activity</h2>
          <button className="link" onClick={() => navigate("Audit log")}>
            Audit history <ArrowRight />
          </button>
        </div>
        {data.activity.length === 0 ? (
          <Empty text="No recorded activity" />
        ) : (
          data.activity.map((a) => (
            <button
              key={a.id}
              className="request"
              onClick={() => navigate("Audit log", a.action)}
            >
              <div className="actionName">
                {a.action.replace(/[._]/g, " ")}
                <small>
                  {a.actor ?? "System"} · {date(a.at)}
                </small>
              </div>
              <ChevronRight />
            </button>
          ))
        )}
      </section>
    </div>
  );
}

type DeviceSummary = {
  active_devices: number;
  revoked_devices: number;
  android_active: number;
  ios_active: number;
  unlinked_students: number;
  pending_requests: number;
};

type Phone = {
  id: string;
  student_id: string;
  name: string;
  roll_number: string;
  code: string;
  model: string | null;
  platform: string;
  bound_at: string;
  revoked_at: string | null;
};
export function Devices() {
  const { hostels, open, done, navigate, refresh } = useDesk();
  const [q, search] = useState(""),
    [hostel, choose] = useState(""),
    [platform, choosePlatform] = useState(""),
    [status, filter] = useState("active"),
    [page, setPage] = useState(0);
  const { data: summary } = useData<DeviceSummary>(
    "/administration/devices/summary",
  );
  const params = new URLSearchParams({ q, status, offset: String(page * 10) });
  if (hostel) params.set("hostel_id", hostel);
  if (platform) params.set("platform", platform);
  const { data, error } = useData<{ items: Phone[]; total: number }>(
    "/administration/devices?" + params,
  );
  function revoke(d: Phone) {
    open(
      <Modal
        title="Unlink this phone?"
        sub={d.name + " · " + d.roll_number}
        action="Unlink phone"
        submit={async () => {
          await post(
            "/students/" +
              d.student_id +
              "/device/revoke?expected_device_id=" +
              d.id,
            {},
          );
          setPage(0);
          done("Phone unlinked and student sessions revoked.");
        }}
      >
        <p>
          {d.model || d.platform} was linked on {date(d.bound_at)}. This signs
          the student out and cancels outstanding codes and change requests.
          Linking another phone will require approval.
        </p>
      </Modal>,
    );
  }
  return (
    <>
      <Title
        title="Device directory"
        sub="Review student phones, platform distribution and revoke access for a lost device."
      >
        <button onClick={refresh}>
          <RefreshCw />
          Refresh
        </button>
        <button onClick={() => navigate("Phone changes")}>
          Review phone changes <ArrowRight />
        </button>
      </Title>
      {summary && (
        <section className="card flush roomSummary deviceSummary" aria-label="Device summary">
          <div>
            Linked phones
            <strong>{summary.active_devices.toLocaleString("en-IN")}</strong>
          </div>
          <div>
            Unlinked students
            <strong>
              {summary.unlinked_students.toLocaleString("en-IN")}
            </strong>
          </div>
          <div>
            Android / iOS
            <strong>
              {summary.android_active} / {summary.ios_active}
            </strong>
          </div>
          <div>
            Revoked phones
            <strong>{summary.revoked_devices.toLocaleString("en-IN")}</strong>
          </div>
          <div>
            Pending requests
            <strong>{summary.pending_requests.toLocaleString("en-IN")}</strong>
          </div>
        </section>
      )}
      <section className="card flush">
        <div className="toolbar">
          <SearchBox
            value={q}
            set={(v) => {
              search(v.slice(0, 100));
              setPage(0);
            }}
            placeholder="Name, roll number or model"
          />
          <select
            aria-label="Device hostel"
            value={hostel}
            onChange={(e) => {
              choose(e.target.value);
              setPage(0);
            }}
          >
            <option value="">All hostels</option>
            {hostels.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
          <select
            aria-label="Device platform"
            value={platform}
            onChange={(e) => {
              choosePlatform(e.target.value);
              setPage(0);
            }}
          >
            <option value="">All platforms</option>
            <option value="android">Android</option>
            <option value="ios">iOS</option>
          </select>
          <select
            aria-label="Device status"
            value={status}
            onChange={(e) => {
              filter(e.target.value);
              setPage(0);
            }}
          >
            <option value="active">Linked phones</option>
            <option value="revoked">Revoked phones</option>
          </select>
        </div>
        {error ? (
          <div className="error">
            {error}
            <button onClick={refresh}>Retry</button>
          </div>
        ) : !data ? (
          <Empty text="Loading phones…" />
        ) : (
          <>
            {data.items.length ? (
              <div className="table directory">
                <table>
                  <thead>
                    <tr>
                      {[
                        "Student",
                        "Current hostel",
                        "Phone",
                        "Linked on",
                        status === "active" ? "Action" : "Revoked on",
                      ].map((h) => (
                        <th key={h}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((d) => (
                      <tr key={d.id}>
                        <td>
                          <strong>{d.name}</strong>
                          <small>{d.roll_number}</small>
                        </td>
                        <td data-label="Hostel">{d.code}</td>
                        <td data-label="Phone">
                          {d.model || "Unknown model"}
                          <small>
                            {d.platform === "ios" ? "iOS" : "Android"}
                          </small>
                        </td>
                        <td data-label="Linked">{date(d.bound_at)}</td>
                        <td>
                          {d.revoked_at ? (
                            date(d.revoked_at)
                          ) : (
                            <button onClick={() => revoke(d)}>Unlink</button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Empty text="No matching phones" />
            )}
            <Pager page={page} total={data.total} set={setPage} />
          </>
        )}
      </section>
    </>
  );
}

type SystemHealth = {
  status: string;
  checked_at: string;
  api_version: string;
  db_latency_ms: number;
  schema_revision: string | null;
  rooms_enabled: boolean;
  checks: { name: string; status: "ok" | "warn"; detail: string }[];
  settings: {
    university_name: string;
    environment: string;
    dev_mode: boolean;
    smtp_configured: boolean;
    smtp_from_domain: string;
    cors_origins_count: number;
    access_token_minutes: number;
    refresh_token_days: number;
    otp_ttl_seconds: number;
    otp_max_attempts: number;
    otp_max_requests_per_15min: number;
  };
  counts: {
    hostels_total: number;
    hostels_active: number;
    rooms_total: number;
    students_active: number;
    students_exited: number;
    staff_active: number;
    audit_entries: number;
    survey_samples: number;
  };
};

export function SystemPage() {
  const { refresh } = useDesk();
  const { data, error } = useData<SystemHealth>("/administration/system-health");
  if (error)
    return (
      <div className="error">
        {error} <button onClick={refresh}>Retry</button>
      </div>
    );
  if (!data) return <Empty text="Checking system health…" />;
  return (
    <>
      <Title
        title="Settings & system health"
        sub="Live database status, migration state and university policy configuration."
      >
        <button onClick={refresh}>
          <RefreshCw />
          Refresh
        </button>
      </Title>

      <section className="card flush roomSummary" aria-label="System metrics">
        <div>
          API status
          <strong>{data.status.toUpperCase()}</strong>
        </div>
        <div>
          DB latency
          <strong>{data.db_latency_ms} ms</strong>
        </div>
        <div>
          Schema revision
          <strong>{data.schema_revision ?? "—"}</strong>
        </div>
        <div>
          API version
          <strong>v{data.api_version}</strong>
        </div>
      </section>

      <div className="overview">
        <section className="card flush">
          <div className="sectionTitle">
            <h2>Health checks</h2>
            <small>
              Checked{" "}
              {new Date(data.checked_at).toLocaleTimeString("en-IN", {
                hour: "numeric",
                minute: "2-digit",
              })}
            </small>
          </div>
          {data.checks.map((c) => (
            <div key={c.name} className="request">
              <div>
                <strong>{c.name}</strong>
                <small>{c.detail}</small>
              </div>
              <span className={"tag " + (c.status === "ok" ? "green" : "")}>
                {c.status === "ok" ? "Healthy" : "Attention"}
              </span>
            </div>
          ))}
        </section>

        <section className="card flush">
          <div className="sectionTitle">
            <h2>University &amp; auth policy</h2>
            <small>Read-only</small>
          </div>
          <div className="body">
            <dl>
              {Object.entries({
                Institution: data.settings.university_name,
                Environment: data.settings.environment,
                "DEV_MODE": data.settings.dev_mode ? "Enabled" : "Disabled",
                "SMTP sender": data.settings.smtp_configured
                  ? data.settings.smtp_from_domain || "Configured"
                  : "Not configured",
                "Allowed origins": String(data.settings.cors_origins_count),
                "Access token TTL": `${data.settings.access_token_minutes} min`,
                "Refresh token TTL": `${data.settings.refresh_token_days} days`,
                "OTP expiry": `${data.settings.otp_ttl_seconds} sec`,
                "OTP max attempts": String(data.settings.otp_max_attempts),
                "OTP rate limit": `${data.settings.otp_max_requests_per_15min} / 15 min`,
              }).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
            <small>
              Secrets, database credentials and SMTP passwords are managed via
              server environment variables and are never sent to the browser.
            </small>
          </div>
        </section>
      </div>

      <section className="card flush">
        <div className="sectionTitle">
          <h2>Database record summary</h2>
          <small>Live counts</small>
        </div>
        <div className="roomSummary" style={{ border: 0, borderRadius: 0 }}>
          <div>
            Active hostels
            <strong>
              {data.counts.hostels_active} / {data.counts.hostels_total}
            </strong>
          </div>
          <div>
            Configured rooms
            <strong>{data.counts.rooms_total.toLocaleString("en-IN")}</strong>
          </div>
          <div>
            Students (active / exited)
            <strong>
              {data.counts.students_active} / {data.counts.students_exited}
            </strong>
          </div>
          <div>
            Active staff / Audit logs
            <strong>
              {data.counts.staff_active} /{" "}
              {data.counts.audit_entries.toLocaleString("en-IN")}
            </strong>
          </div>
        </div>
      </section>
    </>
  );
}
