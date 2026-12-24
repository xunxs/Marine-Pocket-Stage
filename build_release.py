"""Build the public download choices from one checkout, without historical releases."""
import argparse
from pathlib import Path

import build_native
from release_zip import ROOT, VERSION, digest


def build(out, platform=None):
    names = []
    for target in ([platform] if platform else ["Win64", "macOS"]):
        theme = build_native.package(target, out)
        names.append(VERSION + "Theme_" + target)
        if target == "Win64":
            # No Windows compiler or Python MCP dependencies required on a Mac.
            import build_mcp
            build_mcp.package(theme, out)
            names.extend((VERSION+"Full_Win64", build_mcp.PREFIX+"AddOn_Win64"))
    if not platform:
        paths = [out/(name+".zip") for name in sorted(names)]
        (out/"SHA256SUMS.txt").write_bytes("".join(
            f"{digest(path.read_bytes())}  {path.name}\n" for path in paths).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT/"build/release")
    parser.add_argument("--platform", choices=("Win64", "macOS"))
    args = parser.parse_args()
    build(args.out, args.platform)
