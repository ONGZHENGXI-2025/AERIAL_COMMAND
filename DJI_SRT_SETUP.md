# DJI SRT Recorded Mode

This mode replays the GPS telemetry recorded in a DJI `.SRT` file while the existing Ground Control website runs.

## Start on macOS

Open one Terminal:

```bash
source .venv/bin/activate
python run_dji_srt_mode.py /path/to/flight.SRT
```

The launcher prints the website address:

```text
http://127.0.0.1:5001
```

The SRT telemetry service is also available at:

```text
http://127.0.0.1:5003/gps
```

Press `Control+C` once to stop both services.

## Recorded video

Use the video recorded at the same time as the SRT file. Start the video from its beginning, then start the launcher. The bridge follows elapsed playback time and selects the nearest SRT sample.

The SRT file provides latitude, longitude, relative altitude, and absolute altitude. It does not provide heading, pitch, or roll in the supplied format, so geolocation uses the configured camera orientation defaults.

## Check telemetry

With the launcher running, open this URL:

```text
http://127.0.0.1:5003/health
```

Or run:

```bash
curl http://127.0.0.1:5003/gps
```

The response should contain:

```json
"telemetry_source": "dji_srt"
```

Check that the coordinates match your SRT file.

## Return to live mode

Stop the SRT launcher and run the normal services again:

```bash
python jetson_gps_bridge.py
```

In another Terminal:

```bash
python app.py
```

The normal mode uses the live MAVLink configuration from `.env` or `config.py`.

## Important limitation

The current application does not send the exact browser video position to the backend. Therefore, SRT timing is based on elapsed time from when the launcher starts. Do not seek far into the video after starting the launcher; restart the launcher when restarting the video.
