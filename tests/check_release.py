"""Negative controls on disposable files. No REAPER, compiler or installed profile."""
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from check_distribution import checked_archives
import build_release as release
from build_mcp import BASE, EXTENSION, MCP, SCRIPT
from release_zip import archive, check_copy, checksums, digest, read_package


@contextmanager
def rejects(reason):
    try:
        yield
    except (OSError, ValueError) as error:
        assert reason in str(error), error
        print("REJECT", reason)
    else:
        raise AssertionError("Accepted " + reason)


def inputs(tmp, revision):
    # Present a complete disposable copy to Git. Keep even the index private.
    tree = tmp / "copy"
    with ZipFile(io.BytesIO(release.git("archive", "--format=zip", "-0", revision["commit"]))) as z:
        z.extractall(tree)
    directory = Path(release.git("rev-parse", "--absolute-git-dir").decode().strip())
    shutil.copyfile(directory / "index", tmp / "index")
    ignore = tmp / "ignore"
    ignore.write_text("extra-page.lua\n", "utf8")
    # Pass the copy and ignore rules only to Git children. Windows cannot restore
    # inherited empty environment values reliably after clearing os.environ.
    def isolated_git(*args):
        env = dict(os.environ, GIT_DIR=str(directory), GIT_WORK_TREE=str(tree),
                   GIT_INDEX_FILE=str(tmp / "index"))
        return subprocess.check_output(["git", "--no-optional-locks", "-c",
                                        f"core.excludesFile={ignore}", *args], cwd=tree, env=env)

    with patch.object(release, "git", isolated_git), patch.object(release, "ROOT", tree):
        (tree / "build").mkdir()
        (tree / "build/innocent.log").write_bytes(b"not an input")
        assert release.source() == revision
        extra = tree / "src/panel/pages/extra-page.lua"
        extra.write_bytes(b"-- untracked")
        assert not release.git("status", "--porcelain", "--untracked-files=all")
        with rejects("extra-page.lua"):
            release.source()
        extra.unlink()
        modified = tree / "src/mcp/server.py"
        modified.write_bytes(modified.read_bytes() + b"\n")
        with rejects("Dirty checkout"):
            release.source()


def provenance(tmp, revision):
    for name in release.WIN:
        (tmp / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(release.ROOT / name, tmp / name)
    receipt = release.receipt("Win64", revision)
    shutil.copyfile(receipt, tmp / "build" / receipt.name)
    with patch.object(release, "ROOT", tmp), patch.object(release, "BUILD", tmp / "build"):
        release.native("Win64", revision)
        for name in release.WIN:
            item = tmp / name
            before = item.read_bytes()
            item.write_bytes(before + b"x")
            with rejects(name.split("/")[-1]):
                release.keep(item, before)
            assert item.read_bytes() == before + b"x"
            with rejects("native files"):
                release.native("Win64", revision)
            item.write_bytes(before)
        other = dict(revision, commit="0"*40)
        shutil.copyfile(release.receipt("Win64", revision), release.receipt("Win64", other))
        with rejects("native files"):
            release.native("Win64", other)
        with rejects("Missing macOS"):
            release.native("macOS", revision)


def identify(paths, revision):
    # Rebuild the pre-stamp identity and compare it with each copy, including Full.
    manifest = json.loads((paths["Full_Win64"].parent / "BUILD.json").read_bytes())
    assert manifest["source"] == revision
    basis = {k: manifest[k] for k in ("native", "source", "packages")}
    for key, meta in basis["packages"].items():
        assert meta.pop("zip") == paths[key].name
        assert meta.pop("sha256") == digest(paths[key].read_bytes())
        raw = read_package(paths[key])
        assert meta.pop("files_sha256") == digest(checksums(raw))
        for folder, name, present in ((BASE, "Pocket Stage", meta["kind"] != "AddOn"),
                                      (MCP, "MARINE MCP", meta["kind"] != "Theme")):
            path = folder+"MARINE_BUILD.json"
            assert (path in raw) == present
            if present:
                assert json.loads(raw[path]) == dict(component=name, version=meta["versions"][name],
                                                     platform=meta["platform"], source=revision,
                                                     revision=manifest["revision"])
    assert "R" + digest(release.encode(basis))[:16].upper() == manifest["revision"]
    print("PASS installed records, exact package checksums and shared revision")


def mixed(tmp, paths):
    full = paths["Full_Win64"]
    ref = digest(full.read_bytes())
    with ZipFile(full) as z:
        z.extractall(tmp)
    folder = tmp / full.stem
    check_copy(full, ref, folder)
    profile = folder / "Profile"
    check_copy(full, ref, profile, profile=True)
    for key in (MCP+"server.py", MCP+"marine_preview.py", MCP+"Read.lua", MCP+"Render.lua", MCP+"probe.py",
                MCP+"MARINE_BUILD.json", BASE+"MARINE_BUILD.json",
                EXTENSION, BASE+SCRIPT, "Profile/UserPlugins/reaper_marine_deck.dll"):
        path = folder / key
        original = path.read_bytes()
        path.write_bytes(original + b"x")
        with rejects("changed " + key):
            check_copy(full, ref, folder)
        with rejects("changed " + key.removeprefix("Profile/")):
            check_copy(full, ref, profile, profile=True)
        path.write_bytes(original)
    addon = paths["AddOn_Win64"]
    ahash = digest(addon.read_bytes())
    check_copy(addon, ahash, profile, profile=True)
    (profile / "reaper.ini").write_bytes(b"local")
    (profile / "Scripts/__startup.lua").write_bytes(b"-- merged")
    check_copy(full, ref, profile, profile=True)
    with rejects("extra Profile/reaper.ini"):
        check_copy(full, ref, folder)
    (folder / (BASE + SCRIPT)).unlink()
    with rejects("missing Scripts/MarineVSTAGE"):
        check_copy(addon, ahash, profile, profile=True)
    check_copy(addon, ahash, profile, profile=True, mcp_only=True)
    with rejects("trusted SHA-256"):
        check_copy(full, ahash, profile, profile=True)


def replaced(tmp, paths):
    full = paths["Full_Win64"]
    original = full.parent
    scope = None if "Theme_macOS" in paths else "Win64"
    out = tmp / "repacked"
    out.mkdir()
    for name in release.inventory(original):
        shutil.copyfile(original / name, out / name)
    sums = (out / "SHA256SUMS.txt").read_bytes()
    with rejects("fresh output"):
        release.build(out, scope)
    assert (out / "SHA256SUMS.txt").read_bytes() == sums
    files = read_package(full)
    with rejects(".sha256"):
        archive(files, full.stem, out, include_guide=False)
    (out / "extra.zip").touch()
    with rejects("Unexpected release"):
        release.verify(out, scope)
    (out / "extra.zip").unlink()
    # Replace BOTH copies and update every public digest, retaining the old label.
    data = json.loads((out / "BUILD.json").read_bytes())
    for key in ("AddOn_Win64", "Full_Win64"):
        name = paths[key].name
        target = out / name
        files = read_package(target)
        files[EXTENSION] += b"x"
        target.unlink()
        target.with_suffix(".sha256").unlink()
        archive(files, target.stem, out, include_guide=False)
        row = data["packages"][key]
        row.update(sha256=digest(target.read_bytes()), files_sha256=digest(checksums(files)))
    (out / "BUILD.json").write_bytes(release.encode(data))
    (out / "SHA256SUMS.txt").write_bytes(checksums({z.name: z.read_bytes() for z in out.glob("*.zip")}))
    with rejects("changed " + EXTENSION):
        release.verify(out, scope)


if __name__ == "__main__":
    assert __debug__, "Run without -O"
    paths = checked_archives()
    revision = release.source()
    identify(paths, revision)
    with TemporaryDirectory(dir=release.BUILD) as folder:
        tmp = Path(folder)
        inputs(tmp, revision)
        provenance(tmp, revision)
        mixed(tmp, paths)
        replaced(tmp, paths)
    assert release.source() == revision
    print("PASS clean inputs, native records, offline copies and replacement controls")
