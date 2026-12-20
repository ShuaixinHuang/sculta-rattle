"""Dimensioned rectangular plate drawings in millimeters."""
# SPDX-License-Identifier: GPL-3.0-or-later
import csv
import io
import math
from pathlib import Path
from typing import Annotated

from matplotlib.figure import Figure
from matplotlib.patches import Circle, Rectangle
from pydantic import BaseModel, ConfigDict, Field

Length = Annotated[float, Field(gt=0, le=10000, allow_inf_nan=False)]


class Hole(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: Length
    y: Length
    diameter: Length


def validate(width, depth, thickness, holes):
    # Compare in integer micrometers so even decimal tangencies are rejected.
    def um(value):
        n = round(value*1000)
        if n/1000 != value:
            raise ValueError("Use at most three decimal places in mm")
        return n

    w, d, _ = map(um, (width, depth, thickness))
    previous = []
    for i, h in enumerate(holes, 1):
        x, y, dia = map(um, (h.x, h.y, h.diameter))
        if 2*min(x, y, w-x, d-y) <= dia:
            raise ValueError(f"H{i} touches or crosses the plate boundary")
        for j, (a, b, size) in enumerate(previous, 1):
            if 4*((x-a)**2+(y-b)**2) <= (dia+size)**2:
                raise ValueError(f"H{i} touches or overlaps H{j}")
        previous.append((x, y, dia))


def profile(width, depth, holes):
    import ezdxf
    doc = ezdxf.new("R2010", units=ezdxf.units.MM)
    doc.layers.add("OUTLINE")
    doc.layers.add("HOLES")
    space = doc.modelspace()
    space.add_lwpolyline([(0,0), (width,0), (width,depth), (0,depth)],
                         close=True, dxfattribs={"layer":"OUTLINE"})
    for h in holes:
        space.add_circle((h.x, h.y), h.diameter/2, dxfattribs={"layer":"HOLES"})
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf-8")


def number(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


def sheet(width, depth, thickness, holes):
    fig = Figure(figsize=(420/25.4, 297/25.4))
    ax = fig.add_axes([0,0,1,1], xlim=(0,420), ylim=(0,297))
    ax.set_axis_off()
    ink, blue, gray = "#142b40", "#006681", "#577084"

    def label(x, y, value, size=10, color=ink, align="left", **kw):
        ax.text(x, y, value, fontsize=size, color=color, ha=align, va="center", **kw)

    def line(x, y, u, v, color=gray, style="-"):
        ax.plot([x,u], [y,v], color=color, linewidth=.65, linestyle=style)

    def box(x, y, w, h):
        ax.add_patch(Rectangle((x,y), w,h, fill=False, edgecolor=ink, linewidth=1.2))

    def dimension(a, b, value, vertical=False):
        ax.annotate("", xy=a, xytext=b, arrowprops=dict(arrowstyle="<->", color=blue,
                    shrinkA=0, shrinkB=0, lw=.8))
        label((a[0]+b[0])/2-(5 if vertical else 0), (a[1]+b[1])/2+(0 if vertical else 5),
              number(value), 10, blue, "center", rotation=90 if vertical else 0)

    box(8,8,404,281)
    label(17,276,"SCULTA    /    PLATE",18,weight="bold")
    label(403,276,"DESIGN REVIEW     /     mm     /     THIRD ANGLE",11,blue,"right")
    line(8,264,412,264)
    line(286,34,286,264)
    line(8,34,412,34)
    scale = min(195/(width+depth), 150/(depth+thickness))
    w,d,t = width*scale, depth*scale, thickness*scale
    x, y = 44, 55
    top, side = y+t+36, x+w+32
    box(x,top,w,d)
    box(x,y,w,t)
    box(side,y,d,t)
    label(x,top+d+22,"TOP",10,gray)
    label(x,44,"FRONT",10,gray)
    label(side,44,"RIGHT",10,gray)
    for u in (x,x+w):
        line(u,top+d,u,top+d+11)
    dimension((x,top+d+9),(x+w,top+d+9),width)
    for v in (top,top+d):
        line(x-11,v,x,v)
    dimension((x-9,top),(x-9,top+d),depth,True)
    for v in (y,y+t):
        line(x-11,v,x,v)
    dimension((x-9,y),(x-9,y+t),thickness,True)
    label(x,top-7,"O   (0, 0)",9,blue)
    label(295,249,"THROUGH HOLES",12,weight="bold")
    label(295,238,"From O at lower left     /     +X right, +Y up",9,gray)
    columns = (296,341,372,403)
    for col, title in zip(columns, ("ID","X","Y","DIA")):
        label(col,224,title,10,blue,"left" if col==296 else "right")
    line(295,218,404,218)
    labels = []
    circles = [(x+h.x*scale, top+h.y*scale, h.diameter*scale/2) for h in holes]
    for i,h in enumerate(holes,1):
        u,v,r = x+h.x*scale, top+h.y*scale, h.diameter*scale/2
        ax.add_patch(Circle((u,v),r,fill=False,edgecolor=ink,linewidth=1))
        line(u-r-1,v,u+r+1,v,blue)
        line(u,v-r-1,u,v+r+1,blue)
        for sign in (-1,1):
            a, b = u+sign*r, side+h.y*scale+sign*r
            line(a,y,a,y+t,gray,"--")
            line(b,y,b,y+t,gray,"--")
        # Prefer a clear quadrant. Keep the coordinate table authoritative
        # when a dense pattern leaves no room for a readable identifier.
        for sx,sy in ((1,1),(-1,1),(1,-1),(-1,-1)):
            lx,ly = u+sx*(r+5),v+sy*(r+3)
            if not (x+4 < lx < x+w-4 and top+2 < ly < top+d-2):
                continue
            if any(math.hypot(lx-a,ly-b) < radius+4 for a,b,radius in circles):
                continue
            if any(abs(lx-a)<8 and abs(ly-b)<4 for a,b in labels):
                continue
            label(lx,ly,f"H{i}",8,blue,"center")
            labels.append((lx,ly))
            break
        row = 222-i*12
        label(296,row,f"H{i}")
        for col,value in zip(columns[1:],(h.x,h.y,h.diameter)):
            label(col,row,number(value),10,ink,"right")
    label(295,57,"PLATE SIZE    /    X x Y x Z",9,gray)
    label(295,45," x ".join(map(number,(width,depth,thickness))),12,weight="bold")
    label(17,21,"Use stated dimensions and hole coordinates. Do not scale this sheet.",11)
    label(403,21,"A3     /     NTS     /     01",10,blue,"right")
    data = io.BytesIO()
    fig.savefig(data, format="pdf")
    return data.getvalue()


def register(server, write_output):
    @server.tool()
    def sculta_plate_drawing(
        width: Length, depth: Length, thickness: Length,
        holes: Annotated[list[Hole], Field(max_length=12)],
    ) -> dict[str, object]:
        """Create an A3 review PDF, 1:1 top profile DXF and CSV for a rectangular plate.
        All sizes in mm with up to three decimals. Through holes measured from lower left.
        X right, Y up. Use [] for a blank plate. No tolerances or toolpaths."""
        validate(width, depth, thickness, holes)
        stream = io.StringIO()
        table = csv.writer(stream)
        table.writerow(["id","x_mm","y_mm","diameter_mm","depth_mm","type"])
        for i,h in enumerate(holes,1):
            table.writerow([f"H{i}",h.x,h.y,h.diameter,thickness,"THRU"])
        outputs = {"pdf":sheet(width, depth, thickness, holes),
                   "dxf":profile(width, depth, holes), "csv":stream.getvalue().encode()}
        paths = {}
        try:
            for ext, data in outputs.items():
                paths[ext] = write_output("plate", ext, data)
        except Exception:
            for path in paths.values():
                Path(path).unlink(missing_ok=True)
            raise
        return dict(paths=paths, unit="mm", dimensions_xyz=[width,depth,thickness],
                    hole_count=len(holes), net_volume_mm3=thickness*(
                        width*depth-math.pi*sum((h.diameter/2)**2 for h in holes)))
