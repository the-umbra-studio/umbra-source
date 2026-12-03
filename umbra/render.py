"""Timeline -> ffmpeg render. Everything is graded and composited in 16-bit
planar RGB (gbrp16le); the only conversion to the delivery format happens at
the very end with Lanczos + error-diffusion dither."""
import json
import math
import os
import re
import shutil
import subprocess
import tempfile

from . import grade as G
from . import project as P

SCALE_FLAGS = "lanczos+accurate_rnd+full_chroma_int+full_chroma_inp"

# key -> (label, container, encoder required, video args, pix_fmt, audio args, note)
PRESETS = {
    "prores4444xq": ("ProRes 4444 XQ - mastering (.mov)", "mov", "prores_ks",
                     ["-c:v", "prores_ks", "-profile:v", "5", "-vendor", "apl0", "-bits_per_mb", "8000"],
                     "yuv444p10le", ["-c:a", "pcm_s24le"], "Visually lossless intermediate. Huge files."),
    "ffv1": ("FFV1 lossless 16-bit - archive (.mkv)", "mkv", "ffv1",
             ["-c:v", "ffv1", "-level", "3", "-coder", "1", "-context", "1", "-g", "1", "-slicecrc", "1"],
             "yuv444p16le", ["-c:a", "flac", "-compression_level", "12"], "Mathematically lossless archive."),
    "dnxhr444": ("DNxHR 4:4:4 10-bit - editing master (.mov)", "mov", "dnxhd",
                 ["-c:v", "dnxhd", "-profile:v", "dnxhr_444"], "yuv444p10le",
                 ["-c:a", "pcm_s24le"], "Broadcast / Avid-style intermediate."),
    "hevc10": ("HEVC 10-bit - near-lossless (.mp4)", "mp4", "libx265",
               ["-c:v", "libx265", "-preset", "veryslow", "-crf", "10", "-tag:v", "hvc1",
                "-x265-params", "aq-mode=3:psy-rd=2.0:psy-rdoq=1.0:deblock=-1,-1:no-sao=0"],
               "yuv420p10le", ["-c:a", "aac", "-b:a", "320k"], "Best quality-per-byte for sharing / YouTube."),
    "h264": ("H.264 High - universal (.mp4)", "mp4", "libx264",
             ["-c:v", "libx264", "-preset", "veryslow", "-crf", "14", "-profile:v", "high", "-tune", "film"],
             "yuv420p", ["-c:a", "aac", "-b:a", "320k"], "Plays everywhere (8-bit)."),
    "h26410": ("H.264 High 10 - max quality (.mp4)", "mp4", "libx264",
               ["-c:v", "libx264", "-preset", "veryslow", "-crf", "10", "-profile:v", "high10"],
               "yuv420p10le", ["-c:a", "aac", "-b:a", "320k"], "10-bit H.264. Needs a capable player."),
    "av1": ("AV1 10-bit - SVT-AV1 (.mkv)", "mkv", "libsvtav1",
            ["-c:v", "libsvtav1", "-preset", "4", "-crf", "16", "-svtav1-params", "tune=0:film-grain=0"],
            "yuv420p10le", ["-c:a", "libopus", "-b:a", "256k"], "Modern, very efficient."),
    "tiff": ("TIFF 16-bit image sequence", "tiff", "tiff",
             ["-c:v", "tiff", "-compression_algo", "deflate"], "rgb48le",
             [], "One 16-bit TIFF per frame (audio not included)."),
}


def available_encoders():
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    names = set()
    for ln in out.splitlines():
        parts = ln.split()
        if len(parts) > 1 and len(parts[0]) == 6 and parts[0][0] in "VAS" and parts[0][1:].strip(".VFSXBD") == "":
            names.add(parts[1])
    return names


def available_presets():
    enc = available_encoders()
    return [k for k, v in PRESETS.items() if v[2] in enc]


def ffmpeg_major():
    try:
        out = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"version\D*(\d+)", out)
        return int(m.group(1)) if m else 6
    except (OSError, subprocess.SubprocessError):
        return 6


def find_font():
    try:
        f = subprocess.run(["fc-match", "-f", "%{file}", "sans:bold"], capture_output=True, text=True,
                           timeout=5).stdout.strip()
        if f and os.path.exists(f):
            return f
    except (OSError, subprocess.SubprocessError):
        pass
    for f in (os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arialbd.ttf"),
              "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if os.path.exists(f):
            return f
    return ""


def _q(path):
    return path.replace("\\", "/").replace("'", r"'\''").replace(":", r"\:")


def _atempo(sp):
    chain = []
    while sp > 2.0:
        chain.append("atempo=2.0")
        sp /= 2.0
    while sp < 0.5:
        chain.append("atempo=0.5")
        sp /= 0.5
    chain.append("atempo=%.6f" % sp)
    return ",".join(chain)


class Job:
    def __init__(self, cmd, duration, tmpdir):
        self.cmd, self.duration, self.tmpdir = cmd, duration, tmpdir

    def cleanup(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)


def build(p, out_path, preset="hevc10", size=None, fps=None, lut_size=65,
          normalize_audio=False, start=0.0, end=None):
    """Create an ffmpeg Job for project p. Raises ValueError if nothing to render."""
    P.fix_overlaps(p)
    W, H = size or (p["width"], p["height"])
    W, H = W - W % 2, H - H % 2
    fps = fps or p["fps"]
    fx = P.fps_expr(fps)
    total = P.project_duration(p)
    if end is not None:
        total = min(total, end)
    D = total - start
    if D <= 0.04:
        raise ValueError("The timeline is empty.")
    label, container, _enc, vargs, pix, aargs, _n = PRESETS[preset]
    tmp = tempfile.mkdtemp(prefix="umbra_")
    inputs, in_idx = [], {}
    media = {m["id"]: m for m in p["media"]}

    def src(mid):
        if mid not in in_idx:
            m = media[mid]
            if m["still"]:
                inputs.extend(["-loop", "1", "-framerate", fx, "-t", "7200", "-i", m["path"]])
            else:
                inputs.extend(["-i", m["path"]])
            in_idx[mid] = len(in_idx)
        return in_idx[mid]

    fc, cube_cache = [], {}

    def cube_for(grade):
        key = json.dumps(grade, sort_keys=True)
        if key not in cube_cache:
            if G.grade_is_identity(grade):
                cube_cache[key] = None
            else:
                path = os.path.join(tmp, "g%d.cube" % len(cube_cache))
                G.write_cube(path, G.bake(grade, lut_size), lut_size)
                cube_cache[key] = path
        return cube_cache[key]

    def vclip(c, label_out):
        m = media[c["media"]]
        i = src(c["media"])
        sp = c.get("speed", 1.0)
        d = P.clip_dur(c)
        f = []
        if m["still"]:
            f.append("trim=duration=%.6f" % d)
        else:
            f.append("trim=start=%.6f:end=%.6f" % (c["in"], c["out"]))
        f.append("setpts=(PTS-STARTPTS)/%.6f" % sp)
        f.append("fps=%s:round=near" % fx)
        if m.get("ctrc") in ("smpte2084", "arib-std-b67"):  # HDR -> SDR 709 (best effort)
            f.append("zscale=t=linear:npl=100,format=gbrpf32le,tonemap=tonemap=mobius:desat=0,"
                     "zscale=p=bt709:t=bt709:m=bt709:r=tv")
        guess = ""
        if not m.get("cspace") and not m.get("ctrc"):
            guess = ":in_color_matrix=%s" % ("bt709" if m["height"] >= 720 else "bt601")
        if c.get("fit") == "fill":
            f.append("scale=%d:%d:force_original_aspect_ratio=increase:flags=%s%s" % (W, H, SCALE_FLAGS, guess))
            f.append("crop=%d:%d" % (W, H))
            f.append("format=gbrp16le")
        else:
            f.append("scale=%d:%d:force_original_aspect_ratio=decrease:flags=%s%s" % (W, H, SCALE_FLAGS, guess))
            f.append("format=gbrp16le")
            f.append("pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black" % (W, H))
        f.append("setsar=1")
        gr = c["grade"]
        cube = cube_for(gr)
        if cube:
            f.append("lut3d=file='%s':interp=tetrahedral" % _q(cube))
        fxs = gr["fx"]
        if fxs.get("sharpen"):
            f.append("unsharp=lx=5:ly=5:la=%.3f:cx=5:cy=5:ca=0" % (fxs["sharpen"] * 1.5))
        if fxs.get("vignette"):
            f.append("vignette=a=%.3f:eval=init" % (0.2 + 0.5 * fxs["vignette"]))
        if fxs.get("grain"):
            f.append("noise=alls=%.1f:allf=t+u" % (fxs["grain"] * 24))
        fi, fo = c.get("fade_in", 0), c.get("fade_out", 0)
        if c["track"] == "V1":
            if fi > 0:
                f.append("fade=t=in:st=0:d=%.3f" % fi)
            if fo > 0:
                f.append("fade=t=out:st=%.3f:d=%.3f" % (max(0, d - fo), fo))
        chain = ",".join(f)
        if fxs.get("bloom"):
            tag = "bl" + c["id"]
            sig = max(4, W / 70)
            chain += (",split=2[%sa][%sb];[%sb]lutrgb=r='clip((val-maxval*0.62)*2.6,0,maxval)':"
                      "g='clip((val-maxval*0.62)*2.6,0,maxval)':b='clip((val-maxval*0.62)*2.6,0,maxval)',"
                      "gblur=sigma=%.1f[%sg];[%sa][%sg]blend=all_mode=screen:all_opacity=%.3f"
                      % (tag, tag, tag, sig, tag, tag, tag, fxs["bloom"]))
        fc.append("[%d:v]%s,trim=duration=%.6f,setpts=PTS-STARTPTS[%s]" % (i, chain, d, label_out))

    def black(dur, name):
        fc.append("color=c=black:s=%dx%d:r=%s:d=%.6f,format=gbrp16le,setsar=1[%s]" % (W, H, fx, dur, name))

    # ---- V1: gap-filled concat -------------------------------------------
    segs, cursor, n = [], start, 0
    v1 = [c for c in P.clips_on(p, "V1") if c["type"] == "video" and P.clip_end(c) > start and c["start"] < total]
    for c in v1:
        c = dict(c)
        if c["start"] < start:  # clip starts before the render range
            cut = start - c["start"]
            c["in"] += cut * c.get("speed", 1.0)
            c["start"] = start
        if c["start"] > cursor + 1e-4:
            black(c["start"] - cursor, "g%d" % n)
            segs.append("[g%d]" % n)
            n += 1
        vclip(c, "v%d" % n)
        segs.append("[v%d]" % n)
        n += 1
        cursor = P.clip_end(c)
    if cursor < total - 1e-4:
        black(total - cursor, "g%d" % n)
        segs.append("[g%d]" % n)
    fc.append("%sconcat=n=%d:v=1:a=0,trim=duration=%.6f,setpts=PTS-STARTPTS[base]" % ("".join(segs), len(segs), D))
    cur = "base"

    # ---- V2 overlays + titles, in time order -------------------------------
    k = 0
    font = find_font()
    for c in sorted([c for c in p["clips"] if c["track"] in ("V1", "V2") and c["type"] in ("video", "text")
                     and (c["track"] == "V2" or c["type"] == "text")], key=lambda c: c["start"]):
        s, e = c["start"] - start, P.clip_end(c) - start
        if e <= 0 or s >= D:
            continue
        if c["type"] == "text":
            t = c["text"]
            tf = os.path.join(tmp, "t%d.txt" % k)
            with open(tf, "w") as fh:
                fh.write(t["text"])
            fade = ""
            if c.get("fade_in", 0) or c.get("fade_out", 0):
                fi, fo = max(c.get("fade_in", 0), 1e-3), max(c.get("fade_out", 0), 1e-3)
                fade = ":alpha='min(1,min((t-%.3f)/%.3f,(%.3f-t)/%.3f))'" % (s, fi, e, fo)
            fc.append("[%s]drawtext=fontfile='%s':textfile='%s':expansion=none:fontsize=%d:fontcolor=%s:x=(w-text_w)*%.4f:"
                      "y=(h-text_h)*%.4f:shadowcolor=black@0.6:shadowx=2:shadowy=2:enable='between(t,%.3f,%.3f)'%s[o%d]"
                      % (cur, _q(font), _q(tf), int(H * t["size"]), t["color"].replace("#", "0x"),
                         t["x"], t["y"], s, e, fade, k))
        else:
            vclip(dict(c, start=c["start"]), "ov%d" % k)
            fc.append("[ov%d]setpts=PTS+%.6f/TB[ovs%d]" % (k, s, k))
            fc.append("[%s][ovs%d]blend=all_mode=normal:all_opacity=%.3f:enable='between(t,%.3f,%.3f)'[o%d]"
                      % (cur, k, c.get("opacity", 1.0), s, e, k))
        cur = "o%d" % k
        k += 1

    # ---- final colour conversion ------------------------------------------
    if pix.startswith("rgb"):
        fc.append("[%s]format=%s[vout]" % (cur, pix))
    else:
        dith = ":sws_dither=ed" if "10" not in pix and "16" not in pix else ""
        fc.append("[%s]scale=%d:%d:flags=%s:out_color_matrix=bt709:out_range=tv%s,format=%s[vout]"
                  % (cur, W, H, SCALE_FLAGS, dith, pix))

    # ---- audio --------------------------------------------------------------
    alabels = []
    for c in p["clips"]:
        if c["type"] == "text" or c.get("mute") or c["media"] is None:
            continue
        m = media[c["media"]]
        if not m["has_audio"] or P.clip_end(c) <= start or c["start"] >= total:
            continue
        i = src(c["media"])
        d = P.clip_dur(c)
        sp = c.get("speed", 1.0)
        a_in, a_start = c["in"], c["start"] - start
        if a_start < 0:
            a_in += -a_start * sp
            d += a_start
            a_start = 0.0
        f = ["atrim=start=%.6f:end=%.6f" % (a_in, a_in + d * sp), "asetpts=PTS-STARTPTS", _atempo(sp)]
        if abs(c.get("volume", 1.0) - 1.0) > 1e-3:
            f.append("volume=%.4f" % c["volume"])
        if c.get("fade_in", 0):
            f.append("afade=t=in:st=0:d=%.3f" % c["fade_in"])
        if c.get("fade_out", 0):
            f.append("afade=t=out:st=%.3f:d=%.3f" % (max(0, d - c["fade_out"]), c["fade_out"]))
        f.append("aformat=sample_rates=48000:channel_layouts=stereo:sample_fmts=fltp")
        f.append("adelay=%d:all=1" % round(a_start * 1000))
        lab = "a%d" % len(alabels)
        fc.append("[%d:a]%s[%s]" % (i, ",".join(f), lab))
        alabels.append("[%s]" % lab)
    have_audio = bool(alabels) and bool(aargs)
    if have_audio:
        tail = "amix=inputs=%d:duration=longest:normalize=0:dropout_transition=0" % len(alabels)
        if len(alabels) == 1:
            tail = "anull"
        tail += ",apad=whole_dur=%.6f,atrim=duration=%.6f" % (D, D)
        if normalize_audio:
            tail += ",loudnorm=I=-16:TP=-1.5:LRA=11,aformat=sample_rates=48000"
        fc.append("%s%s[aout]" % ("".join(alabels), tail))

    script = os.path.join(tmp, "graph.txt")
    with open(script, "w") as fh:
        fh.write(";\n".join(fc))
    cmd = ["ffmpeg", "-hide_banner", "-y", "-loglevel", "error", "-nostats", "-progress", "pipe:1"] + inputs
    cmd += ["-/filter_complex", script] if ffmpeg_major() >= 7 else ["-filter_complex_script", script]
    cmd += ["-map", "[vout]"] + (["-map", "[aout]"] if have_audio else ["-an"])
    cmd += vargs + ["-pix_fmt", pix, "-r", fx]
    if not pix.startswith("rgb"):
        cmd += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
    if have_audio:
        cmd += aargs + ["-ar", "48000"]
    if container == "mp4":
        cmd += ["-movflags", "+faststart"]
    if container == "tiff":
        os.makedirs(out_path, exist_ok=True)
        out_path = os.path.join(out_path, "frame_%06d.tiff")
    cmd += [out_path]
    return Job(cmd, D, tmp)


def run(job, on_progress=None, should_cancel=None):
    """Blocking render. Returns (ok, message)."""
    proc = subprocess.Popen(job.cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    err = []
    import threading
    threading.Thread(target=lambda: err.extend(proc.stderr), daemon=True).start()
    for line in proc.stdout:
        if should_cancel and should_cancel():
            proc.kill()
            return False, "Cancelled"
        if line.startswith("out_time_us=") and on_progress:
            try:
                on_progress(min(1.0, max(0.0, int(line.split("=")[1]) / 1e6 / job.duration)))
            except ValueError:
                pass
    proc.wait()
    job.cleanup()
    if proc.returncode != 0:
        return False, "".join(err[-12:]).strip() or "ffmpeg failed (%d)" % proc.returncode
    if on_progress:
        on_progress(1.0)
    return True, "Done"
