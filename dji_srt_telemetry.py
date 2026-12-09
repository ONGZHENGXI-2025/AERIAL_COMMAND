"""Parse DJI subtitle telemetry and provide elapsed-video-time lookup."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Optional


_BLOCK_RE = re.compile(
    r"(?ms)^\s*(\d+)\s*\n"
    r"(\d{2}:\d{2}:\d{2}[,.]\d{3})\s+-->\s+"
    r"(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*\n"
    r"(.*?)(?=\n\s*\n|\Z)"
)
_VALUE_RE = {
    "latitude": re.compile(r"\[latitude:\s*([-+]?\d+(?:\.\d+)?)", re.IGNORECASE),
    "longitude": re.compile(r"\[longitude:\s*([-+]?\d+(?:\.\d+)?)", re.IGNORECASE),
    "relative_alt_m": re.compile(r"\[rel_alt:\s*([-+]?\d+(?:\.\d+)?)", re.IGNORECASE),
    "alt_asl_m": re.compile(r"\babs_alt:\s*([-+]?\d+(?:\.\d+)?)", re.IGNORECASE),
    "frame": re.compile(r"\bFrameCnt:\s*(\d+)", re.IGNORECASE),
}
_TIMESTAMP_RE = re.compile(
    r"(?m)(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d{3})"
)


def _subtitle_time(value: str) -> float:
    hours, minutes, seconds = value.replace(",", ".").split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _number(pattern: re.Pattern[str], text: str, cast=float):
    match = pattern.search(text)
    return cast(match.group(1)) if match else None


@dataclass(frozen=True)
class SRTSample:
    index: int
    start_s: float
    end_s: float
    frame: Optional[int]
    timestamp: Optional[float]
    lat: float
    lon: float
    relative_alt_m: Optional[float]
    alt_asl_m: Optional[float]

    def payload(self, source: str) -> dict:
        return {
            "ok": True,
            "lat": self.lat,
            "lon": self.lon,
            "alt_m": self.relative_alt_m,
            "relative_alt_m": self.relative_alt_m,
            "alt_asl_m": self.alt_asl_m,
            "gps_alt_m": self.alt_asl_m,
            "ekf_alt_m": None,
            "alt_source": "DJI_SRT.relative_alt",
            "heading_deg": None,
            "yaw_deg": None,
            "pitch_deg": None,
            "roll_deg": None,
            "speed_mps": None,
            "sats": None,
            "fix_type": 3,
            "battery_pct": None,
            "battery_voltage": None,
            "timestamp": self.timestamp,
            "source": source,
            "telemetry_source": "dji_srt",
            "srt_index": self.index,
            "srt_frame": self.frame,
            "video_offset_s": self.start_s,
        }


def parse_srt_text(text: str) -> list[SRTSample]:
    samples: list[SRTSample] = []
    for match in _BLOCK_RE.finditer(text.replace("\r\n", "\n")):
        index = int(match.group(1))
        start_s = _subtitle_time(match.group(2))
        end_s = _subtitle_time(match.group(3))
        body = match.group(4)
        lat = _number(_VALUE_RE["latitude"], body)
        lon = _number(_VALUE_RE["longitude"], body)
        if lat is None or lon is None:
            continue

        capture_match = _TIMESTAMP_RE.search(body)
        capture_ts = None
        if capture_match:
            parsed = datetime.strptime(capture_match.group(1), "%Y-%m-%d %H:%M:%S.%f")
            capture_ts = parsed.replace(tzinfo=timezone.utc).timestamp()

        samples.append(
            SRTSample(
                index=index,
                start_s=start_s,
                end_s=end_s,
                frame=_number(_VALUE_RE["frame"], body, int),
                timestamp=capture_ts,
                lat=lat,
                lon=lon,
                relative_alt_m=_number(_VALUE_RE["relative_alt_m"], body),
                alt_asl_m=_number(_VALUE_RE["alt_asl_m"], body),
            )
        )

    samples.sort(key=lambda sample: sample.start_s)
    if not samples:
        raise ValueError("No DJI GPS telemetry entries were found in the SRT file")
    return samples


def load_srt(path: str) -> list[SRTSample]:
    with open(path, "r", encoding="utf-8-sig") as source:
        return parse_srt_text(source.read())


def sample_at(samples: list[SRTSample], elapsed_s: float) -> SRTSample:
    if not samples:
        raise ValueError("Telemetry sample list is empty")
    if elapsed_s <= samples[0].start_s:
        return samples[0]

    selected = samples[0]
    for sample in samples:
        if sample.start_s > elapsed_s:
            break
        selected = sample
    return selected


__all__ = ["SRTSample", "load_srt", "parse_srt_text", "sample_at"]
