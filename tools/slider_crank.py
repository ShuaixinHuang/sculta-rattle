"""In-line slider crank with a right-hand slider and constant input speed."""
# SPDX-License-Identifier: GPL-3.0-or-later
import csv
import io
import math
from fractions import Fraction
from pathlib import Path
from typing import Annotated, NamedTuple

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, ConfigDict, Field

from mechanical import Dim, Teeth
from motion_video import encode


class GearStage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    driver: Teeth
    driven: Teeth


def transmission(rpm, stages):
    """Compound external pairs. The driven gear shares the next driver's shaft."""
    # Keep the decimal input and tooth ratios exact for the 120 rpm limit.
    speed = Fraction(str(rpm))
    ratio = Fraction(1)
    speeds = [rpm]
    for pair in stages:
        stage = Fraction(-pair.driven, pair.driver)
        ratio *= stage
        speed /= stage
        speeds.append(float(speed))
    if not speeds[-1] or abs(speed) > 120 or not math.isfinite(60/abs(speeds[-1])):
        raise ValueError("Adjust input speed or gearing for a nonzero crank speed up to 120 rpm")
    return speeds, abs(float(ratio))


class Sample(NamedTuple):
    seconds: float
    crank_deg: float
    pin_x: float
    pin_y: float
    slider_x: float
    displacement: float
    velocity: float
    acceleration: float


def crank_pin(radius, angle):
    # Measure from the nearest quadrant so small offsets survive in either
    # direction and the pin lies exactly on the axes at multiples of 90 degrees.
    quadrant = round(angle/90)
    theta = math.radians(angle - 90*quadrant)
    c, s = radius*math.cos(theta), radius*math.sin(theta)
    return ((c, s), (-s, c), (-c, -s), (s, -c))[quadrant % 4]


def sample(radius, rod, rpm, start_deg, t):
    angle = start_deg + 6*rpm*t
    x, y = crank_pin(radius, angle)
    omega = math.tau*rpm/60
    gap = rod - radius
    delta = gap*(rod + radius)
    # The horizontal rod projection satisfies q² - x² = rod² - radius².
    # Using x retains the offset near vertical even when abs(y) rounds to radius.
    q = math.sqrt(delta + x*x) if y else rod
    if x < 0:
        # Rationalize both radius+x and slider-gap at the left dead center.
        travel = (y*y/(radius-x)) * (2*gap/(q-x+gap))
        slider = gap + travel
    elif x >= radius/2:
        # Here rod-q is at most radius/2. Subtracting it from each position
        # is well conditioned and keeps both within the right travel limit.
        shortening = y*y/(rod+q)
        slider = rod+x-shortening
        travel = radius+x-shortening
    else:
        # Near vertical the shortening can approach the full crank radius.
        slider = q+x
        travel = (radius+x)*((gap+slider)/(rod+q))
    # d(slider)/d(angle) = -y * slider/q, with the angle in radians.
    ratio = slider/q
    velocity = -omega*y*ratio
    acceleration = omega*(omega*(y*y*delta/q**3 - x*ratio))
    return Sample(t, angle, x, y, slider, travel, velocity, acceleration)


def render(samples, radius, rod, speeds):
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
    pen.text((1800, 85), f"Crank   {speeds[-1]:+.5g} rpm", anchor="ra", fill=mint, font=body)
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
        if len(speeds) > 1:
            for j, speed in enumerate(speeds):
                cx = 128+j*345
                phase = math.tau*speed*row.seconds/60
                draw.ellipse((cx-24, 166, cx+24, 214), outline=mint, width=4)
                draw.line((cx, 190, cx+21*math.cos(phase), 190-21*math.sin(phase)), gold, 6)
                draw.text((cx+36, 165), f"S{j}  {speed:+.4g}", fill=white, font=body)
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
        gear_stages: Annotated[list[GearStage], Field(max_length=4)] | None = None,
        video: bool = True, export_csv: bool = True,
    ) -> dict[str, object]:
        """Animate an inline piston and export signed velocity and acceleration.
        Use one length unit. Zero angle points right. Positive rpm is counterclockwise.
        Optional gear_stages are external driver/driven tooth counts in input order.
        rpm drives shaft zero. start_deg sets the crank's initial angle.
        Disable video for analysis only. Peak values are sampled magnitudes."""
        if rod_length <= crank_radius:
            raise ValueError("Rod length must exceed crank radius for nonsingular full rotation")
        if not rpm:
            raise ValueError("Supply nonzero rpm")
        speeds, ratio = transmission(rpm, gear_stages or [])
        crank_rpm = speeds[-1]
        rows = [sample(crank_radius, rod_length, crank_rpm, start_deg, i/fps)
                for i in range(seconds*fps)]
        csv_path = path = None
        if video:
            data = encode(render(rows, crank_radius, rod_length, speeds), fps)
            path = write_output("slider-crank", "mp4", data)
        if export_csv:
            try:
                stream = io.StringIO()
                writer = csv.writer(stream)
                if gear_stages:
                    columns = [f"shaft_{i}_delta_deg" for i in range(len(speeds))]
                    writer.writerow([*Sample._fields, *columns])
                    for row in rows:
                        writer.writerow([*row, *(6*v*row.seconds for v in speeds)])
                else:
                    writer.writerow(Sample._fields)
                    writer.writerows(rows)
                csv_path = write_output("slider-crank", "csv", stream.getvalue().encode())
            except Exception:
                if path:
                    Path(path).unlink(missing_ok=True)
                raise
        return dict(path=path, csv_path=csv_path, frames=len(rows), fps=fps,
                    shaft_rpm=speeds, crank_rpm=crank_rpm, reduction_ratio=ratio,
                    stroke=2*crank_radius, period_seconds=60/abs(crank_rpm),
                    sampled_peak_speed=max(abs(s.velocity) for s in rows),
                    sampled_peak_acceleration=max(abs(s.acceleration) for s in rows))
