"""Planar four-bar kinematics with full-turn closure validation."""
# SPDX-License-Identifier: GPL-3.0-or-later
import csv
import io
import math
from pathlib import Path
from typing import Annotated, Literal, NamedTuple

from PIL import Image, ImageDraw, ImageFont
from pydantic import Field

from mechanical import Dim
from motion_video import encode
from slider_crank import GearStage, crank_pin, transmission


class Pose(NamedTuple):
    seconds: float
    crank_deg: float
    pin_x: float
    pin_y: float
    joint_x: float
    joint_y: float
    trace_x: float
    trace_y: float
    output_deg: float
    transmission_deg: float


def validate(ground, crank, coupler, output):
    # Distance from crank pin to fixed output pivot spans this entire interval.
    tolerance = 1e-12 * max(ground, crank, coupler, output)
    if (abs(ground-crank) <= abs(coupler-output) + tolerance or
            ground+crank >= coupler+output - tolerance):
        raise ValueError("Full turn requires |ground-crank| > |coupler-output| "
                         "and ground+crank < coupler+output, away from tangency")


def pose(ground, crank, coupler, output, side, fraction, angle, time):
    x, y = crank_pin(crank, angle)
    # Preserve crank ± x near the axes even when x rounds to ±crank.
    if x > 0:
        plus = crank+x
        minus = y*y/plus
    else:
        minus = crank-x
        plus = y*y/minus
    gap = (ground-crank) + minus if x > crank/2 else ground-x
    d = math.hypot(gap, y)
    ux, uy = gap/d, -y/d
    # Evaluate d² - (coupler-output)² and (coupler+output)² - d² from
    # the two limits of the crank sweep. Subtracting the rounded distance
    # near tangency can erase the change in height between adjacent frames.
    inner = (math.fsum((ground, -crank, coupler, -output)) *
             math.fsum((ground, -crank, -coupler, output)) + 2*ground*minus)
    outer = (math.fsum((coupler, output, -ground, -crank)) *
             (coupler+output+ground+crank) + 2*ground*plus)
    height = math.sqrt(outer*inner)/(2*d)
    px, py = -side*height*uy, side*height*ux
    # Project from the output pivot directly. Subtracting ground from a
    # rounded joint coordinate loses the direction of a short output link.
    delta = coupler-output
    along = (output*delta - inner/2)/d
    ox, oy = along*ux + px, along*uy + py
    out = math.degrees(math.atan2(oy, ox))
    # Locate the joint from the shorter link to avoid large cancellations.
    if coupler < output:
        along = (coupler*delta + inner/2)/d
        bx, by = x+(along*ux + px), y+(along*uy + py)
    else:
        bx, by = ground+ox, oy
    # The links' cross product has magnitude d*height, their dot product
    # is (coupler² + output² - d²)/2 = (outer-inner)/4.
    acute = math.degrees(math.atan2(d*height, abs(outer-inner)/4))
    return Pose(time, angle, x, y, bx, by, (1-fraction)*x + fraction*bx,
                (1-fraction)*y + fraction*by, out, acute)


def render(rows, ground, rpm):
    points = [(0, 0), (ground, 0)]
    for row in rows:
        points.extend([(row.pin_x, row.pin_y), (row.joint_x, row.joint_y)])
    xs, ys = zip(*points)
    scale = 1/max((max(xs)-min(xs))/1540, (max(ys)-min(ys))/640)
    cx, cy = (max(xs)+min(xs))/2, (max(ys)+min(ys))/2

    def pixel(x, y):
        return (960+(x-cx)*scale, 540-(y-cy)*scale)

    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 44)
    except OSError:
        font = ImageFont.load_default(size=44)
    bg, white, gold, mint = "#091626", "#edf6ff", "#ffc36a", "#52ddca"
    a, b = pixel(0, 0), pixel(ground, 0)
    trail = []
    for row in rows:
        img = Image.new("RGB", (1920, 1080), bg)
        draw = ImageDraw.Draw(img)
        draw.text((90, 60), "SCULTA    /    Four-bar linkage", font=font, fill=white)
        draw.text((1810, 60), f"Input   {rpm:+.4g} rpm", anchor="ra", font=font, fill=gold)
        p = pixel(row.pin_x, row.pin_y)
        q = pixel(row.joint_x, row.joint_y)
        trail.append(pixel(row.trace_x, row.trace_y))
        draw.line([a, b], "#52687f", 10)
        for u, v, color in [(a, p, gold), (p, q, white), (q, b, mint)]:
            draw.line([u, v], color, 24)
        for x, y in (a, b, p, q):
            draw.ellipse((x-23, y-23, x+23, y+23), fill=bg, outline=white, width=7)
        if len(trail) > 1:
            draw.line(trail, "#ff7890", 5)
        x, y = trail[-1]
        draw.ellipse((x-13, y-13, x+13, y+13), fill="#ff7890")
        draw.text((90, 944), f"{row.seconds:.2f} s       Output   {row.output_deg:+.2f} deg"
                  f"       Transmission   {row.transmission_deg:.2f} deg", font=font, fill=mint)
        yield img.resize((960, 540), Image.Resampling.LANCZOS).tobytes()


def register(server, write_output):
    @server.tool()
    def sculta_four_bar(
        ground: Dim, crank: Dim, coupler: Dim, output: Dim,
        branch: Literal["left", "right"] = "left",
        trace_fraction: Annotated[float, Field(ge=0, le=1)] = 0.5,
        rpm: Annotated[float, Field(ge=-120, le=120)] = 30,
        start_deg: Annotated[float, Field(ge=-360, le=360)] = 0,
        seconds: Annotated[int, Field(ge=1, le=10)] = 2,
        fps: Annotated[int, Field(ge=12, le=30)] = 24,
        gear_stages: Annotated[list[GearStage], Field(max_length=4)] | None = None,
        video: bool = True, export_csv: bool = True,
    ) -> dict[str, object]:
        """Trace a point along a four-bar coupler driven by a continuously rotating crank.
        Branch is relative to the ray from crank pin to fixed output pivot.
        Fraction runs from crank pin (0) to moving output joint (1)."""
        validate(ground, crank, coupler, output)
        speeds, ratio = transmission(rpm, gear_stages or [])
        speed = speeds[-1]
        rows = [pose(ground, crank, coupler, output, 1 if branch == "left" else -1,
                     trace_fraction, start_deg+6*speed*(i/fps), i/fps)
                for i in range(seconds*fps)]
        path = csv_path = None
        if video:
            path = write_output("four-bar", "mp4", encode(render(rows, ground, speed), fps))
        if export_csv:
            try:
                stream = io.StringIO()
                writer = csv.writer(stream)
                writer.writerow(Pose._fields)
                writer.writerows(rows)
                csv_path = write_output("four-bar", "csv", stream.getvalue().encode())
            except Exception:
                if path:
                    Path(path).unlink(missing_ok=True)
                raise
        worst = min(rows, key=lambda row: row.transmission_deg)
        return dict(path=path, csv_path=csv_path, frames=len(rows), fps=fps,
                    shaft_rpm=speeds, reduction_ratio=ratio, crank_rpm=speed,
                    period_seconds=60/abs(speed), branch=branch,
                    sampled_min_transmission_deg=worst.transmission_deg,
                    min_transmission_seconds=worst.seconds)
