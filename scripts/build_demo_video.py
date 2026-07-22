from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

from imageio_ffmpeg import get_ffmpeg_exe

SCENES = (
    ("01-hero.png", 15),
    ("02-block-decision.png", 20),
    ("02-block-decision.png", 17),
    ("03-lineage-evidence.png", 26),
    ("04-evidence-writeback.png", 21),
    ("04-evidence-writeback.png", 23),
    ("05-allow-superseded.png", 20),
    ("03-lineage-evidence.png", 16),
    ("01-hero.png", 10),
)


def build(*, assets: Path, audio: Path, output: Path) -> None:
    concat_lines: list[str] = ["ffconcat version 1.0"]
    for filename, duration in SCENES:
        image = (assets / filename).resolve()
        if not image.exists():
            raise FileNotFoundError(image)
        escaped = image.as_posix().replace("'", "'\\''")
        concat_lines.extend([f"file '{escaped}'", f"duration {duration}"])
    final_image = (assets / SCENES[-1][0]).resolve().as_posix().replace("'", "'\\''")
    concat_lines.append(f"file '{final_image}'")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="policylineage-video-") as temporary:
        concat_file = Path(temporary) / "scenes.ffconcat"
        concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
        command = [
            get_ffmpeg_exe(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file),
            "-i",
            str(audio.resolve()),
            "-vf",
            (
                "scale=1920:1080:force_original_aspect_ratio=decrease,"
                "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#f4f2eb,"
                "setsar=1,fps=30,format=yuv420p"
            ),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "22",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            "-shortest",
            str(output.resolve()),
        ]
        subprocess.run(command, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the narrated PolicyLineage demo video")
    parser.add_argument("--assets", type=Path, default=Path("docs/assets"))
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("docs/assets/policylineage-demo.mp4"))
    args = parser.parse_args()
    build(assets=args.assets, audio=args.audio, output=args.output)


if __name__ == "__main__":
    main()
