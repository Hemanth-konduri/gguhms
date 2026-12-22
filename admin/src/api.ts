// Small API client: attaches the access token and renews it once when it expires.
export const BASE = import.meta.env.VITE_API_URL ?? (import.meta.env.PROD ? "/api/v1" : "http://localhost:8000/api/v1");

export type Session = { access_token: string; user_id: string; role: string; name: string };
export type Hostel = { id: string; code: string; name: string; active: boolean; category: "boys" | "girls" | null; whole_hostel:boolean };
export type Block = { id: string; hostel_id: string; code: string; name: string; active: boolean; revision: number; rooms: number };
export type Staff = {
  id: string; name: string; email: string | null; phone: string | null;
  role: string; status: string; hostel_ids: string[];
  block_ids:string[]; block_names:string[]; categories:string[]; access_revision:number;
  created_at?: string | null; active_sessions?: number; last_activity_at?: string | null;
};
export type StaffActivity = {
  total: number;
  items: { id: number; action: string; entity: string; entity_id: string | null; actor_name: string | null; at: string }[];
};
export type PermissionRow = {
  area: string; super_admin: string; chief_warden: string; warden: string;
};
export type Student = {
  floor:number|null; bed:number|null; assignment_id:string|null;
  id: string; name: string; roll_number: string; email: string | null; phone: string | null;
  hostel_id: string; block: string | null; room: string | null; date_of_birth: string | null;
  hostel_member_id: string | null; parent_name: string | null; parent_phone: string | null; marking_mode: string;
  joined_on: string; left_on: string | null; device_bound: boolean;
};
export type StudentDeviceHistory = {
  id: string; platform: string; model: string | null; status: string;
  bound_at: string; revoked_at: string | null;
};
export type StudentDeviceRequestHistory = {
  id: string; platform: string; model: string | null; status: string;
  created_at: string; decided_at: string | null; decided_by_name: string | null;
  decision_note: string | null;
};
export type StudentEventHistory = {
  id: number; action: string; actor_name: string | null; actor_role: string | null;
  before: Record<string, unknown> | null; after: Record<string, unknown> | null; at: string;
};
export type StudentHistory = {
  student_id: string; account_status: string; registered_at: string; active_sessions: number;
  devices: StudentDeviceHistory[]; device_requests: StudentDeviceRequestHistory[];
  total_events: number; events: StudentEventHistory[];
};
export type DeviceRequest = {
  id: string; student_name: string; roll_number: string; platform: string;
  model: string | null; status: string; created_at: string;
};
export type AuditEntry = {
  id: number; actor_id: string | null; actor_name?: string | null; actor_role?: string | null;
  action: string; entity: string; entity_id: string | null;
  before: unknown; after: unknown; ip: string | null; at: string;
};
export type SecuritySummary = {
  as_of: string; active_sessions: number; staff_sessions: number; student_sessions: number;
  events_24h: number; events_7d: number; device_revocations_7d: number;
  disabled_staff: number; pending_device_requests: number; pending_email_changes: number;
  active_rate_limits: number; top_actions_7d: { action: string; count: number }[];
};

if (import.meta.env.PROD) {
  const url = new URL(BASE, location.href);
  const local = ["localhost","127.0.0.1"].includes(url.hostname) && url.hostname === location.hostname;
  if ((url.protocol !== "https:" && !(local && url.protocol === "http:")) ||
      url.username || url.password || url.search || url.hash) throw new Error("Configure an HTTPS API");
}
let session: Session | null = null;
try { sessionStorage.removeItem("hostel-admin-session"); } catch { /* storage disabled */ }
export const getSession = () => session;
let generation = 0;
export function setSession(value: Session | null) {
  generation++;
  session = value;
}

function checkSession(expected: number) {
  if (generation !== expected)
    throw new ApiError(401, "SESSION_CHANGED", "The signed-in account changed. Please retry.");
}

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("X-Hostel-Client", "admin");
  if (session) headers.set("Authorization", "Bearer " + session.access_token);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  return fetch(BASE + path, { ...init, headers, credentials: "include", redirect: "error",
    cache: "no-store", referrerPolicy: "no-referrer" });
}

let renewing: Promise<boolean> | null = null;
export function renew(): Promise<boolean> {
  if (!renewing) {
    const prior = session;
    const expected = generation;
    renewing = raw("/auth/refresh", { method: "POST", body: "{}" }).then(async r => {
      if (!r.ok) return false;
      const next = await r.json();
      if (generation !== expected || session !== prior ||
          (prior && (prior.user_id !== next.user_id || prior.role !== next.role))) return false;
      session = next;
      return true;
    }).finally(() => { renewing = null; });
  }
  return renewing;
}

export async function signOut() {
  const expected = generation;
  if (renewing) await renewing.catch(() => false);
  checkSession(expected);
  const r = await raw("/auth/logout", {method: "POST", body: "{}"});
  checkSession(expected);
  if (!r.ok) throw new Error("Sign out failed");
  setSession(null);
}

async function authorized(path: string, init?: RequestInit) {
  const expected = generation;
  const prior = session;
  let r = await raw(path, init);
  checkSession(expected);
  if (r.status === 401 && prior && session && !path.startsWith("/auth/otp")) {
    const refreshed = session !== prior || await renew();
    checkSession(expected);
    if (refreshed) r = await raw(path, init);
    checkSession(expected);
    if (r.status === 401) {
      setSession(null);
      window.dispatchEvent(new Event("ggu-session-ended"));
    }
  }
  return r;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const expected = generation;
  const r = await authorized(path, init);
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    const d = body.detail;
    if (d && typeof d === "object" && !Array.isArray(d)) throw new ApiError(r.status, d.code, d.message);
    if (Array.isArray(d) && d[0]) throw new ApiError(r.status, "VALIDATION", `${d[0].loc?.slice(-1)[0]}: ${d[0].msg}`);
    throw new ApiError(r.status, "ERROR", "Request failed (" + r.status + ")");
  }
  const value = await r.json();
  checkSession(expected);
  return value;
}

export const post = <T,>(path: string, body: unknown) => api<T>(path, { method: "POST", body: JSON.stringify(body) });
export const patch = <T,>(path: string, body: unknown) => api<T>(path, { method: "PATCH", body: JSON.stringify(body) });

export async function download(path: string, filename: string) {
  const expected = generation;
  const r = await authorized(path);
  if (!r.ok) {
    const body = await r.json().catch(() => null);
    throw new ApiError(r.status, "ERROR", body?.detail?.message ?? "Download failed");
  }
  const blob = await r.blob();
  checkSession(expected);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
