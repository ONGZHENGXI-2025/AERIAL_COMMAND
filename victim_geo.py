import math


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _matmul3(a, b):
    return [
        [
            a[r][0] * b[0][c] + a[r][1] * b[1][c] + a[r][2] * b[2][c]
            for c in range(3)
        ]
        for r in range(3)
    ]


def _matvec3(m, v):
    return [
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    ]


def _normalize3(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n <= 1e-9:
        return None
    return [v[0] / n, v[1] / n, v[2] / n]


def _rot_x(rad):
    c = math.cos(rad)
    s = math.sin(rad)
    return [[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]]


def _rot_y(rad):
    c = math.cos(rad)
    s = math.sin(rad)
    return [[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]]


def _rot_z(rad):
    c = math.cos(rad)
    s = math.sin(rad)
    return [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]


def r_body_to_ned(yaw_deg, pitch_deg, roll_deg):
    # Aerospace sequence in NED: Rz(yaw) * Ry(pitch) * Rx(roll)
    y = math.radians(yaw_deg)
    p = math.radians(pitch_deg)
    r = math.radians(roll_deg)
    return _matmul3(_matmul3(_rot_z(y), _rot_y(p)), _rot_x(r))


def r_cam_to_body(mount_yaw_deg, mount_pitch_deg, mount_roll_deg):
    # Camera mount transform from camera frame to body frame.
    y = math.radians(mount_yaw_deg)
    p = math.radians(mount_pitch_deg)
    r = math.radians(mount_roll_deg)
    return _matmul3(_matmul3(_rot_z(y), _rot_y(p)), _rot_x(r))


def pixel_to_camera_ray(u, v, fx, fy, cx, cy):
    if abs(fx) < 1e-9 or abs(fy) < 1e-9:
        return None
    x = (u - cx) / fx
    y = (v - cy) / fy
    # Pinhole camera ray in camera coordinates.
    return _normalize3([x, y, 1.0])


def ned_offset_to_latlon(lat_deg, lon_deg, north_m, east_m):
    meters_per_deg_lat = 111320.0
    meters_per_deg_lon = max(1e-6, 111320.0 * math.cos(math.radians(lat_deg)))
    dlat = north_m / meters_per_deg_lat
    dlon = east_m / meters_per_deg_lon
    return lat_deg + dlat, lon_deg + dlon


def geolocate_pixel_on_ground(
    u,
    v,
    drone_lat,
    drone_lon,
    alt_agl_m,
    yaw_deg,
    pitch_deg,
    roll_deg,
    fx,
    fy,
    cx,
    cy,
    mount_yaw_deg,
    mount_pitch_deg,
    mount_roll_deg,
    ne_scale_n=1.0,
    ne_scale_e=1.0,
    ne_rotation_deg=0.0,
    ne_bias_n_m=0.0,
    ne_bias_e_m=0.0,
    min_down_component=0.15,
    max_range_multiplier=12.0,
    max_horizontal_range_m=None,
    center_lock_to_drone=False,
    shape_preserve_mode=False,
):
    if alt_agl_m is None or alt_agl_m <= 0:
        return {"ok": False, "error": "alt_agl_m must be > 0"}

    if shape_preserve_mode:
        # Shape-preserving mode for mission planning:
        # map pixel offsets (relative to frame center) directly to local offsets,
        # then rotate by yaw. This preserves crossing/ordering geometry from image.
        if abs(fx) < 1e-9 or abs(fy) < 1e-9:
            return {"ok": False, "error": "invalid camera intrinsics"}

        dx = float(u - cx)
        dy = float(v - cy)

        # Approximate meters-per-pixel from altitude and focal lengths.
        mx = float(alt_agl_m) / max(1e-6, abs(float(fx)))
        my = float(alt_agl_m) / max(1e-6, abs(float(fy)))

        # Camera/image convention: +x right, +y down.
        # Forward in ground plane is opposite of image-down direction.
        forward_m = -dy * my
        right_m = dx * mx

        yaw = math.radians(float(yaw_deg))
        raw_north_m = math.cos(yaw) * forward_m - math.sin(yaw) * right_m
        raw_east_m = math.sin(yaw) * forward_m + math.cos(yaw) * right_m

        # Calibration transform in local N/E plane.
        n_scaled = raw_north_m * float(ne_scale_n)
        e_scaled = raw_east_m * float(ne_scale_e)
        rot = math.radians(float(ne_rotation_deg))
        c = math.cos(rot)
        s = math.sin(rot)
        north_m = c * n_scaled - s * e_scaled + float(ne_bias_n_m)
        east_m = s * n_scaled + c * e_scaled + float(ne_bias_e_m)

        max_horiz = max(1.0, float(max_range_multiplier)) * float(alt_agl_m)
        if max_horizontal_range_m is not None:
            max_horiz = min(max_horiz, max(1.0, float(max_horizontal_range_m)))

        horizontal_range_m = math.sqrt(north_m * north_m + east_m * east_m)
        if horizontal_range_m > max_horiz:
            scale = max_horiz / max(1e-6, horizontal_range_m)
            north_m *= scale
            east_m *= scale
            horizontal_range_m = max_horiz

        victim_lat, victim_lon = ned_offset_to_latlon(drone_lat, drone_lon, north_m, east_m)
        slant_range_m = math.sqrt(horizontal_range_m * horizontal_range_m + float(alt_agl_m) * float(alt_agl_m))
        bearing_deg = (math.degrees(math.atan2(east_m, north_m)) + 360.0) % 360.0

        return {
            "ok": True,
            "victim_lat": victim_lat,
            "victim_lon": victim_lon,
            "range_m": horizontal_range_m,
            "slant_range_m": slant_range_m,
            "bearing_deg": bearing_deg,
            "confidence": 0.86,
            "debug": {
                "shape_preserve_mode": True,
                "dx_px": round(dx, 3),
                "dy_px": round(dy, 3),
                "mx_m_per_px": round(mx, 6),
                "my_m_per_px": round(my, 6),
                "raw_north_m": round(raw_north_m, 3),
                "raw_east_m": round(raw_east_m, 3),
                "north_m": round(north_m, 3),
                "east_m": round(east_m, 3),
                "alt_agl_m": alt_agl_m,
                "calibration": {
                    "ne_scale_n": float(ne_scale_n),
                    "ne_scale_e": float(ne_scale_e),
                    "ne_rotation_deg": float(ne_rotation_deg),
                    "ne_bias_n_m": float(ne_bias_n_m),
                    "ne_bias_e_m": float(ne_bias_e_m),
                },
            },
        }

    ray_cam = pixel_to_camera_ray(u, v, fx, fy, cx, cy)
    if ray_cam is None:
        return {"ok": False, "error": "invalid camera intrinsics"}

    r_cb = r_cam_to_body(mount_yaw_deg, mount_pitch_deg, mount_roll_deg)
    r_bn = r_body_to_ned(yaw_deg, pitch_deg, roll_deg)

    ray_body = _matvec3(r_cb, ray_cam)
    ray_ned = _matvec3(r_bn, ray_body)
    ray_ned = _normalize3(ray_ned)
    if ray_ned is None:
        return {"ok": False, "error": "ray normalization failed"}

    # Ground plane at Down = +alt_agl_m relative to drone in NED frame.
    # Use a robust clamp so groups near image edge still get usable coordinates.
    rz_raw = float(ray_ned[2])
    rz = abs(rz_raw)
    rz_floor = max(1e-3, float(min_down_component))
    fallback_used = rz < rz_floor
    rz = max(rz, rz_floor)

    t = alt_agl_m / rz

    # Avoid extreme outliers when ray is almost parallel to ground.
    max_horiz = max(1.0, float(max_range_multiplier)) * float(alt_agl_m)
    if max_horizontal_range_m is not None:
        max_horiz = min(max_horiz, max(1.0, float(max_horizontal_range_m)))
    raw_north_m = t * ray_ned[0]
    raw_east_m = t * ray_ned[1]

    # Optional center-lock correction:
    # Force image center (cx, cy) to map to drone GPS, then measure all
    # detections as offsets from that center ray-ground intersection.
    center_shift_n_m = 0.0
    center_shift_e_m = 0.0
    if center_lock_to_drone:
        center_ray_cam = pixel_to_camera_ray(cx, cy, fx, fy, cx, cy)
        if center_ray_cam is not None:
            center_ray_body = _matvec3(r_cb, center_ray_cam)
            center_ray_ned = _matvec3(r_bn, center_ray_body)
            center_ray_ned = _normalize3(center_ray_ned)
            if center_ray_ned is not None:
                c_rz = max(abs(float(center_ray_ned[2])), rz_floor)
                c_t = alt_agl_m / c_rz
                center_shift_n_m = c_t * center_ray_ned[0]
                center_shift_e_m = c_t * center_ray_ned[1]
                raw_north_m -= center_shift_n_m
                raw_east_m -= center_shift_e_m

    # Calibration transform in local N/E plane:
    # 1) anisotropic scale, 2) in-plane rotation, 3) translation bias.
    n_scaled = raw_north_m * float(ne_scale_n)
    e_scaled = raw_east_m * float(ne_scale_e)
    rot = math.radians(float(ne_rotation_deg))
    c = math.cos(rot)
    s = math.sin(rot)
    north_m = c * n_scaled - s * e_scaled + float(ne_bias_n_m)
    east_m = s * n_scaled + c * e_scaled + float(ne_bias_e_m)

    victim_lat, victim_lon = ned_offset_to_latlon(drone_lat, drone_lon, north_m, east_m)

    horizontal_range_m = math.sqrt(north_m * north_m + east_m * east_m)
    if horizontal_range_m > max_horiz:
        scale = max_horiz / max(1e-6, horizontal_range_m)
        north_m *= scale
        east_m *= scale
        horizontal_range_m = max_horiz
        victim_lat, victim_lon = ned_offset_to_latlon(drone_lat, drone_lon, north_m, east_m)
    slant_range_m = t
    bearing_deg = (math.degrees(math.atan2(east_m, north_m)) + 360.0) % 360.0

    # Simple geometry confidence: stronger when ray points downward confidently.
    conf_geom = _clamp((rz - 0.1) / 0.9, 0.0, 1.0)
    if fallback_used:
        conf_geom *= 0.55

    return {
        "ok": True,
        "victim_lat": victim_lat,
        "victim_lon": victim_lon,
        "range_m": horizontal_range_m,
        "slant_range_m": slant_range_m,
        "bearing_deg": bearing_deg,
        "confidence": round(conf_geom, 3),
        "debug": {
            "ray_ned": [round(ray_ned[0], 6), round(ray_ned[1], 6), round(ray_ned[2], 6)],
            "rz_raw": round(rz_raw, 6),
            "rz_used": round(rz, 6),
            "fallback_used": fallback_used,
            "raw_north_m": round(raw_north_m, 3),
            "raw_east_m": round(raw_east_m, 3),
            "center_shift_n_m": round(center_shift_n_m, 3),
            "center_shift_e_m": round(center_shift_e_m, 3),
            "north_m": round(north_m, 3),
            "east_m": round(east_m, 3),
            "alt_agl_m": alt_agl_m,
            "calibration": {
                "ne_scale_n": float(ne_scale_n),
                "ne_scale_e": float(ne_scale_e),
                "ne_rotation_deg": float(ne_rotation_deg),
                "ne_bias_n_m": float(ne_bias_n_m),
                "ne_bias_e_m": float(ne_bias_e_m),
            },
        },
    }
