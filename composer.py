import os
import subprocess
from typing import Dict, Any, List, Callable, Optional


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def _is_image(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in IMAGE_EXTS


def compose_edit_from_blueprint(
    blueprint: Dict[str, Any],
    media_paths: List[str],
    output_path: str,
    audio_path: Optional[str] = None,
    words: Optional[List[str]] = None,
    on_progress: Optional[Callable[[int, str], None]] = None,
) -> str:
    """
    Composes the user's images & videos into a 1080x1920 MP4 matching the
    reference video's exact cut durations, transitions, motion, and color grade.
    """
    segments = blueprint.get("segments", [])
    if not segments or not media_paths:
        raise ValueError("Blueprint segments and media_paths are required")

    work_dir = os.path.dirname(output_path)
    seg_files: List[str] = []

    contrast = blueprint.get("hdr_contrast", 1.15)
    saturation = blueprint.get("saturation", 1.2)
    rgb_split = blueprint.get("rgb_split", True)

    total = len(segments)
    for idx, seg in enumerate(segments):
        if on_progress:
            pct = 20 + int((idx / max(1, total)) * 60)
            on_progress(pct, f"Rendering cut {idx + 1}/{total} ({seg['transition']}, {seg['motion']})...")

        src_path = media_paths[idx % len(media_paths)]
        dur = max(0.28, float(seg.get("duration", 0.75)))
        seg_out = os.path.join(work_dir, f"seg_{idx:03d}.mp4")
        frames = max(8, int(round(dur * 30)))

        # Base 9:16 cover-fit + motion
        if _is_image(src_path):
            if seg.get("motion") == "zoom_in":
                zp = f"zoompan=z='min(zoom+0.008,1.28)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
            else:
                zp = f"zoompan=z='if(lte(zoom,1.0),1.24,max(1.0,zoom-0.007))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
            vf_parts = [
                "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
                zp,
            ]
            input_args = ["-loop", "1", "-t", f"{dur:.3f}", "-i", src_path]
        else:
            # Video clip: jump to varied offset across clips
            vf_parts = [
                f"trim=duration={dur:.3f},setpts=PTS-STARTPTS",
                "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
                "fps=30",
            ]
            input_args = ["-stream_loop", "-1", "-i", src_path]

        # Color / HDR / RGB split
        vf_parts.append(f"eq=contrast={contrast}:saturation={saturation}")
        if rgb_split:
            vf_parts.append("rgbashift=rh=-5:bh=5:enable='lt(t,0.18)'")

        # Flash transition at cut entry
        if seg.get("transition") == "flash":
            vf_parts.append("fade=t=in:st=0:d=0.14:color=white")
        elif seg.get("transition") in ("whip_left", "whip_right"):
            vf_parts.append("fade=t=in:st=0:d=0.08:color=black")

        # Optional kinetic word overlay
        if words:
            word = words[idx % len(words)].replace("'", "").replace(":", "")
            vf_parts.append(
                f"drawtext=text='{word}':fontcolor=white:fontsize=84:borderw=6:bordercolor=black:"
                f"x=(w-text_w)/2:y=(h-text_h)/2:enable='lt(t,{dur:.3f})'"
            )

        vf_parts.append("format=yuv420p")
        vf = ",".join(vf_parts)

        cmd = [
            "ffmpeg", "-y",
            *input_args,
            "-vf", vf,
            "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-t", f"{dur:.3f}",
            seg_out,
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        seg_files.append(seg_out)

    if on_progress:
        on_progress(85, "Stitching cuts & syncing audio...")

    concat_list = os.path.join(work_dir, "concat.txt")
    with open(concat_list, "w", encoding="utf-8") as f:
        for sf in seg_files:
            f.write(f"file '{os.path.abspath(sf)}'\n")

    merged_video = os.path.join(work_dir, "merged_no_audio.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list, "-c", "copy", merged_video],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    if audio_path and os.path.exists(audio_path):
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", merged_video,
                "-i", audio_path,
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", output_path,
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    else:
        os.replace(merged_video, output_path)

    if on_progress:
        on_progress(100, "Edit complete!")

    return output_path
