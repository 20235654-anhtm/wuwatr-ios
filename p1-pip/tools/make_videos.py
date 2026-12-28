"""Generate the two test videos used by P1 (needs ffmpeg on PATH or FFMPEG env var).

media/static.mp4 – mode D: every sample line baked in, 3 s each, with a playback clock.
media/bg.mp4     – mode C: neutral background loop with a clock; subtitles come from TextTrack cues.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "media"
W, H, FPS, SEG = 1280, 480, 10, 3
FONT = "C\\:/Windows/Fonts/arial.ttf" if os.name == "nt" else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def load_lines():
    src = (ROOT / "lines.js").read_text(encoding="utf-8")
    body = src[src.index("["): src.rindex("]") + 1]
    body = re.sub(r"(\{|,)\s*(\w+):", r'\1 "\2":', body)  # JS object keys -> JSON
    return json.loads(body)


def dt(textfile, size, color, y, enable=None):
    f = f"drawtext=fontfile='{FONT}':textfile={textfile}:fontsize={size}:fontcolor={color}:x=(w-text_w)/2:y={y}"
    return f + (f":enable='{enable}'" if enable else "")


def clock(label):
    return (f"drawtext=fontfile='{FONT}':text='{label} %{{pts\\:hms}}':fontsize=24:fontcolor=0x7f8794:x=28:y=22")


def encode(filters, duration, out, tmp):
    cmd = [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x0d0f14:s={W}x{H}:r={FPS}:d={duration}",
           "-vf", ",".join(filters), "-c:v", "libx264", "-profile:v", "baseline", "-pix_fmt", "yuv420p",
           "-g", str(FPS * 2), "-b:v", "300k", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True, cwd=tmp)
    print("wrote", out, out.stat().st_size, "bytes")


def main():
    MEDIA.mkdir(exist_ok=True)
    lines = load_lines()
    with tempfile.TemporaryDirectory() as tmp:
        filters = ["drawbox=x=0:y=0:w=iw:h=6:color=0xf2c14e:t=fill", clock("D")]
        for i, line in enumerate(lines):
            for key in ("who", "vi", "en"):
                Path(tmp, f"{key}{i}.txt").write_text(line[key], encoding="utf-8")
            en = f"between(t,{i * SEG},{(i + 1) * SEG})"
            filters += [dt(f"who{i}.txt", 34, "0xf2c14e", 110, en),
                        dt(f"vi{i}.txt", 44, "white", 190, en),
                        dt(f"en{i}.txt", 28, "0xa9b0bb", 290, en)]
            Path(tmp, f"n{i}.txt").write_text(f"#{i + 1}/{len(lines)}", encoding="utf-8")
            filters.append(f"drawtext=fontfile='{FONT}':textfile=n{i}.txt:fontsize=24:fontcolor=0x7f8794:x=w-text_w-28:y=22:enable='{en}'")
        encode(filters, len(lines) * SEG, MEDIA / "static.mp4", tmp)

        Path(tmp, "bg.txt").write_text("Mode C · video nền – phụ đề là TextTrack", encoding="utf-8")
        encode(["drawbox=x=0:y=0:w=iw:h=6:color=0xf2c14e:t=fill", clock("C"),
                dt("bg.txt", 30, "0x5a616c", 120)], 60, MEDIA / "bg.mp4", tmp)


if __name__ == "__main__":
    sys.exit(main())
