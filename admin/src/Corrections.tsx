import { useState } from "react";
import { post } from "./api";
import { Title, Empty, Modal, useData, useDesk } from "./ui";
import { indiaTime } from "./Coverage";

type RecordRequest = {
  id: string;
  name: string;
  roll_number: string;
  starts_at: string;
  submitted: string;
  reason: string;
  status: string;
  revision: number;
};
export function Corrections() {
  const { open, done } = useDesk();
  const [tick, reload] = useState(0);
  const { data, error } = useData<RecordRequest[]>(
    "/student-calendar/requests?refresh=" + tick,
  );
  return (
    <>
      <Title
        title="Attendance corrections"
        sub="Review finalized entries against the register. Students see the decision and updated status. Staff notes stay private."
      />
      <section className="card">
        <div className="sectionTitle">
          <h2>Awaiting review</h2>
          <button onClick={() => reload((n) => n + 1)}>Refresh</button>
        </div>
        {error && <p role="alert">{error}</p>}
        {!data && !error && <p role="status">Loading requests...</p>}
        {data?.length === 0 && <Empty text="No requests awaiting review." />}
        {data?.length === 100 && (
          <p>Showing the oldest 100 requests. Refresh after reviewing.</p>
        )}
        {data?.map((r) => (
          <div className="request" key={r.id}>
            <div>
              <strong>
                {r.name} · {r.roll_number}
              </strong>
              <small>
                {indiaTime(r.starts_at)} IST · {r.status}
              </small>
              <small>Requested {indiaTime(r.submitted)} IST</small>
            </div>
            <button
              onClick={() =>
                open(
                  <Modal
                    title="Review attendance"
                    sub={
                      r.name +
                      " · " +
                      r.roll_number +
                      " · " +
                      indiaTime(r.starts_at) +
                      " IST"
                    }
                    action="Save decision"
                    submit={async (form) => {
                      await post("/student-calendar/review/" + r.id, {
                        decision: form.get("decision"),
                        reason: form.get("reason"),
                      });
                      reload((n) => n + 1);
                      done("Decision saved");
                    }}
                  >
                    <strong>Current status · {r.status}</strong>
                    <p>{r.reason}</p>
                    <label>
                      Decision
                      <select required name="decision" defaultValue="">
                        <option value="" disabled>
                          Choose a decision
                        </option>
                        <option value="reject">
                          Reject and keep current status
                        </option>
                        {["present", "late", "leave", "absent"]
                          .filter((s) => s !== r.status)
                          .map((s) => (
                            <option key={s} value={s}>
                              Approve and mark {s}
                            </option>
                          ))}
                      </select>
                    </label>
                    <label>
                      Private reason for this decision
                      <textarea required name="reason" maxLength={240} />
                    </label>
                    <p>
                      This updates the finalized register. Review any email
                      already sent separately.
                    </p>
                  </Modal>,
                )
              }
            >
              Review
            </button>
          </div>
        ))}
      </section>
    </>
  );
}
