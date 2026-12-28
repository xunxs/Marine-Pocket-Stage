"""Build or verify a clean, revisioned set of local packages."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import build_native
import build_panel
import release_versions
from release_zip import ROOT, STAGE_VERSION, VERSION, archive, checksums, compare, digest, read_package, write_new

WIN = ("src/canvas/MarineCanvas.dll", "src/canvas/reaper_marine_deck.dll",
       "build/reaper_marine_read.dll", "build/mcp_art.h", "build/mcp_rack.h")
MAC = ("build/reaper_marine_canvas.dylib",)
NOTICES = ("LICENSE", "NOTICE.md")
BUILD = ROOT / "build"


def encode(data):
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT)


def source(stage=None):
    if git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Dirty checkout. Build development components separately.")
    release_versions.check(ROOT)
    sha, tree = git("rev-parse", "HEAD", "HEAD^{tree}").decode().split()
    # Compare actual bytes too, even for assume-unchanged paths and ignored Lua pages.
    raw = git("archive", "--format=zip", "-0", sha, "src", "docs", "themes", "README.md", *NOTICES, ":(top,glob)*.py")
    with ZipFile(io.BytesIO(raw)) as z:
        for name in z.namelist():
            if not name.endswith("/") and (ROOT / name).read_bytes() != z.read(name):
                raise ValueError(f"Checkout differs from {sha}: {name}")
        for page in (ROOT / "src/panel/pages").glob("*.lua"):
            if page.relative_to(ROOT).as_posix() not in z.NameToInfo:
                raise ValueError(f"Untracked panel page: {page.name}")
        if stage:
            z.extractall(stage)
    return dict(commit=sha, tree=tree)


def record(root, platform, revision):
    win = platform == "Win64"
    outputs = {}
    for name in WIN if win else MAC:
        data = (root / name).read_bytes()
        if name.endswith(".dll"):
            pe = int.from_bytes(data[60:64], "little")
            if (data[:2] != b"MZ" or data[pe:pe+6] != b"PE\0\0d\x86"
                    or data[pe+24:pe+26] != b"\x0b\x02" or not data[pe+23] & 0x20
                    or b"Benchmark timer" in data):
                raise ValueError(f"Expected production Win64 DLL: {name}")
        outputs[name] = digest(data)
    return dict(source=revision, platform=platform, outputs=outputs,
                architectures=["x86_64"] if win else ["arm64", "x86_64"],
                recipes=["src/canvas/Build.ps1", "src/mcp/build_lab.py:compile_host(bench=False)"]
                        if win else ["src/macos/build_canvas.sh"])


def receipt(platform, revision):
    return BUILD / f"native-{platform}-{revision['commit']}.json"


def keep(path, data):
    if not path.exists():
        write_new(path, data)
    elif path.read_bytes() != data:
        raise ValueError(f"Conflicting generated file: {path}. Use a fresh checkout.")


def compile_native(platform):
    # Build from committed inputs in an empty directory. No ignored DLL, cached
    # header or developer probe from the checkout can become a release input.
    BUILD.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=BUILD) as tmp:
        stage = Path(tmp)
        revision = source(stage)
        print("Building", platform, revision, flush=True)
        if platform == "Win64":
            subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File", "src/canvas/Build.ps1"],
                           cwd=stage, check=True)
            subprocess.run([sys.executable, "-I", "-B", "-c", "import sys; sys.path.insert(0, '.'); "
                            "from src.mcp.build_lab import compile_host; compile_host()"], cwd=stage, check=True)
        else:
            if sys.platform != "darwin":
                raise ValueError("Build the macOS module on a Mac at this exact commit.")
            subprocess.run(["bash", "src/macos/build_canvas.sh"], cwd=stage, check=True)
        proof = record(stage, platform, revision)
        for name, checksum in proof["outputs"].items():
            print(checksum, name)
            keep(ROOT / name, (stage / name).read_bytes())
        keep(receipt(platform, revision), encode(proof))
        return revision


def native(platform, revision):
    path = receipt(platform, revision)
    if not path.is_file():
        raise ValueError(f"Missing {platform} native build record: {path.name}")
    proof = record(ROOT, platform, revision)
    if encode(proof) != path.read_bytes():
        raise ValueError(f"{platform} native files do not match {path.name}")
    return proof


def assemble_packages(targets, revision, label=None):
    def stamp(component, version, platform):
        if label:
            return encode(dict(component=component, version=version, revision=label,
                               source=revision, platform=platform))

    packages = {}
    for target in targets:
        theme = build_native.contents(target, stamp=stamp("Pocket Stage", STAGE_VERSION, target))
        packages["Theme_" + target] = theme
        if target == "Win64":
            import build_mcp
            info = stamp("MARINE MCP", build_mcp.MCP_VERSION, target)
            packages["AddOn_Win64"], packages["Full_Win64"] = build_mcp.contents(theme, stamp=info)
    # Include both notices in the input identity and in every stamped ZIP.
    notices = {name: (ROOT / name).read_bytes() for name in NOTICES}
    for files in packages.values():
        files.update(notices)
    return packages


def plan(platform, revision):
    """Derive expected files from source, never from a package's own claims."""
    targets = [platform] if platform else ["macOS", "Win64"]
    proofs = {target: native(target, revision) for target in targets}
    if "Win64" in targets:
        import build_mcp
    # Identify the original payload before adding the label to both installable components.
    # The second pass also rebuilds Install.lua with the stamp's final length and checksum.
    rows = {}
    for key, files in assemble_packages(targets, revision).items():
        kind, target = key.split("_")
        versions = {"Pocket Stage": STAGE_VERSION}
        if kind != "Theme":
            versions["MARINE MCP"] = build_mcp.MCP_VERSION
            versions["MCP protocol"] = "negotiated at initialize"
        rows[key] = dict(kind=kind, platform=target, versions=versions, input_files_sha256=digest(checksums(files)))
    manifest = dict(source=revision, native=proofs, packages=rows)
    # Bind even an identical payload rebuilt at a different merge commit.
    label = "R" + digest(encode(manifest))[:16].upper()
    manifest["revision"] = label
    packages = assemble_packages(targets, revision, label)
    for key, row in rows.items():
        row["files_sha256"] = digest(checksums(packages[key]))
        prefix = build_mcp.PREFIX if row["kind"] == "AddOn" else VERSION
        row["zip"] = f"{prefix}{label}_{key}.zip"
    return manifest, packages


def finish(out, manifest, packages, *, writing=False):
    files, paths = {}, {}
    for key, row in manifest["packages"].items():
        path = paths[key] = out / row["zip"]
        if writing:
            archive(packages[key], path.stem, out, include_guide=False)
        else:
            compare(path.name, packages[key], read_package(path))
        row["sha256"] = digest(path.read_bytes())
        files[path.name] = f"{row['sha256']}  {path.name}\n".encode()
        if path.with_suffix(".sha256").read_bytes() != files[path.name]:
            raise ValueError(f"Incorrect checksum: {path.name}")
    sums = b"".join(files[name] for name in sorted(files))
    for name, data in (("SHA256SUMS.txt", sums), ("BUILD.json", encode(manifest))):
        if writing:
            write_new(out / name, data)
        if (out / name).read_bytes() != data:
            raise ValueError(f"Incorrect {name}")
    expected = set(files) | {path.with_suffix(".sha256").name for path in paths.values()}
    if inventory(out) != expected | {"SHA256SUMS.txt", "BUILD.json"}:
        raise ValueError("Unexpected release directory contents")
    if source() != manifest["source"]:
        raise ValueError("Checkout changed during packaging")
    print("Verified", manifest["revision"], manifest["source"]["commit"], *paths)
    return paths


def verify(out, platform=None):
    manifest, packages = plan(platform, source())
    return finish(out, manifest, packages)


def inventory(out):
    # Existing Mac smoke jobs put their module and package in build/ together.
    shared = out.resolve() == BUILD
    return {p.name for p in out.iterdir() if not shared
            or p.suffix.lower() in (".zip", ".sha256") or p.name in ("BUILD.json", "SHA256SUMS.txt")}


def build(out, platform=None):
    out.mkdir(parents=True, exist_ok=True)
    if inventory(out):
        raise FileExistsError(f"Use a fresh output directory: {out}")
    if platform is None:
        native("macOS", source())
    revision = compile_native(platform or "Win64")
    build_panel.DST.mkdir(parents=True, exist_ok=True)
    keep(build_panel.DST / build_panel.SCRIPT, build_panel.assemble().encode())
    manifest, packages = plan(platform, revision)
    if source() != revision:
        raise ValueError("Checkout changed during compilation")
    return finish(out, manifest, packages, writing=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=BUILD/"release")
    parser.add_argument("--platform", choices=("Win64", "macOS"))
    parser.add_argument("--verify", action="store_true", help="Read back without compiling or writing")
    args = parser.parse_args()
    (verify if args.verify else build)(args.out, args.platform)
