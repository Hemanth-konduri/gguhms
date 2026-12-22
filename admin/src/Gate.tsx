import { useEffect, useState } from "react";
import { LogOut, RefreshCw, Search, ShieldCheck } from "lucide-react";
import { api, post, Session, signOut } from "./api";
import { date, message } from "./ui";

export type GatePass = {
  id: string;
  pass_code: string;
  kind: "home_leave" | "outing";
  student_name: string;
  hostel_member_id: string | null;
  roll_number: string;
  hostel_name: string;
  block: string | null;
  departure_at: string;
  expected_return_at: string;
  status: "approved" | "out" | "returned";
  overdue: boolean;
  checked_out_at: string | null;
  checked_in_at: string | null;
  late_return: boolean;
  revision: number;
};

type ActiveState = {
  as_of: string;
  currently_out: GatePass[];
  ready_to_depart: GatePass[];
};

function badge(p: GatePass) {
  if (p.overdue) return { label: "OVERDUE", cls: "red" };
  if (p.status === "out") return { label: "OUT", cls: "" };
  if (p.status === "approved") return { label: "APPROVED", cls: "green" };
  if (p.late_return) return { label: "RETURNED LATE", cls: "red" };
  return { label: "RETURNED", cls: "green" };
}

export default function GateConsole({
  session,
  logout,
}: {
  session: Session;
  logout: () => void;
}) {
  const [tab, setTab] = useState<"scan" | "out" | "ready">("scan");
  const [q, setQ] = useState("");
  const [signed, setSigned] = useState("");
  const [matches, setMatches] = useState<GatePass[]>([]);
  const [active, setActive] = useState<ActiveState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function loadActive() {
    try {
      setActive(await api<ActiveState>("/gate/active"));
    } catch (e) {
      setError(message(e));
    }
  }

  useEffect(() => {
    loadActive();
  }, []);

  async function lookup(e?: React.FormEvent) {
    e?.preventDefault();
    const term = q.trim();
    if (!term) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setMatches([]);
      setSigned("");
      const rows = await post<GatePass[]>("/gate/lookup", { q: term });
      setQ("");
      setSigned(rows.length && term.startsWith(rows[0].pass_code+".") ? term : "");
      setMatches(rows);
      if (!rows.length) setError("No matching pass found.");
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function scan(pass: GatePass, action: "checkout" | "checkin") {
    const token = tab==="scan" && signed.startsWith(pass.pass_code + ".") ? signed : null;
    if (!window.confirm((token ? "Verify the signed pass" : "Confirm you checked the physical university ID") +
      " for " + pass.student_name + " (" + pass.roll_number + ") and check " + (action === "checkout" ? "OUT?" : "IN?"))) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const body: Record<string, unknown> = {
        expected_revision: pass.revision,
      };
      if (token) body.qr_token = token;
      else body.checked_id = true;
      const updated = await post<GatePass>(
        `/gate/passes/${pass.id}/${action}`,
        body,
      );
      setMatches([]);
      setSigned("");
      setQ("");
      setNotice(
        action === "checkout"
          ? `${updated.student_name} checked OUT.`
          : updated.late_return
            ? `${updated.student_name} checked IN (LATE RETURN).`
            : `${updated.student_name} checked IN.`,
      );
      await loadActive();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  function renderCard(p: GatePass) {
    const b = badge(p);
    return (
      <div
        key={p.id}
        className="card"
        style={{ display: "grid", gap: 10, padding: 18 }}
      >
        <div
          className="row"
          style={{ justifyContent: "space-between", alignItems: "center" }}
        >
          <div>
            <strong style={{ fontSize: 17 }}>{p.student_name}</strong>
            <small style={{ display: "block" }}>
              Hostel ID: <strong>{p.hostel_member_id || "—"}</strong> · Roll:{" "}
              {p.roll_number}
            </small>
          </div>
          <span className={"tag " + b.cls}>{b.label}</span>
        </div>
        <div className="row" style={{ gap: 18, fontSize: 13 }}>
          <span>
            {p.hostel_name}
            {p.block ? ` / Block ${p.block}` : ""}
          </span>
          <span>{p.kind === "home_leave" ? "Home Leave" : "Outing"}</span>
          <span>Pass: {p.pass_code}</span>
        </div>
        <small>
          Window: {date(p.departure_at)} → {date(p.expected_return_at)}
        </small>
        {p.checked_out_at && <small>OUT: {date(p.checked_out_at)}</small>}
        {p.checked_in_at && <small>IN: {date(p.checked_in_at)}</small>}
        <div className="row">
          {p.status === "approved" && (
            <button
              className="primary"
              disabled={busy}
              onClick={() => scan(p, "checkout")}
            >
              Mark OUT
            </button>
          )}
          {p.status === "out" && (
            <button
              className="primary"
              disabled={busy}
              onClick={() => scan(p, "checkin")}
            >
              Mark IN
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div style={{ minHeight: "100dvh", background: "var(--paper)" }}>
      <header
        className="top"
        style={{
          background: "#fff",
          borderBottom: "1px solid var(--line)",
          padding: "0 24px",
        }}
      >
        <ShieldCheck />
        <strong>GGU Gate Security</strong>
        <span style={{ marginLeft: "auto", fontSize: 13 }}>{session.name}</span>
        <button
          onClick={() => signOut().then(logout).catch((e) => setError(message(e)))}
        >
          <LogOut />
          Sign out
        </button>
      </header>
      <main style={{ maxWidth: 820, margin: "0 auto", padding: 20, display: "grid", gap: 16 }}>
        <div className="tabs" role="tablist" aria-label="Gate sections">
          <button
            role="tab"
            aria-selected={tab === "scan"}
            onClick={() => setTab("scan")}
          >
            Scan / Lookup
          </button>
          <button
            role="tab"
            aria-selected={tab === "out"}
            onClick={() => setTab("out")}
          >
            Currently OUT ({active?.currently_out.length ?? 0})
          </button>
          <button
            role="tab"
            aria-selected={tab === "ready"}
            onClick={() => setTab("ready")}
          >
            Ready to Depart ({active?.ready_to_depart.length ?? 0})
          </button>
          <button
            type="button"
            style={{ marginLeft: "auto" }}
            onClick={loadActive}
          >
            <RefreshCw />
            Refresh
          </button>
        </div>

        {error && (
          <div role="alert" className="error">
            {error}
          </div>
        )}
        {notice && (
          <div role="status" className="roomNote">
            <strong>{notice}</strong>
          </div>
        )}

        {tab === "scan" && (
          <>
            <form onSubmit={lookup} className="row">
              <div className="search" style={{ flex: 1 }}>
                <Search />
                <input
                  type="search"
                  autoFocus
                  aria-label="Scan QR token or enter Hostel ID"
                  placeholder="Scan QR pass or enter Hostel ID, Pass Code or Roll Number"
                  value={q}
                  autoComplete="off" spellCheck={false} disabled={busy}
                  onChange={(e) => { setSigned("");setMatches([]); setQ(e.target.value); }}
                />
              </div>
              <button className="primary" type="submit" disabled={busy}>
                {busy ? "Checking…" : "Verify"}
              </button>
            </form>
            {matches.map(renderCard)}
          </>
        )}

        {tab === "out" && (
          <>
            {active?.currently_out.length ? (
              active.currently_out.map(renderCard)
            ) : (
              <div className="empty">No students currently checked OUT.</div>
            )}
          </>
        )}

        {tab === "ready" && (
          <>
            {active?.ready_to_depart.length ? (
              active.ready_to_depart.map(renderCard)
            ) : (
              <div className="empty">No approved passes waiting to depart.</div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
