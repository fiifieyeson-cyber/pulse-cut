import os
import shutil
import subprocess
import uuid
from typing import Dict, Any, List, Optional

from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from analyzer import analyze_reference_video
from composer import compose_edit_from_blueprint

app = FastAPI(title="PulseCut AI Edit Backend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

JOBS_DIR = os.path.abspath("./jobs")
os.makedirs(JOBS_DIR, exist_ok=True)

JOBS: Dict[str, Dict[str, Any]] = {}


def _extract_audio(video_path: str, out_aac: str) -> Optional[str]:
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", video_path, "-vn", "-c:a", "aac", "-b:a", "192k", out_aac],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return out_aac if os.path.exists(out_aac) else None
    except Exception:
        return None


def _run_job(job_id: str, ref_path: str, media_paths: List[str], song_path: Optional[str], words: List[str]):
    job_dir = os.path.join(JOBS_DIR, job_id)
    try:
        JOBS[job_id]["progress"] = 10
        JOBS[job_id]["status_text"] = "Extracting cuts, transitions & style from reference video..."
        blueprint = analyze_reference_video(ref_path)
        JOBS[job_id]["blueprint"] = blueprint

        audio_to_use = song_path
        if not audio_to_use:
            audio_to_use = _extract_audio(ref_path, os.path.join(job_dir, "ref_audio.m4a"))

        def update_prog(pct: int, msg: str):
            JOBS[job_id]["progress"] = pct
            JOBS[job_id]["status_text"] = msg

        out_mp4 = os.path.join(job_dir, "final_edit.mp4")
        compose_edit_from_blueprint(
            blueprint=blueprint,
            media_paths=media_paths,
            output_path=out_mp4,
            audio_path=audio_to_use,
            words=words,
            on_progress=update_prog,
        )
        JOBS[job_id]["status"] = "completed"
        JOBS[job_id]["progress"] = 100
        JOBS[job_id]["video_url"] = f"/api/videos/{job_id}.mp4"
    except Exception as exc:
        JOBS[job_id]["status"] = "failed"
        JOBS[job_id]["status_text"] = str(exc)


@app.post("/api/generate")
async def create_edit_job(
    background_tasks: BackgroundTasks,
    reference_video: UploadFile = File(...),
    media: List[UploadFile] = File(...),
    song: Optional[UploadFile] = File(None),
    words: str = Form("SMOOTH, VELOCITY, ICONIC"),
):
    job_id = str(uuid.uuid4())[:10]
    job_dir = os.path.join(JOBS_DIR, job_id)
    os.makedirs(job_dir, exist_ok=True)

    ref_path = os.path.join(job_dir, f"ref_{reference_video.filename}")
    with open(ref_path, "wb") as f:
        shutil.copyfileobj(reference_video.file, f)

    media_paths: List[str] = []
    for idx, m in enumerate(media):
        m_path = os.path.join(job_dir, f"media_{idx}_{m.filename}")
        with open(m_path, "wb") as f:
            shutil.copyfileobj(m.file, f)
        media_paths.append(m_path)

    song_path = None
    if song and song.filename:
        song_path = os.path.join(job_dir, f"song_{song.filename}")
        with open(song_path, "wb") as f:
            shutil.copyfileobj(song.file, f)

    word_list = [w.strip() for w in words.split(",") if w.strip()]
    JOBS[job_id] = {
        "job_id": job_id,
        "status": "processing",
        "progress": 2,
        "status_text": "Queued for rendering...",
        "video_url": None,
        "blueprint": None,
    }
    background_tasks.add_task(_run_job, job_id, ref_path, media_paths, song_path, word_list)
    return JOBS[job_id]


@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(status_code=404, detail="Job not found")
    return JOBS[job_id]


@app.get("/api/videos/{job_id}.mp4")
def get_rendered_video(job_id: str):
    out_mp4 = os.path.join(JOBS_DIR, job_id, "final_edit.mp4")
    if not os.path.exists(out_mp4):
        raise HTTPException(status_code=404, detail="Video not ready")
    return FileResponse(out_mp4, media_type="video/mp4", filename=f"pulsecut-{job_id}.mp4")
