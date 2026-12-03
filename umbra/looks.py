"""Built-in looks. Each is a function that edits a fresh grade."""
from . import grade as G


def _g(**kw):
    g = G.new_grade()
    n = g["nodes"][0]
    fx = kw.pop("fx", {})
    for k, v in kw.items():
        if isinstance(v, dict):
            n[k].update(v)
        else:
            n[k] = v
    g["fx"].update(fx)
    return g


def _curve(**pts):
    return {k: v for k, v in pts.items()}


LOOKS = {
    "Neutral": lambda: G.new_grade(),
    "Cinematic Teal & Orange": lambda: _g(
        contrast=0.25, saturation=1.1, shadows=0.05,
        lift=[-0.35, 0.05, 0.30, 0], gain=[0.30, 0.05, -0.30, 0],
        log_shadow=[-0.25, 0.10, 0.30, 0], log_high=[0.25, 0.08, -0.20, 0],
        fx={"vignette": 0.25}),
    "Bleach Bypass": lambda: _g(
        saturation=0.55, contrast=0.45, pivot=0.45,
        curves={"master": [[0, 0], [0.25, 0.20], [0.75, 0.82], [1, 1]]},
        fx={"grain": 0.25, "sharpen": 0.3}),
    "Warm Film": lambda: _g(
        temperature=18, tint=4, contrast=0.12, saturation=1.05,
        curves={"master": [[0, 0.04], [0.3, 0.28], [0.7, 0.74], [1, 0.97]],
                "b": [[0, 0.03], [1, 0.93]]},
        fx={"grain": 0.35, "vignette": 0.2}),
    "Cool Night": lambda: _g(
        temperature=-22, exposure=-0.15, contrast=0.2, saturation=0.9,
        lift=[-0.15, 0.0, 0.25, 0], gamma=[-0.1, 0.0, 0.15, 0],
        fx={"vignette": 0.35}),
    "Noir B&W": lambda: _g(
        saturation=0.0, contrast=0.55,
        curves={"master": [[0, 0], [0.2, 0.12], [0.8, 0.90], [1, 1]]},
        fx={"grain": 0.4, "vignette": 0.4}),
    "Faded Vintage": lambda: _g(
        saturation=0.8, contrast=-0.1, temperature=8,
        curves={"master": [[0, 0.10], [0.5, 0.52], [1, 0.92]],
                "g": [[0, 0.04], [1, 0.97]], "b": [[0, 0.09], [1, 0.84]]},
        fx={"grain": 0.3}),
    "Vivid Pop": lambda: _g(
        saturation=1.25, vibrance=0.5, contrast=0.22,
        fx={"sharpen": 0.35}),
    "Soft Dream": lambda: _g(
        contrast=-0.12, saturation=0.95, highlights=0.1,
        fx={"bloom": 0.35}),
    "Golden Hour": lambda: _g(
        temperature=30, tint=-3, exposure=0.1, saturation=1.12,
        gain=[0.12, 0.04, -0.2, 0], log_shadow=[0.1, 0.0, -0.05, 0],
        fx={"bloom": 0.2, "vignette": 0.2}),
    "Cyberpunk": lambda: _g(
        contrast=0.3, saturation=1.2,
        lift=[0.15, -0.1, 0.3, 0], gain=[0.25, -0.1, 0.15, 0],
        hsl={"hue_sat": [[0, .5], [1/6, .35], [2/6, .5], [3/6, .8], [4/6, .8], [5/6, .8], [1, .5]]},
        fx={"bloom": 0.25, "vignette": 0.25}),
    "Matte Pastel": lambda: _g(
        saturation=0.85, contrast=-0.15, exposure=0.15,
        curves={"master": [[0, 0.12], [1, 0.95]]}),
}


def make(name):
    return G.merge_defaults(LOOKS[name]())
