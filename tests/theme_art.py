"""Shared checks for the generated base pair and the approved, hand-tinted night themes."""
from hashlib import sha256
from pathlib import Path


# These inputs include custom WALTER, toolbar, mixer and MIDI colors. Check the
# actual members, independent of ZIP order, compression or timestamps.
NIGHT = "MarinePocketStage_Night"
BLUE = "MarinePocketStage_Blue"
APPROVED = {
    NIGHT: "0d1405b1048144e122bb3863e6f3fc125798497d061bfd34a9fe262ec29e95b0",
    BLUE: "ee4e01219a4903432002b7601928a136ce6ae1f8ed97637498f18d413b596d3a",
}


def accents(pack, stem):
    if stem not in APPROVED:
        return None
    if stem == NIGHT and stem + "/marine_mixer_dusk.png" not in pack.namelist():
        return None  # Base theme from build_theme.py, checked against the generator.
    digest = sha256()
    for key in sorted(pack.namelist()):
        digest.update(key.encode() + b"\0" + sha256(pack.read(key)).digest())
    assert digest.hexdigest() == APPROVED[stem], f"Unreviewed theme changes in {stem}"
    return stem


def has_blue(folder):
    return folder is not None and (Path(folder) / (BLUE + ".ReaperThemeZip")).is_file()


def check_art(actual, reference, accent, name):
    assert actual.size == reference.size, name
    if accent:
        # The exact RGBs were checked against the approved palette above.
        assert (actual.convert("RGBA").getchannel("A").tobytes()
                == reference.convert("RGBA").getchannel("A").tobytes()), name
    else:
        assert actual.tobytes() == reference.tobytes(), name
