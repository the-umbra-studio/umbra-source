import os
import sys

from . import __version__

USAGE = """Umbra Studio {v} - private, offline video editor with deep colour grading

usage:
  umbra-studio [PROJECT.umbra]            open the editor
  umbra-studio help | --help | -h         this help
  umbra-studio --version
  umbra-studio --list-presets             list render presets available on this machine
  umbra-studio --render PROJECT OUT [--preset KEY] [--size WxH] [--fps N] [--lut 65|129]
  umbra-studio --selftest                 check the colour engine and the ffmpeg pipeline

In the editor: press F1 (or click Help) for the manual, Ctrl+K for the command
palette (type "help"). Nothing is ever uploaded: Umbra Studio works fully offline.
""".replace("{v}", __version__)


def cli_render(args):
    from . import project as P, render as R
    if len(args) < 2:
        print(USAGE)
        return 2
    src, out = args[0], args[1]
    opt = {"--preset": "hevc10", "--size": None, "--fps": None, "--lut": "65"}
    rest = args[2:]
    while rest:
        k = rest.pop(0)
        if k in opt and rest:
            opt[k] = rest.pop(0)
        else:
            print("unknown option", k)
            return 2
    if opt["--preset"] not in R.PRESETS:
        print("unknown preset; choose from:", ", ".join(R.PRESETS))
        return 2
    p = P.load(src)
    size = tuple(int(v) for v in opt["--size"].lower().split("x")) if opt["--size"] else None
    job = R.build(p, out, opt["--preset"], size=size, fps=float(opt["--fps"]) if opt["--fps"] else None,
                  lut_size=int(opt["--lut"]))
    last = [-1]

    def prog(f):
        if int(f * 100) != last[0]:
            last[0] = int(f * 100)
            sys.stdout.write("\rrendering %3d%%" % last[0])
            sys.stdout.flush()
    ok, msg = R.run(job, prog)
    print("\n" + msg)
    return 0 if ok else 1


def selftest():
    import subprocess
    import tempfile
    import numpy as np
    from . import grade as G, looks, project as P, render as R
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("  ok   " if cond else "  FAIL ") + name)
        ok &= bool(cond)
    print("Umbra Studio %s self-test" % __version__)
    check("identity grade bakes to identity LUT", G.grade_is_identity(G.new_grade()))
    for n in looks.LOOKS:
        t = G.bake(looks.make(n), 17)
        check("look '%s' bakes finite and in range" % n, np.isfinite(t).all() and t.min() >= 0 and t.max() <= 1)
    check("encoders found: %s" % ", ".join(R.available_presets()), bool(R.available_presets()))
    d = tempfile.mkdtemp(prefix="umbra_selftest_")
    try:
        a = os.path.join(d, "a.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=24:d=1",
                        "-f", "lavfi", "-i", "sine=d=1", "-shortest", "-c:v", "libx264", "-c:a", "aac", a], check=True)
        p = P.new_project(640, 360, 24.0)
        m = P.add_media(p, a)
        c = P.new_clip(m, "V1", 0.0)
        c["grade"] = looks.make("Cinematic Teal & Orange")
        p["clips"].append(c)
        pr = "h264" if "h264" in R.available_presets() else R.available_presets()[0]
        out = os.path.join(d, "o.mp4")
        job = R.build(p, out, pr, lut_size=17)
        job.cmd = [("ultrafast" if x == "veryslow" else x) for x in job.cmd]
        good, msg = R.run(job)
        check("end-to-end render (%s): %s" % (pr, msg), good and os.path.getsize(out) > 1000)
    except (OSError, subprocess.SubprocessError) as e:
        check("ffmpeg pipeline: %s" % e, False)
    print("PASS" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("help", "--help", "-h", "-?"):
        print(USAGE)
        return 0
    if argv and argv[0] == "--version":
        print(__version__)
        return 0
    if argv and argv[0] == "--list-presets":
        from . import render as R
        for k in R.available_presets():
            print("%-14s %s" % (k, R.PRESETS[k][0]))
        return 0
    if argv and argv[0] == "--selftest":
        return selftest()
    if argv and argv[0] == "--render":
        return cli_render(argv[1:])
    try:
        from .app import run_gui
    except ImportError as e:
        print("Umbra Studio needs PyQt6 for its interface (%s).\n"
              "Install with:  sudo apt install python3-pyqt6" % e, file=sys.stderr)
        return 1
    return run_gui(argv)


if __name__ == "__main__":
    sys.exit(main())
