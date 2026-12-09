"""Run the existing Ground Control app with a DJI SRT telemetry bridge."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from urllib.request import urlopen


ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SRT = os.path.expanduser("~/Downloads/DJI_20260225181959_0138_D.SRT")
BRIDGE_URL = "http://127.0.0.1:5003"


def wait_for_bridge(timeout_s: float = 8.0) -> None:
    deadline = time.monotonic() + timeout_s
    last_error = None
    while time.monotonic() < deadline:
        try:
            with urlopen(f"{BRIDGE_URL}/health", timeout=0.5) as response:
                if response.status == 200:
                    return
        except Exception as error:
            last_error = error
        time.sleep(0.1)
    raise RuntimeError(f"SRT bridge did not start: {last_error}")


def stop_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def main() -> int:
    srt_path = os.path.abspath(os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRT))
    if not os.path.isfile(srt_path):
        print(f"SRT file not found: {srt_path}", file=sys.stderr)
        return 2

    environment = os.environ.copy()
    environment["DJI_SRT_FILE"] = srt_path
    environment["GPS_SOURCE_MODE"] = "jetson_http"
    environment["GPS_SOURCE_URL"] = f"{BRIDGE_URL}/gps"
    environment["LOCAL_GPS_BRIDGE"] = "0"

    bridge = subprocess.Popen([sys.executable, "dji_srt_bridge.py"], cwd=ROOT, env=environment)
    app_process = None
    try:
        wait_for_bridge()
        print(f"[SRT] Using: {srt_path}")
        print("[SRT] Telemetry: http://127.0.0.1:5003/gps")
        print("[APP] Website: http://127.0.0.1:5001")
        app_process = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=environment)

        def stop_all(_signum, _frame):
            stop_process(app_process)
            stop_process(bridge)

        signal.signal(signal.SIGINT, stop_all)
        signal.signal(signal.SIGTERM, stop_all)
        return app_process.wait()
    finally:
        stop_process(app_process)
        stop_process(bridge)


if __name__ == "__main__":
    raise SystemExit(main())
