import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
extra = [getattr(sys, "_MEIPASS", here), here] + (["/opt/homebrew/bin", "/usr/local/bin"] if sys.platform == "darwin" else [])
os.environ["PATH"] = os.pathsep.join(extra + [os.environ.get("PATH", "")])

if os.name == "nt":  # stop a console window flashing up for every ffmpeg call
    class _Popen(subprocess.Popen):
        def __init__(self, *a, **k):
            k["creationflags"] = k.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
            super().__init__(*a, **k)
    subprocess.Popen = _Popen

if not getattr(sys, "frozen", False):
    sys.path.insert(0, here)
from umbra.__main__ import main

sys.exit(main())
