"""Cycloidal radial cam with an inline point follower."""
# SPDX-License-Identifier: GPL-3.0-or-later
import csv
import io
import math
from pathlib import Path
from typing import Annotated, Literal, NamedTuple

import manifold3d as md
import numpy as np
from PIL import Image, ImageDraw
from pydantic import Field

from mechanical import Dim
from motion_video import encode
from slider_crank import GearStage, transmission


class Sample(NamedTuple):
    seconds: float
    angle_deg: float
    displacement: float
    velocity: float
    acceleration: float
    pressure_deg: float


def law(angle, lift, rise, hold, fall):
    """Return travel and its first two derivatives per radian."""
    # Keep the endpoints in the input cycle. A tiny negative angle can
    # round to 360 degrees when reduced modulo one turn.
    start = (angle//360)*360
    top = start+rise
    back = top+hold
    end = back+fall
    if angle < top:
        to_low, to_high = angle-start, top-angle
        span, sign = rise, 1
    elif angle < back:
        return lift, 0., 0.
    elif angle < end:
        to_low, to_high = end-angle, angle-back
        span, sign = fall, -1
    else:
        return 0., 0., 0.

    # Measure from the nearer endpoint, reflecting the sine about the
    # quarter stroke so acceleration also vanishes exactly at midstroke.
    offset = min(to_low, to_high)
    x = math.tau*(offset/span)
    sine = math.sin(math.tau*(min(offset, span/2-offset)/span))
    if x < .25:
        # x - sin(x) through x^11 avoids cancellation near either dwell.
        z = x*x
        factor = 1/6 - z*(1/120 - z*(1/5040 - z*(1/362880 - z/39916800)))
        travel = lift*x*z*(factor/math.tau)
    else:
        travel = lift*((x-sine)/math.tau)
    beta = math.radians(span)
    half_sine = math.sin(x/2)
    slope = sign*2*lift*half_sine*half_sine/beta
    second = lift*math.tau*sine/beta**2
    if to_high < to_low:
        return lift-travel, slope, -second
    return travel, slope, second


def render(rows, profile, base, lift):
    scale = 375/(base+lift)
    center = np.array([540, 575])
    bg, gold, mint = "#091626", "#ffc36a", "#52ddca"
    for i, row in enumerate(rows):
        img = Image.new("RGB", (1920, 1080), bg)
        draw = ImageDraw.Draw(img)
        a = math.radians(row.angle_deg)
        c, s = math.cos(a), math.sin(a)
        pts = profile @ np.array([[c, -s], [-s, -c]])*scale + center
        draw.polygon(pts.ravel().tolist(), fill="#244760", outline=mint, width=6)
        draw.line([tuple(center), tuple(pts[0])], gold, 7)
        draw.ellipse((518, 553, 562, 597), fill=bg, outline=gold, width=6)
        y = 575-(base+row.displacement)*scale
        draw.line((540, 45, 540, y-35), gold, 26)
        draw.polygon([(518, y-36), (562, y-36), (540, y)], fill=gold)
        draw.text((1040, 170), "SCULTA   /   Radial cam", fill=mint, font_size=56)
        draw.text((1040, 290), f"{row.seconds:.2f} s     {row.angle_deg%360:.1f} deg",
                  fill="white", font_size=48)
        draw.text((1040, 390), f"Lift   {row.displacement:.5g}", fill=gold, font_size=46)
        draw.text((1040, 475), f"Pressure angle   {row.pressure_deg:.1f} deg",
                  fill="white", font_size=42)
        trace = [(1040+750*j/(len(rows)-1), 880-240*r.displacement/lift)
                 for j, r in enumerate(rows)]
        draw.line(trace, "#51667e", 6)
        draw.line(trace[:i+1], mint, 7)
        x, y = trace[i]
        draw.ellipse((x-12, y-12, x+12, y+12), fill=gold)
        yield img.resize((960, 540), Image.Resampling.LANCZOS).tobytes()


def register(server, write_output, export_component):
    @server.tool()
    def sculta_cam(
        base_radius: Dim, lift: Dim, width: Dim = 6,
        rise_deg: Annotated[int, Field(ge=15, le=345)] = 120,
        high_dwell_deg: Annotated[int, Field(ge=0, le=330)] = 60,
        return_deg: Annotated[int, Field(ge=15, le=345)] = 120,
        rpm: Annotated[float, Field(ge=-120, le=120)] = 30,
        start_deg: Annotated[float, Field(ge=-360, le=360)] = 0,
        seconds: Annotated[int, Field(ge=1, le=10)] = 2,
        fps: Annotated[int, Field(ge=12, le=30)] = 24,
        gear_stages: Annotated[list[GearStage], Field(max_length=4)] | None = None,
        video: bool = True, export_csv: bool = True,
        mesh: Literal["obj", "stl"] | None = None,
    ) -> dict[str, object]:
        """Analyze a cycloidal radial cam. Unused degrees are low dwell.
        Inline knife-edge follower on +Y. Optional unrotated solid disk without bore.
        Use consistent lengths. Pressure angles are unsigned and sampled."""
        low = 360-rise_deg-high_dwell_deg-return_deg
        if low < 0:
            raise ValueError("Rise, high dwell and return must total at most 360 degrees")
        speeds, ratio = transmission(rpm, gear_stages or [])
        speed = speeds[-1]
        omega = math.tau*speed/60
        args = lift, rise_deg, high_dwell_deg, return_deg
        rows = []
        for i in range(seconds*fps):
            t = i/fps
            angle = start_deg+6*speed*t
            h, dh, ddh = law(angle, *args)
            pressure = math.degrees(math.atan2(abs(dh), base_radius+h))
            rows.append(Sample(t, angle, h, dh*omega, ddh*omega**2, pressure))
        if mesh or video:
            # At rotation theta the local ray 90-theta points along world +Y.
            angles = np.arange(720)*0.5
            radii = np.array([base_radius+law(90-a, *args)[0] for a in angles])
            phi = np.radians(angles)
            profile = np.column_stack((radii*np.cos(phi), radii*np.sin(phi)))
        path = csv_path = model = None
        try:
            if video:
                data = encode(render(rows, profile, base_radius, lift), fps)
                path = write_output("cam", "mp4", data)
            if export_csv:
                stream = io.StringIO()
                writer = csv.writer(stream)
                writer.writerow(Sample._fields)
                writer.writerows(rows)
                csv_path = write_output("cam", "csv", stream.getvalue().encode())
            if mesh:
                solid = md.CrossSection([profile]).extrude(width)
                model = export_component("cam", mesh, solid)
        except Exception:
            for saved in (path, csv_path):
                if saved:
                    Path(saved).unlink(missing_ok=True)
            raise
        peak = max(rows, key=lambda r: r.pressure_deg)
        return dict(path=path, csv_path=csv_path, model=model, frames=len(rows), fps=fps,
                    shaft_rpm=speeds, reduction_ratio=ratio, cam_rpm=speed,
                    low_dwell_deg=low, period_seconds=60/abs(speed),
                    sampled_peak_pressure_deg=peak.pressure_deg, peak_seconds=peak.seconds)
