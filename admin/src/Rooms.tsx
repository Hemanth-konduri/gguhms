import { useState } from "react";
import {
  BedDouble,
  Download,
  Plus,
  RefreshCw,
  ChevronRight,
} from "lucide-react";
import { Block, Student, post, patch, download } from "./api";
import {
  useData,
  useDesk,
  Title,
  Field,
  Modal,
  Empty,
  values,
  Pager,
  message,
  SearchBox,
} from "./ui";

type Room = {
  id: string;
  block: string;
  floor: number;
  number: string;
  capacity: number;
  revision: number;
  beds: number[];
};
type Totals = {
  name: string;
  active: boolean;
  rooms: number;
  capacity: number;
  occupied: number;
};
type Floor = Totals & {
  id: string;
  block: string;
  level: number;
  revision: number;
};
type Report = {
  id: string;
  code: string;
  name: string;
  active: boolean;
  capacity: number;
  occupied: number;
  residents: number;
  rooms: Room[];
  blocks: (Totals & { code: string })[];
  floors: Floor[];
};
const key = (r: Room) => r.block + " / " + r.number + " · Floor " + r.floor;
const available = (r: Room) =>
  Array.from({ length: r.capacity }, (_, i) => i + 1).filter(
    (n) => !r.beds.includes(n),
  );
const status = (r: Room) =>
  !r.capacity
    ? "Closed"
    : !r.beds.length
      ? "Vacant"
      : r.beds.length === r.capacity
        ? "Full"
        : "Partial";

function BlockChoice({
  hid,
  code,
  required = false,
}: {
  hid: string;
  code?: string | null;
  required?: boolean;
}) {
  const { data, error } = useData<Block[]>("/hostels/" + hid + "/blocks");
  const { navigate } = useDesk();
  if (data && !data.length && !required)
    return <Field label="Block" name="block" value={code} max={20} />;
  const active = data?.filter((b) => b.active) ?? [];
  const initial = code?.trim().toUpperCase() ?? "";
  const unmatched = !!initial && !active.some((b) => b.code === initial);
  return (
    <div>
      <label>
        Block
        <select
          key={data ? "ready" : "loading"}
          name="block"
          required={required || !data || unmatched}
          defaultValue={initial}
        >
          <option value="">
            {!data ? "Loading…" : required ? "Choose a block" : "Unassigned"}
          </option>
          {active.map((b) => (
            <option key={b.id} value={b.code}>
              {b.name} ({b.code})
            </option>
          ))}
        </select>
      </label>
      {error && <p className="error">{error}</p>}
      {unmatched && data && (
        <p>Previous label {code} needs review. Choose an active block.</p>
      )}
      {data && !active.length && (
        <button type="button" onClick={() => navigate("Blocks", hid)}>
          Manage blocks first
        </button>
      )}
    </div>
  );
}

function FloorForm({ h, f, block }: { h: Report; f?: Floor; block?: string }) {
  const { done } = useDesk();
  const url = "/rooms/" + h.id + "/floors";
  return (
    <Modal
      title={f ? "Rename floor" : "Add floor"}
      sub={h.name}
      action={f ? "Save changes" : "Create floor"}
      submit={async (form) => {
        const name = form.get("name");
        if (f) await patch(url + "/" + f.id, { revision: f.revision, name });
        else
          await post(url, {
            block: form.get("block"),
            level: Number(form.get("level")),
            name,
          });
        done(f ? "Floor renamed." : "Floor created.");
      }}
    >
      {f ? (
        <p>
          Block {f.block} · Level {f.level}
        </p>
      ) : (
        <>
          <label>
            Block
            <select name="block" required defaultValue={block ?? ""}>
              <option disabled value="">
                Choose a block
              </option>
              {h.blocks
                .filter((b) => b.active)
                .map((b) => (
                  <option key={b.code} value={b.code}>
                    {b.name} ({b.code})
                  </option>
                ))}
            </select>
          </label>
          <label>
            Floor number
            <input
              type="number"
              name="level"
              required
              min="-10"
              max="200"
              defaultValue="0"
            />
          </label>
          <p>
            Use 0 for ground level and negative numbers for basements. Floor
            numbers are permanent within each block.
          </p>
        </>
      )}
      <Field label="Floor name" name="name" value={f?.name} required max={80} />
    </Modal>
  );
}

function FloorDirectory({ h, show }: { h: Report; show: (f: Floor) => void }) {
  const { open, admin, done, navigate } = useDesk();
  const edit = admin && h.active;
  const active = h.blocks.filter((b) => b.active);
  return (
    <section className="card flush floorList">
      <div className="sectionTitle">
        <h2>Blocks &amp; floors</h2>
        {edit &&
          (active.length ? (
            <button
              onClick={() =>
                open(
                  <FloorForm
                    h={h}
                    block={active.length === 1 ? active[0].code : undefined}
                  />,
                )
              }
            >
              <Plus />
              Add floor
            </button>
          ) : (
            <button onClick={() => navigate("Blocks", h.id)}>
              Manage blocks
            </button>
          ))}
      </div>
      {!h.blocks.length && (
        <Empty text="Create a block before adding floors." />
      )}
      {h.blocks.map((b) => {
        const floors = h.floors.filter((f) => f.block === b.code);
        return (
          <details key={b.code} open={h.blocks.length === 1}>
            <summary>
              <span>
                <strong>{b.name}</strong> · {b.code}
                {!b.active && " · Inactive"}
              </span>
              <small>
                {floors.length} {floors.length === 1 ? "floor" : "floors"} ·{" "}
                {b.rooms} {b.rooms === 1 ? "room" : "rooms"}
              </small>
              <span>
                {b.occupied} / {b.capacity} {b.capacity === 1 ? "bed" : "beds"}{" "}
                occupied
              </span>
            </summary>
            {floors.map((f) => {
              const action = f.active ? "Deactivate" : "Activate";
              return (
                <div className="floorLine" key={f.id}>
                  <div>
                    <strong>{f.name}</strong>
                    {!f.active && " · Inactive"}
                    <small>
                      Level {f.level} · {f.rooms}{" "}
                      {f.rooms === 1 ? "room" : "rooms"}
                    </small>
                  </div>
                  <div>
                    <strong>
                      {f.occupied} / {f.capacity} occupied
                    </strong>
                    <small>
                      {f.capacity - f.occupied} free{" "}
                      {f.capacity - f.occupied === 1 ? "bed" : "beds"}
                    </small>
                  </div>
                  <div className="row">
                    {f.rooms > 0 && (
                      <button onClick={() => show(f)}>Show rooms</button>
                    )}
                    {edit && b.active && (
                      <>
                        <button onClick={() => open(<FloorForm h={h} f={f} />)}>
                          Rename
                        </button>
                        <button
                          onClick={() =>
                            open(
                              <Modal
                                title={action + " " + f.name + "?"}
                                action={action}
                                danger={f.active}
                                sub={
                                  b.name +
                                  (f.active
                                    ? " · Close or move all open rooms first."
                                    : " · Closed rooms stay closed until you reopen them.")
                                }
                                submit={async () => {
                                  await patch(
                                    "/rooms/" + h.id + "/floors/" + f.id,
                                    { active: !f.active, revision: f.revision },
                                  );
                                  done("Floor status updated.");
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
                </div>
              );
            })}
            {edit && b.active && h.blocks.length > 1 && (
              <div className="floorLine">
                <button
                  onClick={() => open(<FloorForm h={h} block={b.code} />)}
                >
                  Add floor to {b.name}
                </button>
              </div>
            )}
            {!floors.length && (
              <p className="floorLine">No floors registered.</p>
            )}
          </details>
        );
      })}
    </section>
  );
}

function RoomForm({ h, r }: { h: Report; r?: Room }) {
  const { done } = useDesk();
  const [block, setBlock] = useState(r?.block ?? "");
  const floors = h.floors.filter((f) => f.active && f.block === block);
  return (
    <Modal
      title={r ? "Edit room" : "Add room"}
      sub={h.name}
      action={r ? "Save room" : "Create room"}
      submit={async (f) => {
        const body = {
          block: f.get("block"),
          number: f.get("number"),
          floor: Number(f.get("floor")),
          capacity: Number(f.get("capacity")),
        };
        if (r)
          await patch("/rooms/" + h.id + "/" + r.id, {
            ...body,
            revision: r.revision,
          });
        else await post("/rooms/" + h.id, body);
        done(r ? "Room updated." : "Room created.");
      }}
    >
      <div className="fields">
        <label>
          Block
          <select
            name="block"
            required
            value={block}
            onChange={(e) => setBlock(e.target.value)}
          >
            <option disabled value="">
              Select block
            </option>
            {h.blocks
              .filter(
                (b) =>
                  b.active &&
                  h.floors.some((f) => f.block === b.code && f.active),
              )
              .map((b) => (
                <option key={b.code} value={b.code}>
                  {b.name} ({b.code})
                </option>
              ))}
          </select>
        </label>
        <label>
          Floor
          <select
            name="floor"
            required
            key={block}
            defaultValue={
              r?.block === block && floors.some((f) => f.level === r.floor)
                ? r.floor
                : ""
            }
          >
            <option disabled value="">
              {block ? "Select floor" : "Choose a block first"}
            </option>
            {floors.map((f) => (
              <option key={f.id} value={f.level}>
                {f.name} ({f.level})
              </option>
            ))}
          </select>
        </label>
        <Field
          label="Room number"
          name="number"
          value={r?.number}
          max={20}
          required
        />
        <label>
          Bed capacity
          <input
            type="number"
            min={r ? 0 : 1}
            max="500"
            name="capacity"
            required
            defaultValue={r?.capacity}
          />
        </label>
      </div>
      <p>
        {r
          ? "Set capacity to zero to close an empty room. Move residents before changing the room location or removing their beds."
          : "Each room number must be unique within its block. Beds are numbered from 1 to capacity."}
      </p>
      {!h.rooms.length && (
        <p className="roomNote">
          Creating the first room enables bed management for this hostel. Assign
          existing residents before adding or transferring more students here.
        </p>
      )}
    </Modal>
  );
}

export function RoomFields({
  hid,
  student,
  move = false,
}: {
  hid: string;
  student?: Student;
  move?: boolean;
}) {
  const { data, error } = useData<Report[]>("/rooms?hostel_id=" + hid);
  const [selected, choose] = useState("");
  const report = data?.find((x) => x.id === hid);
  if (error && !error.includes("migration 0004"))
    return <p className="error">{error}</p>;
  if (!report && !error) return <small>Loading room inventory…</small>;
  if (!report?.rooms.length) {
    if (move) return <p>No managed rooms in this hostel.</p>;
    return (
      <>
        <BlockChoice key={hid} hid={hid} code={student?.block} />
        <Field label="Room" name="room" value={student?.room} max={20} />
      </>
    );
  }
  if (student && !move)
    return (
      <small>
        Room changes are available from the student profile using Assign bed or
        Move bed.
      </small>
    );
  const choices = report.rooms.filter((r) => r.beds.length < r.capacity);
  const room = choices.find((r) => r.id === selected);
  return (
    <>
      <label>
        Room with free beds
        <select
          required
          value={selected}
          onChange={(e) => choose(e.target.value)}
        >
          <option value="" disabled>
            {choices.length ? "Select a room" : "No beds available"}
          </option>
          {choices.map((r) => (
            <option value={r.id} key={r.id}>
              {key(r)} · {r.capacity - r.beds.length} free
            </option>
          ))}
        </select>
      </label>
      <label>
        Bed
        <select name="bed" required key={selected} defaultValue="">
          <option value="" disabled>
            Select a bed
          </option>
          {room &&
            available(room).map((n) => (
              <option key={n} value={n}>
                Bed {n}
              </option>
            ))}
        </select>
      </label>
      <input type="hidden" name="block" value={room?.block ?? ""} />
      <input type="hidden" name="room" value={room?.number ?? ""} />
    </>
  );
}
export function Assignment({ student: s }: { student: Student }) {
  const { done } = useDesk();
  const title = s.bed ? "Move bed" : "Assign bed";
  return (
    <Modal
      title={title}
      action={title}
      sub={
        s.name +
        " · " +
        s.roll_number +
        (s.bed ? " · " + s.block + " / " + s.room + " · Bed " + s.bed : "")
      }
      submit={async (f) => {
        const v = values(f);
        await post("/rooms/" + s.hostel_id + "/assign/" + s.id, {
          block: v.block,
          number: v.room,
          bed: Number(v.bed),
          expected: s.assignment_id,
        });
        done(s.bed ? "Student moved." : "Bed assigned.");
      }}
    >
      <RoomFields hid={s.hostel_id} student={s} move />
    </Modal>
  );
}

function Inventory({ h }: { h: Report }) {
  const { open, admin, navigate } = useDesk();
  const [block, setBlock] = useState(""),
    [floor, setFloor] = useState(""),
    [state, setStatus] = useState(""),
    [q, setQ] = useState(""),
    [page, setPage] = useState(0);
  const options = h.rooms.filter((r) => !block || block === r.block);
  const rooms = options.filter(
    (r) =>
      (!floor || String(r.floor) === floor) &&
      (!state || status(r) === state) &&
      r.number.toLowerCase().includes(q.toLowerCase().trim()),
  );
  const current = Math.min(page, Math.max(0, Math.ceil(rooms.length / 10) - 1));
  const pending = h.residents - h.occupied;
  return (
    <>
      <div className="roomSummary">
        {[
          ["Total beds", h.capacity],
          ["Assigned", h.occupied],
          ["Free beds", h.capacity - h.occupied],
          [
            "Occupancy",
            h.capacity
              ? ((100 * h.occupied) / h.capacity).toFixed(1) + "%"
              : "—",
          ],
        ].map(([k, v]) => (
          <div key={k}>
            {k}
            <strong>{v}</strong>
          </div>
        ))}
      </div>
      {pending > 0 && h.rooms.length > 0 && (
        <div className="roomNote row">
          <div>
            <strong>{pending} awaiting bed assignment</strong>
            <p>
              Match existing residents to beds before new admissions.
              {h.capacity < h.residents
                ? " Add at least " + (h.residents - h.capacity) + " more beds."
                : ""}
            </p>
          </div>
          <button onClick={() => navigate("Students", "unassigned:" + h.id)}>
            Review students
            <ChevronRight />
          </button>
        </div>
      )}
      <FloorDirectory
        h={h}
        show={(f) => {
          setBlock(f.block);
          setFloor(String(f.level));
          setQ("");
          setStatus("");
          setPage(0);
          document
            .getElementById("room-inventory")
            ?.scrollIntoView({ block: "start" });
        }}
      />
      <section className="card flush" id="room-inventory">
        <div className="sectionTitle">
          <h2>Room inventory</h2>
          <div className="row">
            <button onClick={() => navigate("Students", h.id)}>
              Residents ({h.residents})
            </button>
            {admin && h.active && (
              <button
                className="primary"
                disabled={!h.floors.some((f) => f.active)}
                onClick={() => open(<RoomForm h={h} />)}
              >
                <Plus />
                Add room
              </button>
            )}
          </div>
        </div>
        {h.rooms.length === 0 ? (
          <Empty
            text={
              h.floors.some((f) => f.active)
                ? "No rooms configured. Existing room labels have been preserved."
                : "Add or activate a floor to create rooms."
            }
          />
        ) : (
          <>
            <div className="toolbar">
              <SearchBox
                placeholder="Search room number"
                value={q}
                set={(v) => {
                  setQ(v);
                  setPage(0);
                }}
              />
              <select
                aria-label="Filter by block"
                value={block}
                onChange={(e) => {
                  setBlock(e.target.value);
                  setFloor("");
                  setPage(0);
                }}
              >
                <option value="">All blocks</option>
                {[...new Set(h.rooms.map((r) => r.block))].map((v) => (
                  <option key={v} value={v}>
                    {h.blocks.find((b) => b.code === v)?.name} ({v})
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter by floor"
                value={floor}
                onChange={(e) => {
                  setFloor(e.target.value);
                  setPage(0);
                }}
              >
                <option value="">All floors</option>
                {[...new Set(options.map((r) => r.floor))]
                  .sort((a, b) => a - b)
                  .map((v) => (
                    <option key={v} value={v}>
                      Floor {v}
                    </option>
                  ))}
              </select>
              <select
                aria-label="Room status"
                value={state}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setPage(0);
                }}
              >
                <option value="">All statuses</option>
                {["Vacant", "Partial", "Full", "Closed"].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </div>
            <div className="table directory">
              <table>
                <thead>
                  <tr>
                    {[
                      "Block / Room",
                      "Floor",
                      "Occupied",
                      "Free beds",
                      "Status",
                      "",
                    ].map((v) => (
                      <th key={v}>{v}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rooms.slice(current * 10, current * 10 + 10).map((r) => (
                    <tr key={r.id}>
                      <td>
                        <strong>
                          {r.block} / {r.number}
                        </strong>
                      </td>
                      <td data-label="Floor">
                        {
                          h.floors.find(
                            (f) => f.level === r.floor && f.block === r.block,
                          )?.name
                        }{" "}
                        ({r.floor})
                      </td>
                      <td data-label="Occupied">
                        {r.beds.length} / {r.capacity}
                      </td>
                      <td data-label="Free beds">
                        {r.capacity - r.beds.length}
                      </td>
                      <td>
                        <span
                          className={
                            "tag " + (status(r) === "Vacant" ? "green" : "")
                          }
                        >
                          {status(r)}
                        </span>
                      </td>
                      <td>
                        <div className="row end">
                          <button
                            onClick={() =>
                              open(
                                <Modal title={key(r)} sub={h.name}>
                                  <p>Occupied beds</p>
                                  <strong>{r.beds.join(", ") || "None"}</strong>
                                  <p>Free beds</p>
                                  <strong>
                                    {available(r).join(", ") || "None"}
                                  </strong>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      navigate(
                                        "Students",
                                        "room:" +
                                          JSON.stringify([
                                            h.id,
                                            r.id,
                                            r.block,
                                            r.number,
                                          ]),
                                      )
                                    }
                                  >
                                    View residents
                                  </button>
                                </Modal>,
                              )
                            }
                          >
                            Beds
                          </button>
                          {admin && h.active && (
                            <button
                              onClick={() => open(<RoomForm h={h} r={r} />)}
                            >
                              Edit room
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!rooms.length && <Empty text="No matching rooms" />}
            <Pager page={current} set={setPage} total={rooms.length} />
          </>
        )}
      </section>
    </>
  );
}

export function Rooms() {
  const { filter, refresh } = useDesk();
  const { data, error } = useData<Report[]>("/rooms");
  const [id, set] = useState(filter);
  const [failure, fail] = useState("");
  const h = data?.find((x) => x.id === id);
  const report = async () => {
    try {
      fail("");
      await download(
        "/rooms/export.xlsx" + (h ? "?hostel_id=" + h.id : ""),
        "occupancy.xlsx",
      );
    } catch (e) {
      fail(message(e));
    }
  };
  return (
    <div className="housing">
      <Title
        title="Rooms & beds"
        sub="Select a hostel to manage its rooms and review bed occupancy."
      >
        <button onClick={refresh}>
          <RefreshCw />
          Refresh
        </button>
        <button disabled={!data} onClick={report}>
          <Download />
          Export Excel
        </button>
      </Title>
      {failure && <p className="error">{failure}</p>}
      {error ? (
        <div className="error">{error}</div>
      ) : !data ? (
        <p>Loading rooms…</p>
      ) : !data.length ? (
        <Empty text="No hostels available" />
      ) : (
        <>
          <div className="row">
            <BedDouble />
            <select
              aria-label="Room inventory hostel"
              value={id}
              onChange={(e) => set(e.target.value)}
            >
              <option value="">All hostels</option>
              {data.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.name}
                  {x.active ? "" : " (inactive)"}
                </option>
              ))}
            </select>
          </div>
          {h ? (
            <Inventory key={h.id} h={h} />
          ) : (
            <section className="card flush">
              <div className="sectionTitle">
                <h2>Hostel occupancy</h2>
                <small>Assigned beds / total capacity</small>
              </div>
              {data.map((x) => (
                <button
                  key={x.id}
                  className="distribution"
                  onClick={() => set(x.id)}
                >
                  <span className="code">{x.code}</span>
                  <div>
                    <strong>
                      {x.name}
                      {x.active ? "" : " (inactive)"}
                    </strong>
                    <div className="bar">
                      <b
                        style={{
                          width:
                            (x.capacity ? (100 * x.occupied) / x.capacity : 0) +
                            "%",
                        }}
                      />
                    </div>
                    <small>
                      {x.rooms.length
                        ? x.rooms.length +
                          " rooms · " +
                          (x.capacity - x.occupied) +
                          " free beds"
                        : "Rooms not configured"}{" "}
                      · {x.residents - x.occupied} unassigned
                    </small>
                  </div>
                  <strong>
                    {x.occupied} / {x.capacity}
                  </strong>
                  <ChevronRight />
                </button>
              ))}
            </section>
          )}
        </>
      )}
    </div>
  );
}
