"""Serve recorded DJI SRT telemetry through the Ground Control GPS contract."""

from __future__ import annotations

from flask import Flask, jsonify
import os
import threading
import time

from dji_srt_telemetry import load_srt, sample_at


app = Flask(__name__)
SRT_PATH = os.path.abspath(os.path.expanduser(os.getenv("DJI_SRT_FILE", "")))
BRIDGE_HOST = os.getenv("DJI_SRT_HOST", "127.0.0.1")
BRIDGE_PORT = int(os.getenv("DJI_SRT_PORT", "5003"))
SOURCE_LABEL = f"dji_srt:{SRT_PATH}"

_samples = []
_clock_lock = threading.Lock()
_clock_started_at = time.monotonic()
_clock_offset_s = float(os.getenv("DJI_SRT_START_OFFSET_S", "0"))


def reset_clock(offset_s: float = 0.0) -> None:
    global _clock_started_at, _clock_offset_s
    with _clock_lock:
        _clock_started_at = time.monotonic()
        _clock_offset_s = max(0.0, float(offset_s))


def elapsed_video_s() -> float:
    with _clock_lock:
        return max(0.0, time.monotonic() - _clock_started_at + _clock_offset_s)


@app.get("/health")
def health():
    return jsonify({
        "ok": bool(_samples),
        "source": SOURCE_LABEL,
        "samples": len(_samples),
        "elapsed_s": round(elapsed_video_s(), 3),
    })


@app.get("/gps")
def gps():
    if not _samples:
        return jsonify({
            "ok": False,
            "error": "DJI SRT telemetry is not loaded",
            "source": SOURCE_LABEL,
            "telemetry_source": "dji_srt",
        }), 503

    sample = sample_at(_samples, elapsed_video_s())
    payload = sample.payload(SOURCE_LABEL)
    # The main app uses timestamp to detect stale live links. Keep that value
    # current during replay and preserve the original DJI time separately.
    payload["capture_timestamp"] = payload.get("timestamp")
    payload["timestamp"] = time.time()
    payload["bridge_elapsed_s"] = round(elapsed_video_s(), 3)
    return jsonify(payload)


@app.post("/reset")
def reset():
    reset_clock(0.0)
    return jsonify({"ok": True, "elapsed_s": 0.0, "source": SOURCE_LABEL})


def main() -> None:
    global _samples
    if not SRT_PATH:
        raise SystemExit("Set DJI_SRT_FILE to the DJI .SRT file path")
    if not os.path.isfile(SRT_PATH):
        raise SystemExit(f"DJI SRT file not found: {SRT_PATH}")

    _samples = load_srt(SRT_PATH)
    print(f"[SRT] Loaded {len(_samples)} telemetry samples from {SRT_PATH}")
    print(f"[SRT] Bridge: http://{BRIDGE_HOST}:{BRIDGE_PORT}")
    app.run(host=BRIDGE_HOST, port=BRIDGE_PORT, debug=False, threaded=True)


if __name__ == "__main__":
    main()
