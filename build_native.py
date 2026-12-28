"""Build one clean profile per platform. Install.lua imports only the native allowlist."""
import io
from zipfile import ZipFile
from zlib import crc32

from build_guide import guide_html, plain_text
from build_panel import ROOT, SCRIPT, assemble
from release_zip import (ART, BASE, STARTUP, digest, mixer_files,
                         MAC_CANVAS, mac_canvas, windows_modules)

ART_SHA = "6570dadbcf0695b8c35340e704434869219208453de45d3974171f11bed4267f"


def installer(payload, platform):
    manifest = "\n".join(
        f'  {{"{key}", {len(data)}, 0x{crc32(data):08x}}},'
        for key, data in sorted(payload.items())
    )
    source = (ROOT / "src/native/Install.lua").read_text("utf8")
    hook = (ROOT / "src/launcher" / STARTUP).read_text("utf8").strip()
    return (source.replace("@PLATFORM@", platform)
            .replace("--@FILES@", manifest)
            .replace("--@START@", hook).encode())


def contents(platform, *, stamp=None):
    source = (ROOT / "src/theme/assets/pocket-art.zip").read_bytes()
    if digest(source) != ART_SHA:
        raise ValueError("Unexpected Pocket Stage source artwork")
    with ZipFile(io.BytesIO(source)) as art:
        files = {k: art.read(k) for k in art.namelist()}
    if len(files) != 45 or any(not k.startswith((ART, "Profile/Data/"))
                               or not k.endswith((".bmp", ".jpg", ".png")) for k in files):
        raise ValueError("Incomplete or unexpected artwork")
    files[ART+"arrange/MidnightStage.png"] = (ROOT/"src/theme/assets/arrange/MidnightStage.png").read_bytes()
    files.update(mixer_files())
    files[BASE + SCRIPT] = assemble().encode()
    if stamp is not None:
        files[BASE + "MARINE_BUILD.json"] = stamp
    files[BASE + "MARINE_Toggle.lua"] = (ROOT/"src/native/MARINE_Toggle.lua").read_bytes()
    if platform == "Win64":
        launch = ROOT / "src/launcher"
        files.update(windows_modules())
        names = ("Profile.ini", "Start.cmd")
    elif platform == "macOS":
        launch = ROOT / "src/macos"
        files["Profile/" + MAC_CANVAS] = mac_canvas()
        names = ("Profile.ini", "Start.command", "Launch.sh")
    else:
        raise ValueError(platform)

    # Freeze the native manifest before adding portable preferences and startup.
    # The installer independently merges the startup hook on user consent.
    payload = {k.removeprefix("Profile/"): v for k, v in files.items() if k.startswith("Profile/")}
    files["Install.lua"] = installer(payload, platform)
    files[STARTUP] = (ROOT/"src/launcher"/STARTUP).read_bytes()
    files["Profile/reaper-extstate.ini"] = (launch/"reaper-extstate.ini").read_bytes()
    for name in names:
        files[name] = (launch/name).read_bytes()
    for name, doc in (("README.txt", "native"), ("Guide.txt", "guide"), ("Upgrade.txt", "upgrade"),
                      ("Portable.txt", "windows" if platform == "Win64" else "macos")):
        files[name] = (ROOT/"docs"/(doc+".md")).read_text("utf8").encode("utf-8-sig")
    files["Guide.html"] = guide_html()
    files["Guide.txt"] = plain_text(files["Guide.txt"])
    return files
