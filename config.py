import os
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Jetson endpoint used by the ground control backend.
# Default points to Jetson Tailscale IP so it remains reachable over LTE.
JETSON_IP = os.getenv("JETSON_IP", "100.67.34.7")
JETSON_PORT = os.getenv("JETSON_PORT", "5001")

# Flask backend bind settings (used by app.py).
# Keep host as 0.0.0.0 so the backend is reachable via LTE/Tailscale.
APP_HOST = "0.0.0.0"
APP_PORT = 5001
APP_DEBUG = False

# Supabase integration (set with environment variables in production).
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_API_KEY = os.getenv("SUPABASE_API_KEY", "")
SUPABASE_AUTH_BEARER = os.getenv("SUPABASE_AUTH_BEARER", "")
SUPABASE_MISSIONS_TABLE = os.getenv("SUPABASE_MISSIONS_TABLE", "missions")
SUPABASE_IMAGES_BUCKET = os.getenv("SUPABASE_IMAGES_BUCKET", "clustered-images")
SUPABASE_WAYPOINTS_BUCKET = os.getenv("SUPABASE_WAYPOINTS_BUCKET", "waypoint-files")
SUPABASE_RESCUE_TEAMS_TABLE = os.getenv("SUPABASE_RESCUE_TEAMS_TABLE", "rescue_teams")
SUPABASE_RESCUE_GROUPS_TABLE = os.getenv("SUPABASE_RESCUE_GROUPS_TABLE", "rescue_groups")
SUPABASE_MESSAGES_TABLE = os.getenv("SUPABASE_MESSAGES_TABLE", "team_messages")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
CHAT_SYSTEM_PROMPT = os.getenv("CHAT_SYSTEM_PROMPT", "You are 'Ground Control AI', a highly intelligent but very conversational, friendly, and human-like teammate for a search and rescue squad. Speak naturally, be concise, avoid sounding like a robot or generating lists. Just chat like a normal person helping out the team.")

# Optional hostname mode. If your laptop can resolve jetson-nano on the network,
# set USE_HOSTNAME = True and keep JETSON_HOSTNAME updated.
JETSON_HOSTNAME = os.getenv("JETSON_HOSTNAME", "jetson-nano")
USE_HOSTNAME = os.getenv("USE_HOSTNAME", "False").strip().lower() in {"1", "true", "yes", "on"}

# Video source mode controls which stream the backend reads from.
#   jetson_http  — Jetson Nano HTTP MJPEG stream (default, LTE pipeline)
#   unirc_rtsp   — UniRC 7 Series Ground Station RTSP stream (dedicated radio link)
#   rtsp_direct  — Any custom RTSP URL via RTSP_STREAM_URL
VIDEO_SOURCE_MODE = os.getenv("VIDEO_SOURCE_MODE", "local_file")

# UniRC 7 Series Ground Station RTSP output.
# Typical UniRC hotspot setup:
#   1) Enable WLAN Hotspot on UniRC 7 and connect laptop to it
#   2) Disable laptop Ethernet adapter if connected (can block UDP routing)
#   3) Use UniRC RTSP endpoint below (or your unit's equivalent)
UNIRC_RTSP_URL = os.getenv("UNIRC_RTSP_URL", "rtsp://192.168.144.25:8554/video1")
# Optional comma-separated RTSP paths/URLs to probe if UNIRC_RTSP_URL fails.
# Example:
#   UNIRC_RTSP_CANDIDATES=/video0,/video1,/live,/h264/ch1/main/av_stream
UNIRC_RTSP_CANDIDATES = os.getenv("UNIRC_RTSP_CANDIDATES", "")
# Force RTSP transport for UniRC links ("tcp" recommended for WiFi stability).
UNIRC_RTSP_TRANSPORT = os.getenv("UNIRC_RTSP_TRANSPORT", "tcp")
# Live stream processing mode:
#   auto  -> disable AI overlay for UniRC RTSP (favor smooth realtime), enable elsewhere
#   on    -> always run AI overlay
#   off   -> always raw passthrough video
LIVE_STREAM_ENABLE_AI = os.getenv("LIVE_STREAM_ENABLE_AI", "auto")
# Reconnect and read tuning for unstable RTSP links.
LIVE_STREAM_RECONNECT_DELAY_S = float(os.getenv("LIVE_STREAM_RECONNECT_DELAY_S", "0.8"))
LIVE_STREAM_READ_RETRY_LIMIT = int(os.getenv("LIVE_STREAM_READ_RETRY_LIMIT", "45"))
LIVE_STREAM_OPEN_TIMEOUT_MS = int(os.getenv("LIVE_STREAM_OPEN_TIMEOUT_MS", "5000"))
LIVE_STREAM_READ_TIMEOUT_MS = int(os.getenv("LIVE_STREAM_READ_TIMEOUT_MS", "3000"))
LIVE_STREAM_PROBE_ATTEMPTS = int(os.getenv("LIVE_STREAM_PROBE_ATTEMPTS", "80"))
LIVE_STREAM_PROBE_SLEEP_S = float(os.getenv("LIVE_STREAM_PROBE_SLEEP_S", "0.05"))
# Run YOLO inference only every Nth frame to reduce CPU load while keeping stream smooth.
# 1 = every frame (full AI, low FPS on weak hardware)
# 3 = every 3rd frame (balanced, recommended for laptop)
# 5 = every 5th frame (very smooth, lower detection density)
YOLO_FRAME_SKIP = int(os.getenv("YOLO_FRAME_SKIP", "3"))
# Live-stream YOLO confidence threshold (lower = more detections, more false positives).
YOLO_LIVE_CONF = float(os.getenv("YOLO_LIVE_CONF", "0.25"))
# People-mode confidence threshold (higher to reduce chair/object false positives).
YOLO_PEOPLE_CONF = float(os.getenv("YOLO_PEOPLE_CONF", "0.55"))
# Detection mode:
#   balloon       -> local custom balloon model
#   people_online -> online general people model (person class)
YOLO_DETECTION_MODE = os.getenv("YOLO_DETECTION_MODE", "people_online").strip().lower()
# Local balloon model path.
YOLO_BALLOON_MODEL_PATH = os.getenv("YOLO_BALLOON_MODEL_PATH", "weights.pt")
# Online people model path (Ultralytics will download if missing).
YOLO_PEOPLE_MODEL_PATH = os.getenv("YOLO_PEOPLE_MODEL_PATH", "yolov8n.pt")
YOLO_PEOPLE_CONF = 0.25
# People-mode shape filters (applied only when detection mode = people_online).
YOLO_PEOPLE_MIN_BOX_AREA = int(os.getenv("YOLO_PEOPLE_MIN_BOX_AREA", "900"))
YOLO_PEOPLE_MIN_HEIGHT_WIDTH_RATIO = float(os.getenv("YOLO_PEOPLE_MIN_HEIGHT_WIDTH_RATIO", "1.05"))
YOLO_PEOPLE_MAX_BOX_AREA_RATIO = float(os.getenv("YOLO_PEOPLE_MAX_BOX_AREA_RATIO", "0.45"))
# Optional class filter. Leave empty to accept all detected classes from weights.pt.
YOLO_TARGET_CLASS = os.getenv("YOLO_TARGET_CLASS", "").strip()
# Aspect ratio filter: reject detections whose bbox width/height ratio is outside this range.
# Balloons are roughly circular (ratio ~1.0). White lines produce very elongated boxes.
# Set YOLO_MIN_ASPECT=0 and YOLO_MAX_ASPECT=999 to disable.
YOLO_MIN_ASPECT = float(os.getenv("YOLO_MIN_ASPECT", "0.35"))
YOLO_MAX_ASPECT = float(os.getenv("YOLO_MAX_ASPECT", "2.8"))
# Minimum bounding box area (pixels²) — filters tiny noise detections from line edges.
YOLO_MIN_BOX_AREA = int(os.getenv("YOLO_MIN_BOX_AREA", "400"))
# Downscale frame before live YOLO inference (max side in pixels). Lower = faster.
YOLO_INFER_MAX_DIM = int(os.getenv("YOLO_INFER_MAX_DIM", "832"))
# Live MJPEG output tuning for long flights.
LIVE_STREAM_TARGET_FPS = float(os.getenv("LIVE_STREAM_TARGET_FPS", "12.0"))
LIVE_STREAM_JPEG_QUALITY = int(os.getenv("LIVE_STREAM_JPEG_QUALITY", "70"))
LIVE_STREAM_MAX_WIDTH = int(os.getenv("LIVE_STREAM_MAX_WIDTH", "960"))

# Generic RTSP URL used when VIDEO_SOURCE_MODE=rtsp_direct.
RTSP_STREAM_URL = os.getenv("RTSP_STREAM_URL", "")

if VIDEO_SOURCE_MODE == "local_file":
    CAMERA_STREAM = os.getenv("CAMERA_STREAM", "static/mock_videos/7.mp4")
elif VIDEO_SOURCE_MODE == "unirc_rtsp":
    CAMERA_STREAM = UNIRC_RTSP_URL
elif VIDEO_SOURCE_MODE == "rtsp_direct" and RTSP_STREAM_URL:
    CAMERA_STREAM = RTSP_STREAM_URL
elif USE_HOSTNAME:
    CAMERA_STREAM = f"http://{JETSON_HOSTNAME}:{JETSON_PORT}/video"
else:
    CAMERA_STREAM = f"http://{JETSON_IP}:{JETSON_PORT}/video"

# GPS telemetry source settings.
# jetson_http: backend reads telemetry JSON from GPS_SOURCE_URL
# disabled: disables map polling
GPS_SOURCE_MODE = os.getenv("GPS_SOURCE_MODE", "jetson_http")
JETSON_GPS_PORT = os.getenv("JETSON_GPS_PORT", "5002")
GPS_SOURCE_URL = os.getenv("GPS_SOURCE_URL", "").strip()

if not GPS_SOURCE_URL:
    # When running jetson_gps_bridge.py locally (UniRC WiFi setup),
    # the bridge is on localhost. Fall back to Jetson IP for remote setups.
    local_bridge = os.getenv("LOCAL_GPS_BRIDGE", "1")
    if local_bridge.strip().lower() in ("1", "true", "yes", "on"):
        GPS_SOURCE_URL = f"http://127.0.0.1:{JETSON_GPS_PORT}/gps"
    elif USE_HOSTNAME:
        GPS_SOURCE_URL = f"http://{JETSON_HOSTNAME}:{JETSON_GPS_PORT}/gps"
    else:
        GPS_SOURCE_URL = f"http://{JETSON_IP}:{JETSON_GPS_PORT}/gps"

# AI planning defaults
CRUISE_SPEED_MPS = 8.0
AI_SAFE_RADIUS_M = 35.0
MAPBOX_ACCESS_TOKEN = os.getenv("MAPBOX_ACCESS_TOKEN", "")

# Telemetry quality checks
GPS_STALE_THRESHOLD_S = 3.0

# Camera geometry defaults for victim geolocation MVP.
# These should be replaced with calibrated values from your camera.
CAMERA_FX_PX = 900.0
CAMERA_FY_PX = 900.0
CAMERA_CX_PX = 640.0
CAMERA_CY_PX = 360.0

# Calibration reference frame used for the intrinsics above.
CAMERA_CALIB_WIDTH_PX = 1280.0
CAMERA_CALIB_HEIGHT_PX = 720.0

# Camera mount angles (camera frame -> drone body frame).
# For down-facing camera, pitch is often around -90 deg.
CAMERA_MOUNT_YAW_DEG = 0.0
CAMERA_MOUNT_PITCH_DEG = -90.0
CAMERA_MOUNT_ROLL_DEG = 0.0

# Ground reference altitude (MSL) for converting MSL altitude to AGL in geometry.
GEO_GROUND_ALT_M = 0.0

# Altitude written into exported QGC mission waypoints.
MISSION_WAYPOINT_ALT_M = float(os.getenv("MISSION_WAYPOINT_ALT_M", "16.0"))
# Hold time (seconds) at each generated waypoint (param1 for NAV_WAYPOINT).
MISSION_WAYPOINT_HOLD_S = float(os.getenv("MISSION_WAYPOINT_HOLD_S", "10.0"))

# Post-DBSCAN merge to reduce over-splitting of very close groups.
CLUSTER_MERGE_ENABLED = True
CLUSTER_MERGE_FACTOR = 2.2
CLUSTER_MERGE_MAX_PX = 180.0
CLUSTER_MERGE_BBOX_MARGIN_PX = 36.0
CLUSTER_MERGE_CENTROID_FACTOR = 4.2
CLUSTER_MERGE_GAP_PX = 95.0

# Geolocation calibration in local N/E plane.
# Use these to correct systematic offset/rotation/scale errors after field tests.
GEO_NE_SCALE_N = 1.0
GEO_NE_SCALE_E = 1.0
GEO_NE_ROTATION_DEG = 0.0
GEO_NE_BIAS_N_M = 0.0
GEO_NE_BIAS_E_M = 0.0

# Robust projection safety for edge groups.
# Higher GEO_MIN_DOWN_COMPONENT improves stability but can reduce precision.
GEO_MIN_DOWN_COMPONENT = 0.15
# Max horizontal range as multiplier of altitude AGL to avoid outliers.
GEO_MAX_RANGE_MULTIPLIER = 12.0
# Absolute max horizontal range (meters). If set, applies in addition to multiplier cap.
GEO_MAX_HORIZONTAL_RANGE_M = 120.0

# Automatically adapt intrinsics to current frame size to reduce scale errors
# when source videos do not match calibration resolution.
GEO_AUTO_SCALE_INTRINSICS = True
# Automatically set principal point to frame center for center-lock workflow.
GEO_AUTO_CENTER_FROM_FRAME = True

# Preserve relative image geometry in waypoint projection (useful for matching
# crossing-line shape between clustered image and mission map).
GEO_SHAPE_PRESERVE_MODE = True

# If True, force image center (cx, cy) to map to the drone GPS position.
# This is useful when mission workflow defines frame center as drone location.
GEO_CENTER_LOCK_TO_DRONE = True

# Ignore very small relative altitude values (often near-zero on ground or bad reset)
# and fall back to alt_m - GEO_GROUND_ALT_M for projection scale.
GEO_MIN_VALID_RELATIVE_ALT_M = 3.0
