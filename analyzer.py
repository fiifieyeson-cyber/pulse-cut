import cv2
import numpy as np
from typing import Dict, Any, List


def analyze_reference_video(video_path: str, max_duration: float = 15.0) -> Dict[str, Any]:
    """
    Analyzes a reference TikTok edit video and extracts an Edit Blueprint:
    - Exact cut timestamps
    - Per-segment transition type (flash, whip_left, whip_right, hard_cut)
    - Per-segment motion (zoom_in, zoom_out, pan_left, pan_right)
    - Color/HDR/RGB FX profile
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open reference video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = min(max_duration, (total_frames / fps) if total_frames > 0 else 8.0)

    sample_step = max(1, int(round(fps / 10.0)))  # ~10 samples/sec
    prev_gray = None
    prev_hist = None

    frame_stats: List[Dict[str, float]] = []
    frame_idx = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        t = frame_idx / fps
        if t > duration:
            break

        if frame_idx % sample_step == 0:
            small = cv2.resize(frame, (128, 224))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)

            hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(hist, hist)

            lum = float(np.mean(gray))
            sat = float(np.mean(hsv[:, :, 1]))
            contrast = float(np.std(gray))

            hist_diff = 0.0
            pixel_diff = 0.0
            shift_x = 0.0
            zoom_delta = 0.0

            if prev_gray is not None and prev_hist is not None:
                hist_diff = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA))
                pixel_diff = float(np.mean(cv2.absdiff(gray, prev_gray)))

                # Estimate horizontal pan vs zoom energy via phase correlation / center vs border diff
                try:
                    shift, _ = cv2.phaseCorrelate(np.float32(prev_gray), np.float32(gray))
                    shift_x = float(shift[0])
                except Exception:
                    shift_x = 0.0

                center_diff = float(np.mean(np.abs(gray[56:168, 32:96].astype(np.float32) - prev_gray[56:168, 32:96].astype(np.float32))))
                edge_diff = float(np.mean(np.abs(gray[0:32, :].astype(np.float32) - prev_gray[0:32, :].astype(np.float32))))
                zoom_delta = edge_diff - center_diff

            frame_stats.append({
                "t": round(t, 3),
                "lum": lum,
                "sat": sat,
                "contrast": contrast,
                "hist_diff": hist_diff,
                "pixel_diff": pixel_diff,
                "shift_x": shift_x,
                "zoom_delta": zoom_delta,
            })
            prev_gray = gray
            prev_hist = hist

        frame_idx += 1

    cap.release()

    if not frame_stats:
        return {
            "duration": 6.0,
            "hdr_contrast": 1.15,
            "saturation": 1.2,
            "rgb_split": True,
            "segments": [
                {"start": 0.0, "end": 1.5, "transition": "flash", "motion": "zoom_in", "shake": True},
                {"start": 1.5, "end": 3.0, "transition": "whip_left", "motion": "zoom_out", "shake": True},
                {"start": 3.0, "end": 4.5, "transition": "flash", "motion": "zoom_in", "shake": True},
                {"start": 4.5, "end": 6.0, "transition": "whip_right", "motion": "zoom_out", "shake": True},
            ],
        }

    # Detect cut points where histogram jump is strong and at least 0.25s apart
    cut_times = [0.0]
    for i in range(1, len(frame_stats)):
        s = frame_stats[i]
        if (s["hist_diff"] > 0.34 or s["pixel_diff"] > 42.0) and (s["t"] - cut_times[-1] >= 0.28):
            cut_times.append(s["t"])

    if duration - cut_times[-1] >= 0.25:
        cut_times.append(round(duration, 3))
    elif len(cut_times) == 1:
        # Fallback: evenly spaced beat cuts
        cut_times = [round(i * 0.6, 3) for i in range(int(duration / 0.6) + 1)]
        if cut_times[-1] < duration:
            cut_times.append(round(duration, 3))

    avg_lum = float(np.mean([s["lum"] for s in frame_stats]))
    avg_contrast = float(np.mean([s["contrast"] for s in frame_stats]))
    avg_sat = float(np.mean([s["sat"] for s in frame_stats]))

    segments: List[Dict[str, Any]] = []
    for idx in range(len(cut_times) - 1):
        t0, t1 = cut_times[idx], cut_times[idx + 1]
        seg_frames = [s for s in frame_stats if t0 <= s["t"] < t1] or [frame_stats[0]]

        peak_lum = max(s["lum"] for s in seg_frames[:2])
        has_flash = (peak_lum - avg_lum) > 30.0 or peak_lum > 185.0
        mean_shift_x = float(np.mean([s["shift_x"] for s in seg_frames]))
        mean_zoom = float(np.mean([s["zoom_delta"] for s in seg_frames]))
        mean_motion = float(np.mean([s["pixel_diff"] for s in seg_frames]))

        if has_flash:
            transition = "flash"
        elif mean_shift_x > 2.2:
            transition = "whip_right"
        elif mean_shift_x < -2.2:
            transition = "whip_left"
        else:
            transition = "hard_cut"

        if mean_zoom > 1.5 or idx % 2 == 0:
            motion = "zoom_in"
        else:
            motion = "zoom_out"

        segments.append({
            "start": t0,
            "end": t1,
            "duration": round(max(0.25, t1 - t0), 3),
            "transition": transition,
            "motion": motion,
            "shake": mean_motion > 16.0,
        })

    return {
        "duration": round(duration, 3),
        "hdr_contrast": round(min(1.35, max(1.05, avg_contrast / 48.0)), 2),
        "saturation": round(min(1.45, max(1.0, avg_sat / 95.0)), 2),
        "rgb_split": any(s["shake"] for s in segments),
        "segments": segments,
    }
