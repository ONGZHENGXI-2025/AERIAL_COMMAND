from flask import Flask, jsonify
from pymavlink import mavutil
import threading
import time
import os
import math
import socket

app = Flask(__name__)

# MAVLink connection string for the GPS/telemetry source.
# UniRC 7 WiFi hotspot (push mode — UniGCS pushes to laptop):
#   MAVLINK_CONNECTION=udpin:0.0.0.0:14550
# UniRC 7 WiFi (pull mode):
#   MAVLINK_CONNECTION=udp:192.168.144.20:19856
# Serial (Jetson / USB-C):
#   MAVLINK_CONNECTION=/dev/ttyACM0  or  COM3
MAVLINK_CONNECTION = os.getenv("MAVLINK_CONNECTION", "udpin:0.0.0.0:14550")
MAVLINK_BAUD = int(os.getenv("MAVLINK_BAUD", "115200"))
GPS_INTERVAL_HZ = float(os.getenv("GPS_INTERVAL_HZ", "5"))

latest_gps = {
    "ok": False,
    "lat": None,
    "lon": None,
    "alt_m": None,
    "alt_asl_m": None,
    "gps_alt_m": None,
    "relative_alt_m": None,
    "ekf_alt_m": None,
    "alt_source": None,
    "heading_deg": None,
    "yaw_deg": None,
    "speed_mps": None,
    "sats": None,
    "fix_type": None,
    "battery_pct": None,
    "battery_voltage": None,
    "timestamp": None,
    "source": MAVLINK_CONNECTION,
}


def _is_network_link(connection: str) -> bool:
    return any(connection.startswith(p) for p in ("udp:", "tcp:", "udpin:", "udpout:"))


def _is_udp_client_mode(connection: str) -> bool:
    return connection.startswith(("udp:", "udpout:"))


def _open_udp_client(host: str, port: int):
    """Connect to a remote UDP MAVLink server.

    pymavlink's udp: mode calls socket.bind() with the remote IP on Windows,
    causing WinError 10049.  socket.connect() on a UDP socket instead sets the
    default destination AND binds to a local ephemeral port — both send() and
    recv() then work without errors.
    """
    print(f"[GPS] UDP client socket → {host}:{port}")
    raw = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    raw.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    raw.settimeout(2.0)
    raw.connect((host, port))          # ephemeral bind + default destination set

    # mavudp(input=False) skips bind() and just stores target_address — safe on Windows.
    master = mavutil.mavudp(f"{host}:{port}", input=False)
    master.port.close()                # discard the dummy socket mavudp created
    master.port = raw
    master.target_address = None       # use send() (connected socket), not sendto()
    return master


def open_mavlink():
    conn = MAVLINK_CONNECTION
    if conn.startswith(("udp:", "udpout:")):
        # Extract host:port from "udp:host:port" or "udpout:host:port"
        rest = conn.split(":", 1)[1].lstrip(":")  # remove prefix, e.g. "192.168.144.20:19856"
        host, port_str = rest.rsplit(":", 1)
        return _open_udp_client(host, int(port_str))
    if conn.startswith("tcp:"):
        print(f"[GPS] TCP link: {conn}")
        return mavutil.mavlink_connection(conn)
    if conn.startswith("udpin:"):
        # Listen mode (e.g. udpin:0.0.0.0:14550) — pymavlink handles this fine
        print(f"[GPS] Listening: {conn}")
        return mavutil.mavlink_connection(conn)
    # Serial (COM port or /dev/ttyXXX)
    print(f"[GPS] Serial link: {conn} @ {MAVLINK_BAUD}")
    return mavutil.mavlink_connection(conn, baud=MAVLINK_BAUD)


def wait_for_heartbeat_with_probe(master, timeout_s=30):
    """Wait for HEARTBEAT, probing UDP servers that require a client announce."""
    deadline = time.time() + max(1, int(timeout_s))
    last_probe = 0.0
    while time.time() < deadline:
        msg = master.recv_match(type="HEARTBEAT", blocking=True, timeout=1)
        if msg is not None:
            return msg

        if _is_udp_client_mode(MAVLINK_CONNECTION) and (time.time() - last_probe) >= 1.0:
            try:
                master.mav.heartbeat_send(
                    mavutil.mavlink.MAV_TYPE_GCS,
                    mavutil.mavlink.MAV_AUTOPILOT_INVALID,
                    0,
                    0,
                    mavutil.mavlink.MAV_STATE_ACTIVE,
                )
            except Exception:
                # Some endpoints don't accept outbound probe packets; keep waiting.
                pass
            last_probe = time.time()

    raise TimeoutError("No MAVLink HEARTBEAT received")


def request_message_rates(master):
    interval_us = int(1_000_000 / max(1.0, GPS_INTERVAL_HZ))
    for msg_id in (
        mavutil.mavlink.MAVLINK_MSG_ID_GLOBAL_POSITION_INT,
        mavutil.mavlink.MAVLINK_MSG_ID_GPS_RAW_INT,
        mavutil.mavlink.MAVLINK_MSG_ID_ATTITUDE,
        mavutil.mavlink.MAVLINK_MSG_ID_SYS_STATUS,
        mavutil.mavlink.MAVLINK_MSG_ID_BATTERY_STATUS,
    ):
        master.mav.command_long_send(
            master.target_system,
            master.target_component,
            mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL,
            0,
            msg_id,
            interval_us,
            0, 0, 0, 0, 0,
        )
    print(f"[GPS] Requested 5 message types @ {GPS_INTERVAL_HZ:.1f} Hz")


def mavlink_reader():
    global latest_gps
    while True:
        try:
            master = open_mavlink()
            print("[GPS] Waiting for heartbeat…")
            wait_for_heartbeat_with_probe(master, timeout_s=30)
            print(f"[GPS] Heartbeat OK — system {master.target_system}")
            request_message_rates(master)

            while True:
                msg = master.recv_match(
                    type=["GLOBAL_POSITION_INT", "GPS_RAW_INT", "ATTITUDE", "SYS_STATUS", "BATTERY_STATUS"],
                    blocking=True, timeout=2,
                )
                if msg is None:
                    continue

                mtype = msg.get_type()
                now = time.time()

                if mtype == "GLOBAL_POSITION_INT":
                    ekf_alt_m = msg.alt / 1000.0
                    relative_alt_m = msg.relative_alt / 1000.0
                    heading_deg = None if msg.hdg == 65535 else msg.hdg / 100.0
                    speed_mps = (msg.vx ** 2 + msg.vy ** 2) ** 0.5 / 100.0
                    latest_gps.update({
                        "ok": True,
                        "lat": msg.lat / 1e7,
                        "lon": msg.lon / 1e7,
                        "alt_m": relative_alt_m,
                        "alt_asl_m": ekf_alt_m,
                        "ekf_alt_m": ekf_alt_m,
                        "relative_alt_m": relative_alt_m,
                        "heading_deg": heading_deg,
                        "speed_mps": speed_mps,
                        "alt_source": "GLOBAL_POSITION_INT.relative_alt",
                        "timestamp": now,
                        "source": MAVLINK_CONNECTION,
                    })

                elif mtype == "GPS_RAW_INT":
                    gps_alt_mm = getattr(msg, "alt", None)
                    latest_gps.update({
                        "ok": True,
                        "sats": getattr(msg, "satellites_visible", None),
                        "fix_type": getattr(msg, "fix_type", None),
                        "gps_alt_m": gps_alt_mm / 1000.0 if gps_alt_mm is not None else None,
                        "timestamp": now,
                        "source": MAVLINK_CONNECTION,
                    })

                elif mtype == "ATTITUDE":
                    # yaw in radians → degrees, normalised 0–360
                    yaw_deg = math.degrees(msg.yaw) % 360
                    latest_gps.update({
                        "yaw_deg": round(yaw_deg, 1),
                        "timestamp": now,
                    })

                elif mtype == "SYS_STATUS":
                    batt_pct = getattr(msg, "battery_remaining", None)
                    voltage = getattr(msg, "voltage_battery", None)
                    latest_gps.update({
                        "battery_pct": batt_pct if batt_pct not in (None, 255, -1) else None,
                        "battery_voltage": round(voltage / 1000.0, 2) if voltage else None,
                        "timestamp": now,
                    })

                elif mtype == "BATTERY_STATUS":
                    batt_pct = getattr(msg, "battery_remaining", None)
                    pack_voltage_v = None

                    voltages = getattr(msg, "voltages", None)
                    if isinstance(voltages, (list, tuple)):
                        valid_cells_mv = [
                            int(v) for v in voltages
                            if isinstance(v, (int, float)) and v not in (0, 65535, 65534)
                        ]
                        if valid_cells_mv:
                            pack_voltage_v = round(sum(valid_cells_mv) / 1000.0, 2)

                    update_payload = {"timestamp": now}
                    if batt_pct not in (None, 255, -1):
                        update_payload["battery_pct"] = batt_pct
                    if pack_voltage_v is not None:
                        update_payload["battery_voltage"] = pack_voltage_v
                    latest_gps.update(update_payload)

        except Exception as e:
            print(f"[GPS] Link error: {e} — reconnecting in 3 s")
            latest_gps["ok"] = False
            time.sleep(3)


@app.route("/gps")
def gps():
    return jsonify(latest_gps)


@app.route("/")
def root():
    return "GPS bridge is running. Use /gps"


if __name__ == "__main__":
    t = threading.Thread(target=mavlink_reader, daemon=True)
    t.start()
    app.run(host="0.0.0.0", port=5002, debug=False, threaded=True)


if __name__ == "__main__":
    t = threading.Thread(target=mavlink_reader, daemon=True)
    t.start()
    app.run(host="0.0.0.0", port=5002, debug=False, threaded=True)
