"""Thread-safe 10 Hz live ring-buffer + Start/Stop Drive Recorder & Replayer (SRP)."""

from __future__ import annotations

import csv
import io
import threading
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from safebridge.oem.plugin import ManufacturerPlugin
from safebridge.transport.drive_sim import (
    ChannelMeta,
    DriveScenario,
    TelemetrySample,
    VehicleDriveSimulator,
)


@dataclass(frozen=True)
class TimelineBookmark:
    t_s: float
    label: str
    severity: str = "INFO"


@dataclass
class DriveRecording:
    id: str
    name: str
    vin: str
    manufacturer_id: str
    started_at: str
    channels: list[ChannelMeta]
    samples: list[TelemetrySample]
    bookmarks: list[TimelineBookmark]


class DriveSessionRecorder:
    """Manages live telemetry ring buffer, active Start/Stop drive recordings, bookmarks & replay sessions."""

    def __init__(self, ring_capacity: int = 600) -> None:
        self._lock = threading.Lock()
        self._ring: deque[TelemetrySample] = deque(maxlen=ring_capacity)
        self._active_recording: DriveRecording | None = None
        self._recordings: dict[str, DriveRecording] = {}
        self._rec_counter = 0

    def seed_sample_road_spin(self, plugin: ManufacturerPlugin, vin: str) -> str:
        """Pre-populate one realistic 25-second road-test recording so Replay works immediately."""
        sim = VehicleDriveSimulator(DriveScenario.CITY_SPIN)
        channels = list(sim.channels_for_plugin(plugin))
        samples: list[TelemetrySample] = []
        for i in range(250):
            if i == 70:
                sim.set_scenario(DriveScenario.SPIRITED_PULL)
            elif i == 160:
                sim.set_scenario(DriveScenario.ALTERNATOR_SAG_FAULT)
            elif i == 215:
                sim.set_scenario(DriveScenario.IDLE_BAY)
            samples.append(sim.step(0.1, plugin))
        bookmarks = [
            TimelineBookmark(7.0, "2nd->3rd WOT Pull (1.4 bar boost)", "INFO"),
            TimelineBookmark(16.0, "Alternator Regulator Sag (<12.4 V!)", "FAULT"),
            TimelineBookmark(21.5, "Bay Idle Recovery (VBAT Stable)", "INFO"),
        ]
        rec_id = "rec_sample_road_spin"
        with self._lock:
            self._recordings[rec_id] = DriveRecording(
                id=rec_id,
                name="Sample Road Spin — WOT Pull & Alternator Dip",
                vin=vin,
                manufacturer_id=plugin.metadata.id,
                started_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                channels=channels,
                samples=samples,
                bookmarks=bookmarks,
            )
        return rec_id

    def push_sample(self, sample: TelemetrySample) -> None:
        with self._lock:
            self._ring.append(sample)
            if self._active_recording is not None:
                self._active_recording.samples.append(sample)

    def live_samples(self, since_seq: int = 0) -> list[dict]:
        with self._lock:
            return [asdict(s) for s in self._ring if s.seq > since_seq]

    def is_recording(self) -> bool:
        with self._lock:
            return self._active_recording is not None

    def active_recording_summary(self) -> dict | None:
        with self._lock:
            r = self._active_recording
            if r is None:
                return None
            dur = (r.samples[-1].t_s - r.samples[0].t_s) if len(r.samples) >= 2 else 0.0
            return {
                "id": r.id,
                "name": r.name,
                "sample_count": len(r.samples),
                "duration_s": round(dur, 1),
                "bookmarks": [asdict(b) for b in r.bookmarks],
            }

    def start_recording(self, name: str, vin: str, plugin: ManufacturerPlugin, channels: tuple[ChannelMeta, ...]) -> dict:
        with self._lock:
            self._rec_counter += 1
            rec_id = f"rec_{self._rec_counter:03d}"
            label = name.strip() or f"Drive Log #{self._rec_counter} ({plugin.metadata.id.upper()})"
            self._active_recording = DriveRecording(
                id=rec_id,
                name=label,
                vin=vin,
                manufacturer_id=plugin.metadata.id,
                started_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                channels=list(channels),
                samples=[],
                bookmarks=[],
            )
            return {"id": rec_id, "name": label}

    def stop_recording(self) -> dict | None:
        with self._lock:
            rec = self._active_recording
            self._active_recording = None
            if rec is None:
                return None
            if rec.samples:
                t0 = rec.samples[0].t_s
                rec.samples = [
                    TelemetrySample(s.seq, round(s.t_s - t0, 2), s.scenario, s.values)
                    for s in rec.samples
                ]
                rec.bookmarks = [
                    TimelineBookmark(round(max(0.0, b.t_s - t0), 2), b.label, b.severity)
                    for b in rec.bookmarks
                ]
                self._recordings[rec.id] = rec
            return self._summary(rec)

    def add_bookmark(self, label: str, severity: str = "INFO") -> dict | None:
        with self._lock:
            if self._active_recording is None or not self._ring:
                return None
            bm = TimelineBookmark(t_s=self._ring[-1].t_s, label=label.strip() or "Event Mark", severity=severity)
            self._active_recording.bookmarks.append(bm)
            return asdict(bm)

    def list_recordings(self) -> list[dict]:
        with self._lock:
            return [self._summary(r) for r in self._recordings.values()]

    def delete_recording(self, rec_id: str) -> bool:
        with self._lock:
            return self._recordings.pop(rec_id, None) is not None

    def clear_live_buffer(self) -> None:
        with self._lock:
            self._ring.clear()

    def get_recording(self, rec_id: str) -> dict | None:
        with self._lock:
            r = self._recordings.get(rec_id)
            if r is None:
                return None
            return {
                "id": r.id,
                "name": r.name,
                "vin": r.vin,
                "manufacturer_id": r.manufacturer_id,
                "started_at": r.started_at,
                "channels": [asdict(c) for c in r.channels],
                "samples": [asdict(s) for s in r.samples],
                "bookmarks": [asdict(b) for b in r.bookmarks],
            }

    def export_csv(self, rec_id: str) -> str | None:
        with self._lock:
            r = self._recordings.get(rec_id)
            if r is None:
                return None
            buf = io.StringIO()
            keys = [c.key for c in r.channels]
            w = csv.writer(buf)
            w.writerow(["t_s", "scenario", *keys])
            for s in r.samples:
                w.writerow([s.t_s, s.scenario, *(s.values.get(k, "") for k in keys)])
            return buf.getvalue()

    @staticmethod
    def _summary(r: DriveRecording) -> dict:
        dur = (r.samples[-1].t_s - r.samples[0].t_s) if len(r.samples) >= 2 else 0.0
        return {
            "id": r.id,
            "name": r.name,
            "vin": r.vin,
            "manufacturer_id": r.manufacturer_id,
            "started_at": r.started_at,
            "sample_count": len(r.samples),
            "duration_s": round(dur, 1),
            "bookmark_count": len(r.bookmarks),
        }
