"""Preview engine: frame decoding (ffmpeg pipes), compositing, grading, playback thread."""
import collections
import shutil
import subprocess
import threading
import time

import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal

from . import grade as G
from . import project as P


def _vf(w, h, fit):
    if fit == "fill":
        return "scale=%d:%d:force_original_aspect_ratio=increase:flags=bilinear,crop=%d:%d" % (w, h, w, h)
    return ("scale=%d:%d:force_original_aspect_ratio=decrease:flags=bilinear,"
            "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black" % (w, h, w, h))


def decode_frame(path, t, w, h, fit="fit"):
    cmd = ["ffmpeg", "-v", "error", "-ss", "%.3f" % max(0.0, t), "-i", path, "-frames:v", "1",
           "-vf", _vf(w, h, fit), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    if len(out) < w * h * 3:
        return None
    return np.frombuffer(out[:w * h * 3], np.uint8).reshape(h, w, 3)


class Streamer:
    """Sequential decoder used during playback (one ffmpeg process per active clip)."""

    def __init__(self, path, src_t0, speed, fps, w, h, fit, t_start):
        self.w, self.h, self.fps, self.t_start = w, h, fps, t_start
        vf = "setpts=PTS/%.6f,fps=%s,%s" % (speed, P.fps_expr(fps), _vf(w, h, fit))
        self.proc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-ss", "%.3f" % max(0.0, src_t0), "-i", path, "-an", "-vf", vf,
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=w * h * 3 * 4)
        self.q = collections.deque()
        self.base = 0          # index of q[0]
        self.last = None
        self.done = False
        self.lock = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        n = self.w * self.h * 3
        idx = 0
        while True:
            while len(self.q) > 24:
                time.sleep(0.004)
                if self.proc.poll() is not None and not self.q:
                    return
            buf = self.proc.stdout.read(n)
            if len(buf) < n:
                self.done = True
                return
            with self.lock:
                self.q.append((idx, np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 3)))
            idx += 1

    def frame_for(self, t):
        n = int(round((t - self.t_start) * self.fps))
        with self.lock:
            while self.q and self.q[0][0] < n:
                self.last = self.q.popleft()[1]
            if self.q and self.q[0][0] == n:
                self.last = self.q[0][1]
        return self.last

    def close(self):
        try:
            self.proc.kill()
        except OSError:
            pass


class Compositor:
    def __init__(self):
        self.grader = G.PreviewGrader()
        self.cache = collections.OrderedDict()

    def _still_or_frame(self, m, c, src_t, w, h):
        key = (m["path"], round(src_t, 2) if not m["still"] else 0, w, h, c.get("fit"))
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        fr = decode_frame(m["path"], 0.0 if m["still"] else src_t, w, h, c.get("fit", "fit"))
        if fr is not None:
            self.cache[key] = fr
            while len(self.cache) > 40:
                self.cache.popitem(last=False)
        return fr

    def raw_clip_frame(self, p, c, t, w, h, streams=None):
        m = P.media_by_id(p, c["media"])
        if not m or not m["has_video"]:
            return None
        src_t = c["in"] + (t - c["start"]) * c.get("speed", 1.0)
        if streams is not None and not m["still"]:
            s = streams.get(c["id"])
            if s is None or s.w != w or s.h != h:
                if s:
                    s.close()
                s = streams[c["id"]] = Streamer(m["path"], src_t, c.get("speed", 1.0), p["fps"], w, h,
                                                c.get("fit", "fit"), t)
            fr = s.frame_for(t)
            if fr is not None:
                return fr
        return self._still_or_frame(m, c, src_t, w, h)

    def frame_at(self, p, t, w, h, graded=True, streams=None):
        """Returns (rgb uint8 HxWx3, [text overlays])."""
        out = np.zeros((h, w, 3), np.uint8)
        texts = []
        for tr in ("V1", "V2"):
            c = P.clip_at(p, tr, t)
            if c is None:
                continue
            fade = 1.0
            if c["type"] == "text":
                x = c["text"]
                a = c.get("opacity", 1.0)
                if c.get("fade_in", 0) > 0:
                    a *= min(1.0, (t - c["start"]) / c["fade_in"])
                if c.get("fade_out", 0) > 0:
                    a *= min(1.0, (P.clip_end(c) - t) / c["fade_out"])
                texts.append((x["text"], x["size"], x["color"], x["x"], x["y"], max(0.0, a)))
                continue
            fr = self.raw_clip_frame(p, c, t, w, h, streams)
            if fr is None:
                continue
            if graded:
                fr = self.grader.apply(fr, c["grade"])
            if tr == "V1":
                if c.get("fade_in", 0) > 0:
                    fade = min(fade, (t - c["start"]) / c["fade_in"])
                if c.get("fade_out", 0) > 0:
                    fade = min(fade, (P.clip_end(c) - t) / c["fade_out"])
                fade = min(1.0, max(0.0, fade))
                out = fr if fade >= 0.999 else (fr * fade).astype(np.uint8)
            else:
                a = c.get("opacity", 1.0)
                out = fr if a >= 0.999 else (out * (1 - a) + fr * a).astype(np.uint8)
        return out, texts


class PlayerThread(QThread):
    frameReady = pyqtSignal(object, object, float)   # rgb array, texts, time
    reachedEnd = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.cv = threading.Condition()
        self.comp = Compositor()
        self.p = P.new_project()
        self.h = 540
        self.graded = True
        self.compare = False
        self.playing = False
        self.target = None
        self.t0, self.clock0 = 0.0, 0.0
        self.streams = {}
        self.audio = []
        self.audio_done = set()
        self._stop = False

    # ------------------------------------------------------- thread-safe api
    def set_project(self, snapshot):
        with self.cv:
            self.p = snapshot
            if not self.playing:
                self.target = self.target if self.target is not None else self._last_t
            self.cv.notify()

    _last_t = 0.0

    def request(self, t):
        with self.cv:
            self._last_t = t
            self.target = t
            if self.playing:
                self.t0, self.clock0 = t, time.monotonic()
                self._reset_streams()
            self.cv.notify()

    def refresh(self):
        self.request(self._last_t)

    def play(self, t):
        with self.cv:
            self.playing = True
            self.t0, self.clock0 = t, time.monotonic()
            self.audio_done = set()
            self._reset_streams()
            self.cv.notify()

    def pause(self):
        with self.cv:
            self.playing = False
            self.target = self._last_t
            self._reset_streams()
            self.cv.notify()

    def shutdown(self):
        with self.cv:
            self._stop = True
            self.cv.notify()
        self.wait(2000)
        self._reset_streams()

    # ----------------------------------------------------------------- guts
    def _size(self):
        W, H = self.p["width"], self.p["height"]
        h = self.h
        w = int(round(h * W / H / 2.0)) * 2
        return w, h - h % 2

    def _reset_streams(self):
        for s in self.streams.values():
            s.close()
        self.streams = {}
        for a in self.audio:
            try:
                a.kill()
            except OSError:
                pass
        self.audio = []

    def _audio_tick(self, t_prev, t):
        if not shutil.which("ffplay"):
            return
        for c in self.p["clips"]:
            if c["type"] == "text" or c.get("mute") or c["id"] in self.audio_done or c["media"] is None:
                continue
            m = P.media_by_id(self.p, c["media"])
            if not m or not m["has_audio"]:
                continue
            if c["start"] <= t < P.clip_end(c) and (c["start"] >= t_prev or t_prev <= self.t0 + 0.05):
                self.audio_done.add(c["id"])
                sp = c.get("speed", 1.0)
                src_t = c["in"] + (t - c["start"]) * sp
                filt = ["atempo=%.4f" % sp] if abs(sp - 1) > 1e-3 else []
                if c.get("volume", 1.0) != 1.0:
                    filt.append("volume=%.3f" % c["volume"])
                cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-vn", "-ss", "%.3f" % src_t,
                       "-t", "%.3f" % ((P.clip_end(c) - t) * sp + 0.1)]
                if filt:
                    cmd += ["-af", ",".join(filt)]
                try:
                    self.audio.append(subprocess.Popen(cmd + [m["path"]], stdin=subprocess.DEVNULL,
                                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
                except OSError:
                    pass

    def run(self):
        next_tick, prev_t = 0.0, 0.0
        while True:
            with self.cv:
                while not self._stop and not self.playing and self.target is None:
                    self.cv.wait(0.5)
                if self._stop:
                    return
                playing, target, p, graded = self.playing, self.target, self.p, self.graded
                self.target = None
                t0, clock0 = self.t0, self.clock0
            w, h = self._size()
            try:
                if playing:
                    now = time.monotonic()
                    t = t0 + (now - clock0)
                    end = P.project_duration(p)
                    if t >= end:
                        with self.cv:
                            self.playing = False
                        self._reset_streams()
                        self._last_t = end
                        self.reachedEnd.emit()
                        continue
                    self._audio_tick(prev_t, t)
                    prev_t = t
                    arr, texts = self.comp.frame_at(p, t, w, h, graded, self.streams)
                    self._last_t = t
                    self.frameReady.emit(arr, texts, t)  # (no before/after while playing)
                    next_tick = max(next_tick + 1.0 / p["fps"], time.monotonic())
                    time.sleep(max(0.0, min(1.0 / p["fps"], next_tick - time.monotonic())))
                elif target is not None:
                    arr, texts = self.comp.frame_at(p, target, w, h, graded, None)
                    if self.compare:
                        orig, _ = self.comp.frame_at(p, target, w, h, False, None)
                        arr = (arr, orig)
                    self.frameReady.emit(arr, texts, target)
            except Exception as e:  # keep the preview alive whatever a file does
                print("preview error:", e)
                time.sleep(0.1)
