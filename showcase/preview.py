"""Create the linked GitHub README animation from the full film."""
from pathlib import Path
from subprocess import run
from PIL import Image, ImageDraw, ImageFont

out = Path("build/teaser")
out.mkdir(parents=True, exist_ok=True)
for name, start in [("Kite",0), ("Bastion",3), ("Pulse",6)]:
    run(["ffmpeg","-loglevel","error","-y","-ss",str(start),"-i",
         "showcase/Sculta-Rattle-EN.mp4","-t","3","-vf",
         "fps=15,crop=900:840:956:120,scale=300:280",str(out / (name+"%02d.png"))],check=True)
font = lambda size: ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",size)
frames = []
for i in range(1,46):
    im = Image.new("RGB",(900,402),(9,15,26))
    d = ImageDraw.Draw(im)
    d.text((24,28),"SCULTA  /  RATTLE",font=font(21),anchor="lm",fill="#8fffe0")
    d.text((876,28),"RUST DIALECT    /    GEOMETRY DEMO",font=font(15),anchor="rm",fill="#becce7")
    for j, name in enumerate(["Kite","Bastion","Pulse"]):
        im.paste(Image.open(out / f"{name}{i:02d}.png"),(300*j,52))
        d.text((150+300*j,339),name.upper(),font=font(14),anchor="mm",fill="#becce7")
    d.rounded_rectangle((290,359,610,395),18,fill="#8fffe0")
    d.polygon([(314,370),(314,384),(325,377)],fill="#0a1320")
    d.text((459,377),"Watch the English demo   ·   0:18",font=font(15),fill="#0a1320",anchor="mm")
    frames.append(im.quantize(160))
frames[0].save("showcase/preview.gif",save_all=True,append_images=frames[1:],duration=[70,70,60]*15,loop=0)
