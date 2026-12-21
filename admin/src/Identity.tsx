import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { post } from "./api";
import { Empty, Field, Modal, Title, useData, useDesk, values } from "./ui";
import { indiaTime } from "./Coverage";

type Review = {
  id: string;
  name: string;
  roll: string;
  hostel: string;
  block: string;
  submitted_at: string;
  kind: "manual" | "appeal" | "enrollment";
  status: string;
  outcome: string | null;
};
const kinds = {
  manual: "In-person check",
  appeal: "Appeal",
  enrollment: "Face enrollment",
};

export function Consent({ id }: { id: string }) {
  const { write, open, done } = useDesk();
  const path = "/biometrics/students/" + id;
  const { data, error } = useData<{
    consent_status: string;
    consented_for_current_version: boolean;
    enrolled: boolean;
  }>(path + "/consent");
  if (!data) return <p>{error || "Checking consent…"}</p>;
  const granted = data.consent_status === "granted";
  return (
    <>
      <p>
        Face consent ·{" "}
        {granted && !data.consented_for_current_version
          ? "Renewal required"
          : data.consent_status}
        {data.enrolled ? " · Enrolled" : ""}
      </p>
      {write && granted && (
        <button
          type="button"
          onClick={() =>
            open(
              <Modal
                danger
                title="Record withdrawal"
                action="Withdraw consent"
                sub="Only on the student's request. This deletes the face template and cancels pending enrollment."
                submit={async (f) => {
                  await post(path + "/withdraw", values(f));
                  done("Consent withdrawn");
                }}
              >
                <Field
                  name="reason"
                  label="How was withdrawal requested?"
                  required
                  max={240}
                />
              </Modal>,
            )
          }
        >
          Record withdrawal
        </button>
      )}
    </>
  );
}

export function Identity() {
  const { write, admin, open, done, refresh } = useDesk();
  const [status, set] = useState("pending");
  const [offset, page] = useState(0);
  const { data, error } = useData<{ items: Review[]; more: boolean }>(
    "/biometrics/reviews?status=" + status + "&offset=" + offset,
  );
  function review(item: Review) {
    open(
      <Modal
        title={kinds[item.kind]}
        sub={
          item.name +
          " · " +
          item.roll +
          " · " +
          item.hostel +
          " / " +
          item.block
        }
        action="Save decision"
        submit={async (f) => {
          await post("/biometrics/reviews/" + item.id, values(f));
          done("Decision recorded");
        }}
      >
        <p>
          {item.kind === "enrollment"
            ? "Confirm only if you witnessed this enrollment and checked the student's university ID."
            : item.kind === "manual"
              ? "Check the student's university ID in person before confirming."
              : "Hear the student and verify their identity in person. Confirmation selects manual checks."}
        </p>
        <label>
          Decision
          <select name="status" required defaultValue="">
            <option value="">Select decision</option>
            <option value="confirmed">Confirm</option>
            <option value="declined">Decline</option>
          </select>
        </label>
        <Field name="outcome" label="Message to student" required max={240} />
        <small>
          Explain the result and next steps. Leave out ID numbers and sensitive
          information.
        </small>
      </Modal>,
    );
  }
  return (
    <>
      <Title
        title="Identity checks"
        sub="Review student requests and supervised enrollments. Decisions do not mark attendance."
      >
        <button onClick={refresh}>
          <RefreshCw /> Refresh
        </button>
      </Title>
      <section className="card flush">
        <div className="coverTools">
          <select
            aria-label="Review status"
            value={status}
            onChange={(e) => {
              page(0);
              set(e.target.value);
            }}
          >
            <option value="pending">Pending</option>
            <option value="confirmed">Confirmed</option>
            <option value="declined">Declined</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </div>
        {error ? (
          <div className="error">{error}</div>
        ) : !data ? (
          <Empty text="Loading requests…" />
        ) : data.items.length === 0 ? (
          <Empty text="No matching identity requests" />
        ) : (
          data.items.map((item) => (
            <article className="coverRow" key={item.id}>
              <div>
                <strong>{item.name}</strong>
                <p>
                  {item.roll} · {item.hostel} / {item.block}
                </p>
              </div>
              <div>
                <strong>{kinds[item.kind]}</strong>
                <p>{indiaTime(item.submitted_at)}</p>
              </div>
              <div>
                {item.status === "pending" &&
                write &&
                (admin || item.kind !== "appeal") ? (
                  <button onClick={() => review(item)}>Review request</button>
                ) : (
                  <span>
                    {item.status === "pending" && item.kind === "appeal"
                      ? "Super Admin review"
                      : item.status}
                  </span>
                )}
              </div>
              {item.outcome && (
                <div className="coverDetail">{item.outcome}</div>
              )}
            </article>
          ))
        )}
        {(offset > 0 || data?.more) && (
          <div className="coverTools">
            <button disabled={!offset} onClick={() => page(offset - 25)}>
              Previous
            </button>
            <button disabled={!data?.more} onClick={() => page(offset + 25)}>
              Next
            </button>
          </div>
        )}
      </section>
    </>
  );
}
