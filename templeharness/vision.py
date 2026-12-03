"""Capture lossless QMP screenshots and compare exact RGB pixels."""

from pathlib import Path
import tempfile

from PIL import Image


def capture(qmp, destination):
    path = Path(destination).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        ppm = Path(directory) / "screen.ppm"
        qmp.execute("screendump", {"filename": str(ppm), "format": "ppm"})
        with Image.open(ppm) as image:
            image.convert("RGB").save(path, format="PNG")
    return path


def pixel_difference(before, after):
    with Image.open(before) as left, Image.open(after) as right:
        if left.size != right.size:
            raise ValueError("Framebuffer dimensions differ")
        return sum(a != b for a, b in zip(left.convert("RGB").getdata(),
                                         right.convert("RGB").getdata())) / (left.width * left.height)
