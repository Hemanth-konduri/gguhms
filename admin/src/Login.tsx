import { useState } from "react";
import { ArrowRight, ArrowLeft, ShieldCheck, Mail } from "lucide-react";
import { post, Session } from "./api";
import { Password, message } from "./ui";

export default function Login({
  login,
  changed,
}: {
  login: (s: Session) => void;
  changed: boolean;
}) {
  const [email, setEmail] = useState(""),
    [verify, setVerify] = useState(false),
    [hint, setHint] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <div className="login">
      <div className="poster">
        <div>
          <span>Godavari Global University</span>
          <h1>
            Hostel
            <br />
            Administration
          </h1>
        </div>
      </div>
      <section>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy) return;
            const f = new FormData(e.currentTarget);
            setError("");
            setBusy(true);
            try {
              if (!verify) {
                const result = await post<{ dev_otp?: string }>(
                  "/auth/otp/request",
                  { identifier: email.trim(), password: f.get("password") },
                );
                setHint(result.dev_otp ?? "");
                setVerify(true);
              } else {
                login(
                  await post<Session>("/auth/otp/verify", {
                    identifier: email.trim(),
                    otp: f.get("otp"),
                  }),
                );
              }
            } catch (e) {
              setError(message(e));
            } finally {
              setBusy(false);
            }
          }}
        >
          <img
            className="logo"
            src="/ggu.png"
            alt="GGU • Godavari Global University"
          />
          <h1>{verify ? "Check your email" : "Staff sign in"}</h1>
          <p>
            {verify
              ? "Enter the six-digit code for " + email + "."
              : changed
                ? "Password changed. Sign in with your new password."
                : "Use your university account to continue."}
          </p>
          {verify ? (
            <>
              <label>
                Verification code
                <input
                  autoFocus
                  autoComplete="one-time-code"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  name="otp"
                  maxLength={6}
                  required
                />
              </label>
              {hint && (
                <div className="dev">
                  Development code <strong>{hint}</strong>
                </div>
              )}
            </>
          ) : (
            <>
              <label>
                University email
                <span className="email">
                  <Mail />
                  <input
                    type="email"
                    autoComplete="username"
                    placeholder="name@ggu.edu.in"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                  />
                </span>
              </label>
              <Password current label="Password" />
            </>
          )}
          {error && (
            <div className="error" role="alert">
              {error}
            </div>
          )}
          <button className="primary" disabled={busy}>
            {busy ? "Please wait…" : verify ? "Sign in" : "Continue"}
            <ArrowRight />
          </button>
          {verify ? (
            <button
              className="link"
              type="button"
              onClick={() => {
                setVerify(false);
                setError("");
              }}
            >
              <ArrowLeft />
              Back to sign in
            </button>
          ) : (
            <small>
              <ShieldCheck />
              We’ll send a code to your university email.
            </small>
          )}
        </form>
        <footer>© {new Date().getFullYear()} Godavari Global University</footer>
      </section>
    </div>
  );
}
