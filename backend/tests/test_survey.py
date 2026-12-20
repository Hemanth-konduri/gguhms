import io

from openpyxl import load_workbook

from app.geo import signed_edge_distance

API = "/api/v1"
# A 40 m x 40 m building near Rajamahendravaram. 1 m is about 0.000009046 deg latitude
# and 0.00000939 deg longitude at this latitude.
LAT0, LNG0 = 17.0, 81.8
M_LAT, M_LNG = 1 / 110_540, 1 / (111_320 * 0.95630)


def at(x_m: float, y_m: float) -> tuple[float, float]:
    return LAT0 + y_m * M_LAT, LNG0 + x_m * M_LNG


SQUARE = [at(0, 0), at(40, 0), at(40, 40), at(0, 40)]


def test_edge_distance():
    assert abs(signed_edge_distance(at(20, 20), SQUARE) - 20) < 0.1
    assert abs(signed_edge_distance(at(5, 20), SQUARE) - 5) < 0.1
    assert abs(signed_edge_distance(at(-10, 20), SQUARE) + 10) < 0.1
    assert abs(signed_edge_distance(at(50, 50), SQUARE) + 14.14) < 0.1


def sample(hostel_id, place, x, y, acc=6.0, wifi=None, corner=None, n=5):
    lat, lng = at(x, y)
    return {
        "hostel_id": hostel_id, "place_type": place, "corner_no": corner, "floor": 0,
        "platform": "android", "model": "Test Phone", "first_fix_ms": 4000,
        "wifi_connected": wifi is not None, "wifi_ssid": '"GGU-Hostel"' if wifi else None, "wifi_bssid": wifi,
        "readings": [{"lat": lat, "lng": lng, "accuracy_m": acc, "is_mock": False} for _ in range(n)],
    }


def record(client, headers, body):
    r = client.post(f"{API}/survey/samples", headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_survey_report(client, world):
    wa, hid = world["wa"], world["a"]["id"]
    # wardens can only survey their own hostel
    assert client.post(f"{API}/survey/samples", headers=world["wb"],
                       json=sample(hid, "room", 20, 20)).status_code == 403
    # a corner needs a number
    assert client.post(f"{API}/survey/samples", headers=wa,
                       json=sample(hid, "corner", 0, 0)).status_code == 400

    for i, (x, y) in enumerate([(0, 0), (40, 0), (40, 40), (0, 40)], start=1):
        record(client, wa, sample(hid, "corner", x, y, acc=4, corner=i))

    record(client, wa, sample(hid, "courtyard", 20, 20, acc=6, wifi="AA:BB:CC:00:00:01"))  # standard + strict
    record(client, wa, sample(hid, "room", 10, 20, acc=12, wifi="AA:BB:CC:00:00:01"))      # standard, not strict
    record(client, wa, sample(hid, "room", 4, 20, acc=9))                                  # inside margin: fails GPS
    record(client, wa, sample(hid, "room", 20, 20, acc=25, wifi="aa:bb:cc:00:00:02"))      # accuracy too poor
    record(client, wa, {**sample(hid, "corridor", 20, 20, n=0), "first_fix_ms": None})     # no GPS fix at all
    record(client, wa, sample(hid, "outside_5m", -5, 20, acc=8, wifi="AA:BB:CC:00:00:01")) # outside, still on Wi-Fi
    record(client, wa, sample(hid, "outside_20m", -20, 20, acc=5))

    rep = client.get(f"{API}/survey/report", headers=wa, params={"hostel_id": hid}).json()
    assert rep["has_boundary"] and len(rep["corners"]) == 4
    ins, outs = rep["inside"], rep["outside"]
    assert ins["samples"] == 5 and outs["samples"] == 2
    assert ins["gps_fix_share"] == 0.8
    assert ins["gps_standard_pass_share"] == 0.4   # 2 of 5
    assert ins["gps_strict_pass_share"] == 0.2     # 1 of 5
    assert ins["wifi_share"] == 0.6                # 3 of 5
    assert ins["wifi_or_gps_pass_share"] == 0.6    # the two GPS passes are also on Wi-Fi, plus the poor-accuracy room
    assert outs["gps_standard_pass_share"] == 0.0
    assert outs["wifi_share"] == 0.5
    aps = {a["bssid"]: a for a in rep["wifi_access_points"]}
    assert aps["aa:bb:cc:00:00:01"] == {"bssid": "aa:bb:cc:00:00:01", "ssid": "GGU-Hostel",
                                        "inside_samples": 2, "outside_samples": 1}
    assert any("Strict" in f for f in rep["findings"])

    # a smaller margin lets the room 4 m from the wall pass
    rep2 = client.get(f"{API}/survey/report", headers=wa, params={"hostel_id": hid, "margin_m": 3}).json()
    assert rep2["inside"]["gps_standard_pass_share"] == 0.6

    # other hostel's warden cannot read it
    assert client.get(f"{API}/survey/report", headers=world["wb"], params={"hostel_id": hid}).status_code == 403

    r = client.get(f"{API}/survey/export.xlsx", headers=wa, params={"hostel_id": hid})
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Summary", "Wi-Fi access points", "Corners", "Samples"]
    assert wb["Samples"].max_row == 12  # header + 11 samples

    # delete a mistaken sample
    sid = client.get(f"{API}/survey/samples", headers=wa, params={"hostel_id": hid}).json()[0]["id"]
    assert client.delete(f"{API}/survey/samples/{sid}", headers=wa).status_code == 200
    assert len(client.get(f"{API}/survey/samples", headers=wa, params={"hostel_id": hid}).json()) == 10


def test_report_without_corners(client, world):
    wa, hid = world["wa"], world["a"]["id"]
    record(client, wa, sample(hid, "room", 20, 20))
    rep = client.get(f"{API}/survey/report", headers=wa, params={"hostel_id": hid}).json()
    assert rep["has_boundary"] is False and rep["inside"]["gps_standard_pass_share"] is None
    assert any("corners" in f for f in rep["findings"])
