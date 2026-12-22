import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  ReactNode,
} from "react";
import {
  ChevronLeft,
  ChevronRight,
  Search,
  X,
  Eye,
  EyeOff,
  Inbox,
} from "lucide-react";
import { ApiError, Hostel, Session, api, DeviceRequest } from "./api";

export type Page =
  | "Overview"
  | "Students"
  | "Hostels"
  | "Blocks"
  | "Rooms & beds"
  | "Staff"
  | "Coverage"
  | "Devices"
  | "Identity"
  | "Roll calls"
  | "Leaves & outings"
  | "Reports"
  | "Corrections"
  | "Absentee emails"
  | "Phone changes"
  | "Pilot survey"
  | "Location rules"
  | "Audit log"
  | "System";
export type Building = Hostel & { students: number; linked: number };
export const Workspace = createContext<{
  session: Session;
  admin: boolean;
  write: boolean;
  hostels: Building[];
  requests: DeviceRequest[];
  open: (node: ReactNode) => void;
  close: () => void;
  done: (text: string) => void;
  refresh: () => void;
  revision: number;
  navigate: (page: Page, hostel?: string) => void;
  filter: string;
  reset: () => void;
}>(null!);
export const useDesk = () => useContext(Workspace);
export const nameOf = (role: string) =>
  ({
    super_admin: "Super admin",
    chief_warden: "Chief warden",
    gate_security: "Gate security",
    warden: "Warden",
  })[role] ?? role;
export const message = (e: unknown) =>
  e instanceof ApiError || (e instanceof Error && !(e instanceof TypeError))
    ? e.message
    : "Could not reach the server. Check your connection.";
export const date = (v: string) =>
  new Date(v).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
export const initials = (s: string) =>
  s
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((n) => n[0])
    .join("")
    .toUpperCase();

export function useData<T>(url: string | null) {
  const { revision } = useDesk();
  const [state, set] = useState<{ data?: T; error?: string }>({});
  useEffect(() => {
    let current = true;
    set({});
    if (!url) return;
    api<T>(url)
      .then((data) => {
        if (current) set({ data });
      })
      .catch((e) => {
        if (current) set({ error: message(e) });
      });
    return () => {
      current = false;
    };
  }, [url, revision]);
  return state;
}
export function Title({
  title,
  sub,
  children,
}: {
  title: string;
  sub: string;
  children?: ReactNode;
}) {
  return (
    <header className="heading">
      <div>
        <h1>{title}</h1>
        <p>{sub}</p>
      </div>
      <div className="row">{children}</div>
    </header>
  );
}
export function Empty({ text }: { text: string }) {
  return (
    <div className="empty">
      <Inbox />
      {text}
    </div>
  );
}
export function SearchBox({
  value,
  set,
  placeholder,
}: {
  value: string;
  set: (s: string) => void;
  placeholder: string;
}) {
  return (
    <div className="search">
      <Search />
      <input
        aria-label={placeholder}
        type="search"
        placeholder={placeholder}
        value={value}
        onChange={(e) => set(e.target.value)}
      />
    </div>
  );
}
export function Pager({
  page,
  size = 10,
  total,
  set,
  more,
}: {
  page: number;
  size?: number;
  total?: number;
  set: (p: number) => void;
  more?: boolean;
}) {
  const end = total === undefined ? !more : (page + 1) * size >= total;
  return (
    <footer className="pager">
      <span>
        {total === undefined
          ? "Page " + (page + 1)
          : total === 0
            ? "0 results"
            : page * size +
              1 +
              "–" +
              Math.min((page + 1) * size, total) +
              " of " +
              total}
      </span>
      <div className="row">
        <button disabled={!page} onClick={() => set(page - 1)}>
          <ChevronLeft />
          Previous
        </button>
        <button disabled={end} onClick={() => set(page + 1)}>
          Next
          <ChevronRight />
        </button>
      </div>
    </footer>
  );
}
export function Password({
  label,
  name = "password",
  current = false,
}: {
  label: string;
  name?: string;
  current?: boolean;
}) {
  const [show, toggle] = useState(false);
  return (
    <label>
      {label}
      <span className="password">
        <input
          name={name}
          type={show ? "text" : "password"}
          autoComplete={current ? "current-password" : "new-password"}
          required
          minLength={current ? 1 : 10}
          maxLength={128}
          placeholder={
            current ? "Enter your password" : "At least 10 characters"
          }
        />
        <button
          type="button"
          aria-label={show ? "Hide password" : "Show password"}
          onClick={() => toggle(!show)}
        >
          {show ? <EyeOff /> : <Eye />}
        </button>
      </span>
    </label>
  );
}
export function Field({
  label,
  name,
  value,
  type = "text",
  required = false,
  max = 120,
}: {
  label: string;
  name: string;
  value?: string | null;
  type?: string;
  required?: boolean;
  max?: number;
}) {
  return (
    <label>
      {label}
      <input
        name={name}
        defaultValue={value ?? ""}
        maxLength={max}
        type={type}
        required={required}
        pattern={required && type === "text" ? "^.*\\S.*$" : undefined}
      />
    </label>
  );
}
export function values(form: FormData) {
  return Object.fromEntries(
    [...form].map(([key, val]) => [key, String(val).trim() || null]),
  );
}
export function Modal({
  title,
  sub,
  children,
  submit,
  action,
  danger = false,
  wide = false,
}: {
  title: string;
  sub?: string;
  children?: ReactNode;
  submit?: (form: FormData) => Promise<unknown>;
  action?: string;
  danger?: boolean;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const { close } = useDesk();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className={wide ? "wide" : ""}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
    >
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (!submit || busy) return;
          const form = new FormData(e.currentTarget);
          setBusy(true);
          setError("");
          try {
            await submit(form);
          } catch (e) {
            setError(message(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="modalTitle">
          <h2>{title}</h2>
          <button
            className="icon"
            type="button"
            disabled={busy}
            aria-label="Close"
            onClick={close}
          >
            <X />
          </button>
        </div>
        <div className="body">
          {sub && <p>{sub}</p>}
          {children}
        </div>
        {error && (
          <div role="alert" className="error">
            {error}
          </div>
        )}
        {action && (
          <footer className="row">
            <button type="button" disabled={busy} onClick={close}>
              Cancel
            </button>
            <button disabled={busy} className={danger ? "danger" : "primary"}>
              {busy ? "Saving…" : action}
            </button>
          </footer>
        )}
      </form>
    </dialog>
  );
}
export function PasswordForm({ id, name }: { id?: string; name?: string }) {
  const { done, reset } = useDesk();
  return (
    <Modal
      title={id ? "Reset password" : "Change password"}
      sub={
        (id ? name + " will be" : "You’ll be") + " signed out on all devices."
      }
      action={id ? "Reset password" : "Change password"}
      submit={async (f) => {
        const password = f.get("password");
        if (password !== f.get("confirm")) throw Error("Passwords must match.");
        await api(id ? "/staff/" + id : "/auth/password", {
          method: id ? "PATCH" : "POST",
          body: JSON.stringify({
            password,
            current_password: id ? undefined : f.get("current_password"),
          }),
        });
        if (id) done("Password reset.");
        else reset();
      }}
    >
      {!id && (
        <Password name="current_password" current label="Current password" />
      )}
      <Password label="New password" />
      <Password label="Confirm new password" name="confirm" />
    </Modal>
  );
}
