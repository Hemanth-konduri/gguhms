import { useEffect, useRef, useState } from "react";
import { Hostel, post } from "./api";
import { Title, date, message, useData, useDesk } from "./ui";
import { loadGoogleMaps, type Report } from "./Survey";

type Point = { lat: number; lng: number };
type Rule = {
  version: number;
  enabled: boolean;
  approved_at: string;
  polygon: Point[];
  bssids: string[];
  max_accuracy_m: number;
  max_age_s: number;
};
type Draft = { lat: string; lng: string };
const draft = ({ lat, lng }: Point) => ({ lat: String(lat), lng: String(lng) });
const mapsKey = import.meta.env.VITE_GOOGLE_MAPS_KEY;

function Preview({
  corners,
  change,
}: {
  corners: Draft[];
  change?: (v: Draft[]) => void;
}) {
  const element = useRef<HTMLDivElement>(null);
  const [failed, fail] = useState(false);
  const points = corners
    .map(({ lat, lng }, index) => ({
      lat: parseFloat(lat),
      lng: parseFloat(lng),
      index,
    }))
    .filter((p) => Math.abs(p.lat) <= 85 && Math.abs(p.lng) <= 180);
  const data = JSON.stringify(points);
  const actions = useRef({ change, corners });
  actions.current = { change, corners };
  useEffect(() => {
    if (!mapsKey || !points.length || failed) return;
    let live = true;
    const listeners: any[] = [];
    loadGoogleMaps(mapsKey)
      .then(() => {
        if (!live || !element.current) return;
        const g = (window as any).google.maps;
        const map = new g.Map(element.current, {
          mapTypeId: "satellite",
          maxZoom: 21,
          streetViewControl: false,
        });
        const bounds = new g.LatLngBounds();
        const update = (index: number, event: any) => {
          const { change, corners } = actions.current;
          const copy = corners.slice();
          copy[index] = draft({
            lat: +event.latLng.lat().toFixed(7),
            lng: +event.latLng.lng().toFixed(7),
          });
          change?.(copy);
        };
        points.forEach(({ lat, lng, index }) => {
          bounds.extend({ lat, lng });
          const pin = new g.Marker({
            map,
            position: { lat, lng },
            label: String(index + 1),
            draggable: !!change,
          });
          listeners.push(
            pin.addListener("dragend", (e: any) => update(index, e)),
          );
        });
        if (change)
          listeners.push(
            map.addListener("click", (e: any) => {
              const c = actions.current.corners;
              const i = c.findIndex((p) => !p.lat && !p.lng);
              if (i >= 0 || c.length < 64) update(i >= 0 ? i : c.length, e);
            }),
          );
        new g.Polygon({
          map,
          paths: points,
          strokeColor: "#ffffff",
          fillColor: "#9c214b",
          fillOpacity: 0.4,
        });
        map.fitBounds(bounds, 40);
      })
      .catch(() => {
        if (live) fail(true);
      });
    return () => {
      live = false;
      listeners.forEach((l) => l.remove());
    };
  }, [data, failed]);
  if (!points.length)
    return (
      <p className="muted">
        Import survey corners or enter coordinates below to preview the
        boundary.
      </p>
    );
  if (mapsKey && !failed)
    return (
      <>
        <div ref={element} style={{ height: 300 }} />
        {change && <p>Click to add a corner or drag a marker to adjust it.</p>}
      </>
    );
  const lat = Math.max(...points.map((p) => p.lat)),
    lng = Math.min(...points.map((p) => p.lng));
  const xy = points.map((p) => ({
    x: (p.lng - lng) * Math.cos((lat * Math.PI) / 180),
    y: lat - p.lat,
    i: p.index,
  }));
  const w = Math.max(...xy.map((p) => p.x)),
    h = Math.max(...xy.map((p) => p.y));
  const scale = Math.min(350 / (w || 1e-10), 145 / (h || 1e-10));
  const plot = xy.map((p) => ({
    x: 200 + (p.x - w / 2) * scale,
    y: 94 + (p.y - h / 2) * scale,
    i: p.i,
  }));
  return (
    <svg
      viewBox="0 0 400 210"
      role="img"
      aria-label="Boundary preview with north at the top"
    >
      <polygon
        points={plot.map((p) => p.x + "," + p.y).join(" ")}
        stroke="#512877"
        strokeWidth="2"
        fill="#eee6f4"
      />
      {plot.map((p) => (
        <g key={p.i}>
          <circle cx={p.x} cy={p.y} r="10" fill="#952044" />
          <text
            x={p.x}
            y={p.y + 4}
            fill="white"
            fontSize="11"
            textAnchor="middle"
          >
            {p.i + 1}
          </text>
        </g>
      ))}
      <text x="12" y="202" fill="#594b65" fontSize="11">
        Boundary sketch · North up
      </text>
    </svg>
  );
}

export default function Location() {
  const { hostels: assigned, admin } = useDesk();
  const hostels = assigned;
  const [selected, select] = useState("");
  const hostel = hostels.find((h) => h.id === selected) ?? hostels[0];
  return (
    <>
      <Title
        title="Location rules"
        sub="A check requires both an accurate GPS fix inside the building and a registered Wi-Fi access point."
      />
      {hostel ? (
        <>
          <div className="card row">
            <label>
              Hostel{" "}
              <select
                aria-label="Hostel"
                value={hostel.id}
                onChange={(e) => select(e.target.value)}
              >
                {hostels.map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <Rules key={hostel.id} hostel={hostel} />
        </>
      ) : (
        <p>
          {admin
            ? "Create a hostel before setting its location rules."
            : "Location rules are unavailable without an assignment."}
        </p>
      )}
    </>
  );
}
function Rules({ hostel }: { hostel: Hostel }) {
  const { data: blocks, error } = useData<
    { id: string; name: string; code: string; active: boolean }[]
  >("/hostels/" + hostel.id + "/blocks");
  const [selected, select] = useState<string>();
  if (!blocks) return <p>{error ?? "Loading blocks…"}</p>;
  const block =
    blocks.find((b) => b.id === selected) ??
    (selected === "" ? undefined : (blocks.find((b) => b.active) ?? blocks[0]));
  return (
    <>
      {!!blocks.length && (
        <div className="card row">
          <label>
            Location rule area
            <select
              aria-label="Location rule area"
              value={block?.id ?? ""}
              onChange={(e) => select(e.target.value)}
            >
              {blocks.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.code}){b.active ? "" : " · Inactive"}
                </option>
              ))}
              {hostel.whole_hostel && (
                <option value="">Legacy hostel rules</option>
              )}
            </select>
          </label>
        </div>
      )}
      {!block && !hostel.whole_hostel ? (
        <p>No block rules in your assignment.</p>
      ) : (
        <RuleEditor
          key={block?.id ?? "hostel"}
          hostel={hostel}
          block={block}
          legacy={blocks.length > 0 && !block}
        />
      )}
    </>
  );
}

function RuleEditor({
  hostel,
  block,
  legacy,
}: {
  hostel: Hostel;
  block?: { id: string; name: string; active: boolean };
  legacy: boolean;
}) {
  const url = "/location/rules/" + hostel.id;
  const query = block ? "?block_id=" + block.id : "";
  const { data, error } = useData<{ versions: Rule[]; engine: string }>(
    url + query,
  );
  const report = useData<Report>(
    !block && !legacy
      ? "/survey/report?hostel_id=" +
          hostel.id +
          "&margin_m=5&max_accuracy_m=15"
      : null,
  );
  if (!data) return <p>{error ?? "Loading rules…"}</p>;
  const current = data.versions[0];
  return (
    <>
      {legacy && (
        <p>
          Students in this hostel use block rules. These earlier versions are
          kept for review.
        </p>
      )}
      <div className="row">
        <h2>
          {current
            ? (current.enabled ? "Active" : "Suspended") +
              " · Version " +
              current.version
            : "No approved rules"}
        </h2>
        <span>{data.engine}</span>
      </div>
      <Editor
        key={current?.version ?? 0}
        hostel={hostel}
        versions={data.versions}
        url={url}
        query={query}
        area={block ? hostel.name + " / " + block.name : hostel.name}
        editable={!legacy && (block?.active ?? true)}
        report={report.data}
      />
      {report.error && <p role="alert">{report.error}</p>}
    </>
  );
}

function Editor({
  hostel,
  versions,
  url,
  query,
  area,
  editable,
  report,
}: {
  hostel: Hostel;
  versions: Rule[];
  url: string;
  query: string;
  area: string;
  editable: boolean;
  report?: Report;
}) {
  const { admin, done } = useDesk();
  const latest = versions[0];
  const edit = admin && hostel.active && editable;
  const [corners, points] = useState<Draft[]>(
    latest?.polygon.map(draft) ??
      Array.from({ length: 3 }, () => ({ lat: "", lng: "" })),
  );
  const [wifi, setWifi] = useState(latest?.bssids.join("\n") ?? "");
  const [accuracy, setAccuracy] = useState(latest?.max_accuracy_m ?? 15);
  const [age, setAge] = useState(latest?.max_age_s ?? 20);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const aps = wifi.trim().toLowerCase().split(/\s+/).filter(Boolean);
  async function publish(suspend: boolean) {
    const version = latest?.version ?? 0;
    if (
      !window.confirm(
        (suspend
          ? "Suspend location checks for "
          : "Approve these rules immediately for ") +
          area +
          "?",
      )
    )
      return;
    setBusy(true);
    setError("");
    try {
      await post(
        suspend
          ? url +
              "/suspend?version=" +
              version +
              (query ? "&" + query.slice(1) : "")
          : url + query,
        suspend
          ? {}
          : {
              expected_version: version,
              polygon: corners.map((c) => ({
                lat: Number(c.lat),
                lng: Number(c.lng),
              })),
              bssids: aps,
              max_accuracy_m: accuracy,
              max_age_s: age,
            },
      );
      done(suspend ? "Location checks suspended" : "Location rules approved");
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  if (!edit && !latest)
    return (
      <p>
        Checks remain off until a Super Admin approves the boundary and Wi-Fi
        list.
      </p>
    );
  return (
    <form
      className="location"
      onSubmit={(e) => {
        e.preventDefault();
        void publish(false);
      }}
    >
      <section className="card">
        <h2>Building boundary</h2>
        <p>
          Enter 3 to 64 corners in order around the building. The final edge
          closes automatically.
        </p>
        {edit && report && report.corners.length >= 3 && (
          <button
            type="button"
            onClick={() => points(report.corners.map(draft))}
          >
            Use {report.corners.length} survey corners
          </button>
        )}
        <Preview corners={corners} change={edit ? points : undefined} />
        <div className="coords">
          <span>#</span>
          <span>Latitude</span>
          <span>Longitude</span>
        </div>
        {corners.map((p, i) => (
          <div key={i} className="coords">
            <b>{i + 1}</b>
            {(["lat", "lng"] as const).map((k) => (
              <input
                key={k}
                type="number"
                step="any"
                required
                readOnly={!edit}
                aria-label={
                  (k === "lat" ? "Latitude " : "Longitude ") + (i + 1)
                }
                value={p[k]}
                min={k === "lat" ? -85 : -180}
                max={k === "lat" ? 85 : 180}
                onChange={(e) =>
                  points(
                    corners.map((c, j) =>
                      i === j ? { ...p, [k]: e.target.value } : c,
                    ),
                  )
                }
              />
            ))}
            {edit && (
              <button
                type="button"
                disabled={corners.length <= 3}
                aria-label={"Remove corner " + (i + 1)}
                onClick={() => points(corners.filter((_, j) => j !== i))}
              >
                ×
              </button>
            )}
          </div>
        ))}
        {edit && (
          <button
            type="button"
            disabled={corners.length >= 64}
            onClick={() => points([...corners, { lat: "", lng: "" }])}
          >
            Add corner
          </button>
        )}
      </section>
      <div>
        <section className="card">
          <h2>Registered Wi-Fi</h2>
          <label>
            Access point IDs (BSSIDs)
            <textarea
              required
              rows={4}
              readOnly={!edit}
              placeholder="One per line, e.g. 10:22:33:44:55:66"
              value={wifi}
              onChange={(e) => setWifi(e.target.value)}
            />
          </label>
          {edit && !!report?.wifi_access_points.length && (
            <details>
              <summary>Choose from survey</summary>
              {report.wifi_access_points.map((a) => (
                <label key={a.bssid}>
                  <input
                    type="checkbox"
                    checked={aps.includes(a.bssid.toLowerCase())}
                    onChange={(e) =>
                      setWifi(
                        (e.target.checked
                          ? [...aps, a.bssid]
                          : aps.filter((v) => v !== a.bssid.toLowerCase())
                        ).join("\n"),
                      )
                    }
                  />{" "}
                  {a.ssid} · {a.bssid} · {a.inside_samples} inside /{" "}
                  {a.outside_samples} outside
                </label>
              ))}
            </details>
          )}
          <h2>GPS limits</h2>
          <label>
            Maximum uncertainty (metres)
            <input
              type="number"
              required
              min="1"
              max="50"
              readOnly={!edit}
              value={accuracy || ""}
              onChange={(e) => setAccuracy(+e.target.value)}
            />
          </label>
          <label>
            Maximum reading age (seconds)
            <input
              type="number"
              required
              min="5"
              max="60"
              readOnly={!edit}
              value={age || ""}
              onChange={(e) => setAge(+e.target.value)}
            />
          </label>
          <p>
            The entire accuracy circle must fit inside the boundary. Checks do
            not mark attendance.
          </p>
          {error && <p role="alert">{error}</p>}
          <div className="row">
            {edit && (
              <button className="primary" disabled={busy}>
                Approve rules
              </button>
            )}
            {admin && latest?.enabled && (
              <button
                type="button"
                disabled={busy}
                onClick={() => publish(true)}
              >
                Suspend checks
              </button>
            )}
          </div>
        </section>
        {!!versions.length && (
          <section className="card">
            <h2>Recent versions</h2>
            {versions.map((r) => (
              <p key={r.version}>
                v{r.version} · {r.enabled ? "Approved" : "Suspended"} ·{" "}
                {date(r.approved_at)}{" "}
                {edit && (
                  <button
                    type="button"
                    onClick={() => {
                      points(r.polygon.map(draft));
                      setWifi(r.bssids.join("\n"));
                      setAccuracy(r.max_accuracy_m);
                      setAge(r.max_age_s);
                    }}
                  >
                    Load v{r.version}
                  </button>
                )}
              </p>
            ))}
          </section>
        )}
      </div>
    </form>
  );
}
