import { useEffect, useRef, useState } from "react";
import { ApiError, Hostel, api, download } from "./api";

type Summary = {
  samples: number;
  gps_fix_share: number | null;
  median_accuracy_m: number | null;
  accuracy_ok_share: number | null;
  median_first_fix_s: number | null;
  wifi_share: number | null;
  gps_standard_pass_share: number | null;
  gps_strict_pass_share: number | null;
  wifi_or_gps_pass_share: number | null;
};
type Point = {
  id: string;
  place_type: string;
  lat: number;
  lng: number;
  accuracy_m: number | null;
  edge_distance_m: number | null;
  wifi: boolean;
  standard: boolean | null;
  strict: boolean | null;
};
export type Report = {
  has_boundary: boolean;
  findings: string[];
  corners: {
    corner_no: number;
    lat: number;
    lng: number;
    accuracy_m: number | null;
  }[];
  by_place: (Summary & { place_type: string })[];
  inside: Summary;
  outside: Summary;
  wifi_access_points: {
    bssid: string;
    ssid: string | null;
    inside_samples: number;
    outside_samples: number;
  }[];
  points: Point[];
};

const MAPS_KEY = import.meta.env.VITE_GOOGLE_MAPS_KEY as string | undefined;
const pct = (x: number | null) =>
  x === null ? "-" : Math.round(x * 100) + "%";
const num = (x: number | null) => (x === null ? "-" : String(x));
const label = (p: string) => p.replace(/_/g, " ");

let mapsLoading: Promise<void> | null = null;
export function loadGoogleMaps(key: string): Promise<void> {
  if ((window as any).google?.maps) return Promise.resolve();
  if (!mapsLoading) {
    mapsLoading = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src =
        "https://maps.googleapis.com/maps/api/js?key=" +
        encodeURIComponent(key);
      s.async = true;
      s.onload = () => resolve();
      s.onerror = () => reject(new Error("Google Maps failed to load"));
      document.head.appendChild(s);
    });
  }
  return mapsLoading;
}

/** Satellite map: surveyed corners joined as the provisional boundary, each sample drawn as its accuracy circle. */
function SurveyMap({ report }: { report: Report }) {
  const el = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!MAPS_KEY || !el.current) return;
    const all = [...report.corners, ...report.points];
    if (all.length === 0) return;
    let cancelled = false;
    loadGoogleMaps(MAPS_KEY)
      .then(() => {
        if (cancelled || !el.current) return;
        const g = (window as any).google.maps;
        const map = new g.Map(el.current, {
          mapTypeId: "satellite",
          tilt: 0,
          zoom: 19,
          center: all[0],
        });
        const bounds = new g.LatLngBounds();
        all.forEach((p) => bounds.extend({ lat: p.lat, lng: p.lng }));
        map.fitBounds(bounds, 40);
        if (report.corners.length >= 3) {
          new g.Polygon({
            map,
            paths: report.corners.map((c) => ({ lat: c.lat, lng: c.lng })),
            strokeColor: "#ffffff",
            strokeWeight: 2,
            fillColor: "#ffffff",
            fillOpacity: 0.08,
            clickable: false,
          });
        }
        report.corners.forEach(
          (c) =>
            new g.Marker({
              map,
              position: { lat: c.lat, lng: c.lng },
              label: String(c.corner_no),
              title: `Corner ${c.corner_no}`,
            }),
        );
        report.points.forEach((p) => {
          const outside = p.place_type.startsWith("outside");
          // green = inside spot that passes, amber = inside spot that fails, red = outside spot that passes (a problem)
          const passes = p.standard === true;
          const colour = outside
            ? passes
              ? "#e53935"
              : "#9e9e9e"
            : passes
              ? "#43a047"
              : "#ffb300";
          new g.Circle({
            map,
            center: { lat: p.lat, lng: p.lng },
            radius: Math.max(p.accuracy_m ?? 3, 1.5),
            strokeColor: colour,
            strokeWeight: 1.5,
            fillColor: colour,
            fillOpacity: 0.25,
            clickable: false,
          });
        });
      })
      .catch((e) => setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [report]);

  if (!MAPS_KEY) {
    return (
      <p className="muted">
        Add VITE_GOOGLE_MAPS_KEY to admin/.env to see the samples on a Google
        satellite map.
      </p>
    );
  }
  return (
    <>
      {error && <p className="error">{error}</p>}
      <div ref={el} style={{ height: 460, borderRadius: 8 }} />
      <p className="muted">
        Colors reflect GPS only. Wi-Fi is unverified. Circle size = reported GPS
        accuracy. Green: inside spot that passes. Amber: inside spot that fails.
        Red: outside spot that passes. Grey: outside spot correctly rejected.
      </p>
    </>
  );
}

export default function Survey() {
  const [hostels, setHostels] = useState<Hostel[]>([]);
  const [hostelId, setHostelId] = useState("");
  const [margin, setMargin] = useState(8);
  const [accuracy, setAccuracy] = useState(15);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Hostel[]>("/hostels")
      .then((h) => {
        const allowed = h.filter((x) => x.whole_hostel);
        setHostels(allowed);
        if (allowed[0]) setHostelId(allowed[0].id);
        else
          setError(
            "No hostels available. Surveys require whole-hostel access.",
          );
      })
      .catch((e) =>
        setError(e instanceof ApiError ? e.message : "Could not load hostels."),
      );
  }, []);

  const query = `hostel_id=${hostelId}&margin_m=${margin}&max_accuracy_m=${accuracy}`;
  useEffect(() => {
    if (!hostelId) return;
    let current = true;
    setReport(null);
    api<Report>("/survey/report?" + query)
      .then((r) => {
        if (!current) return;
        setReport(r);
        setError("");
      })
      .catch((e) => {
        if (current)
          setError(
            e instanceof ApiError ? e.message : "Could not load the report.",
          );
      });
    return () => {
      current = false;
    };
  }, [query, hostelId]);

  const row = (name: string, s: Summary, strong = false) => (
    <tr key={name} style={strong ? { fontWeight: 600 } : undefined}>
      <td>{name}</td>
      <td>{s.samples}</td>
      <td>{pct(s.gps_fix_share)}</td>
      <td>{num(s.median_accuracy_m)}</td>
      <td>{pct(s.accuracy_ok_share)}</td>
      <td>{num(s.median_first_fix_s)}</td>
      <td>{pct(s.wifi_share)}</td>
      <td>{pct(s.gps_standard_pass_share)}</td>
      <td>{pct(s.gps_strict_pass_share)}</td>
      <td>{pct(s.wifi_or_gps_pass_share)}</td>
    </tr>
  );

  return (
    <>
      <h1>Pilot survey</h1>
      <div className="card row survey">
        <label>
          Hostel
          <select
            value={hostelId}
            onChange={(e) => setHostelId(e.target.value)}
          >
            {hostels.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Margin (m){" "}
          <input
            type="number"
            min={0}
            max={50}
            value={margin}
            style={{ width: 80 }}
            onChange={(e) => setMargin(Number(e.target.value) || 0)}
          />
        </label>
        <label>
          Accuracy limit (m){" "}
          <input
            type="number"
            min={1}
            max={100}
            value={accuracy}
            style={{ width: 80 }}
            onChange={(e) => setAccuracy(Number(e.target.value) || 1)}
          />
        </label>
        <button
          className="btn quiet"
          disabled={!hostelId}
          onClick={() =>
            download("/survey/export.xlsx?" + query, "survey.xlsx").catch(() =>
              setError("Could not download the report."),
            )
          }
        >
          Download Excel
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      {report && (
        <>
          <div className="card">
            <h2>What the survey shows</h2>
            {report.findings.length === 0 && (
              <p className="muted">No findings yet.</p>
            )}
            <ul>
              {report.findings.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </ul>
          </div>
          <div className="card">
            <SurveyMap report={report} />
          </div>
          <div className="card">
            <h2>Results by place</h2>
            <table>
              <thead>
                <tr>
                  <th>Place</th>
                  <th>Samples</th>
                  <th>GPS fix</th>
                  <th>Median accuracy (m)</th>
                  <th>Within limit</th>
                  <th>First fix (s)</th>
                  <th>Observed Wi-Fi</th>
                  <th>GPS Standard</th>
                  <th>GPS Strict</th>
                  <th>Any Wi-Fi or GPS (simulation)</th>
                </tr>
              </thead>
              <tbody>
                {report.by_place.map((p) => row(label(p.place_type), p))}
                {row("All inside", report.inside, true)}
                {row("All outside", report.outside, true)}
              </tbody>
            </table>
            <p className="muted">
              For inside rows a high pass rate is good. For outside rows any
              pass is a person outside the building being accepted.
            </p>
          </div>
          <div className="card">
            <h2>Wi-Fi access points seen</h2>
            <table>
              <thead>
                <tr>
                  <th>BSSID</th>
                  <th>Network name</th>
                  <th>Inside samples</th>
                  <th>Outside samples</th>
                </tr>
              </thead>
              <tbody>
                {report.wifi_access_points.map((a) => (
                  <tr key={a.bssid}>
                    <td>{a.bssid}</td>
                    <td>{a.ssid ?? "-"}</td>
                    <td>{a.inside_samples}</td>
                    <td>{a.outside_samples}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {report.wifi_access_points.length === 0 && (
              <p className="muted">No Wi-Fi recorded yet.</p>
            )}
          </div>
          <div className="card">
            <h2>Building corners (current-location coordinates)</h2>
            <table>
              <thead>
                <tr>
                  <th>Corner</th>
                  <th>Latitude</th>
                  <th>Longitude</th>
                  <th>Accuracy (m)</th>
                </tr>
              </thead>
              <tbody>
                {report.corners.map((c) => (
                  <tr key={c.corner_no}>
                    <td>{c.corner_no}</td>
                    <td>{c.lat.toFixed(6)}</td>
                    <td>{c.lng.toFixed(6)}</td>
                    <td>{num(c.accuracy_m)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!report.has_boundary && (
              <p className="muted">
                Record at least 3 corners in the app to form the boundary.
              </p>
            )}
          </div>
        </>
      )}
    </>
  );
}
