"""Verify the two shipped skins have a complete native envelope control set."""
from io import BytesIO
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.theme import envelope_keys


def check_readouts(layout):
    # On single-row lanes the right-aligned unit must stop before the
    # first key. An FX lane has two more keys than a volume lane.
    rows = [line for line in layout.splitlines() if line.startswith("set envcp.value ?marineEnvRow ")]
    assert len(rows) == 1
    slots = re.findall(r"\[(\d+) 1 (\d+) 20 1 0 1 0\]", rows[0])
    assert len(slots) == 2
    for (x, width), key in zip(slots, ("mod", "bypass")):
        button = re.search(rf"(?m)^set envcp\.{key} .*?\[(\d+) 1 20 20 1 0 1 0\]", layout)
        assert button and int(width) >= 60
        assert int(x) + int(width) <= int(button[1])-4
    assert "set envcp.value.margin ?marineEnvRow [0 0 0 0 1] [0 0 0 0 0]" in layout


def check(night):
    stem = "MarinePocketStage" + ("_Night" if night else "")
    with ZipFile(ROOT / "themes" / (stem + ".ReaperThemeZip")) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names)) and not archive.testzip()
        check_readouts(archive.read(stem+"/rtconfig.txt").decode("utf8"))
        required = {"envcp_" + name + ".png" for name in (
            "bg", "bgsel", "parammod", "parammod_on", "learn", "learn_on",
            "bypass_off", "bypass_on", "hide")}
        assets = dict(envelope_keys.assets(night))
        assert required <= assets.keys()
        normal = set()
        for name, expected in assets.items():
            img = Image.open(BytesIO(archive.read(stem + "/" + name)))
            assert img.mode == "RGBA" and img.size == expected.size
            assert img.tobytes() == expected.tobytes(), name
            if name.startswith("envcp_bg"):
                assert img.getpixel((0, 0)) == img.getpixel((img.width-1, img.height-1)) == (255, 0, 255, 255)
                continue
            assert img.size == (120, 40)
            faces = [img.crop((x, 0, x+40, 40)) for x in (0, 40, 80)]
            assert len({face.tobytes() for face in faces}) == 3
            assert all(face.getbbox() == (4, 4, 36, 36) for face in faces)
            normal.add(faces[0].tobytes())
        assert len(normal) == 7
    print(stem, "PASS: envelope backgrounds, three-state keys and latched variants")


if __name__ == "__main__":
    for dark in (False, True):
        check(dark)
