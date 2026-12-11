# PulseCut AI Reference-Edit Backend

Extracts an **Edit Blueprint** (exact cut timestamps, flash/whip transitions, zoom motion, and color grade) from any uploaded reference TikTok edit video, then composes your photos/videos + audio into a 1080x1920 MP4 using FFmpeg.

## Run Locally
```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
*(Requires `ffmpeg` installed on your machine, or use Docker below.)*

## Run with Docker / Deploy to Railway
```bash
docker build -t pulsecut-backend .
docker run -p 8000:8000 pulsecut-backend
```
