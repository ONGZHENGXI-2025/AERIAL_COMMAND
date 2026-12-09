# Aerial Command

Drone video, telemetry, and mission tools for search and rescue. The Flask backend serves the dashboard and bundled demo videos.

## Run locally

Install Python 3.12 and Git LFS. Run `git lfs install` before cloning, or run `git lfs pull` inside an existing clone to download the larger videos.

From the project folder on macOS or Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
GPS_SOURCE_MODE=disabled VIDEO_SOURCE_MODE=local_file python app.py
```

Open http://127.0.0.1:5001 and select a demo clip from the video source menu. The app defaults to `7.mp4` in local file mode. The original dashboard videos are in `static/mock_videos/`.

For live video, GPS, or optional Supabase, Gemini, and Mapbox features, set your own environment variables. Keep credentials in a local `.env`. See the [setup guide](SETUP_GUIDE.md), [DJI replay guide](DJI_SRT_SETUP.md), and SQL setup files for the database.

The Cloudflare Pages build (`npm run build:pages`) publishes the frontend. Configure `BACKEND_API_URL` for the Flask service. Hosts serving the larger demo clips need to fetch the LFS objects when deploying the backend.
