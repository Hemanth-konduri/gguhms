"""Run explicitly with pytest tests/mobile_acceptance.py against a disposable database."""

import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import uvicorn

from app.main import app


def test_flutter_client(world, client, admin):
    from .test_location import policy

    hostel_id = world["a"]["id"]
    block = client.post(
        f"/api/v1/hostels/{hostel_id}/blocks", headers=admin, json={"code": "A", "name": "Test block"}
    )
    assert block.status_code == 201
    url = f"/api/v1/location/rules/{hostel_id}?block_id={block.json()['id']}"
    assert client.post(url, headers=admin, json=policy()).status_code == 201
    flutter = shutil.which("flutter")
    assert flutter, "Install Flutter and run flutter pub get in mobile first"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", ws="none"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            subprocess.run(
                [
                    flutter,
                    "--no-version-check",
                    "test",
                    "--no-pub",
                    "--reporter",
                    "expanded",
                    f"--dart-define=API_URL=http://127.0.0.1:{port}/api/v1",
                    "test/mobile_api.dart",
                ],
                cwd=Path(__file__).resolve().parents[2] / "mobile",
                check=True,
                timeout=180,
            )
        finally:
            server.should_exit = True
            thread.join(timeout=10)
