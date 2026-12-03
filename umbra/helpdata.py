"""Built-in manual (shown by the Help button, F1, Ctrl+K > help, and the man page)."""

SHORTCUTS = [
    ("Playback", [("Space", "Play / pause"), ("← / →", "Step one frame"), ("Shift + ← / →", "Jump one second"),
                  ("Home / End", "Go to start / end"), ("\\", "Before / after compare")]),
    ("Editing", [("S", "Split clip at the playhead"), ("Delete", "Delete selected clip"),
                 ("Shift + Delete", "Ripple delete (close the gap)"), ("T", "Add a title at the playhead"),
                 ("N", "Toggle snapping"), ("Ctrl + D", "Duplicate selected clip"),
                 ("Ctrl + Z", "Undo"), ("Ctrl + Shift + Z  /  Ctrl + Y", "Redo")]),
    ("Timeline view", [("Ctrl + wheel", "Zoom"), ("Wheel", "Scroll"), ("Middle-drag", "Pan"),
                       ("Ctrl + =  /  Ctrl + -", "Zoom in / out"), ("Shift + Z", "Fit project in view")]),
    ("Colour", [("Ctrl + B", "Auto balance"), ("Ctrl + Alt + C / V", "Copy / paste grade"),
                ("Double-click a slider name or wheel", "Reset it")]),
    ("Project", [("Ctrl + N / O / S", "New / open / save"), ("Ctrl + I", "Import media"),
                 ("Ctrl + E", "Go to Render"), ("1 / 2 / 3", "Workspaces: Edit / Color / Deliver"),
                 ("Ctrl + K", "Command palette (type what you want to do)"), ("F1", "This help")]),
]

CSS = ("<style>body{color:#e7e7ea;font-size:10.5pt;line-height:1.5}h2{color:#fff;margin:0 0 6px}"
       "h3{color:#fff;margin:18px 0 4px}code,kbd{background:#1b1b1f;border:1px solid #2c2c33;border-radius:4px;"
       "padding:1px 5px;color:#fff}td{padding:4px 14px 4px 0}li{margin:3px 0}.m{color:#8d8d95}</style>")

TOPICS = [
    ("Quick start", """<h2>Quick start</h2>
<ol>
<li><b>Import</b> your clips: press <kbd>Ctrl</kbd>+<kbd>I</kbd> or drag files into the window.</li>
<li><b>Add to the timeline</b>: double-click a clip in the Media panel, or drag it onto <b>V1</b>.</li>
<li><b>Cut</b>: move the playhead (click the ruler) and press <kbd>S</kbd> to split. Drag clip edges to trim,
drag clips to move them. Select a clip and press <kbd>Delete</kbd> to remove it.</li>
<li><b>Grade</b>: press <kbd>2</kbd> for the Color workspace. Start with a <i>Look</i>, or press <kbd>Ctrl</kbd>+<kbd>B</kbd>
for Auto balance, then fine-tune with the sliders, wheels and curves.</li>
<li><b>Render</b>: press <kbd>3</kbd> (or <b>Export</b>), choose a format and press Render. Pick
<b>HEVC 10-bit</b> for sharing or <b>ProRes 4444 XQ</b> for a mastering file.</li>
</ol>
<p class="m">Lost? Press <kbd>Ctrl</kbd>+<kbd>K</kbd> and type what you want to do. Every control has a tooltip.</p>"""),

    ("Editing", """<h2>Editing</h2>
<h3>Tracks</h3><p><b>V1</b> is the main video track. <b>V2</b> sits on top: use it for overlays, logos and titles
(its <i>Opacity</i> is in the Inspector). <b>A1 / A2</b> hold music and voice-over. Video clips carry their own audio.</p>
<h3>Moving and trimming</h3><ul>
<li>Drag a clip to move it; clips snap to the playhead and to each other (toggle with <kbd>N</kbd>).</li>
<li>Drag the left or right edge of a clip to trim it. A clip can't overlap another one on the same track: if you
drop it on top of one it springs back.</li>
<li><kbd>Shift</kbd>+<kbd>Delete</kbd> removes a clip and closes the gap.</li></ul>
<h3>Inspector</h3><p>Speed (0.1× to 8×, audio pitch-corrected), volume, mute, fades, Fit/Fill framing, opacity
for overlays. Titles have text, size, position and colour.</p>
<h3>Undo</h3><p>Every edit, including colour changes, can be undone with <kbd>Ctrl</kbd>+<kbd>Z</kbd>.</p>"""),

    ("Color grading", """<h2>Colour grading</h2>
<p>Each video clip has a <b>grade</b>: a chain of <b>nodes</b> applied one after another, plus an optional LUT and finishing effects.
Press <kbd>2</kbd> to open the Color workspace.</p>
<h3>Primary</h3><p>Exposure (in stops, applied in linear light), contrast around an adjustable pivot, saturation, vibrance
(protects already-strong colours), temperature, tint, hue shift, and highlight / shadow recovery.</p>
<h3>Wheels</h3><p><b>Lift / Gamma / Gain / Offset</b> tint the shadows, midtones, highlights and the whole image. Drag the
puck towards a colour to push the tone that way; the slider under each wheel is the master brightness for that range.
<b>Tonal range wheels</b> colour shadows / midtones / highlights with a soft, adjustable falloff.</p>
<h3>Curves</h3><p>Luma and per-channel RGB curves with smooth monotone interpolation. Click to add points, drag to shape,
double-click a point to delete it.</p>
<h3>HSL</h3><p>Five curves keyed on colour: <i>Hue vs Hue, Hue vs Saturation, Hue vs Luminance, Luminance vs Saturation,
Saturation vs Saturation</i>. Example: Hue vs Saturation, pull the green region down to calm foliage.</p>
<h3>Qualifier (secondary grading)</h3><p>Limits a node to a range of hue, saturation and luminance with soft edges, so you can
grade only skin tones or only the sky. Use the quick buttons (Skin, Sky, Foliage…), then adjust. Make a second node
for the secondary correction so the primary stays untouched.</p>
<h3>Looks &amp; FX</h3><p>One-click looks (they replace the clip's grade). Load any <code>.cube</code> LUT with adjustable strength.
Finishing effects: vignette, film grain, sharpen, bloom. <b>Export .cube LUT</b> saves your grade for use in other software.</p>
<h3>Why it looks the same on export</h3><p>The whole colour pipeline is baked into a high-resolution 3D LUT and applied with
tetrahedral interpolation in 16-bit: the preview and the render share the same maths.</p>"""),

    ("Scopes", """<h2>Scopes</h2>
<p>Scopes measure the picture so you don't have to trust your eyes or monitor.</p><ul>
<li><b>Waveform</b>: brightness across the frame. 0 is black, 100 is white. Keep important detail inside the range.</li>
<li><b>RGB Parade</b>: the same for red, green and blue. If one channel sits higher than the others in the shadows
or highlights, you have a colour cast.</li>
<li><b>Vectorscope</b>: hue and saturation. Skin tones should land near the orange line. Colours should stay inside the
boxes (75% bars).</li>
<li><b>Histogram</b>: how many pixels sit at each level. A pile-up on either end means clipping.</li></ul>"""),

    ("Rendering", """<h2>Rendering</h2>
<p>All grading and compositing happens in <b>16-bit</b>. A single high-quality conversion (Lanczos scaling with
error-diffusion dithering) happens at the very end.</p><table>
<tr><td><b>ProRes 4444 XQ</b></td><td>Visually lossless mastering file (10-bit 4:4:4). Very large.</td></tr>
<tr><td><b>FFV1 16-bit</b></td><td>Mathematically lossless archive.</td></tr>
<tr><td><b>DNxHR 4:4:4</b></td><td>10-bit editing intermediate for other editors.</td></tr>
<tr><td><b>HEVC 10-bit</b></td><td>Near-lossless, best size for sharing. Slow encoder preset on purpose.</td></tr>
<tr><td><b>H.264 High</b></td><td>8-bit, plays absolutely everywhere.</td></tr>
<tr><td><b>H.264 High 10</b></td><td>10-bit H.264 (needs a capable player).</td></tr>
<tr><td><b>AV1 10-bit</b></td><td>Modern, efficient.</td></tr>
<tr><td><b>TIFF 16-bit</b></td><td>Image sequence, no audio.</td></tr></table>
<p>Only encoders present on your system are listed. <b>Colour accuracy – Maximum</b> uses a 129³ LUT.
Renders use the slow, high-quality encoder presets, so be patient: quality over speed.</p>
<p>Command line: <code>umbra-studio --render project.umbra out.mp4 --preset hevc10</code></p>"""),

    ("Keyboard shortcuts", None),

    ("Tips &amp; troubleshooting", """<h2>Tips &amp; troubleshooting</h2><ul>
<li><b>Preview is choppy?</b> Lower <i>Preview</i> to 360p (below the picture). The render is never affected.</li>
<li><b>No sound in the preview?</b> It uses <code>ffplay</code> (part of the ffmpeg package). Rendering always includes audio.</li>
<li><b>HDR / log footage</b> is tone-mapped to SDR Rec.709 on export. For log footage, load the camera's LUT first
(Looks &amp; FX → Load LUT), then grade.</li>
<li><b>Colours look different elsewhere?</b> Umbra tags exports as Rec.709. Some players ignore tags.</li>
<li><b>Moved a clip and it jumped back?</b> It would have overlapped another clip. Make room or use V2.</li>
<li><b>Autosave:</b> a recovery copy is written every minute (File \u2192 Recover autosave). Save with <kbd>Ctrl</kbd>+<kbd>S</kbd>. Projects are small <code>.umbra</code> files that point to your
media, so keep the media where it is.</li></ul>"""),

    ("Privacy", """<h2>Private by design</h2>
<p>Umbra Studio never connects to the internet, has no accounts, telemetry, analytics or cloud features. Your media, projects
and settings stay on this computer. All processing is done locally with ffmpeg.</p>"""),
]


def shortcuts_html():
    out = ["<h2>Keyboard shortcuts</h2>"]
    for group, rows in SHORTCUTS:
        out.append("<h3>%s</h3><table>" % group)
        for k, d in rows:
            out.append("<tr><td><kbd>%s</kbd></td><td>%s</td></tr>" % (k.replace(" / ", "</kbd> / <kbd>"), d))
        out.append("</table>")
    return "".join(out)


def topic_html(i):
    t, html = TOPICS[i]
    return CSS + (html if html is not None else shortcuts_html())


def plain_text():
    """Plain-text manual for the man page."""
    import re
    out = []
    for i, (t, html) in enumerate(TOPICS):
        h = html if html is not None else shortcuts_html()
        h = re.sub(r"</(h2|h3|p|li|tr)>", "\n", h)
        h = re.sub(r"<[^>]+>", "", h).replace("&amp;", "&")
        out.append("== %s ==\n%s" % (re.sub(r"<[^>]+>", "", t).replace("&amp;", "&"), h.strip()))
    return "\n\n".join(out)
