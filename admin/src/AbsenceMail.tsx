import { useState } from "react";
import { post } from "./api";
import { Title, useData, message, Empty } from "./ui";
import { indiaTime } from "./Coverage";
import "./absenceMail.css";

const groups = {
  student: ["Students", "Each absent student receives their own notice."],
  guardian: [
    "Parents or guardians",
    "One notice per absent student with an authorized contact on file.",
  ],
  warden: [
    "Assigned wardens",
    "Includes staff with active temporary coverage for this block.",
  ],
  chief_warden: [
    "Chief Wardens",
    "Only those responsible for this hostel category.",
  ],
  super_admin: [
    "Super Admins",
    "All active Super Admins across the university.",
  ],
};
type Group = keyof typeof groups;
type Policy = {
  revision: number;
  recipients: Group[];
  delay: number;
  running: boolean;
};
type History = {
  counts: Record<string, number>;
  more: boolean;
  items: {
    id: string;
    kind: Group;
    name: string;
    state: string;
    attempts: number;
    updated: string;
    due: string;
    block: string;
    hostel: string;
    starts_at: string;
  }[];
};

export function AbsenceMail() {
  const [refresh, reload] = useState(0);
  const { data, error } = useData<Policy>("/absence-mail?refresh=" + refresh);
  return (
    <div className="mailDesk">
      <Title
        title="Absentee emails"
        sub="Choose who gets a notice after a roll call is finalized. These settings apply across the university."
      />
      {error && <p role="alert">{error}</p>}
      {data ? (
        <Settings
          key={data.revision}
          current={data}
          refresh={() => reload((x) => x + 1)}
        />
      ) : (
        !error && <p>Loading preferences...</p>
      )}
      <Delivery key={refresh} />
    </div>
  );
}

function Settings({
  current,
  refresh,
}: {
  current: Policy;
  refresh: () => void;
}) {
  const [targets, set] = useState(current.recipients);
  const [delay, wait] = useState(String(current.delay));
  const [failure, fail] = useState(""),
    [busy, save] = useState(false);
  const changed =
    Number(delay) !== current.delay ||
    targets.length !== current.recipients.length ||
    targets.some((g) => !current.recipients.includes(g));
  async function submit() {
    if (busy || !changed) return;
    const action = targets.length
      ? "Send notices to " +
        targets.map((g) => groups[g][0]).join(", ") +
        " after " +
        delay +
        " minutes?"
      : "Turn off absentee emails?";
    if (
      !window.confirm(
        action +
          " Existing queued notices will be cancelled. Messages already sending may still arrive.",
      )
    )
      return;
    save(true);
    try {
      await post("/absence-mail", {
        revision: current.revision,
        recipients: targets,
        delay: Number(delay),
      });
      refresh();
    } catch (e) {
      fail(message(e));
      save(false);
    }
  }
  return (
    <form
      className="card"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <div className="sectionTitle">
        <h2>Recipients</h2>
        <strong role="status">
          {current.recipients.length
            ? current.running
              ? "Enabled"
              : "Delivery paused"
            : "Off"}
        </strong>
      </div>
      {!current.running && (
        <p>Automatic delivery is unavailable in this environment.</p>
      )}
      <fieldset disabled={busy}>
        {Object.keys(groups).map((key) => {
          const g = key as Group;
          return (
            <label key={g} className="mailChoice">
              <input
                type="checkbox"
                checked={targets.includes(g)}
                onChange={(e) =>
                  set(
                    e.target.checked
                      ? [...targets, g]
                      : targets.filter((t) => t !== g),
                  )
                }
              />
              <span>
                <strong>{groups[g][0]}</strong>
                <small>{groups[g][1]}</small>
              </span>
            </label>
          );
        })}
        <p>
          Staff get one summary per block roll call with no student names. Add
          guardian contacts in Students under Contact &amp; family.
        </p>
        <label>
          Delay after finalization (minutes)
          <input
            required
            type="number"
            min={0}
            max={1440}
            step={1}
            value={delay}
            onChange={(e) => wait(e.target.value)}
          />
        </label>
        <p>
          Allow time for corrections. Choose 0 for the next processing cycle.
          Clear every group to turn off notices.
        </p>
        <div className="row">
          <button disabled={!changed} className="primary">
            {busy ? "Saving..." : "Save preferences"}
          </button>
          <button
            type="button"
            onClick={() => set([])}
            disabled={!targets.length}
          >
            Clear all
          </button>
          {failure && <p role="alert">{failure}</p>}
        </div>
      </fieldset>
    </form>
  );
}
function Delivery() {
  const [offset, go] = useState(0),
    [tick, reload] = useState(0);
  const { data, error } = useData<History>(
    "/absence-mail/history?offset=" + offset + "&refresh=" + tick,
  );
  return (
    <section className="card">
      <div className="sectionTitle">
        <h2>Delivery history</h2>
        <button
          onClick={() => {
            go(0);
            reload(tick + 1);
          }}
        >
          Refresh
        </button>
      </div>
      <p>
        Accepted means the provider received the message. Check unknown outcomes
        with the provider before taking action. All times are IST.
      </p>
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          <div className="row">
            {Object.entries(data.counts).map(([state, n]) => (
              <strong key={state}>
                {n} {state}
              </strong>
            ))}
          </div>
          {!data.items.length ? (
            <Empty text="No notices on this page." />
          ) : (
            <div className="table">
              <table>
                <thead>
                  <tr>
                    <th>Roll call</th>
                    <th>Recipient</th>
                    <th>Status</th>
                    <th>Attempts</th>
                    <th>Due / updated</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((j) => (
                    <tr key={j.id}>
                      <td>
                        {j.hostel} / {j.block}
                        <br />
                        {indiaTime(j.starts_at)}
                      </td>
                      <td>
                        {j.kind === "guardian" ? "Guardian of " : ""}
                        {j.name}
                        <br />
                        {groups[j.kind][0]}
                      </td>
                      <td>{j.state}</td>
                      <td>{j.attempts}</td>
                      <td>
                        {indiaTime(j.state === "queued" ? j.due : j.updated)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="row">
            <button disabled={offset === 0} onClick={() => go(offset - 50)}>
              Previous
            </button>
            <button disabled={!data.more} onClick={() => go(offset + 50)}>
              Next
            </button>
          </div>
        </>
      )}
    </section>
  );
}

type Contact = { email: string | null; revision: number };
export function GuardianContact({ id }: { id: string }) {
  const url = "/absence-mail/guardian/" + id;
  const [tick, reload] = useState(0);
  const { data, error } = useData<Contact>(url + "?refresh=" + tick);
  const [editing, edit] = useState(false),
    [address, set] = useState(""),
    [confirmed, confirmAddress] = useState(false);
  const [failure, fail] = useState(""),
    [busy, save] = useState(false);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p>Loading guardian contact...</p>;
  async function submit(revision: number) {
    if (
      busy ||
      !window.confirm(
        address.trim()
          ? "Save the authorized guardian email?"
          : "Remove this guardian email?",
      )
    )
      return;
    save(true);
    try {
      await post(url, {
        revision,
        email: address.trim() || null,
        authorized: confirmed,
      });
      edit(false);
      reload(tick + 1);
    } catch (e) {
      fail(message(e));
    } finally {
      save(false);
    }
  }
  return (
    <div className="guardianEmail">
      <strong>Guardian email for absence notices</strong>
      {editing ? (
        <>
          <label>
            Email address
            <input
              maxLength={254}
              type="email"
              value={address}
              onChange={(e) => {
                set(e.target.value);
                confirmAddress(false);
              }}
              placeholder="Leave blank to remove"
            />
          </label>
          {address.trim() && (
            <label className="mailChoice">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => confirmAddress(e.target.checked)}
              />
              I verified this address and authorization to share attendance.
            </label>
          )}
          <div className="row">
            <button
              type="button"
              disabled={busy || (!!address.trim() && !confirmed)}
              onClick={() => submit(data.revision)}
            >
              Save contact
            </button>
            <button type="button" disabled={busy} onClick={() => edit(false)}>
              Cancel
            </button>
          </div>
          {failure && <p role="alert">{failure}</p>}
        </>
      ) : (
        <div>
          {data.email || "No authorized address"}{" "}
          <button
            className="link"
            type="button"
            onClick={() => {
              set(data.email ?? "");
              confirmAddress(false);
              fail("");
              edit(true);
            }}
          >
            {data.email ? "Edit" : "Add"}
          </button>
        </div>
      )}
    </div>
  );
}
