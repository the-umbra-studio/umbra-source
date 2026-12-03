"""Project model: media pool, clips on tracks, JSON save/load, ffprobe helper."""
import json
import os
import subprocess
import uuid

from . import grade as G

TRACKS = ["V2", "V1", "A1", "A2"]
VIDEO_TRACKS = ("V1", "V2")
FPS_CHOICES = [23.976, 24.0, 25.0, 29.97, 30.0, 50.0, 59.94, 60.0]
STILL_CODECS = {"mjpeg", "png", "bmp", "webp", "tiff", "jpeg2000", "gif"}
FILE_EXT = ".umbra"


def fps_expr(fps):
    for v, e in ((23.976, "24000/1001"), (29.97, "30000/1001"), (59.94, "60000/1001")):
        if abs(fps - v) < 0.01:
            return e
    return ("%g" % fps)


def new_project(w=1920, h=1080, fps=30.0):
    return {"version": 1, "name": "Untitled", "width": w, "height": h, "fps": fps,
            "media": [], "clips": [], "playhead": 0.0}


def uid():
    return uuid.uuid4().hex[:8]


def probe(path):
    """Returns media dict or raises ValueError."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                            "-show_streams", "-show_format", path],
                           capture_output=True, text=True, timeout=60)
        d = json.loads(r.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        raise ValueError("ffprobe failed: %s" % e)
    streams = d.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v and not a:
        raise ValueError("No audio or video stream in %s" % os.path.basename(path))
    still = bool(v and v.get("codec_name") in STILL_CODECS
                 and d.get("format", {}).get("format_name", "").split(",")[0] in
                 ("image2", "png_pipe", "jpeg_pipe", "webp_pipe", "bmp_pipe", "tiff_pipe", "gif"))
    dur = float(d.get("format", {}).get("duration") or (v or a).get("duration") or 0)
    if still or dur <= 0:
        dur = 5.0 if v else dur
    m = {"id": uid(), "path": os.path.abspath(path), "name": os.path.basename(path),
         "duration": dur, "has_video": bool(v), "has_audio": bool(a), "still": still,
         "width": int(v.get("width", 0)) if v else 0, "height": int(v.get("height", 0)) if v else 0,
         "fps": 0.0, "cspace": "", "ctrc": ""}
    if v:
        try:
            n, dd = (v.get("avg_frame_rate") or "0/1").split("/")
            m["fps"] = float(n) / float(dd) if float(dd) else 0.0
        except ValueError:
            pass
        cs = v.get("color_space", "")
        m["cspace"] = "" if cs in ("", "unknown", "reserved") else cs
        tr = v.get("color_transfer", "")
        m["ctrc"] = "" if tr in ("unknown", "reserved") else tr
        rot = 0
        for sd in v.get("side_data_list", []) or []:
            rot = int(sd.get("rotation", rot) or 0)
        m["rotation"] = rot
    return m


def add_media(p, path):
    path = os.path.abspath(path)
    for m in p["media"]:
        if m["path"] == path:
            return m
    m = probe(path)
    p["media"].append(m)
    return m


def media_by_id(p, mid):
    return next((m for m in p["media"] if m["id"] == mid), None)


def clip_dur(c):
    return max(0.0, (c["out"] - c["in"]) / max(c.get("speed", 1.0), 1e-3))


def clip_end(c):
    return c["start"] + clip_dur(c)


def project_duration(p):
    return max([clip_end(c) for c in p["clips"]] + [0.0])


def new_clip(media, track, start, duration=None):
    dur = media["duration"] if duration is None else duration
    return {"id": uid(), "type": "audio" if track.startswith("A") else "video",
            "track": track, "media": media["id"], "start": float(start),
            "in": 0.0, "out": float(dur), "speed": 1.0, "volume": 1.0, "mute": False,
            "opacity": 1.0, "fade_in": 0.0, "fade_out": 0.0, "fit": "fit",
            "grade": G.new_grade(), "name": media["name"]}


def new_text_clip(track, start, text="Title", dur=4.0):
    return {"id": uid(), "type": "text", "track": track, "media": None, "start": float(start),
            "in": 0.0, "out": float(dur), "speed": 1.0, "volume": 1.0, "mute": True,
            "opacity": 1.0, "fade_in": 0.0, "fade_out": 0.0, "fit": "fit",
            "grade": G.new_grade(), "name": "Title",
            "text": {"text": text, "size": 0.09, "color": "#FFFFFF", "x": 0.5, "y": 0.5}}


def clips_on(p, track):
    return sorted([c for c in p["clips"] if c["track"] == track], key=lambda c: c["start"])


def clip_at(p, track, t):
    for c in clips_on(p, track):
        if c["start"] <= t < clip_end(c):
            return c
    return None


def fix_overlaps(p):
    """Trim the head of any clip that overlaps the previous one on its track."""
    for tr in TRACKS:
        cur = 0.0
        for c in clips_on(p, tr):
            if c["start"] < cur - 1e-6:
                cut = cur - c["start"]
                c["in"] += cut * c.get("speed", 1.0)
                c["start"] = cur
            cur = clip_end(c)
    p["clips"] = [c for c in p["clips"] if clip_dur(c) > 1e-3]


def split_clip(p, c, t):
    """Split clip c at timeline time t. Returns the new right-hand clip or None."""
    if not (c["start"] + 0.04 < t < clip_end(c) - 0.04):
        return None
    right = json.loads(json.dumps(c))
    right["id"] = uid()
    src_t = c["in"] + (t - c["start"]) * c.get("speed", 1.0)
    right["start"], right["in"] = t, src_t
    c["out"] = src_t
    right["fade_in"], c["fade_out"] = 0.0, 0.0
    p["clips"].append(right)
    return right


def save(p, path):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(p, f, indent=1)
    os.replace(tmp, path)


def load(path):
    with open(path) as f:
        p = json.load(f)
    base = new_project()
    for k, v in base.items():
        p.setdefault(k, v)
    for c in p["clips"]:
        c["grade"] = G.merge_defaults(c.get("grade", {}))
    return p
