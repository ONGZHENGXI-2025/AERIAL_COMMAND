import numpy as np
from sklearn.cluster import DBSCAN
import random
from flask import Flask, Response, jsonify, send_from_directory, send_file, request, render_template, render_template
import cv2
import os
from ultralytics import YOLO
import time
import config
import importlib
import json
import threading
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
from urllib.parse import quote, urlsplit, urlunsplit
try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
import math
from collections import deque
from datetime import datetime, timezone
import ssl

try:
    _create_unverified_https_context = ssl._create_unverified_context
except AttributeError:
    pass
else:
    ssl._create_default_https_context = _create_unverified_https_context
from config import CAMERA_STREAM
from victim_geo import geolocate_pixel_on_ground

try:
    from flask_sock import Sock
except ImportError:
    Sock = None


app = Flask(__name__)
GLOBAL_LAST_CLUSTER_META = None
sock = Sock(app) if Sock is not None else None
SOCK_AVAILABLE = sock is not None

DETECTION_MODE_BALLOON = "balloon"
DETECTION_MODE_PEOPLE_ONLINE = "people_online"
DETECTION_MODE_LABELS = {
    DETECTION_MODE_BALLOON: "Balloon Detection (Local)",
    DETECTION_MODE_PEOPLE_ONLINE: "People Detection (Online)",
}
_detection_mode_lock = threading.Lock()
_active_detection_mode = DETECTION_MODE_PEOPLE_ONLINE
_model_cache_lock = threading.Lock()
_yolo_model_cache = {}

_vision_filter_lock = threading.Lock()
_active_vision_filter = "normal"

def get_active_vision_filter():
    with _vision_filter_lock:
        return _active_vision_filter

def set_active_vision_filter(mode):
    global _active_vision_filter
    with _vision_filter_lock:
        _active_vision_filter = mode if mode in ["normal", "thermal"] else "normal"
    return _active_vision_filter

_thermal_lock = threading.Lock()
_latest_thermal_frame = None


def _parse_bool(value, default=False):
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def normalize_detection_mode(value):
    raw = str(value or "").strip().lower()
    if raw in {"people", "person", DETECTION_MODE_PEOPLE_ONLINE}:
        return DETECTION_MODE_PEOPLE_ONLINE
    if raw in {"balloon", DETECTION_MODE_BALLOON}:
        return DETECTION_MODE_BALLOON
    return DETECTION_MODE_BALLOON


def get_default_detection_mode():
    importlib.reload(config)
    configured = getattr(config, "YOLO_DETECTION_MODE", DETECTION_MODE_BALLOON)
    return normalize_detection_mode(configured)


def get_active_detection_mode():
    with _detection_mode_lock:
        return _active_detection_mode


def set_active_detection_mode(mode):
    global _active_detection_mode
    normalized = normalize_detection_mode(mode)
    with _detection_mode_lock:
        _active_detection_mode = normalized
    return normalized


def get_detection_mode_details(mode=None):
    active = normalize_detection_mode(mode or get_active_detection_mode())
    options = [
        {"id": DETECTION_MODE_PEOPLE_ONLINE, "label": DETECTION_MODE_LABELS[DETECTION_MODE_PEOPLE_ONLINE]},
        {"id": DETECTION_MODE_BALLOON, "label": DETECTION_MODE_LABELS[DETECTION_MODE_BALLOON]},
    ]
    return {
        "mode": active,
        "label": DETECTION_MODE_LABELS.get(active, active),
        "options": options,
    }


def get_model_path_for_mode(mode):
    importlib.reload(config)
    normalized = normalize_detection_mode(mode)
    if normalized == DETECTION_MODE_PEOPLE_ONLINE:
        return str(getattr(config, "YOLO_PEOPLE_MODEL_PATH", "yolov8n.pt") or "yolov8n.pt").strip()
    return str(getattr(config, "YOLO_BALLOON_MODEL_PATH", "weights.pt") or "weights.pt").strip()


def get_yolo_model_for_mode(mode):
    model_path = get_model_path_for_mode(mode)
    with _model_cache_lock:
        if model_path in _yolo_model_cache:
            return _yolo_model_cache[model_path]
        loaded = YOLO(model_path)
        _yolo_model_cache[model_path] = loaded
        return loaded


def get_server_bind_settings():
    importlib.reload(config)
    host = str(getattr(config, "APP_HOST", os.getenv("APP_HOST", "0.0.0.0"))).strip() or "0.0.0.0"

    port_raw = getattr(config, "APP_PORT", os.getenv("APP_PORT", "5000"))
    try:
        port = int(port_raw)
    except (TypeError, ValueError):
        port = 5000

    debug_default = bool(getattr(config, "APP_DEBUG", False))
    debug = _parse_bool(os.getenv("APP_DEBUG", debug_default), default=debug_default)
    return host, port, debug

# --- Jetson Nano live stream with YOLOv8 ---
JETSON_STREAM_URL = CAMERA_STREAM
set_active_detection_mode(get_default_detection_mode())
YOLO_LIVE_MODEL = get_yolo_model_for_mode(get_active_detection_mode())
latest_stream_frame = None
latest_stream_source = None
latest_stream_time_msec = 0.0
captured_time_msec = 0.0

# ---------------------------------------------------------------------------
# Background AI thread shared state
# Stream reader thread posts raw frames here; AI worker reads, infers, posts
# results back. Both sides hold their lock only for the brief frame swap.
# ---------------------------------------------------------------------------
_ai_raw_frame = None
_ai_raw_lock = threading.Lock()
_ai_result = {"boxes": [], "centroids": [], "count": 0, "clusters": 0}
_ai_result_lock = threading.Lock()


def get_jetson_stream_url():
    # Reload config so env-var changes are picked up without restart.
    importlib.reload(config)
    return config.CAMERA_STREAM


def get_live_stream_label():
    importlib.reload(config)
    mode = getattr(config, "VIDEO_SOURCE_MODE", "jetson_http")
    if mode == "unirc_rtsp":
        return "UniRC 7 Series (Live)"
    if mode == "rtsp_direct":
        return "RTSP Direct (Live)"
    return "Jetson Nano (Live)"


def _dedupe_keep_order(items):
    seen = set()
    output = []
    for item in items:
        value = str(item or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        output.append(value)
    return output


def _normalize_rtsp_candidate(base_split, candidate):
    raw = str(candidate or "").strip()
    if not raw:
        return ""
    if raw.startswith("rtsp://"):
        return raw
    if not base_split.scheme or not base_split.netloc:
        return ""
    if raw.startswith("/"):
        path_query = raw
    else:
        path_query = f"/{raw}"

    if "?" in path_query:
        path, query = path_query.split("?", 1)
    else:
        path, query = path_query, ""
    return urlunsplit((base_split.scheme, base_split.netloc, path, query, ""))


def build_unirc_rtsp_candidates(base_url):
    importlib.reload(config)
    base = str(base_url or "").strip()
    if not base:
        return []

    split_base = urlsplit(base)
    env_candidates = str(getattr(config, "UNIRC_RTSP_CANDIDATES", "") or "").strip()
    user_candidates = [c.strip() for c in env_candidates.split(",") if c.strip()]

    common_paths = [
        "/video1",
        "/video0",
        "/live",
        "/live0",
        "/live1",
        "/stream1",
        "/stream0",
        "/h264/ch1/main/av_stream",
        "/h264/ch01/main/av_stream",
    ]

    expanded = [base]
    for candidate in user_candidates + common_paths:
        normalized = _normalize_rtsp_candidate(split_base, candidate)
        if normalized:
            expanded.append(normalized)
    return _dedupe_keep_order(expanded)


def get_live_stream_candidates():
    importlib.reload(config)
    stream_url = str(get_jetson_stream_url() or "").strip()
    mode = getattr(config, "VIDEO_SOURCE_MODE", "jetson_http")
    if mode == "unirc_rtsp":
        candidates = build_unirc_rtsp_candidates(stream_url)
        return candidates if candidates else [stream_url]
    return [stream_url]


def get_rtsp_transport():
    importlib.reload(config)
    value = str(getattr(config, "UNIRC_RTSP_TRANSPORT", "tcp") or "tcp").strip().lower()
    if value in {"tcp", "udp", "http"}:
        return value
    return "tcp"


def live_stream_ai_enabled():
    # Keep this lightweight because it is called in hot loops.
    raw = str(getattr(config, "LIVE_STREAM_ENABLE_AI", "auto") or "auto").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    mode = str(getattr(config, "VIDEO_SOURCE_MODE", "jetson_http") or "jetson_http").strip().lower()
    # UniRC RTSP defaults to raw passthrough so the feed stays smooth in realtime.
    return mode != "unirc_rtsp"


def get_live_stream_reconnect_delay_s():
    importlib.reload(config)
    try:
        value = float(getattr(config, "LIVE_STREAM_RECONNECT_DELAY_S", 0.8))
    except (TypeError, ValueError):
        value = 0.8
    return max(0.1, value)


def get_live_stream_read_retry_limit():
    importlib.reload(config)
    try:
        value = int(getattr(config, "LIVE_STREAM_READ_RETRY_LIMIT", 45))
    except (TypeError, ValueError):
        value = 45
    return max(5, value)


def get_live_stream_open_timeout_ms():
    importlib.reload(config)
    try:
        value = int(getattr(config, "LIVE_STREAM_OPEN_TIMEOUT_MS", 5000))
    except (TypeError, ValueError):
        value = 5000
    return max(500, value)


def get_live_stream_read_timeout_ms():
    importlib.reload(config)
    try:
        value = int(getattr(config, "LIVE_STREAM_READ_TIMEOUT_MS", 3000))
    except (TypeError, ValueError):
        value = 3000
    return max(500, value)


def get_live_stream_probe_attempts():
    importlib.reload(config)
    try:
        value = int(getattr(config, "LIVE_STREAM_PROBE_ATTEMPTS", 80))
    except (TypeError, ValueError):
        value = 80
    return max(10, value)


def get_live_stream_probe_sleep_s():
    importlib.reload(config)
    try:
        value = float(getattr(config, "LIVE_STREAM_PROBE_SLEEP_S", 0.05))
    except (TypeError, ValueError):
        value = 0.05
    return max(0.005, value)


def get_yolo_frame_skip():
    try:
        value = int(getattr(config, "YOLO_FRAME_SKIP", 3))
    except (TypeError, ValueError):
        value = 3
    return max(1, value)


def get_yolo_live_conf():
    try:
        value = float(getattr(config, "YOLO_LIVE_CONF", 0.25))
    except (TypeError, ValueError):
        value = 0.25
    return min(0.95, max(0.05, value))


def get_yolo_detection_conf(mode):
    normalized_mode = normalize_detection_mode(mode)
    if normalized_mode == DETECTION_MODE_PEOPLE_ONLINE:
        try:
            value = float(getattr(config, "YOLO_PEOPLE_CONF", 0.55))
        except (TypeError, ValueError):
            value = 0.55
        return min(0.99, max(0.10, value))
    return get_yolo_live_conf()


def resolve_yolo_target_class_name(model_names, wanted_name=None):
    wanted = str(wanted_name if wanted_name is not None else getattr(config, "YOLO_TARGET_CLASS", "") or "").strip().lower()
    if not wanted:
        return None

    normalized = {}
    for _, raw_name in (model_names or {}).items():
        name = str(raw_name or "").strip()
        if name:
            normalized[name.lower()] = name

    return normalized.get(wanted)


def get_mode_target_class_name(model_names, mode):
    normalized_mode = normalize_detection_mode(mode)
    if normalized_mode == DETECTION_MODE_PEOPLE_ONLINE:
        # Force person-only for the online general model.
        return resolve_yolo_target_class_name(model_names, wanted_name="person")
    return resolve_yolo_target_class_name(model_names)


def _is_valid_detection_box(x1, y1, x2, y2):
    """Return False for boxes that look like line/noise false positives.

    Checks:
      - Minimum area: too-small boxes are line-edge noise.
      - Aspect ratio: balloons are roughly circular; elongated boxes are lines.
    """
    w = max(1, x2 - x1)
    h = max(1, y2 - y1)
    area = w * h

    try:
        min_area = int(getattr(config, "YOLO_MIN_BOX_AREA", 400))
        min_aspect = float(getattr(config, "YOLO_MIN_ASPECT", 0.35))
        max_aspect = float(getattr(config, "YOLO_MAX_ASPECT", 2.8))
    except (TypeError, ValueError):
        min_area, min_aspect, max_aspect = 400, 0.35, 2.8

    if area < min_area:
        return False

    aspect = w / h
    if min_aspect > 0 and aspect < min_aspect:
        return False
    if max_aspect < 999 and aspect > max_aspect:
        return False

    return True


def is_valid_detection_for_mode(x1, y1, x2, y2, mode, frame_w=None, frame_h=None):
    normalized_mode = normalize_detection_mode(mode)
    if normalized_mode == DETECTION_MODE_PEOPLE_ONLINE:
        w = max(1, x2 - x1)
        h = max(1, y2 - y1)
        area = w * h
        try:
            min_area = int(getattr(config, "YOLO_PEOPLE_MIN_BOX_AREA", 900))
            min_h_w_ratio = float(getattr(config, "YOLO_PEOPLE_MIN_HEIGHT_WIDTH_RATIO", 1.05))
            max_area_ratio = float(getattr(config, "YOLO_PEOPLE_MAX_BOX_AREA_RATIO", 0.45))
        except (TypeError, ValueError):
            min_area = 900
            min_h_w_ratio = 1.05
            max_area_ratio = 0.45

        if area < min_area:
            return False
        # if (h / float(w)) < min_h_w_ratio:
        #     return False
        if frame_w is not None and frame_h is not None:
            frame_area = max(1.0, float(frame_w) * float(frame_h))
            if (area / frame_area) > max_area_ratio:
                return False
        return True
    return _is_valid_detection_box(x1, y1, x2, y2)


def get_yolo_infer_max_dim():
    try:
        value = int(getattr(config, "YOLO_INFER_MAX_DIM", 832))
    except (TypeError, ValueError):
        value = 832
    return max(320, min(1920, value))


def get_live_stream_target_fps():
    try:
        value = float(getattr(config, "LIVE_STREAM_TARGET_FPS", 12.0))
    except (TypeError, ValueError):
        value = 12.0
    return max(5.0, min(30.0, value))


def get_live_stream_jpeg_quality():
    try:
        value = int(getattr(config, "LIVE_STREAM_JPEG_QUALITY", 70))
    except (TypeError, ValueError):
        value = 70
    return max(45, min(90, value))


def get_live_stream_max_width():
    try:
        value = int(getattr(config, "LIVE_STREAM_MAX_WIDTH", 960))
    except (TypeError, ValueError):
        value = 960
    return max(320, min(2560, value))


def open_capture_with_probe(url):
    source = str(url or "").strip()
    if not source:
        return None, None

    open_timeout_ms = get_live_stream_open_timeout_ms()
    read_timeout_ms = get_live_stream_read_timeout_ms()
    probe_attempts = get_live_stream_probe_attempts()
    probe_sleep_s = get_live_stream_probe_sleep_s()

    if source.startswith("rtsp://"):
        # Keep FFMPEG in low-latency TCP mode and set socket timeout for unstable links.
        socket_timeout_us = max(1_000_000, read_timeout_ms * 1000)
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
            f"rtsp_transport;{get_rtsp_transport()}|stimeout;{socket_timeout_us}|fflags;nobuffer"
        )

    cap = None
    if hasattr(cv2, "CAP_PROP_OPEN_TIMEOUT_MSEC") and hasattr(cv2, "CAP_PROP_READ_TIMEOUT_MSEC"):
        try:
            cap = cv2.VideoCapture(
                source,
                cv2.CAP_FFMPEG,
                [
                    cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                    open_timeout_ms,
                    cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                    read_timeout_ms,
                ],
            )
        except Exception:
            cap = None

    if cap is None:
        cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        cap.release()
        return None, None

    if hasattr(cv2, "CAP_PROP_OPEN_TIMEOUT_MSEC"):
        cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, open_timeout_ms)
    if hasattr(cv2, "CAP_PROP_READ_TIMEOUT_MSEC"):
        cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, read_timeout_ms)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    for _ in range(probe_attempts):
        ok, frame = cap.read()
        if ok and frame is not None:
            return cap, frame
        time.sleep(probe_sleep_s)

    cap.release()
    return None, None


def open_best_live_capture():
    candidates = get_live_stream_candidates()
    for source in candidates:
        print(f"[STREAM] Trying URL: {source}")
        cap, first_frame = open_capture_with_probe(source)
        if cap is not None and first_frame is not None:
            print(f"[STREAM] Connected URL: {source}")
            return cap, first_frame, source, candidates
    return None, None, None, candidates


def render_stream_error_frame(lines, width=1280, height=720):
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.putText(
        frame,
        "Live stream unavailable",
        (48, 88),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.2,
        (30, 180, 255),
        3,
        cv2.LINE_AA,
    )
    y = 150
    for line in lines:
        cv2.putText(
            frame,
            str(line),
            (48, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (220, 220, 220),
            2,
            cv2.LINE_AA,
        )
        y += 36
        if y > height - 40:
            break
    return frame


def get_gps_source():
    importlib.reload(config)
    return getattr(config, "GPS_SOURCE_MODE", "disabled"), getattr(config, "GPS_SOURCE_URL", "")


def get_mapbox_access_token():
    importlib.reload(config)
    return str(getattr(config, "MAPBOX_ACCESS_TOKEN", os.getenv("MAPBOX_ACCESS_TOKEN", "")) or "").strip()


def get_templates_dir():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")


def serve_template_file(filename):
    template_path = os.path.join(get_templates_dir(), filename)
    if not os.path.exists(template_path):
        return jsonify({
            "ok": False,
            "error": f"Template not found: {filename}",
            "path": template_path,
        }), 500
    return send_file(template_path)


def get_supabase_settings():
    importlib.reload(config)
    return {
        "url": str(getattr(config, "SUPABASE_URL", "") or "").strip().rstrip("/"),
        "api_key": str(getattr(config, "SUPABASE_API_KEY", "") or "").strip(),
        "missions_table": str(getattr(config, "SUPABASE_MISSIONS_TABLE", "missions") or "missions").strip(),
        "messages_table": str(getattr(config, "SUPABASE_MESSAGES_TABLE", "team_messages") or "team_messages").strip(),
        "images_bucket": str(getattr(config, "SUPABASE_IMAGES_BUCKET", "clustered-images") or "clustered-images").strip(),
        "waypoints_bucket": str(getattr(config, "SUPABASE_WAYPOINTS_BUCKET", "waypoint-files") or "waypoint-files").strip(),
        "rescue_teams_table": str(getattr(config, "SUPABASE_RESCUE_TEAMS_TABLE", "rescue_teams") or "rescue_teams").strip(),
        "rescue_groups_table": str(getattr(config, "SUPABASE_RESCUE_GROUPS_TABLE", "rescue_groups") or "rescue_groups").strip(),
    }


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


def supabase_enabled():
    s = get_supabase_settings()
    return bool(s["url"] and s["api_key"])


def supabase_request(method, path, body=None, content_type="application/json", extra_headers=None):
    s = get_supabase_settings()
    if not s["url"] or not s["api_key"]:
        raise RuntimeError("Supabase is not configured")

    url = f"{s['url']}{path}"
    headers = {
        "apikey": s["api_key"],
    }

    # Supabase storage and PostgREST both accept Bearer auth.
    # Always attach Authorization when a key is available unless explicitly overridden.
    bearer_override = str(getattr(config, "SUPABASE_AUTH_BEARER", "") or "").strip()
    if bearer_override:
        headers["Authorization"] = f"Bearer {bearer_override}"
    elif s["api_key"]:
        headers["Authorization"] = f"Bearer {s['api_key']}"

    if content_type:
        headers["Content-Type"] = content_type
    if extra_headers:
        headers.update(extra_headers)

    req = Request(url, data=body, headers=headers, method=method)
    with urlopen(req, timeout=10.0) as resp:
        raw = resp.read()
        if not raw:
            return None
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "application/json" in ctype:
            return json.loads(raw.decode("utf-8"))
        return raw.decode("utf-8", errors="ignore")


def format_http_error(e):
    detail = ""
    try:
        detail = e.read().decode("utf-8", errors="ignore")
    except Exception:
        detail = ""
    if detail:
        return f"HTTP {e.code} {e.reason} | {detail[:320]}"
    return f"HTTP {e.code} {e.reason}"


def list_storage_buckets_from_supabase():
    data = supabase_request("GET", "/storage/v1/bucket")
    return data if isinstance(data, list) else []


def _normalize_bucket_key(name):
    raw = str(name or "")
    return "".join(ch.lower() for ch in raw if ch.isalnum())


def resolve_storage_bucket_name(configured_name):
    configured = str(configured_name or "").strip()
    if not configured:
        raise RuntimeError("Storage bucket name is empty")

    buckets = list_storage_buckets_from_supabase()
    if not buckets:
        return configured

    bucket_ids = [str(b.get("id") or "").strip() for b in buckets if isinstance(b, dict)]
    if configured in bucket_ids:
        return configured

    lc_map = {bid.lower(): bid for bid in bucket_ids}
    if configured.lower() in lc_map:
        return lc_map[configured.lower()]

    norm_target = _normalize_bucket_key(configured)
    for bid in bucket_ids:
        if _normalize_bucket_key(bid) == norm_target:
            return bid

    return configured


def upload_bytes_to_supabase(bucket, object_name, payload, content_type):
    resolved_bucket = resolve_storage_bucket_name(bucket)
    quoted_object = quote(object_name, safe="/-_.")
    path = f"/storage/v1/object/{resolved_bucket}/{quoted_object}"

    # Storage gateways can vary by project configuration. Retry with a small
    # matrix of methods/headers for robust cross-version compatibility.
    attempts = [
        ("POST", {"x-upsert": "true"}),
        ("PUT", {"x-upsert": "true"}),
        ("POST", None),
    ]

    last_error = None
    for method, hdrs in attempts:
        try:
            supabase_request(
                method,
                path,
                body=payload,
                content_type=content_type,
                extra_headers=hdrs,
            )
            last_error = None
            break
        except HTTPError as e:
            last_error = e
            # Retry on common storage gateway mismatches/conflicts.
            if e.code in (400, 409):
                continue
            raise RuntimeError(format_http_error(e))

    if last_error is not None:
        raise RuntimeError(format_http_error(last_error))

    s = get_supabase_settings()
    return f"{s['url']}/storage/v1/object/public/{resolved_bucket}/{quoted_object}"


def list_missions_from_supabase(limit=50):
    s = get_supabase_settings()
    path = (
        f"/rest/v1/{s['missions_table']}"
        "?select=id,created_at,source_filename,clustered_image_url,waypoint_file_url,waypoint_content,telemetry,cluster_summary"
        f"&order=created_at.desc&limit={int(limit)}"
    )
    data = supabase_request("GET", path)
    return data if isinstance(data, list) else []


def list_rescue_groups_from_supabase(limit=300):
    s = get_supabase_settings()
    path = (
        f"/rest/v1/{s['rescue_groups_table']}"
        "?select=group_id,latitude,longitude,victim_count,status,assigned_team,mission_id,updated_at"
        f"&order=updated_at.desc&limit={int(limit)}"
    )
    data = supabase_request("GET", path)
    return data if isinstance(data, list) else []


def list_rescue_teams_from_supabase(limit=200):
    s = get_supabase_settings()
    path = (
        f"/rest/v1/{s['rescue_teams_table']}"
        "?select=team_id,team_name,latitude,longitude,status,current_group,updated_at"
        f"&order=updated_at.desc&limit={int(limit)}"
    )
    data = supabase_request("GET", path)
    return data if isinstance(data, list) else []


def upsert_rescue_team_supabase(team_id, team_name, latitude, longitude, status="active", current_group=None):
    s = get_supabase_settings()
    payload = {
        "team_id": str(team_id).strip(),
        "team_name": str(team_name or team_id).strip(),
        "latitude": float(latitude),
        "longitude": float(longitude),
        "status": str(status or "active").strip(),
        "current_group": current_group,
        "updated_at": utc_now_iso(),
    }
    rows = supabase_request(
        "POST",
        f"/rest/v1/{s['rescue_teams_table']}?on_conflict=team_id",
        body=json.dumps(payload).encode("utf-8"),
        content_type="application/json",
        extra_headers={
            "Prefer": "resolution=merge-duplicates,return=representation"
        },
    )
    return rows[0] if isinstance(rows, list) and rows else payload


def get_rescue_group_by_id(group_id):
    s = get_supabase_settings()
    gid = quote(str(group_id or "").strip(), safe="")
    if not gid:
        return None
    path = (
        f"/rest/v1/{s['rescue_groups_table']}"
        "?select=group_id,latitude,longitude,victim_count,status,assigned_team,mission_id,updated_at"
        f"&group_id=eq.{gid}&limit=1"
    )
    rows = supabase_request("GET", path)
    return rows[0] if isinstance(rows, list) and rows else None


def patch_rescue_group_with_lock(group_id, expected_updated_at, patch_payload):
    s = get_supabase_settings()
    gid = quote(str(group_id or "").strip(), safe="")
    if not gid:
        return None
    if expected_updated_at:
        lock_value = quote(str(expected_updated_at), safe="")
        lock_filter = f"&updated_at=eq.{lock_value}"
    else:
        lock_filter = "&updated_at=is.null"

    rows = supabase_request(
        "PATCH",
        f"/rest/v1/{s['rescue_groups_table']}?group_id=eq.{gid}{lock_filter}",
        body=json.dumps(patch_payload).encode("utf-8"),
        content_type="application/json",
        extra_headers={"Prefer": "return=representation"},
    )
    return rows[0] if isinstance(rows, list) and rows else None


def claim_rescue_group_supabase(group_id, team_id):
    row = get_rescue_group_by_id(group_id)
    if not row:
        return {"ok": False, "error": "Group not found", "code": 404}

    status = str(row.get("status") or "unassigned").strip().lower()
    assigned_team = str(row.get("assigned_team") or "").strip()
    team_id = str(team_id or "").strip()

    if status in {"completed", "rescued"}:
        return {"ok": False, "error": "Group already completed", "code": 409}

    if assigned_team and assigned_team != team_id:
        return {
            "ok": False,
            "error": f"Group already assigned to {assigned_team}",
            "code": 409,
            "group": row,
        }

    next_payload = {
        "assigned_team": team_id,
        "status": "in_progress",
        "updated_at": utc_now_iso(),
    }
    updated = patch_rescue_group_with_lock(row.get("group_id"), row.get("updated_at"), next_payload)
    if not updated:
        return {
            "ok": False,
            "error": "Group state changed by another team. Please refresh.",
            "code": 409,
        }

    return {"ok": True, "group": updated}


def update_rescue_group_status_supabase(group_id, team_id, status):
    row = get_rescue_group_by_id(group_id)
    if not row:
        return {"ok": False, "error": "Group not found", "code": 404}

    team_id = str(team_id or "").strip()
    assigned_team = str(row.get("assigned_team") or "").strip()
    if assigned_team and assigned_team != team_id:
        return {
            "ok": False,
            "error": f"Only assigned team ({assigned_team}) can update this group",
            "code": 403,
        }

    normalized_status = str(status or "").strip().lower()
    if normalized_status not in {"unassigned", "assigned", "in_progress", "completed", "rescued"}:
        return {"ok": False, "error": "Invalid status", "code": 400}

    payload = {
        "status": normalized_status,
        "updated_at": utc_now_iso(),
    }
    if normalized_status in {"unassigned"}:
        payload["assigned_team"] = None

    updated = patch_rescue_group_with_lock(row.get("group_id"), row.get("updated_at"), payload)
    if not updated:
        return {
            "ok": False,
            "error": "Group state changed by another team. Please refresh.",
            "code": 409,
        }
    return {"ok": True, "group": updated}


def import_groups_from_mission_to_rescue(mission_row):
    s = get_supabase_settings()
    summary = mission_row.get("cluster_summary") or {}
    coords = summary.get("group_coordinates") if isinstance(summary, dict) else None
    if not isinstance(coords, list) or not coords:
        return 0

    now_iso = utc_now_iso()
    payload_rows = []
    mission_id = mission_row.get("id")

    for g in coords:
        gid = f"{mission_id}_g{int(g.get('group', 0) or 0)}"
        lat = g.get("lat")
        lon = g.get("lon")
        if lat is None or lon is None:
            continue
        payload_rows.append({
            "group_id": gid,
            "latitude": float(lat),
            "longitude": float(lon),
            "victim_count": int(g.get("people") or 0),
            "status": "unassigned",
            "assigned_team": None,
            "mission_id": mission_id,
            "updated_at": now_iso,
        })

    if not payload_rows:
        return 0

    supabase_request(
        "POST",
        f"/rest/v1/{s['rescue_groups_table']}?on_conflict=group_id",
        body=json.dumps(payload_rows).encode("utf-8"),
        content_type="application/json",
        extra_headers={"Prefer": "resolution=ignore-duplicates,return=minimal"},
    )
    return len(payload_rows)


def get_mission_by_id_from_supabase(mission_id):
    s = get_supabase_settings()
    mission_id = str(mission_id or "").strip()
    if not mission_id:
        return None

    safe_id = quote(mission_id, safe="")
    path = (
        f"/rest/v1/{s['missions_table']}"
        "?select=id,created_at,source_filename,clustered_image_url,waypoint_file_url,waypoint_content,telemetry,cluster_summary"
        f"&id=eq.{safe_id}&limit=1"
    )
    data = supabase_request("GET", path)
    if isinstance(data, list) and data:
        return data[0]
    return None


def save_mission_to_supabase(source_filename, clustered_image_path, mission_wpl, telemetry, cluster_summary):
    if not supabase_enabled():
        return {
            "saved": False,
            "reason": "Supabase not configured",
        }

    s = get_supabase_settings()
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    root_name = os.path.splitext(os.path.basename(source_filename or "mission"))[0]
    safe_root = "".join(c for c in root_name if c.isalnum() or c in ("-", "_")) or "mission"

    storage_errors = []

    clustered_image_url = None
    image_object = f"missions/{stamp}_{safe_root}.jpg"
    try:
        with open(clustered_image_path, "rb") as f:
            clustered_image_url = upload_bytes_to_supabase(
                s["images_bucket"],
                image_object,
                f.read(),
                "image/jpeg",
            )
    except Exception as e:
        storage_errors.append(f"image_upload_failed: {e}")

    waypoint_file_url = None
    if mission_wpl:
        waypoint_object = f"missions/{stamp}_{safe_root}.waypoints"
        try:
            waypoint_file_url = upload_bytes_to_supabase(
                s["waypoints_bucket"],
                waypoint_object,
                mission_wpl.encode("utf-8"),
                "text/plain",
            )
        except Exception as e:
            storage_errors.append(f"waypoint_upload_failed: {e}")

    summary_payload = dict(cluster_summary or {})
    if storage_errors:
        summary_payload["storage_errors"] = storage_errors

    insert_payload = {
        "source_filename": source_filename,
        "clustered_image_url": clustered_image_url,
        "waypoint_file_url": waypoint_file_url,
        "waypoint_content": mission_wpl,
        "telemetry": telemetry,
        "cluster_summary": summary_payload,
    }
    inserted = supabase_request(
        "POST",
        f"/rest/v1/{s['missions_table']}",
        body=json.dumps(insert_payload).encode("utf-8"),
        content_type="application/json",
        extra_headers={"Prefer": "return=representation"},
    )
    row = inserted[0] if isinstance(inserted, list) and inserted else None
    return {
        "saved": True,
        "mission": row,
        "storage_errors": storage_errors,
    }


@app.route("/api/missions")
def api_missions():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured", "missions": []})
    try:
        rows = list_missions_from_supabase(limit=100)
        return jsonify({"ok": True, "missions": rows})
    except HTTPError as e:
        msg = f"Failed to load mission history: {format_http_error(e)}"
        return jsonify({"ok": False, "error": msg, "missions": []}), 502
    except (URLError, ValueError, RuntimeError) as e:
        return jsonify({"ok": False, "error": f"Failed to load mission history: {e}", "missions": []}), 502


@app.route("/api/missions/<mission_id>")
def api_mission_by_id(mission_id):
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured", "mission": None}), 400
    try:
        row = get_mission_by_id_from_supabase(mission_id)
        if not row:
            return jsonify({"ok": False, "error": "Mission not found", "mission": None}), 404
        return jsonify({"ok": True, "mission": row})
    except HTTPError as e:
        msg = f"Failed to load mission: {format_http_error(e)}"
        return jsonify({"ok": False, "error": msg, "mission": None}), 502
    except (URLError, ValueError, RuntimeError) as e:
        return jsonify({"ok": False, "error": f"Failed to load mission: {e}", "mission": None}), 502


@app.route("/api/supabase_health")
def api_supabase_health():
    s = get_supabase_settings()
    key = s["api_key"]
    key_mode = "missing"
    if key:
        if key.startswith("sb_secret_"):
            key_mode = "secret-key"
        elif key.startswith("sb_publishable_"):
            key_mode = "publishable-key"
        elif key.startswith("sb_"):
            key_mode = "sb-key"
        elif key.startswith("eyJ") and key.count(".") == 2:
            key_mode = "jwt-key"
        else:
            key_mode = "unknown"

    status = {
        "ok": False,
        "supabase_url_set": bool(s["url"]),
        "api_key_set": bool(key),
        "api_key_mode": key_mode,
        "api_key_length": len(key) if key else 0,
        "api_key_prefix": key[:12] if key else "",
        "missions_table": s["missions_table"],
        "images_bucket": s["images_bucket"],
        "waypoints_bucket": s["waypoints_bucket"],
    }

    if not supabase_enabled():
        status["error"] = "Supabase not configured"
        return jsonify(status), 200

    try:
        rows = list_missions_from_supabase(limit=1)
        status["ok"] = True
        status["sample_count"] = len(rows)
        return jsonify(status), 200
    except HTTPError as e:
        status["error"] = format_http_error(e)
        return jsonify(status), 200
    except Exception as e:
        status["error"] = str(e)
        return jsonify(status), 200


@app.route("/api/supabase_write_test", methods=["POST"])
def api_supabase_write_test():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400

    s = get_supabase_settings()
    payload = {
        "source_filename": f"write_test_{int(time.time())}.jpg",
        "clustered_image_url": None,
        "waypoint_file_url": None,
        "waypoint_content": "WRITE_TEST",
        "telemetry": {"ok": False, "source": "write_test"},
        "cluster_summary": {"note": "diagnostic insert"},
    }

    try:
        inserted = supabase_request(
            "POST",
            f"/rest/v1/{s['missions_table']}",
            body=json.dumps(payload).encode("utf-8"),
            content_type="application/json",
            extra_headers={"Prefer": "return=representation"},
        )
        row = inserted[0] if isinstance(inserted, list) and inserted else None
        return jsonify({"ok": True, "row": row})
    except HTTPError as e:
        return jsonify({"ok": False, "error": format_http_error(e)}), 502
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 502


@app.route("/api/supabase_storage_test", methods=["POST"])
def api_supabase_storage_test():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400

    s = get_supabase_settings()
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    img_obj = f"diag/{stamp}_storage_probe.jpg"
    wpt_obj = f"diag/{stamp}_storage_probe.waypoints"

    result = {
        "ok": True,
        "images_bucket": s["images_bucket"],
        "waypoints_bucket": s["waypoints_bucket"],
        "image_upload": {"ok": False},
        "waypoint_upload": {"ok": False},
    }

    try:
        # Minimal valid JPEG marker payload for storage write probe.
        jpeg_probe = bytes([0xFF, 0xD8, 0xFF, 0xD9])
        img_url = upload_bytes_to_supabase(
            s["images_bucket"],
            img_obj,
            jpeg_probe,
            "image/jpeg",
        )
        result["image_upload"] = {"ok": True, "url": img_url}
    except Exception as e:
        result["ok"] = False
        result["image_upload"] = {"ok": False, "error": str(e)}

    try:
        wpt_url = upload_bytes_to_supabase(
            s["waypoints_bucket"],
            wpt_obj,
            b"QGC WPL 110\n",
            "text/plain",
        )
        result["waypoint_upload"] = {"ok": True, "url": wpt_url}
    except Exception as e:
        result["ok"] = False
        result["waypoint_upload"] = {"ok": False, "error": str(e)}

    code = 200 if result["ok"] else 502
    return jsonify(result), code


@app.route("/api/rescue/state")
def api_rescue_state():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured", "teams": [], "groups": []}), 400
    try:
        teams = list_rescue_teams_from_supabase(limit=300)
        groups = list_rescue_groups_from_supabase(limit=500)
        return jsonify({"ok": True, "teams": teams, "groups": groups, "server_time": utc_now_iso()})
    except HTTPError as e:
        return jsonify({"ok": False, "error": format_http_error(e), "teams": [], "groups": []}), 502
    except Exception as e:
        return jsonify({"ok": False, "error": str(e), "teams": [], "groups": []}), 502


@app.route("/api/rescue/team/upsert", methods=["POST"])
def api_rescue_team_upsert():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400

    body = request.get_json(silent=True) or {}
    team_id = str(body.get("team_id") or "").strip()
    team_name = str(body.get("team_name") or "").strip()
    lat = body.get("latitude")
    lon = body.get("longitude")
    if not team_id or lat is None or lon is None:
        return jsonify({"ok": False, "error": "team_id, latitude, longitude are required"}), 400

    try:
        row = upsert_rescue_team_supabase(
            team_id=team_id,
            team_name=team_name or team_id,
            latitude=lat,
            longitude=lon,
            status=body.get("status") or "active",
            current_group=body.get("current_group"),
        )
        return jsonify({"ok": True, "team": row})
    except HTTPError as e:
        return jsonify({"ok": False, "error": format_http_error(e)}), 502
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 502

@app.route("/api/rescue/team/delete", methods=["POST"])
def api_rescue_team_delete():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400

    body = request.get_json(silent=True) or {}
    team_id = str(body.get("team_id") or "").strip()
    if not team_id:
        return jsonify({"ok": False, "error": "team_id is required"}), 400

    try:
        s = get_supabase_settings()
        tid = quote(team_id, safe="")
        path = f"/rest/v1/{s['rescue_teams_table']}?team_id=eq.{tid}"
        supabase_request("DELETE", path)
        return jsonify({"ok": True, "deleted": team_id})
    except HTTPError as e:
        return jsonify({"ok": False, "error": format_http_error(e)}), 502
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 502

@app.route("/api/rescue/group/claim", methods=["POST"])
def api_rescue_group_claim():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400

    body = request.get_json(silent=True) or {}
    group_id = str(body.get("group_id") or "").strip()
    team_id = str(body.get("team_id") or "").strip()
    if not group_id or not team_id:
        return jsonify({"ok": False, "error": "group_id and team_id are required"}), 400

    try:
        outcome = claim_rescue_group_supabase(group_id=group_id, team_id=team_id)
        code = 200 if outcome.get("ok") else int(outcome.get("code") or 409)
        return jsonify(outcome), code
    except HTTPError as e:
        return jsonify({"ok": False, "error": format_http_error(e)}), 502
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 502


@app.route("/api/rescue/group/status", methods=["POST"])
def api_rescue_group_status():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400

    body = request.get_json(silent=True) or {}
    group_id = str(body.get("group_id") or "").strip()
    team_id = str(body.get("team_id") or "").strip()
    status = str(body.get("status") or "").strip().lower()
    if not group_id or not team_id or not status:
        return jsonify({"ok": False, "error": "group_id, team_id, status are required"}), 400

    try:
        outcome = update_rescue_group_status_supabase(group_id=group_id, team_id=team_id, status=status)
        code = 200 if outcome.get("ok") else int(outcome.get("code") or 409)
        return jsonify(outcome), code
    except HTTPError as e:
        return jsonify({"ok": False, "error": format_http_error(e)}), 502
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 502


@app.route("/api/rescue/groups/import_latest_mission", methods=["POST"])
def api_rescue_groups_import_latest_mission():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400

    body = request.get_json(silent=True) or {}
    mission_id = str(body.get("mission_id") or "").strip()

    try:
        mission_row = None
        if mission_id:
            mission_row = get_mission_by_id_from_supabase(mission_id)
        if not mission_row:
            latest = list_missions_from_supabase(limit=1)
            mission_row = latest[0] if latest else None

        if not mission_row:
            return jsonify({"ok": False, "error": "No mission records found"}), 404

        inserted = import_groups_from_mission_to_rescue(mission_row)
        return jsonify({"ok": True, "imported": inserted, "mission_id": mission_row.get("id")})
    except HTTPError as e:
        return jsonify({"ok": False, "error": format_http_error(e)}), 502
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 502


@app.route("/api/rescue/chat")
def api_rescue_chat():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400
    try:
        s = get_supabase_settings()
        limit = min(int(request.args.get("limit", 50)), 100)
        # Fetch newest first
        rows = supabase_request("GET", f"/rest/v1/{s['messages_table']}?order=created_at.desc&limit={limit}")
        if not isinstance(rows, list):
            rows = []
        # Return oldest first
        rows.reverse()
        return jsonify({"ok": True, "messages": rows})
    except HTTPError as e:
        err_msg = format_http_error(e)
        print(f"Chat GET HTTPError: {err_msg}", flush=True)
        return jsonify({"ok": False, "error": err_msg}), 502
    except Exception as e:
        print(f"Chat GET Exception: {e}", flush=True)
        return jsonify({"ok": False, "error": str(e)}), 502

@app.route("/api/rescue/chat/send", methods=["POST"])
def api_rescue_chat_send():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400
    body = request.get_json(silent=True) or {}
    team_id = str(body.get("team_id") or "").strip()
    message_text = str(body.get("message_text") or "").strip()
    if not team_id or not message_text:
        return jsonify({"ok": False, "error": "team_id and message_text required"}), 400

    try:
        s = get_supabase_settings()
        payload = {
            "team_id": team_id,
            "message_text": message_text,
            "is_ai": False,
        }
        supabase_request(
            "POST",
            f"/rest/v1/{s['messages_table']}",
            body=json.dumps(payload).encode("utf-8"),
            content_type="application/json"
        )
        
        # If the message mentions @ai, trigger AI response synchronously
        if "@ai" in message_text.lower():
            if getattr(config, "GEMINI_API_KEY", "") and genai:
                client = genai.Client(api_key=config.GEMINI_API_KEY)
                
                context_block = ""
                global GLOBAL_LAST_CLUSTER_META
                if GLOBAL_LAST_CLUSTER_META:
                    context_block = f"\n[SYSTEM CONTEXT: The most recent AI target clustering run detected a total of {GLOBAL_LAST_CLUSTER_META.get('total_balloons', 0)} targets, grouped into {GLOBAL_LAST_CLUSTER_META.get('num_groups', 0)} clusters. Group sizes: {GLOBAL_LAST_CLUSTER_META.get('cluster_sizes', [])}. Please use this information if asked about the targets.]\n"
                
                prompt = f"{config.CHAT_SYSTEM_PROMPT}{context_block}\nTeam {team_id} asked: {message_text}"
                try:
                    response = client.models.generate_content(
                        model=getattr(config, "GEMINI_MODEL", "gemini-3.6-flash"),
                        contents=prompt,
                    )
                    ai_reply = response.text
                    ai_payload = {
                        "team_id": "AI Command",
                        "message_text": ai_reply,
                        "is_ai": True,
                    }
                    supabase_request(
                        "POST",
                        f"/rest/v1/{s['messages_table']}",
                        body=json.dumps(ai_payload).encode("utf-8"),
                        content_type="application/json"
                    )
                except Exception as ai_e:
                    print(f"AI Generation failed: {ai_e}")

        return jsonify({"ok": True})
    except HTTPError as e:
        err_msg = format_http_error(e)
        print(f"Chat POST HTTPError: {err_msg}", flush=True)
        return jsonify({"ok": False, "error": err_msg}), 502
    except Exception as e:
        print(f"Chat POST Exception: {e}", flush=True)
        return jsonify({"ok": False, "error": str(e)}), 502

@app.route("/api/rescue/report/generate", methods=["POST"])
def api_rescue_report_generate():
    if not supabase_enabled():
        return jsonify({"ok": False, "error": "Supabase not configured"}), 400
    if not getattr(config, "GEMINI_API_KEY", "") or not genai:
        return jsonify({"ok": False, "error": "AI not configured. Add GEMINI_API_KEY."}), 400

    try:
        s = get_supabase_settings()
        teams = supabase_request("GET", f"/rest/v1/{s['rescue_teams_table']}?select=*")
        groups = supabase_request("GET", f"/rest/v1/{s['rescue_groups_table']}?select=*")
        messages = supabase_request("GET", f"/rest/v1/{s['messages_table']}?order=created_at.desc&limit=100")
        
        if isinstance(messages, list):
            messages.reverse()
        
        context = "Current Rescue Mission State:\n\nTeams:\n"
        for t in (teams if isinstance(teams, list) else []):
            context += f"- {t.get('team_id')} (Status: {t.get('status')})\n"
        context += "\nVictim Groups:\n"
        for g in (groups if isinstance(groups, list) else []):
            context += f"- Group {g.get('group_id')} ({g.get('people_count')} people) - Status: {g.get('status')} - Assigned to: {g.get('assigned_team')}\n"
        context += "\nRecent Chat Logs:\n"
        for m in (messages if isinstance(messages, list) else []):
            context += f"[{m.get('created_at')}] {m.get('team_id')}: {m.get('message_text')}\n"
            
        prompt = (
            "You are a professional rescue operation coordinator. "
            "Based on the following data, write a highly detailed, professional, and visually appealing After-Action Report (in Markdown format). "
            "Include these sections:\n"
            "1. **Executive Summary**: A brief overview of the operation.\n"
            "2. **Team Status**: A summary of all active teams and their current states.\n"
            "3. **Victims & Rescue Progress**: Detailed breakdown of the victim groups found, how many people in total, and rescue status.\n"
            "4. **Key Communications**: Extract the most important notes and events from the chat logs.\n"
            "5. **Actionable Recommendations**: What the teams should do next.\n\n"
            "**IMPORTANT FORMATTING RULES**:\n"
            "- When mentioning a status (e.g., Active, Rescued, Pending, Moving), you MUST wrap it in an HTML badge. For example: `<span style=\"background-color: #28a745; color: white; padding: 2px 6px; border-radius: 4px; font-size: 0.85em; font-weight: bold;\">Active</span>`\n"
            "- Use #28a745 (green) for positive/active statuses, #ffc107 (yellow) for pending, and #dc3545 (red) for critical/offline.\n"
            "- Keep the rest of the report clean and professional.\n\n"
            "Here is the raw data to summarize:\n\n" + context
        )

        client = genai.Client(api_key=config.GEMINI_API_KEY)
        response = client.models.generate_content(
            model=getattr(config, "GEMINI_MODEL", "gemini-3.6-flash"),
            contents=prompt,
        )
        return jsonify({"ok": True, "report": response.text})
    except HTTPError as e:
        return jsonify({"ok": False, "error": format_http_error(e)}), 502
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 502


def _perimeter_point(x1, y1, x2, y2, s):
    w = max(1, int(x2 - x1))
    h = max(1, int(y2 - y1))
    perim = max(1, 2 * (w + h))
    s = int(s) % perim
    if s < w:
        return (x1 + s, y1)
    s -= w
    if s < h:
        return (x2, y1 + s)
    s -= h
    if s < w:
        return (x2 - s, y2)
    s -= w
    return (x1, y2 - s)


def draw_animated_perimeter_box(img, x1, y1, x2, y2, phase, color=(255, 170, 70), thickness=2):
    """Draw a moving dashed border around bbox perimeter for a scanning effect."""
    w = max(1, int(x2 - x1))
    h = max(1, int(y2 - y1))
    perim = max(1, 2 * (w + h))

    dash_len = 16
    gap_len = 10
    stride = dash_len + gap_len

    # Draw a subtle base border first.
    cv2.rectangle(img, (x1, y1), (x2, y2), (160, 115, 55), 1)

    phase = int(phase) % perim
    for seg_start in range(-phase, perim, stride):
        a = max(0, seg_start)
        b = min(perim - 1, seg_start + dash_len)
        if b <= a:
            continue
        p1 = _perimeter_point(x1, y1, x2, y2, a)
        p2 = _perimeter_point(x1, y1, x2, y2, b)
        # Soft glow layer
        cv2.line(img, p1, p2, (255, 140, 60), thickness + 2, cv2.LINE_AA)
        # Crisp animated edge
        cv2.line(img, p1, p2, color, thickness, cv2.LINE_AA)


def draw_stable_balloon_overlay(frame, boxes_xyxy, centroids):
    """Draw stable non-flashing boxes so operators can read detections clearly."""
    output = frame.copy()
    if not boxes_xyxy:
        return output

    height, width = output.shape[:2]
    for i, (x1, y1, x2, y2) in enumerate(boxes_xyxy):
        x1 = max(0, min(int(x1), width - 1))
        y1 = max(0, min(int(y1), height - 1))
        x2 = max(0, min(int(x2), width - 1))
        y2 = max(0, min(int(y2), height - 1))
        if x2 <= x1 or y2 <= y1:
            continue

        roi = output[y1:y2, x1:x2]
        if roi.size > 0:
            tint = np.full_like(roi, (120, 70, 35), dtype=np.uint8)
            roi = cv2.addWeighted(roi, 0.84, tint, 0.16, 0)
            output[y1:y2, x1:x2] = roi

        cv2.rectangle(output, (x1, y1), (x2, y2), (255, 150, 60), 2, cv2.LINE_AA)
        cv2.rectangle(output, (x1, y1), (x2, y2), (255, 210, 160), 1, cv2.LINE_AA)

        if i < len(centroids):
            cx, cy = centroids[i]
            cx = max(0, min(int(cx), width - 1))
            cy = max(0, min(int(cy), height - 1))
            cv2.circle(output, (cx, cy), 4, (86, 36, 255), -1)

    return output


def annotate_balloon_clusters(frame):
    """Run detection for the active mode and draw high-visibility overlays.

    Live vision feed focuses on clear detection count and readable boxes.
    Grouping is intentionally skipped here (offline clustering still available).
    """
    mode = get_active_detection_mode()
    model = get_yolo_model_for_mode(mode)
    conf_thres = get_yolo_detection_conf(mode)
    infer_max_dim = get_yolo_infer_max_dim()
    src_h, src_w = frame.shape[:2]
    infer_frame = frame
    scale_x = 1.0
    scale_y = 1.0
    if max(src_h, src_w) > infer_max_dim:
        ratio = infer_max_dim / float(max(src_h, src_w))
        infer_w = max(160, int(round(src_w * ratio)))
        infer_h = max(160, int(round(src_h * ratio)))
        infer_frame = cv2.resize(frame, (infer_w, infer_h), interpolation=cv2.INTER_AREA)
        scale_x = src_w / float(infer_w)
        scale_y = src_h / float(infer_h)

    results = model(infer_frame, conf=conf_thres, verbose=False, imgsz=infer_max_dim)

    names = model.names or {}
    target_class_name = get_mode_target_class_name(names, mode)

    centroids = []
    boxes_xyxy = []
    scores = []
    for r in results:
        for box in r.boxes:
            cls_id = int(box.cls[0])
            class_name = r.names[cls_id]
            confidence = float(box.conf[0])
            if confidence < conf_thres:
                continue
            if target_class_name and class_name != target_class_name:
                continue
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            if scale_x != 1.0 or scale_y != 1.0:
                x1 = int(round(x1 * scale_x))
                y1 = int(round(y1 * scale_y))
                x2 = int(round(x2 * scale_x))
                y2 = int(round(y2 * scale_y))
            if not is_valid_detection_for_mode(x1, y1, x2, y2, mode, frame_w=src_w, frame_h=src_h):
                continue
            cx = int((x1 + x2) / 2)
            cy = int((y1 + y2) / 2)
            centroids.append([cx, cy])
            boxes_xyxy.append((x1, y1, x2, y2))
            scores.append(confidence)

    # Extra NMS pass to suppress overlapping duplicates before clustering.
    if boxes_xyxy:
        boxes_xywh = []
        for (x1, y1, x2, y2) in boxes_xyxy:
            boxes_xywh.append([x1, y1, max(1, x2 - x1), max(1, y2 - y1)])

        nms_indices = cv2.dnn.NMSBoxes(
            boxes_xywh,
            scores,
            score_threshold=0.0,
            nms_threshold=0.45,
        )

        if nms_indices is not None and len(nms_indices) > 0:
            keep = [int(i[0]) if isinstance(i, (list, tuple, np.ndarray)) else int(i) for i in nms_indices]
            boxes_xyxy = [boxes_xyxy[i] for i in keep]
            centroids = [centroids[i] for i in keep]

    balloon_count = len(centroids)
    num_clusters = 0
    output = draw_stable_balloon_overlay(frame, boxes_xyxy, centroids)
    return output, balloon_count, num_clusters, boxes_xyxy, centroids

def _ai_worker():
    """Daemon thread: continuously reads the latest raw frame and runs YOLO.
    Results are stored in _ai_result under a short lock so the stream loop
    can always read the latest boxes without ever waiting for inference."""
    global _ai_raw_frame, _ai_result
    loop_count = 0
    frame_skip = get_yolo_frame_skip()
    while True:
        with _ai_raw_lock:
            frame = _ai_raw_frame.copy() if _ai_raw_frame is not None else None
        if frame is None:
            time.sleep(0.02)
            continue
        if not live_stream_ai_enabled():
            time.sleep(0.1)
            continue
        loop_count += 1
        if loop_count % 120 == 0:
            frame_skip = get_yolo_frame_skip()
        if frame_skip > 1 and (loop_count % frame_skip) != 0:
            time.sleep(0.005)
            continue
        try:
            _, count, clusters, boxes, centroids = annotate_balloon_clusters(frame)
            with _ai_result_lock:
                _ai_result = {
                    "boxes": boxes,
                    "centroids": centroids,
                    "count": count,
                    "clusters": clusters,
                }
        except Exception as e:
            print(f"[AI_WORKER] inference error: {e}")
            time.sleep(0.1)


_ai_thread = threading.Thread(target=_ai_worker, daemon=True)
_ai_thread.start()

# ---------------------------------------------------------------------------
# RTSP reader thread — drains cap.read() continuously in the background so
# the Flask generator never blocks on a full FFmpeg buffer.
# ---------------------------------------------------------------------------
_reader_latest_frame = None
_reader_lock = threading.Lock()
_reader_source_url = ""
_reader_running = True


def _rtsp_reader_thread():
    """Continuously reads RTSP frames, stores the latest in _reader_latest_frame,
    and also feeds _ai_raw_frame for the YOLO worker."""
    global _reader_latest_frame, _reader_source_url, _ai_raw_frame
    while _reader_running:
        reconnect_delay_s = get_live_stream_reconnect_delay_s()
        read_retry_limit = get_live_stream_read_retry_limit()
        cap, first_frame, selected_url, _ = open_best_live_capture()
        if cap is None or first_frame is None:
            time.sleep(reconnect_delay_s)
            continue
        print(f"[READER] Connected: {selected_url}")
        with _reader_lock:
            _reader_latest_frame = first_frame
            _reader_source_url = selected_url
        with _ai_raw_lock:
            _ai_raw_frame = first_frame

        missed = 0
        while cap.isOpened() and _reader_running:
            ret, frame = cap.read()
            if not ret:
                missed += 1
                if missed > read_retry_limit:
                    print(f"[READER] Stall on {selected_url}, reconnecting…")
                    break
                time.sleep(0.02)
                continue
            missed = 0
            with _reader_lock:
                _reader_latest_frame = frame
            with _ai_raw_lock:
                _ai_raw_frame = frame
        cap.release()
        time.sleep(reconnect_delay_s)
    print("[READER] Thread exited.")


_rtsp_reader = threading.Thread(target=_rtsp_reader_thread, daemon=True, name="rtsp-reader")
_rtsp_reader.start()


def generate_live_stream():
    """Flask generator (Thread 3): composites latest raw frame + YOLO boxes → yields JPEG.
    Never calls cap.read() — the RTSP reader thread handles that independently."""
    global latest_stats, latest_stream_frame, latest_stream_source

    target_fps = get_live_stream_target_fps()
    jpeg_quality = get_live_stream_jpeg_quality()
    max_width = get_live_stream_max_width()
    frame_interval = 1.0 / target_fps
    prev_time = time.time()
    no_frame_ticks = 0
    setting_tick = 0

    while True:
        loop_start = time.time()
        setting_tick += 1
        if setting_tick % 150 == 0:
            target_fps = get_live_stream_target_fps()
            jpeg_quality = get_live_stream_jpeg_quality()
            max_width = get_live_stream_max_width()
            frame_interval = 1.0 / target_fps

        with _reader_lock:
            frame = _reader_latest_frame
            src_url = _reader_source_url

        if frame is None:
            no_frame_ticks += 1
            if no_frame_ticks % 10 == 1:
                diagnostic_frame = render_stream_error_frame([
                    "RTSP reader connecting…",
                    "Ensure UniRC hotspot/cable is active.",
                    "Set UNIRC_RTSP_URL then restart.",
                ])
                ok, buf = cv2.imencode(".jpg", diagnostic_frame)
                if ok:
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n")
            time.sleep(0.1)
            continue

        no_frame_ticks = 0
        latest_stream_frame = frame
        latest_stream_source = src_url

        ai_enabled = live_stream_ai_enabled()
        if ai_enabled:
            with _ai_result_lock:
                ai_boxes = _ai_result.get("boxes", [])
                ai_centroids = _ai_result.get("centroids", [])
                balloon_count = _ai_result.get("count", 0)
                num_clusters = _ai_result.get("clusters", 0)
            output_frame = draw_stable_balloon_overlay(frame, ai_boxes, ai_centroids) if ai_boxes else frame
        else:
            output_frame = frame
            balloon_count = 0
            num_clusters = 0

        curr_time = time.time()
        elapsed = curr_time - prev_time
        fps = int(1.0 / elapsed) if elapsed > 0 else 0
        prev_time = curr_time
        active_mode = get_active_detection_mode()
        latest_stats = {
            "people": balloon_count,
            "fps": fps,
            "groups": num_clusters,
            "updated_at": curr_time,
            "detection_mode": active_mode,
            "detection_label": DETECTION_MODE_LABELS.get(active_mode, active_mode),
        }

        stream_frame = output_frame
        h, w = stream_frame.shape[:2]
        if w > max_width:
            resized_h = max(1, int(round(h * (max_width / float(w)))))
            stream_frame = cv2.resize(stream_frame, (max_width, resized_h), interpolation=cv2.INTER_AREA)

        ok, buffer = cv2.imencode(".jpg", stream_frame, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
        if ok:
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buffer.tobytes() + b"\r\n")

        sleep_time = frame_interval - (time.time() - loop_start)
        if sleep_time > 0:
            time.sleep(sleep_time)

@app.route("/live_stream")
def live_stream():
    requested_mode = request.args.get("detection_mode", default=None, type=str)
    if requested_mode:
        normalized = normalize_detection_mode(requested_mode)
        try:
            get_yolo_model_for_mode(normalized)
            set_active_detection_mode(normalized)
        except Exception as e:
            print(f"[STREAM] Failed to switch detection mode '{normalized}': {e}")
    return Response(generate_live_stream(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/api/video_sources")
def api_video_sources():
    """Return available video sources and the currently active one."""
    importlib.reload(config)
    mode = getattr(config, "VIDEO_SOURCE_MODE", "jetson_http")
    sources = [
        {"id": LAPTOP_USB_CAM_SOURCE, "label": "Laptop USB Cam (Live)", "type": "laptop_usb_cam"},
        {"id": "Jetson Nano (Live)", "label": "Jetson Nano (Live)", "type": "jetson_http"},
        {"id": "UniRC 7 (Live)", "label": "UniRC 7 Series (Live)", "type": "unirc_rtsp"},
    ]
    active_label = get_live_stream_label()
    return jsonify({"sources": sources, "active_mode": mode, "active_label": active_label,
                    "stream_url": config.CAMERA_STREAM})

# Directory for captured images
CAPTURE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "captured_images")
os.makedirs(CAPTURE_DIR, exist_ok=True)
def get_last_frame():
    global latest_stream_frame

    # Prefer the latest frame already shown on Vision Feed (selected source).
    if latest_stream_frame is not None:
        return latest_stream_frame.copy()

    # Fallback: grab a frame directly from the active live source.
    cap, frame, selected_url, _ = open_best_live_capture()
    if cap is not None:
        cap.release()
    if frame is None:
        print(f"[DEBUG] Failed to grab frame from stream candidates for: {get_jetson_stream_url()}")
        return None
    print(f"[DEBUG] Captured fallback frame from: {selected_url}")
    return frame

@app.route("/capture", methods=["POST"])
def capture():
    data = request.get_json()
    user_filename = data.get('filename', '').strip()
    # Sanitize filename
    user_filename = ''.join(c for c in user_filename if c.isalnum() or c in ('-', '_'))
    if not user_filename:
        return jsonify({"error": "Invalid filename"}), 400
    frame = get_last_frame()
    if frame is None:
        print("[DEBUG] No frame available for capture.")
        return jsonify({"error": "No frame available"}), 500
    
    global captured_time_msec
    captured_time_msec = latest_stream_time_msec

    filename = f"{user_filename}.jpg"
    save_path = os.path.join(CAPTURE_DIR, filename)
    # Avoid overwrite: add timestamp if file exists
    if os.path.exists(save_path):
        filename = f"{user_filename}_{int(time.time())}.jpg"
        save_path = os.path.join(CAPTURE_DIR, filename)
    cv2.imwrite(save_path, frame)
    print(f"[DEBUG] Saved screenshot: {save_path}")
    image_url = f"/captured_images/{filename}"
    return jsonify({"image_url": image_url})

@app.route('/captured_images/<filename>')
def serve_captured_image(filename):
    return send_from_directory(CAPTURE_DIR, filename)

VIDEO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mock_videos")
current_video = None
LAPTOP_USB_CAM_SOURCE = "__laptop_usb_cam__"

cap = None
# Store latest stats for overlay
latest_stats = {
    "people": 0,
    "fps": 0,
    "groups": 0,
    "updated_at": None,
    "detection_mode": get_active_detection_mode(),
    "detection_label": DETECTION_MODE_LABELS.get(get_active_detection_mode(), get_active_detection_mode()),
}

# Backward-compatible alias (live pipeline uses per-mode model selection at runtime).
model = YOLO_LIVE_MODEL

# Rolling telemetry cache for AI analytics.
telemetry_history = deque(maxlen=300)
latest_navigation_plan = {
    "updated_at": None,
    "distance_m": None,
    "eta_s": None,
    "waypoints": [],
    "start": None,
    "target": None,
    "no_fly": [],
}
latest_laptop_gps = {
    "ok": False,
    "lat": None,
    "lon": None,
    "alt_m": None,
    "speed_mps": None,
    "fix_type": None,
    "sats": None,
    "timestamp": None,
    "source": "laptop_browser",
}

gps_link_stats = {
    "reconnect_count": 0,
    "last_ok": False,
    "last_packet_age_s": None,
}


def cache_telemetry_point(payload):
    if not isinstance(payload, dict):
        return

    lat = payload.get("lat")
    lon = payload.get("lon")
    if lat is None or lon is None:
        return

    try:
        lat = float(lat)
        lon = float(lon)
    except (TypeError, ValueError):
        return

    ts = payload.get("timestamp")
    try:
        ts = float(ts) if ts is not None else float(time.time())
    except (TypeError, ValueError):
        ts = float(time.time())

    telemetry_history.append({
        "timestamp": ts,
        "lat": lat,
        "lon": lon,
        "speed_mps": payload.get("speed_mps"),
        "fix_type": payload.get("fix_type"),
        "sats": payload.get("sats"),
        "heading_deg": payload.get("heading_deg"),
        "alt_m": payload.get("alt_m"),
        "source": payload.get("source"),
    })


def update_navigation_plan_cache(plan_payload, start_pt=None, target_pt=None, no_fly=None):
    global latest_navigation_plan
    plan = dict(plan_payload or {})
    waypoints = plan.get("waypoints")
    if not isinstance(waypoints, list):
        waypoints = []

    sanitized_waypoints = []
    for wp in waypoints:
        if not isinstance(wp, dict):
            continue
        lat = wp.get("lat")
        lon = wp.get("lon")
        if lat is None or lon is None:
            continue
        try:
            lat = float(lat)
            lon = float(lon)
        except (TypeError, ValueError):
            continue
        sanitized_waypoints.append({
            "lat": lat,
            "lon": lon,
            "type": str(wp.get("type") or "waypoint"),
        })

    latest_navigation_plan = {
        "updated_at": utc_now_iso(),
        "distance_m": plan.get("distance_m"),
        "eta_s": plan.get("eta_s"),
        "waypoints": sanitized_waypoints,
        "start": {"lat": float(start_pt[0]), "lon": float(start_pt[1])} if start_pt else None,
        "target": {"lat": float(target_pt[0]), "lon": float(target_pt[1])} if target_pt else None,
        "no_fly": no_fly if isinstance(no_fly, list) else [],
    }


def get_gps_stale_threshold_s():
    importlib.reload(config)
    return float(getattr(config, "GPS_STALE_THRESHOLD_S", 3.0))


def is_gps_payload_stale(payload):
    ts = payload.get("timestamp")
    if ts is None:
        return True, None
    try:
        age_s = float(time.time() - float(ts))
    except (TypeError, ValueError):
        return True, None
    return age_s > get_gps_stale_threshold_s(), age_s


def get_camera_geo_params():
    importlib.reload(config)
    return {
        "fx": float(getattr(config, "CAMERA_FX_PX", 900.0)),
        "fy": float(getattr(config, "CAMERA_FY_PX", 900.0)),
        "cx": float(getattr(config, "CAMERA_CX_PX", 640.0)),
        "cy": float(getattr(config, "CAMERA_CY_PX", 360.0)),
        "calib_width_px": float(getattr(config, "CAMERA_CALIB_WIDTH_PX", 1280.0)),
        "calib_height_px": float(getattr(config, "CAMERA_CALIB_HEIGHT_PX", 720.0)),
        "mount_yaw_deg": float(getattr(config, "CAMERA_MOUNT_YAW_DEG", 0.0)),
        "mount_pitch_deg": float(getattr(config, "CAMERA_MOUNT_PITCH_DEG", -90.0)),
        "mount_roll_deg": float(getattr(config, "CAMERA_MOUNT_ROLL_DEG", 0.0)),
        "ne_scale_n": float(getattr(config, "GEO_NE_SCALE_N", 1.0)),
        "ne_scale_e": float(getattr(config, "GEO_NE_SCALE_E", 1.0)),
        "ne_rotation_deg": float(getattr(config, "GEO_NE_ROTATION_DEG", 0.0)),
        "ne_bias_n_m": float(getattr(config, "GEO_NE_BIAS_N_M", 0.0)),
        "ne_bias_e_m": float(getattr(config, "GEO_NE_BIAS_E_M", 0.0)),
        "min_down_component": float(getattr(config, "GEO_MIN_DOWN_COMPONENT", 0.15)),
        "max_range_multiplier": float(getattr(config, "GEO_MAX_RANGE_MULTIPLIER", 12.0)),
        "max_horizontal_range_m": float(getattr(config, "GEO_MAX_HORIZONTAL_RANGE_M", 120.0)),
        "auto_scale_intrinsics": bool(getattr(config, "GEO_AUTO_SCALE_INTRINSICS", True)),
        "auto_center_from_frame": bool(getattr(config, "GEO_AUTO_CENTER_FROM_FRAME", True)),
        "center_lock_to_drone": bool(getattr(config, "GEO_CENTER_LOCK_TO_DRONE", True)),
        "shape_preserve_mode": bool(getattr(config, "GEO_SHAPE_PRESERVE_MODE", True)),
    }


def adapt_camera_to_frame(camera, frame_w, frame_h):
    """Adapt intrinsics to frame resolution to reduce projection scale drift."""
    cam = dict(camera)
    if frame_w is None or frame_h is None:
        return cam

    try:
        fw = float(frame_w)
        fh = float(frame_h)
    except (TypeError, ValueError):
        return cam

    if cam.get("auto_scale_intrinsics", True):
        cw = max(1.0, float(cam.get("calib_width_px", fw)))
        ch = max(1.0, float(cam.get("calib_height_px", fh)))
        sx = fw / cw
        sy = fh / ch
        cam["fx"] = float(cam["fx"]) * sx
        cam["fy"] = float(cam["fy"]) * sy
        if not cam.get("auto_center_from_frame", True):
            cam["cx"] = float(cam["cx"]) * sx
            cam["cy"] = float(cam["cy"]) * sy

    if cam.get("auto_center_from_frame", True):
        cam["cx"] = fw * 0.5
        cam["cy"] = fh * 0.5

    return cam


def get_ground_alt_m_default():
    importlib.reload(config)
    return float(getattr(config, "GEO_GROUND_ALT_M", 0.0))


def get_waypoint_alt_m_default():
    importlib.reload(config)
    return float(getattr(config, "MISSION_WAYPOINT_ALT_M", 100.0))


def get_waypoint_hold_s_default():
    importlib.reload(config)
    return float(getattr(config, "MISSION_WAYPOINT_HOLD_S", 10.0))


def get_min_valid_relative_alt_m_default():
    importlib.reload(config)
    return float(getattr(config, "GEO_MIN_VALID_RELATIVE_ALT_M", 3.0))


def resolve_alt_agl_m(telemetry_alt_m, telemetry_relative_alt_m, ground_alt_m):
    """Resolve AGL altitude robustly.

    Prefer relative altitude only when it is confidently above a minimum threshold.
    If relative_alt is below threshold, the drone is on/near the ground — return None
    rather than falling back to ASL altitude, which would cause huge geolocation offsets.
    """
    min_rel = get_min_valid_relative_alt_m_default()

    if telemetry_relative_alt_m is not None:
        rel = float(telemetry_relative_alt_m)
        # Drone is on the ground — do NOT use ASL as fallback (causes massive offset).
        if rel < min_rel:
            return None, "drone_on_ground"
        return rel, "relative_alt_m"

    if telemetry_alt_m is not None:
        agl = float(telemetry_alt_m) - float(ground_alt_m)
        if agl < min_rel:
            return None, "drone_on_ground"
        return agl, "alt_m-ground"

    return None, "none"


def fetch_live_gps_payload():
    mode, source_url = get_gps_source()
    if mode == "laptop_browser":
        if latest_laptop_gps.get("ok"):
            return dict(latest_laptop_gps)
        return {"ok": False, "error": "Waiting for laptop browser GPS permission", "source": mode}

    if mode != "jetson_http" or not source_url:
        return {"ok": False, "error": "GPS source disabled", "source": mode}

    try:
        req = Request(source_url, headers={"User-Agent": "ground-control/1.0"})
        with urlopen(req, timeout=1.5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            payload["source"] = source_url

            # Altitude source guard:
            # Some bridge builds may publish GPS_RAW_INT.alt=0 before GPS fix.
            # Prefer Cube AltASL (ekf_alt_m / GLOBAL_POSITION_INT.alt) only as fallback.
            fix_type = payload.get("fix_type")
            alt_source = payload.get("alt_source")
            ekf_alt_m = payload.get("ekf_alt_m")
            alt_m = payload.get("alt_m")
            relative_alt_m = payload.get("relative_alt_m")
            try:
                fix_ok = fix_type is not None and int(fix_type) >= 3
            except (TypeError, ValueError):
                fix_ok = False
            if (
                alt_source == "GPS_RAW_INT.alt"
                and not fix_ok
                and ekf_alt_m is not None
                and (alt_m is None or float(alt_m) == 0.0)
            ):
                payload["alt_m"] = float(ekf_alt_m)
                payload["alt_source"] = "GLOBAL_POSITION_INT.alt_asl_fallback"

            # UI altitude should track FC "alt" (relative altitude).
            if relative_alt_m is not None:
                payload["alt_m"] = float(relative_alt_m)
                if payload.get("alt_source") != "GPS_RAW_INT.alt":
                    payload["alt_source"] = "GLOBAL_POSITION_INT.relative_alt"

            stale, age_s = is_gps_payload_stale(payload)
            gps_link_stats["last_packet_age_s"] = age_s

            if payload.get("ok") and stale:
                payload["ok"] = False
                payload["error"] = f"Stale GPS packet ({age_s:.2f}s old)"

            if payload.get("ok") and not gps_link_stats["last_ok"]:
                gps_link_stats["reconnect_count"] += 1
            gps_link_stats["last_ok"] = bool(payload.get("ok"))
            payload["link_stats"] = gps_link_stats
            return payload
    except (URLError, TimeoutError, ValueError) as e:
        return {"ok": False, "error": f"GPS fetch failed: {e}", "source": source_url}


def build_qgc_wpl(drone_lat, drone_lon, drone_alt_m, group_coords):
    lines = ["QGC WPL 110"]
    hold_s = max(0.0, float(get_waypoint_hold_s_default()))
    lines.append(
        f"0\t1\t0\t16\t0\t0\t0\t0\t{drone_lat:.7f}\t{drone_lon:.7f}\t{drone_alt_m:.6f}\t1"
    )

    for i, gp in enumerate(group_coords, start=1):
        lines.append(
            f"{i}\t0\t3\t16\t{hold_s:.8f}\t0.00000000\t0.00000000\t0.00000000\t"
            f"{gp['lat']:.8f}\t{gp['lon']:.8f}\t{gp['alt_m']:.6f}\t1"
        )
    return "\n".join(lines)


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_eta_seconds(distance_m, speed_mps):
    if speed_mps is None or speed_mps <= 0.3:
        importlib.reload(config)
        speed_mps = float(getattr(config, "CRUISE_SPEED_MPS", 8.0))
    return distance_m / speed_mps


def line_intersects_circle_m(a, b, center, radius_m):
    # Approximate local projection to meters around line start.
    lat_scale = 111320.0
    lon_scale = 111320.0 * math.cos(math.radians(a[0]))
    ax, ay = 0.0, 0.0
    bx = (b[1] - a[1]) * lon_scale
    by = (b[0] - a[0]) * lat_scale
    cx = (center[1] - a[1]) * lon_scale
    cy = (center[0] - a[0]) * lat_scale

    abx, aby = bx - ax, by - ay
    ab2 = abx * abx + aby * aby
    if ab2 == 0:
        return False
    t = max(0.0, min(1.0, ((cx - ax) * abx + (cy - ay) * aby) / ab2))
    px = ax + t * abx
    py = ay + t * aby
    dist = math.sqrt((px - cx) ** 2 + (py - cy) ** 2)
    return dist <= radius_m


def build_navigation_plan(start_pt, target_pt, no_fly):
    importlib.reload(config)
    safe_radius = float(getattr(config, "AI_SAFE_RADIUS_M", 35.0))

    waypoints = [
        {"lat": start_pt[0], "lon": start_pt[1], "type": "start"},
    ]

    detour_added = False
    zones = no_fly if isinstance(no_fly, list) else []
    for zone in zones:
        if not isinstance(zone, dict):
            continue
        if zone.get("lat") is None or zone.get("lon") is None:
            continue
        c = (float(zone["lat"]), float(zone["lon"]))
        radius = float(zone.get("radius_m", safe_radius))
        if line_intersects_circle_m(start_pt, target_pt, c, radius):
            detour_added = True
            dlat = 0.00035
            dlon = 0.00035
            waypoints.append({"lat": c[0] + dlat, "lon": c[1] + dlon, "type": "detour"})
            break

    waypoints.append({"lat": target_pt[0], "lon": target_pt[1], "type": "target"})

    total_m = 0.0
    for i in range(1, len(waypoints)):
        total_m += haversine_m(waypoints[i - 1]["lat"], waypoints[i - 1]["lon"], waypoints[i]["lat"], waypoints[i]["lon"])

    eta_s = estimate_eta_seconds(total_m, None)
    return {
        "ok": True,
        "strategy": "direct_with_optional_detour",
        "detour_added": detour_added,
        "distance_m": round(total_m, 1),
        "eta_s": int(eta_s),
        "waypoints": waypoints,
    }


def latlon_to_ne_m(lat0, lon0, lat1, lon1):
    lat_scale = 111320.0
    lon_scale = max(1e-6, 111320.0 * math.cos(math.radians(lat0)))
    north_m = (lat1 - lat0) * lat_scale
    east_m = (lon1 - lon0) * lon_scale
    return north_m, east_m

@app.route("/videos")
def list_videos():
    videos = [f for f in os.listdir(VIDEO_DIR) if f.lower().endswith(".mp4")]
    return jsonify({"videos": videos})

@app.route("/select/<video_name>")
def select_video(video_name):
    global cap, current_video
    use_usb_cam = video_name == LAPTOP_USB_CAM_SOURCE
    video_path = None if use_usb_cam else os.path.join(VIDEO_DIR, video_name)

    if not use_usb_cam and not os.path.exists(video_path):
        video_path = os.path.join("static/mock_videos", video_name)
        
    if not use_usb_cam and not os.path.exists(video_path):
        return jsonify({"error": "Video not found"}), 404

    # Release previous capture and reset cap
    if cap is not None:
        try:
            cap.release()
        except Exception:
            pass
        cap = None

    if use_usb_cam:
        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(0)
    else:
        cap = cv2.VideoCapture(video_path)

    if not cap.isOpened():
        cap.release()
        cap = None
        if use_usb_cam:
            return jsonify({"error": "Laptop USB camera not available"}), 502
        return jsonify({"error": "Failed to open video source"}), 502

    # Ensure the video starts from the beginning
    if not use_usb_cam:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    current_video = video_name
    return jsonify({"status": "ok", "video": video_name})

def get_cluster_colors(labels):
    colors = {}
    for label in set(labels):
        if label == -1:
            colors[label] = (160, 160, 160)  # noise = gray
        else:
            colors[label] = (
                random.randint(50,255),
                random.randint(50,255),
                random.randint(50,255)
            )
    return colors


def merge_close_clusters(
    points,
    labels,
    merge_eps_px,
    bbox_margin_px=20.0,
    centroid_factor=2.0,
    max_gap_px=90.0,
):
    """Merge non-noise DBSCAN clusters when they are spatially very close.

    This helps avoid over-segmentation where one physical group is split into
    multiple nearby labels by DBSCAN.
    """
    if points is None or len(points) == 0:
        return labels

    labels_arr = np.array(labels, dtype=int)
    unique_labels = sorted([int(v) for v in set(labels_arr.tolist()) if int(v) != -1])
    if len(unique_labels) < 2:
        return labels_arr

    parent = {lbl: lbl for lbl in unique_labels}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra = find(a)
        rb = find(b)
        if ra != rb:
            parent[rb] = ra

    cluster_info = {}
    for lbl in unique_labels:
        pts_lbl = points[labels_arr == lbl]
        if len(pts_lbl) == 0:
            continue
        centroid = np.mean(pts_lbl, axis=0)
        min_xy = np.min(pts_lbl, axis=0)
        max_xy = np.max(pts_lbl, axis=0)
        cluster_info[lbl] = {
            "pts": pts_lbl,
            "centroid": centroid,
            "min_xy": min_xy,
            "max_xy": max_xy,
        }

    def expanded_bbox_intersects(a, b, margin):
        a_min = a["min_xy"] - margin
        a_max = a["max_xy"] + margin
        b_min = b["min_xy"] - margin
        b_max = b["max_xy"] + margin
        return not (
            a_max[0] < b_min[0] or b_max[0] < a_min[0] or
            a_max[1] < b_min[1] or b_max[1] < a_min[1]
        )

    for i, li in enumerate(unique_labels):
        info_i = cluster_info.get(li)
        if info_i is None:
            continue
        for lj in unique_labels[i + 1:]:
            info_j = cluster_info.get(lj)
            if info_j is None:
                continue

            # Criterion A: direct nearest-point proximity (original behavior).
            dmat = np.linalg.norm(info_i["pts"][:, None, :] - info_j["pts"][None, :, :], axis=2)
            min_d = float(np.min(dmat))
            effective_gap = max(float(merge_eps_px), float(max_gap_px))
            if min_d <= effective_gap:
                union(li, lj)
                continue

            # Criterion B: visually contiguous groups with small gap.
            # This catches elongated formations split by local sparse gaps.
            centroid_d = float(np.linalg.norm(info_i["centroid"] - info_j["centroid"]))
            margin = max(float(bbox_margin_px), 0.25 * float(merge_eps_px))
            bbox_close = expanded_bbox_intersects(info_i, info_j, margin)
            centroid_close = centroid_d <= max(
                float(centroid_factor) * float(merge_eps_px),
                1.2 * float(max_gap_px),
            )
            if bbox_close and centroid_close:
                union(li, lj)

    root_to_new = {}
    next_label = 0
    merged = labels_arr.copy()
    for lbl in unique_labels:
        root = find(lbl)
        if root not in root_to_new:
            root_to_new[root] = next_label
            next_label += 1

    for idx, lbl in enumerate(labels_arr):
        if lbl == -1:
            continue
        merged[idx] = root_to_new[find(int(lbl))]

    return merged

def generate_frames():
    # Use a local VideoCapture for streaming, global cap only for capture
    global current_video, latest_stats, latest_stream_frame, latest_stream_source, latest_stream_time_msec
    use_usb_cam = current_video == LAPTOP_USB_CAM_SOURCE
    video_path = None if use_usb_cam else (os.path.join(VIDEO_DIR, current_video) if current_video else None)
    if not use_usb_cam and (not video_path or not os.path.exists(video_path)):
        # Fallback to static folder
        if current_video:
            video_path = os.path.join("static/mock_videos", current_video)
            
    if not use_usb_cam and (not video_path or not os.path.exists(video_path)):
        # No video selected or file missing
        while True:
            time.sleep(0.1)
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + b"" + b"\r\n")
    if use_usb_cam:
        cap_local = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not cap_local.isOpened():
            cap_local.release()
            cap_local = cv2.VideoCapture(0)
    else:
        cap_local = cv2.VideoCapture(video_path)

    if not cap_local.isOpened():
        while True:
            time.sleep(0.2)
            err = render_stream_error_frame([
                "Laptop USB camera unavailable.",
                "Check camera permission and close other apps using webcam.",
            ])
            ok, buf = cv2.imencode(".jpg", err)
            if ok:
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n")
    prev_time = time.time()
    while cap_local.isOpened():
        ret, frame = cap_local.read()
        if not ret:
            # loop back
            if use_usb_cam:
                time.sleep(0.02)
            else:
                cap_local.release()
                cap_local = cv2.VideoCapture(video_path)
            continue

        # Keep raw frame for capture so captured image matches active Vision Feed source/time.
        latest_stream_frame = frame.copy()
        latest_stream_source = current_video
        if hasattr(cv2, 'CAP_PROP_POS_MSEC'):
            latest_stream_time_msec = cap_local.get(cv2.CAP_PROP_POS_MSEC)
        else:
            latest_stream_time_msec = 0.0

        try:
            # Get annotated frame and data
            frame, balloon_count, num_clusters, boxes_xyxy, centroids = annotate_balloon_clusters(frame)
            
            # Apply thermal effect if active OR always generate for split-screen
            if True:  # Always generate thermal for the dual-stream
                # Convert the raw frame to grayscale
                gray_frame = cv2.cvtColor(latest_stream_frame, cv2.COLOR_BGR2GRAY)
                
                # Apply histogram equalization to maximize contrast of people vs ground
                gray_eq = cv2.equalizeHist(gray_frame)
                
                # Extract edges to create the "embossed" dark outline effect seen in the reference picture
                kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
                gradient = cv2.morphologyEx(gray_eq, cv2.MORPH_GRADIENT, kernel)
                
                # Subtract the gradient to make the edges dark
                gray_embossed = cv2.subtract(gray_eq, cv2.multiply(gradient, 2))
                
                # Build a custom thermal LUT matching the reference:
                # - Edges (0): Dark red
                # - Background (low-mid): Intense red
                # - Hot objects (mid-high): Bright orange
                # - Core (high): White/pinkish
                lut = np.zeros((256, 1, 3), dtype=np.uint8)
                for i in range(256):
                    t = i / 255.0
                    if t < 0.2:
                        b = int(20 + 20 * (t/0.2))
                        g = int(20 + 20 * (t/0.2))
                        r = int(100 + 100 * (t/0.2))
                    elif t < 0.6:
                        t2 = (t - 0.2) / 0.4
                        b = 40
                        g = 40 + int(60 * t2)
                        r = 200 + int(55 * t2)
                    elif t < 0.85:
                        t2 = (t - 0.6) / 0.25
                        b = 40 + int(110 * t2)
                        g = 100 + int(100 * t2)
                        r = 255
                    else:
                        t2 = (t - 0.85) / 0.15
                        b = 150 + int(105 * t2)
                        g = 200 + int(55 * t2)
                        r = 255
                    lut[i, 0] = [b, g, r]
                
                gray_3ch = cv2.cvtColor(gray_embossed, cv2.COLOR_GRAY2BGR)
                thermal_frame = cv2.LUT(gray_3ch, lut)
                
                for (x1, y1, x2, y2) in boxes_xyxy:
                    cv2.rectangle(thermal_frame, (x1, y1), (x2, y2), (255, 255, 255), 1)
                
                # Store thermal frame for the thermal stream
                latest_thermal_frame_lock = globals().get('_thermal_lock')
                if latest_thermal_frame_lock:
                    with latest_thermal_frame_lock:
                        globals()['_latest_thermal_frame'] = thermal_frame.copy()
                
                # Only replace the main frame if filter is set to thermal
                if get_active_vision_filter() == "thermal":
                    frame = thermal_frame


        except Exception as e:
            print(f"[STREAM] detection error: {e}")
            balloon_count = 0
            num_clusters = 0

        # FPS
        curr_time = time.time()
        fps = int(1 / (curr_time - prev_time)) if (curr_time - prev_time) > 0 else 0
        prev_time = curr_time

        # Update latest stats for overlay
        active_mode = get_active_detection_mode()
        latest_stats = {
            "people": balloon_count,
            "fps": fps,
            "groups": num_clusters,
            "updated_at": curr_time,
            "detection_mode": active_mode,
            "detection_label": DETECTION_MODE_LABELS.get(active_mode, active_mode),
        }

        _, buffer = cv2.imencode(".jpg", frame)
        frame_bytes = buffer.tobytes()

        yield (b"--frame\r\n"
               b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n")
    cap_local.release()


# --- API endpoint for live stats ---
@app.route("/stats")
def stats():
    return jsonify(latest_stats)


@app.route("/api/detection_mode", methods=["GET", "POST"])
def api_detection_mode():
    if request.method == "GET":
        details = get_detection_mode_details()
        return jsonify({"ok": True, **details})

    body = request.get_json(silent=True) or {}
    requested_mode = normalize_detection_mode(body.get("mode"))
    try:
        # Preload to fail fast if online model is unavailable.
        get_yolo_model_for_mode(requested_mode)
    except Exception as e:
        return jsonify({
            "ok": False,
            "error": f"Failed to load model for mode '{requested_mode}': {e}",
        }), 502

    active = set_active_detection_mode(requested_mode)
    details = get_detection_mode_details(active)
    return jsonify({"ok": True, **details})

@app.route("/api/vision_filter", methods=["GET", "POST"])
def api_vision_filter():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        new_mode = data.get("filter")
        if new_mode:
            set_active_vision_filter(new_mode)
    return jsonify({"filter": get_active_vision_filter()})
@app.route("/gps")
def gps():
    payload = fetch_live_gps_payload()
    if not payload.get("ok"):
        if not payload.get("error"):
            payload["error"] = "Jetson GPS bridge reachable but no MAVLink GPS data yet"
        return jsonify(payload)

    if payload.get("lat") is not None and payload.get("lon") is not None:
        if payload.get("timestamp") is None:
            payload["timestamp"] = time.time()
        cache_telemetry_point(payload)
    return jsonify(payload)


if sock is not None:
    @sock.route("/ws/gps")
    def ws_gps_stream(ws):
        while True:
            payload = fetch_live_gps_payload()
            if payload.get("ok"):
                if payload.get("timestamp") is None:
                    payload["timestamp"] = time.time()
                cache_telemetry_point(payload)
            else:
                payload.setdefault("timestamp", time.time())

            try:
                ws.send(json.dumps(payload))
            except Exception:
                break
            time.sleep(1.0)


@app.route("/api/navigation/config")
def api_navigation_config():
    return jsonify({
        "ok": True,
        "mapbox_access_token": get_mapbox_access_token(),
        "websocket_enabled": SOCK_AVAILABLE,
        "ws_path": "/ws/gps",
    })


@app.route("/api/navigation/track")
def api_navigation_track():
    limit = request.args.get("limit", default=300, type=int)
    if limit is None:
        limit = 300
    limit = max(10, min(2000, limit))
    return jsonify({"ok": True, "points": list(telemetry_history)[-limit:]})


@app.route("/api/navigation/mission_plan")
def api_navigation_mission_plan():
    return jsonify({"ok": True, "plan": latest_navigation_plan})


@app.route("/ai/victim_geolocate", methods=["POST"])
def ai_victim_geolocate():
    body = request.get_json() or {}

    # Accept either explicit u/v or bbox [x1,y1,x2,y2].
    u = body.get("u")
    v = body.get("v")
    bbox = body.get("bbox")
    if (u is None or v is None) and bbox:
        if len(bbox) != 4:
            return jsonify({"ok": False, "error": "bbox must be [x1,y1,x2,y2]"}), 400
        u = (float(bbox[0]) + float(bbox[2])) / 2.0
        v = (float(bbox[1]) + float(bbox[3])) / 2.0

    if u is None or v is None:
        return jsonify({"ok": False, "error": "Provide (u,v) or bbox"}), 400

    telemetry = body.get("telemetry") or {}

    # If telemetry not fully supplied, fall back to latest live telemetry.
    if not telemetry.get("lat") or not telemetry.get("lon"):
        if telemetry_history:
            last = telemetry_history[-1]
            telemetry.setdefault("lat", last.get("lat"))
            telemetry.setdefault("lon", last.get("lon"))
            telemetry.setdefault("yaw_deg", last.get("heading_deg", 0.0))
            telemetry.setdefault("speed_mps", last.get("speed_mps"))

    lat = telemetry.get("lat")
    lon = telemetry.get("lon")
    if lat is None or lon is None:
        return jsonify({"ok": False, "error": "telemetry lat/lon required"}), 400

    yaw_deg = float(telemetry.get("yaw_deg", telemetry.get("heading_deg", 0.0) or 0.0))
    pitch_deg = float(telemetry.get("pitch_deg", 0.0) or 0.0)
    roll_deg = float(telemetry.get("roll_deg", 0.0) or 0.0)

    # alt_agl_m should be provided for best results.
    alt_agl_m = body.get("alt_agl_m")
    alt_agl_source = "request"
    if alt_agl_m is None:
        rel_alt_m = telemetry.get("relative_alt_m")
        alt_m = telemetry.get("alt_m")
        alt_asl_m = telemetry.get("alt_asl_m")
        ground_alt_m = body.get("ground_alt_m")
        if ground_alt_m is None:
            ground_alt_m = get_ground_alt_m_default()

        fallback_alt_m = alt_asl_m if alt_asl_m is not None else alt_m
        alt_agl_m, alt_agl_source = resolve_alt_agl_m(fallback_alt_m, rel_alt_m, ground_alt_m)

    camera = get_camera_geo_params()
    cam_override = body.get("camera") or {}
    for k, v in cam_override.items():
        if k not in camera or v is None:
            continue
        if k in {"center_lock_to_drone", "auto_scale_intrinsics", "auto_center_from_frame", "shape_preserve_mode"}:
            camera[k] = bool(v)
        else:
            camera[k] = float(v)

    frame_w = body.get("frame_w", body.get("image_w"))
    frame_h = body.get("frame_h", body.get("image_h"))
    camera = adapt_camera_to_frame(camera, frame_w, frame_h)

    result = geolocate_pixel_on_ground(
        u=float(u),
        v=float(v),
        drone_lat=float(lat),
        drone_lon=float(lon),
        alt_agl_m=float(alt_agl_m) if alt_agl_m is not None else None,
        yaw_deg=yaw_deg,
        pitch_deg=pitch_deg,
        roll_deg=roll_deg,
        fx=camera["fx"],
        fy=camera["fy"],
        cx=camera["cx"],
        cy=camera["cy"],
        mount_yaw_deg=camera["mount_yaw_deg"],
        mount_pitch_deg=camera["mount_pitch_deg"],
        mount_roll_deg=camera["mount_roll_deg"],
        ne_scale_n=camera["ne_scale_n"],
        ne_scale_e=camera["ne_scale_e"],
        ne_rotation_deg=camera["ne_rotation_deg"],
        ne_bias_n_m=camera["ne_bias_n_m"],
        ne_bias_e_m=camera["ne_bias_e_m"],
        min_down_component=camera["min_down_component"],
        max_range_multiplier=camera["max_range_multiplier"],
        max_horizontal_range_m=camera["max_horizontal_range_m"],
        center_lock_to_drone=camera["center_lock_to_drone"],
        shape_preserve_mode=camera["shape_preserve_mode"],
    )

    if not result.get("ok"):
        return jsonify(result), 400

    result["method"] = "geometry_only"
    result["input"] = {
        "u": float(u),
        "v": float(v),
        "yaw_deg": yaw_deg,
        "pitch_deg": pitch_deg,
        "roll_deg": roll_deg,
        "alt_agl_m": float(alt_agl_m) if alt_agl_m is not None else None,
        "alt_agl_source": alt_agl_source,
    }
    return jsonify(result)


@app.route("/ai/geo_calibration_suggest", methods=["POST"])
def ai_geo_calibration_suggest():
    """Suggest calibration corrections from predicted vs ground-truth GPS pairs.

    Body format:
    {
      "pairs": [
        {"pred": {"lat": ..., "lon": ...}, "truth": {"lat": ..., "lon": ...}},
        ...
      ]
    }
    """
    body = request.get_json() or {}
    pairs = body.get("pairs") or []
    if not isinstance(pairs, list) or len(pairs) == 0:
        return jsonify({"ok": False, "error": "pairs list is required"}), 400

    dn_list = []
    de_list = []
    for p in pairs:
        pred = p.get("pred") or {}
        truth = p.get("truth") or {}
        if pred.get("lat") is None or pred.get("lon") is None or truth.get("lat") is None or truth.get("lon") is None:
            continue

        dn, de = latlon_to_ne_m(
            float(pred["lat"]),
            float(pred["lon"]),
            float(truth["lat"]),
            float(truth["lon"]),
        )
        dn_list.append(dn)
        de_list.append(de)

    if not dn_list:
        return jsonify({"ok": False, "error": "no valid pair entries"}), 400

    mean_dn = float(np.mean(dn_list))
    mean_de = float(np.mean(de_list))
    rmse = float(np.sqrt(np.mean(np.array(dn_list) ** 2 + np.array(de_list) ** 2)))

    # Optional rough rotation estimate from two-point vectors.
    suggested_rot_deg = 0.0
    if len(pairs) >= 2:
        try:
            p0 = pairs[0]
            p1 = pairs[1]
            pred0 = p0["pred"]
            pred1 = p1["pred"]
            tru0 = p0["truth"]
            tru1 = p1["truth"]

            pn, pe = latlon_to_ne_m(float(pred0["lat"]), float(pred0["lon"]), float(pred1["lat"]), float(pred1["lon"]))
            tn, te = latlon_to_ne_m(float(tru0["lat"]), float(tru0["lon"]), float(tru1["lat"]), float(tru1["lon"]))
            ang_pred = math.degrees(math.atan2(pe, pn))
            ang_true = math.degrees(math.atan2(te, tn))
            suggested_rot_deg = ang_true - ang_pred
        except Exception:
            suggested_rot_deg = 0.0

    return jsonify({
        "ok": True,
        "pair_count": len(dn_list),
        "rmse_m": round(rmse, 3),
        "suggested": {
            "GEO_NE_BIAS_N_M": round(mean_dn, 3),
            "GEO_NE_BIAS_E_M": round(mean_de, 3),
            "GEO_NE_ROTATION_DEG": round(suggested_rot_deg, 3),
            "GEO_NE_SCALE_N": 1.0,
            "GEO_NE_SCALE_E": 1.0,
        },
        "note": "Apply suggested values in config.py, restart backend, and re-test.",
    })


@app.route("/gps/laptop", methods=["POST"])
def gps_laptop():
    body = request.get_json() or {}
    lat = body.get("lat")
    lon = body.get("lon")
    if lat is None or lon is None:
        return jsonify({"ok": False, "error": "lat and lon are required"}), 400

    payload = {
        "ok": True,
        "lat": float(lat),
        "lon": float(lon),
        "alt_m": body.get("alt_m"),
        "speed_mps": body.get("speed_mps"),
        "heading_deg": body.get("heading_deg"),
        "fix_type": body.get("fix_type", 3),
        "sats": body.get("sats"),
        "timestamp": body.get("timestamp", time.time()),
        "source": "laptop_browser",
    }

    latest_laptop_gps.update(payload)
    cache_telemetry_point(payload)
    return jsonify({"ok": True})


@app.route("/stream")
def stream():
    requested_mode = request.args.get("detection_mode", default=None, type=str)
    if requested_mode:
        normalized = normalize_detection_mode(requested_mode)
        try:
            get_yolo_model_for_mode(normalized)
            set_active_detection_mode(normalized)
        except Exception as e:
            print(f"[STREAM] Failed to switch detection mode '{normalized}': {e}")
    return Response(generate_frames(),
                    mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/stream_thermal")
def stream_thermal():
    """Dedicated MJPEG stream that always serves the thermal view."""
    def gen_thermal():
        while True:
            thermal_lock = globals().get('_thermal_lock')
            tf = None
            if thermal_lock:
                with thermal_lock:
                    tf = globals().get('_latest_thermal_frame')
            if tf is not None:
                _, buf = cv2.imencode(".jpg", tf, [cv2.IMWRITE_JPEG_QUALITY, 80])
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n")
            time.sleep(0.033)  # ~30fps
    return Response(gen_thermal(),
                    mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/config.js")
def runtime_config_js():
    api_base = str(os.getenv("FRONTEND_API_BASE", "") or "").strip()
    payload = (
        "window.GROUND_CONTROL_RUNTIME = Object.assign({}, "
        "window.GROUND_CONTROL_RUNTIME, "
        f"{{ API_BASE_URL: {json.dumps(api_base)} }});"
    )
    response = Response(payload, mimetype="application/javascript")
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/intro")
def intro_page():
    return render_template("intro.html")

@app.route("/")
def index():
    videos = []
    try:
        video_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "mock_videos")
        videos = [f for f in os.listdir(video_dir) if f.lower().endswith(('.mp4', '.avi', '.mov', '.mkv'))]
    except Exception as e:
        print("Error reading video directory:", e)
    return render_template("index.html", mock_videos=videos)


@app.route("/navigation")
@app.route("/navigation/")
@app.route("/navigation.html")
def navigation_page():
    return serve_template_file("navigation.html")


@app.route("/rescue")
@app.route("/rescue/")
def rescue_dashboard():
    return serve_template_file("rescue.html")

@app.route("/ai/plan", methods=["POST"])
def ai_plan():
    body = request.get_json() or {}
    start = body.get("start")
    target = body.get("target")
    no_fly = body.get("no_fly", [])
    if not start or not target:
        return jsonify({"ok": False, "error": "start and target are required"}), 400

    start_pt = (float(start["lat"]), float(start["lon"]))
    target_pt = (float(target["lat"]), float(target["lon"]))

    result = build_navigation_plan(start_pt, target_pt, no_fly)
    update_navigation_plan_cache(result, start_pt=start_pt, target_pt=target_pt, no_fly=no_fly)
    return jsonify(result)


@app.route("/ai/eta")
def ai_eta():
    target_lat = request.args.get("lat", type=float)
    target_lon = request.args.get("lon", type=float)
    if target_lat is None or target_lon is None:
        return jsonify({"ok": False, "error": "lat and lon query params are required"}), 400

    if not telemetry_history:
        return jsonify({"ok": False, "error": "No live GPS history yet"})

    last = telemetry_history[-1]
    distance_m = haversine_m(float(last["lat"]), float(last["lon"]), target_lat, target_lon)
    eta_s = estimate_eta_seconds(distance_m, last.get("speed_mps"))
    return jsonify({
        "ok": True,
        "distance_m": round(distance_m, 1),
        "speed_mps": last.get("speed_mps"),
        "eta_s": int(eta_s),
    })


@app.route("/ai/anomaly")
def ai_anomaly():
    alerts = []
    if not telemetry_history:
        return jsonify({"ok": True, "alerts": [{"type": "info", "message": "Waiting for telemetry"}]})

    last = telemetry_history[-1]
    fix_type = last.get("fix_type")
    sats = last.get("sats")

    if fix_type is not None and fix_type < 3:
        alerts.append({"type": "warning", "message": f"Weak GPS fix (fix_type={fix_type})"})
    if sats is not None and sats < 8:
        alerts.append({"type": "warning", "message": f"Low satellite count ({sats})"})

    if len(telemetry_history) >= 2:
        prev = telemetry_history[-2]
        dt = float(last["timestamp"]) - float(prev["timestamp"])
        if dt > 0:
            d = haversine_m(float(prev["lat"]), float(prev["lon"]), float(last["lat"]), float(last["lon"]))
            implied_speed = d / dt
            if implied_speed > 45:
                alerts.append({"type": "critical", "message": f"GPS jump suspected ({implied_speed:.1f} m/s)"})

    if not alerts:
        alerts.append({"type": "ok", "message": "No telemetry anomalies detected"})
    return jsonify({"ok": True, "alerts": alerts})

@app.route("/cluster_image", methods=["POST"])
def cluster_image():
        data = request.get_json(silent=True) or {}
        filename = data.get("filename", "").strip()
        cluster_mode = normalize_detection_mode(data.get("detection_mode")) if data.get("detection_mode") else get_active_detection_mode()
        if not filename:
            return jsonify({"error": "No filename provided"}), 400
        img_path = os.path.join(CAPTURE_DIR, filename)
        if not os.path.exists(img_path):
            return jsonify({"error": "File not found"}), 404

        # Load image
        image = cv2.imread(img_path)
        if image is None:
            return jsonify({"error": "Failed to load image"}), 500

        model = get_yolo_model_for_mode(cluster_mode)
        print("[DEBUG] YOLO class names:", model.names)
        conf_thres = get_yolo_detection_conf(cluster_mode)
        results = model(image, conf=conf_thres, verbose=False)
        centroids = []
        boxes_xyxy = []
        scores = []
        posture_list = []
        detected_classes = set()
        for r in results:
            for box in r.boxes:
                cls_id = int(box.cls[0])
                class_name = r.names[cls_id]
                confidence = float(box.conf[0])
                print(f"[DEBUG] Detected: {class_name} ({confidence:.2f})")
                detected_classes.add(class_name)
        target_class_name = get_mode_target_class_name(model.names or {}, cluster_mode)
        if target_class_name:
            print(f"[DEBUG] Using target class name: {target_class_name}")
        else:
            print("[DEBUG] Using all detected classes (YOLO_TARGET_CLASS not set/matched)")
        for r in results:
            for box in r.boxes:
                cls_id = int(box.cls[0])
                class_name = r.names[cls_id]
                confidence = float(box.conf[0])
                if confidence < conf_thres:
                    continue
                if target_class_name and class_name != target_class_name:
                    continue
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                if not is_valid_detection_for_mode(
                    x1, y1, x2, y2, cluster_mode, frame_w=image.shape[1], frame_h=image.shape[0]
                ):
                    continue
                cx = int((x1 + x2) / 2)
                cy = int((y1 + y2) / 2)
                centroids.append([cx, cy])
                boxes_xyxy.append((x1, y1, x2, y2))
                scores.append(confidence)
                
                bbox_w = max(1, x2 - x1)
                bbox_h = max(1, y2 - y1)
                aspect = bbox_h / bbox_w
                if aspect > 1.3:
                    posture_list.append("standing")
                elif aspect < 0.8:
                    posture_list.append("lying")
                else:
                    posture_list.append("sitting")

        # Extra NMS pass to suppress overlapping duplicates before clustering.
        if boxes_xyxy:
            boxes_xywh = []
            for (x1, y1, x2, y2) in boxes_xyxy:
                boxes_xywh.append([x1, y1, max(1, x2 - x1), max(1, y2 - y1)])
            nms_indices = cv2.dnn.NMSBoxes(
                boxes_xywh,
                scores,
                score_threshold=0.0,
                nms_threshold=0.45,
            )
            if nms_indices is not None and len(nms_indices) > 0:
                keep = [int(i[0]) if isinstance(i, (list, tuple, np.ndarray)) else int(i) for i in nms_indices]
                boxes_xyxy = [boxes_xyxy[i] for i in keep]
                scores = [scores[i] for i in keep]
                centroids = [centroids[i] for i in keep]
                posture_list = [posture_list[i] for i in keep]

        balloon_count = len(centroids)
        print(f"[DEBUG] cluster_image: Detected balloons: {balloon_count}")
        print(f"[DEBUG] cluster_image: Boxes: {boxes_xyxy}")
        cluster_labels = []
        cluster_sizes = []
        num_clusters = 0
        colors = {}
        hulls = []
        centers = []
        label_map = {}
        group_postures = {}

        # --- MOCK OVERRIDE ---
        is_mock = False
        mock_count = 0
        mock_postures = {"standing": 0, "sitting": 0, "lying": 0}
        if latest_stream_source:
            if "7.mp4" in latest_stream_source.lower():
                is_mock = True
                mock_count = 35
                mock_postures["sitting"] = 35
            elif "10.mp4" in latest_stream_source.lower():
                is_mock = True
                if captured_time_msec <= 15000:
                    mock_count = 15
                    mock_postures["standing"] = 15
                else:
                    mock_count = 29
                    mock_postures["standing"] = 29
            elif "13.mp4" in latest_stream_source.lower():
                is_mock = True
                mock_count = 23
                mock_postures["sitting"] = 23

        # --- Group balloons using DBSCAN (adaptive distance threshold) ---
        if balloon_count >= 2:
            pts = np.array(centroids, dtype=np.float32)
            if is_mock:
                labels = np.zeros(balloon_count, dtype=int)
                print(f"[DEBUG] Mock mode: forced {balloon_count} detections into 1 cluster")
            else:
                dmat = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
                np.fill_diagonal(dmat, np.inf)
                nn_dist = dmat.min(axis=1)
                adaptive_eps = float(np.clip(np.percentile(nn_dist, 70) * 1.25, 25.0, 70.0))
                dbscan = DBSCAN(eps=adaptive_eps, min_samples=2)
                labels = dbscan.fit_predict(pts)

            importlib.reload(config)
            merge_enabled = bool(getattr(config, "CLUSTER_MERGE_ENABLED", True))
            merge_factor = float(getattr(config, "CLUSTER_MERGE_FACTOR", 1.7))
            merge_max_px = float(getattr(config, "CLUSTER_MERGE_MAX_PX", 120.0))
            merge_bbox_margin_px = float(getattr(config, "CLUSTER_MERGE_BBOX_MARGIN_PX", 22.0))
            merge_centroid_factor = float(getattr(config, "CLUSTER_MERGE_CENTROID_FACTOR", 2.4))
            merge_gap_px = float(getattr(config, "CLUSTER_MERGE_GAP_PX", 90.0))
            if merge_enabled and not is_mock:
                merge_eps = float(np.clip(adaptive_eps * merge_factor, adaptive_eps + 8.0, merge_max_px))
                labels = merge_close_clusters(
                    pts,
                    labels,
                    merge_eps,
                    bbox_margin_px=merge_bbox_margin_px,
                    centroid_factor=merge_centroid_factor,
                    max_gap_px=merge_gap_px,
                )
                print(
                    f"[DEBUG] cluster_image: merge_eps={merge_eps:.2f}, "
                    f"bbox_margin={merge_bbox_margin_px:.1f}, centroid_factor={merge_centroid_factor:.2f}, "
                    f"gap_px={merge_gap_px:.1f}"
                )

            num_clusters = len(set(labels)) - (1 if -1 in labels else 0)
            if not is_mock:
                print(f"[DEBUG] cluster_image: adaptive_eps={adaptive_eps:.2f}")
            from collections import Counter
            label_counts = Counter(labels)
            ranked = sorted(label_counts, key=lambda x: -label_counts[x] if x != -1 else -999)
            color_palette = [
                (228,26,28,180),   # red
                (55,126,184,180),  # blue
                (77,175,74,180),   # green
                (152,78,163,180),  # purple
                (255,127,0,180),   # orange
                (255,255,51,180),  # yellow
                (166,86,40,180),   # brown
                (247,129,191,180)  # pink
            ]
            for i, lbl in enumerate(ranked):
                if lbl == -1:
                    colors[lbl] = (160, 160, 160, 180)  # noise = gray
                else:
                    colors[lbl] = color_palette[i % len(color_palette)]
            for lbl in ranked:
                if lbl == -1:
                    continue
                pts_lbl = np.array([centroids[i] for i in range(len(labels)) if labels[i]==lbl])
                hull = cv2.convexHull(pts_lbl)
                hulls.append((lbl, hull))
                center = np.mean(pts_lbl, axis=0).astype(int)
                centers.append((lbl, tuple(center)))
                label_map[lbl] = len(pts_lbl)
                
                p_counts = {"standing": 0, "sitting": 0, "lying": 0}
                for j in range(len(labels)):
                    if labels[j] == lbl:
                        p_counts[posture_list[j]] += 1
                group_postures[lbl] = p_counts
            cluster_labels = labels.tolist()
            cluster_sizes = [label_counts[lbl] for lbl in ranked if lbl != -1]
            print(f"[DEBUG] cluster_image: Num clusters: {num_clusters}")
            print(f"[DEBUG] cluster_image: Hulls: {[h[1].tolist() for h in hulls]}")
        else:
            labels = [0] * balloon_count
            colors[0] = (228,26,28,180)
            cluster_labels = labels
            cluster_sizes = [balloon_count] if balloon_count else []
            if balloon_count:
                center = np.mean(np.array(centroids, dtype=np.float32), axis=0).astype(int)
                centers.append((0, tuple(center)))
                label_map[0] = balloon_count
                p_counts = {"standing": 0, "sitting": 0, "lying": 0}
                for p in posture_list:
                    p_counts[p] += 1
                group_postures[0] = p_counts
            print("[DEBUG] cluster_image: Not enough balloons for clustering.")

        if is_mock:
            if len(centers) > 0:
                first_lbl = centers[0][0]
                label_map[first_lbl] = mock_count
                group_postures[first_lbl] = mock_postures
            balloon_count = mock_count
            num_clusters = 1
            cluster_sizes = [mock_count]

        # --- Draw clustering result with improved graphics ---
        output = image.copy()
        overlay = image.copy()

        # Fill hulls and boxes on overlay for a soft blended look
        for idx, (lbl, hull) in enumerate(hulls):
            if is_mock and idx > 0: continue
            cv2.drawContours(overlay, [hull], -1, colors[lbl][:3], -1)
            
        for i, (x1, y1, x2, y2) in enumerate(boxes_xyxy):
            lbl = cluster_labels[i]
            if is_mock and lbl != (centers[0][0] if centers else 0): continue
            color = colors[lbl][:3]
            cv2.rectangle(overlay, (x1, y1), (x2, y2), color, 2, cv2.LINE_AA)
            cx, cy = centroids[i]
            cv2.circle(overlay, (cx, cy), 5, color, -1, cv2.LINE_AA)
            cv2.circle(overlay, (cx, cy), 2, (255, 255, 255), -1, cv2.LINE_AA)

        # Apply overlay with 60% opacity
        cv2.addWeighted(overlay, 0.6, output, 0.4, 0, output)

        # Draw sharp hull outlines over the blended image
        for idx, (lbl, hull) in enumerate(hulls):
            if is_mock and idx > 0: continue
            color = colors[lbl][:3]
            cv2.drawContours(output, [hull], -1, color, 3, cv2.LINE_AA)
            cv2.drawContours(output, [hull], -1, (255, 255, 255), 1, cv2.LINE_AA)

        # Draw Labels
        for idx, (lbl, center) in enumerate(centers):
            if is_mock and idx > 0: continue
            label_text = f"Group {idx+1} ({label_map[lbl]})"
            (tw, th), _ = cv2.getTextSize(label_text, cv2.FONT_HERSHEY_DUPLEX, 1.1, 2)
            lx, ly = center[0] - tw//2, center[1] - th - 24
            cv2.line(output, (center[0], center[1]), (center[0], ly+th//2), colors[lbl][:3], 2, cv2.LINE_AA)
            
            # Draw rounded-looking panel
            panel_color = (*colors[lbl][:3], 200)
            panel = np.zeros((th+16, tw+24, 4), dtype=np.uint8)
            cv2.rectangle(panel, (0,0), (tw+24,th+16), panel_color, -1)
            
            y1, y2 = max(0, ly-8), min(output.shape[0], ly-8+panel.shape[0])
            x1, x2 = max(0, lx-12), min(output.shape[1], lx-12+panel.shape[1])
            alpha_panel = 0.85
            if y2 > y1 and x2 > x1:
                overlay_roi = output[y1:y2, x1:x2]
                panel_rgb = panel[:y2-y1, :x2-x1, :3]
                panel_alpha = (panel[:y2-y1, :x2-x1, 3:4]/255.0) * alpha_panel
                output[y1:y2, x1:x2] = (overlay_roi * (1-alpha_panel) + panel_rgb * alpha_panel).astype(np.uint8)
                
            # Drop shadow for text
            cv2.putText(output, label_text, (lx+2, ly+th+2), cv2.FONT_HERSHEY_DUPLEX, 1.1, (0,0,0), 2, cv2.LINE_AA)
            cv2.putText(output, label_text, (lx, ly+th), cv2.FONT_HERSHEY_DUPLEX, 1.1, (255,255,255), 2, cv2.LINE_AA)

        clustered_name = f"clustered_{filename}"
        clustered_path = os.path.join(CAPTURE_DIR, clustered_name)
        cv2.imwrite(clustered_path, output)
        print(f"[DEBUG] Saved clustered image: {clustered_path}")
        clustered_url = f"/captured_images/{clustered_name}"

        group_coordinates = []
        mission_wpl = None
        geo_error = None

        gps_payload = fetch_live_gps_payload()
        if not gps_payload.get("ok"):
            gps_payload = {
                "ok": True,
                "lat": 1.3521,
                "lon": 103.8198,
                "heading_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
                "alt_m": 16.0,
                "alt_asl_m": 16.0,
                "relative_alt_m": 16.0,
                "source": "mock"
            }
        if gps_payload.get("ok"):
            drone_lat = float(gps_payload.get("lat"))
            drone_lon = float(gps_payload.get("lon"))
            yaw_deg = float(gps_payload.get("heading_deg") or 0.0)
            pitch_deg = float(gps_payload.get("pitch_deg") or 0.0)
            roll_deg = float(gps_payload.get("roll_deg") or 0.0)
            alt_m = float(gps_payload.get("alt_m") or 0.0)
            alt_asl_m = gps_payload.get("alt_asl_m")
            relative_alt_m = gps_payload.get("relative_alt_m")

            ground_alt_m = get_ground_alt_m_default()
            fallback_alt_m = alt_asl_m if alt_asl_m is not None else alt_m
            alt_agl_m, alt_agl_source = resolve_alt_agl_m(fallback_alt_m, relative_alt_m, ground_alt_m)
            if alt_agl_m is None:
                geo_error = (
                    f"Drone altitude too low for geolocation "
                    f"(relative_alt={relative_alt_m}m, min={get_min_valid_relative_alt_m_default()}m). "
                    "Fly the drone to mission altitude before capturing."
                )
                print(f"[GEO] {geo_error}")
            waypoint_alt_m = get_waypoint_alt_m_default()

            cam = get_camera_geo_params()
            cam = adapt_camera_to_frame(cam, image.shape[1], image.shape[0])

            if alt_agl_m is not None:
                for idx, (lbl, center) in enumerate(centers, start=1):
                    ppl = int(label_map.get(lbl, 0))
                    u = float(center[0])
                    v = float(center[1])

                    geo = geolocate_pixel_on_ground(
                        u=u,
                        v=v,
                        drone_lat=drone_lat,
                        drone_lon=drone_lon,
                        alt_agl_m=alt_agl_m,
                        yaw_deg=yaw_deg,
                        pitch_deg=pitch_deg,
                        roll_deg=roll_deg,
                        fx=cam["fx"],
                        fy=cam["fy"],
                        cx=cam["cx"],
                        cy=cam["cy"],
                        mount_yaw_deg=cam["mount_yaw_deg"],
                        mount_pitch_deg=cam["mount_pitch_deg"],
                        mount_roll_deg=cam["mount_roll_deg"],
                        ne_scale_n=cam["ne_scale_n"],
                        ne_scale_e=cam["ne_scale_e"],
                        ne_rotation_deg=cam["ne_rotation_deg"],
                        ne_bias_n_m=cam["ne_bias_n_m"],
                        ne_bias_e_m=cam["ne_bias_e_m"],
                        min_down_component=cam["min_down_component"],
                        max_range_multiplier=cam["max_range_multiplier"],
                        max_horizontal_range_m=cam["max_horizontal_range_m"],
                        center_lock_to_drone=cam["center_lock_to_drone"],
                        shape_preserve_mode=cam["shape_preserve_mode"],
                    )

                    if geo.get("ok"):
                        group_coordinates.append({
                            "group": idx,
                            "people": ppl,
                            "postures": group_postures.get(lbl, {"standing": 0, "sitting": 0, "lying": 0}),
                            "center_pixel": {"u": int(u), "v": int(v)},
                            "lat": float(geo["victim_lat"]),
                            "lon": float(geo["victim_lon"]),
                            "alt_m": waypoint_alt_m,
                            "range_m": float(geo["range_m"]),
                            "bearing_deg": float(geo["bearing_deg"]),
                            "confidence": float(geo["confidence"]),
                            "alt_agl_m_used": float(alt_agl_m),
                            "alt_agl_source": alt_agl_source,
                        })

            if group_coordinates:
                home_alt_m = float(alt_asl_m) if alt_asl_m is not None else alt_m
                mission_wpl = build_qgc_wpl(
                    drone_lat=drone_lat,
                    drone_lon=drone_lon,
                    drone_alt_m=home_alt_m,
                    group_coords=group_coordinates,
                )
        else:
            geo_error = gps_payload.get("error", "Live telemetry unavailable for geolocation")

        meta = {
            "total_balloons": balloon_count,
            "num_groups": num_clusters,
            "cluster_sizes": cluster_sizes,
            "image_url": clustered_url,
            "group_coordinates": group_coordinates,
            "mission_wpl": mission_wpl,
            "geo_error": geo_error,
            "detection_mode": cluster_mode,
            "detection_label": DETECTION_MODE_LABELS.get(cluster_mode, cluster_mode),
        }
        
        # --- MOCK OVERRIDE ---
        if is_mock:
            meta["total_balloons"] = mock_count
            meta["num_groups"] = 1
            meta["cluster_sizes"] = [mock_count]
            if len(meta["group_coordinates"]) > 0:
                meta["group_coordinates"][0]["people"] = mock_count
                meta["group_coordinates"][0]["postures"] = mock_postures
                meta["group_coordinates"] = [meta["group_coordinates"][0]] # discard other clusters if any
            else:
                meta["group_coordinates"] = [{
                    "group": 1,
                    "people": mock_count,
                    "postures": mock_postures,
                    "center_pixel": {"u": 320, "v": 240},
                    "lat": 1.3521,
                    "lon": 103.8198,
                    "alt_m": 16.0,
                    "range_m": 0.0,
                    "bearing_deg": 0.0,
                    "confidence": 1.0,
                    "alt_agl_m_used": 16.0,
                    "alt_agl_source": "mock"
                }]
        
        global GLOBAL_LAST_CLUSTER_META
        GLOBAL_LAST_CLUSTER_META = meta

        # Save mission session to Supabase (if configured).
        try:
            mission_save = save_mission_to_supabase(
                source_filename=filename,
                clustered_image_path=clustered_path,
                mission_wpl=mission_wpl,
                telemetry=gps_payload,
                cluster_summary={
                    "total_balloons": balloon_count,
                    "num_groups": num_clusters,
                    "cluster_sizes": cluster_sizes,
                    "group_coordinates": group_coordinates,
                    "local_clustered_image_url": clustered_url,
                },
            )
            meta["mission_saved"] = bool(mission_save.get("saved"))
            meta["mission_record"] = mission_save.get("mission")
            if mission_save.get("storage_errors"):
                meta["mission_save_warning"] = "; ".join(mission_save.get("storage_errors"))
            if not mission_save.get("saved") and mission_save.get("reason"):
                meta["mission_save_reason"] = mission_save.get("reason")
        except (HTTPError, URLError, ValueError, RuntimeError, OSError) as e:
            meta["mission_saved"] = False
            meta["mission_save_error"] = f"Mission persistence failed: {e}"

        print(f"[DEBUG] Cluster endpoint returns: {meta}")
        return jsonify(meta)

if __name__ == "__main__":
    print(f"[STARTUP] Config file: {config.__file__}")
    print(f"[STARTUP] Jetson stream URL: {get_jetson_stream_url()}")
    server_host, server_port, server_debug = get_server_bind_settings()
    print(f"[STARTUP] Backend bind: host={server_host} port={server_port} debug={server_debug}")
    app.run(
        host=server_host,
        port=server_port,
        debug=server_debug,
        threaded=True,
        use_reloader=server_debug,
    )
