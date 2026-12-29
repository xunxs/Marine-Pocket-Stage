"""Bounded views of a complete, authorized listening clip. No files, host calls or cache."""
from array import array
from decimal import Decimal, ROUND_FLOOR
import math
import sys

from marine_schema import MAX_WAVE_BINS, WAVE_BINS


def waveform_error(options):
    """Check cross-field limits before submitting a plan or fetching any PCM."""
    times = options.get("project_seconds", ())
    if max(1, len(times)) * options.get("bins", WAVE_BINS) > MAX_WAVE_BINS:
        return dict(error="INVALID_ARGUMENTS", path=["waveform", "bins"],
                    reason=f"Use at most {MAX_WAVE_BINS} bins total across all project_seconds.")
    for i, value in enumerate(times):
        if not math.isfinite(value):
            return dict(error="INVALID_ARGUMENTS", path=["waveform", "project_seconds", i],
                        reason="Use finite project seconds.")


def _channel(samples, base):
    low, high = min(samples), max(samples)
    peak = max(abs(low), abs(high))
    at = next(base + i for i, x in enumerate(samples) if abs(x) == peak) if peak else None
    rms = math.sqrt(sum(x*x for x in samples) / len(samples))
    return low, high, at, round(rms, 3)


def waveform(pcm, clip, options):
    """Rows retain the requested bin grid. Only its intersection with the clip is observable."""
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    left, right = samples[::2], samples[1::2]
    rate, frames = clip["sample_rate_hz"], clip["frames"]
    origin = clip["start_ms"] * (rate // 1000)
    count = int(options.get("bins", WAVE_BINS))
    offset = int(options.get("offset_frames", 0))
    times = options.get("project_seconds")
    step = int(options.get("frames_per_bin", 48 if times else math.ceil(frames / count)))
    windows = []
    measured = {}  # Chord notes can share entire windows. Keep input order, reuse only in this reply.
    for seconds in times or [origin / rate]:
        # Snap to the nearest sample on the project grid, with ties towards later time.
        # Preserve a decimal tie even when binary multiplication falls one ULP short.
        sample = Decimal(str(seconds)) * rate + Decimal("0.5")
        anchor = int(sample.to_integral_value(rounding=ROUND_FLOOR)) - origin
        start = anchor + offset
        rows = []
        for i in range(count):
            a = start + step*i
            lo, hi = max(0, a), min(frames, a + step)
            if lo >= hi:
                continue
            if (lo, hi) not in measured:
                measured[lo, hi] = [lo, hi, (origin + lo) / rate,
                                    *_channel(left[lo:hi], lo), *_channel(right[lo:hi], lo)]
            rows.append(measured[lo, hi])
        state = "outside" if not rows else "clipped" if start < 0 or start + step*count > frames else "complete"
        windows.append(dict(project_seconds=seconds, anchor_frame=anchor, state=state, rows=rows))
    return {
        **{k: clip[k] for k in ("position", "track_ref", "source", "round", "paired_round", "monitor_gain_db",
                                "start_ms", "sample_rate_hz", "frames") if k in clip},
        "pre_roll_ms": clip.get("pre_roll_ms", 0), "frame_zero_project_seconds": origin / rate,
        "unit": "PCM16_after_monitor_gain", "wav_included": options.get("include_wav", False),
        "offset_frames": offset, "frames_per_bin": step, "bins": count,
        "columns": ["start_frame", "end_frame_exclusive", "project_seconds",
                    "min_l", "max_l", "peak_frame_l", "rms_l", "min_r", "max_r", "peak_frame_r", "rms_r"],
        "windows": windows,
    }
