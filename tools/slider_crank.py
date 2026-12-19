"""In-line slider crank with a right-hand slider and constant input speed."""
# SPDX-License-Identifier: GPL-3.0-or-later
import csv
import io
import math
from pathlib import Path
from typing import Annotated, NamedTuple

from PIL import Image, ImageDraw, ImageFont
from pydantic import Field

from mechanical import Dim
from motion_video import encode


class Sample(NamedTuple):
    seconds: float
    crank_deg: float
    pin_x: float
    pin_y: float
    slider_x: float
    displacement: float
    velocity: float
    acceleration: float


def sample(radius, rod, rpm, start_deg, t):
    angle = start_deg + 6*rpm*t
    theta = math.radians(angle % 360)
    omega = math.tau*rpm/60
    x, y = radius*math.cos(theta), radius*math.sin(theta)
    if angle % 180 == 0:
        # Keep both dead centers exact despite sin(pi) roundoff.
        y = 0.0
    # Horizontal projection of the rod. Factor to retain precision near vertical.
    q = math.sqrt((rod-abs(y))*(rod+abs(y)))
    dq = -x*y/q
    ddq = (y*y-x*x-dq*dq)/q
    # Rationalize the travel near the left limit to avoid cancellation.
    if x < 0:
        travel = y*y * 2*(rod-radius)/((radius-x)*(q+rod-radius-x))
    else:
        travel = radius+x-y*y/(rod+q)
    return Sample(t, angle, x, y, x+q, travel,
                  omega*(dq-y), omega**2*(ddq-x))


def render(samples, radius, rod, rpm):
    bg, white, gold, mint = "#091626", "#edf6ff", "#ffc36a", "#52ddca"
    scale = min(265/radius, 1540/(rod+2*radius))
    ox, oy = 960-rod*scale/2, 526
    base = Image.new("RGB", (1920, 1080), bg)
    pen = ImageDraw.Draw(base)

    def font(size):
        try:
            return ImageFont.truetype("DejaVuSans.ttf", size)
        except OSError:
            return ImageFont.load_default(size=size)

    title, body = font(58), font(36)
    pen.text((95, 60), "SCULTA    /    Slider crank", fill=white, font=title)
    pen.text((1800, 85), f"{rpm:+g} rpm", anchor="ra", fill=mint, font=body)
    r = radius*scale
    pen.ellipse((ox-r, oy-r, ox+r, oy+r), outline="#51667e", width=4)
    left, right = ox+(rod-radius)*scale, ox+(rod+radius)*scale
    pen.line((90, oy, 1830, oy), "#35485e", 3)
    for side in (-1, 1):
        y = oy+side*63
        pen.line((left-85, y, right+85, y), "#849ab5", 9)
    for i, row in enumerate(samples):
        img = base.copy()
        draw = ImageDraw.Draw(img)
        px, py = ox+row.pin_x*scale, oy-row.pin_y*scale
        sx = ox+row.slider_x*scale
        draw.rounded_rectangle((sx-70, oy-56, sx+70, oy+56), 14, fill=mint)
        draw.line((ox, oy, px, py), gold, 44)
        draw.line((px, py, sx, oy), white, 28)
        for x, y, color in [(ox, oy, gold), (px, py, gold), (sx, oy, white)]:
            draw.ellipse((x-29, y-29, x+29, y+29), fill=bg, outline=color, width=9)
        for j, text in enumerate((f"{row.seconds:.2f} s", f"Travel   {row.displacement:.5g}",
                                  f"Velocity   {row.velocity:+.5g}", f"Accel   {row.acceleration:+.5g}")):
            draw.text((96+j*438, 901), text, fill=white, font=body)
        draw.line((96, 1000, 96+1728*(i+1)/len(samples), 1000), mint, 6)
        yield img.resize((960, 540), Image.Resampling.LANCZOS).tobytes()


def register(server, write_output):
    @server.tool()
    def sculta_slider_crank(
        crank_radius: Dim, rod_length: Dim,
        rpm: Annotated[float, Field(ge=-120, le=120)] = 30,
        start_deg: Annotated[float, Field(ge=-360, le=360)] = 0,
        seconds: Annotated[int, Field(ge=1, le=10)] = 2,
        fps: Annotated[int, Field(ge=12, le=30)] = 24,
        video: bool = True, export_csv: bool = True,
    ) -> dict[str, object]:
        """Animate an inline piston and export signed velocity and acceleration.
        Use one length unit. Zero angle points right. Positive rpm is counterclockwise.
        Disable video for analysis only. Peak values are sampled magnitudes."""
        if rod_length <= crank_radius:
            raise ValueError("Rod length must exceed crank radius for nonsingular full rotation")
        if not rpm:
            raise ValueError("Supply nonzero rpm")
        rows = [sample(crank_radius, rod_length, rpm, start_deg, i/fps)
                for i in range(seconds*fps)]
        csv_path = path = None
        if video:
            data = encode(render(rows, crank_radius, rod_length, rpm), fps)
            path = write_output("slider-crank", "mp4", data)
        if export_csv:
            try:
                stream = io.StringIO()
                writer = csv.writer(stream)
                writer.writerow(Sample._fields)
                writer.writerows(rows)
                csv_path = write_output("slider-crank", "csv", stream.getvalue().encode())
            except Exception:
                if path:
                    Path(path).unlink(missing_ok=True)
                raise
        return dict(path=path, csv_path=csv_path, frames=len(rows), fps=fps,
                    stroke=2*crank_radius, period_seconds=60/abs(rpm),
                    sampled_peak_speed=max(abs(s.velocity) for s in rows),
                    sampled_peak_acceleration=max(abs(s.acceleration) for s in rows))
