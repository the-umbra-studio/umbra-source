# Umbra Studio
This is Umbra Studio's official source code. Umbra Studio is a private, offline video editor with colour grading, for Linux, Windows and macOS.

## Run from source
Needs Python 3.9+, PyQt6, NumPy and FFmpeg (ffmpeg, ffprobe, ffplay).

    python3 run.py
    python3 run.py --selftest

## Build
- Linux: `./build-deb.sh`
- Windows and macOS: GitHub Actions, see `.github/workflows/build.yml`

## License
GNU GPL v3. See `LICENSE` and `THIRD_PARTY.md`.

## Note
This app is made primarily for Linux.
