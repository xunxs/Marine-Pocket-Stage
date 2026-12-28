"""Verify current labels, a simulated version bump, fixed history and isolated failures."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_mcp
import build_panel
import build_release
import release_versions as version
import release_zip


@contextmanager
def rejects(fragment):
    try:
        yield
    except ValueError as e:
        assert fragment in str(e), e
    else:
        raise AssertionError(f"Accepted drift: {fragment}")


def check(root):
    version.check(root)
    assert build_mcp.PREFIX == f"MARINE_MCP_{version.MCP_VERSION}_"
    assert release_zip.VERSION == f"MARINE_{version.STAGE_VERSION}_"
    assert build_release.STAGE_VERSION == version.STAGE_VERSION
    label = version.badge(version.STAGE_VERSION)
    panel = build_panel.assemble()
    assert panel.count(f'px("{label}", ') == 2 and panel.count(f'px_w("{label}",1)') == 1
    assert version.badge("5.1.0-preview.1") == "V5.1P1"
    assert version.badge("5.1.1") == "V5.1.1"
    with TemporaryDirectory() as folder:
        copy = Path(folder).resolve(strict=True)
        names = {name for table in (version.STAGE, version.SERVICE, version.BADGE)
                 for name, *_ in table} | {"docs/upgrade.md"}
        for name in names:
            item = copy / name
            item.parent.mkdir(exist_ok=True, parents=True)
            item.write_bytes((root / name).read_bytes())
        version.check(copy)
        intro = copy / "README.md"
        history = b"\nArchived test identifier 0.8.1\n"
        intro.write_bytes(intro.read_bytes() + history)
        old = {p: p.read_bytes() for p in (copy / f for f in names)}
        # Neither the check nor the dry diff modifies history or any real file.
        with patch.object(version, "STAGE_VERSION", "91.2.0-preview.2"), \
                patch.object(version, "MCP_VERSION", "17.8.5"):
            changed = version.changes(copy)
            assert set(changed) == {p for p in old if p != copy / "docs/upgrade.md"}
            assert all(p.read_bytes() == old[p] for p in old)
            with rejects("release_versions.py --sync"):
                version.check(copy)
            for p, text in changed.items():
                p.write_bytes(text.encode("utf8"))
            version.check(copy)
            assert intro.read_bytes().endswith(history)
            assert not version.changes(copy)
            # One wrong location at a time, including the measurement of the short header.
            for p, correct in changed.items():
                p.write_bytes(old[p])
                with rejects(p.relative_to(copy).as_posix()):
                    version.check(copy)
                p.write_bytes(correct.encode("utf8"))
            print("PASS synchronized labels and independent drift detection", len(changed))
        for p, data in old.items():
            p.write_bytes(data)
        server = copy / "src/mcp/server.py"
        server.write_bytes(old[server].replace(b'Server("marine", version=', b'Server("other", version='))
        with rejects("src/mcp/server.py"):
            version.check(copy)
        server.write_bytes(old[server] * 2)
        with rejects("src/mcp/server.py"):
            version.check(copy)
        entry = f'Server("marine", version="{version.MCP_VERSION}"'.encode()
        wrong = old[server].replace(entry, b'Server("marine",version="0.0.1"')
        server.write_bytes(wrong + b"\n# " + entry + b")\n")
        with rejects("actual Server"):
            version.check(copy)
        server.write_bytes(old[server])
        intro.write_bytes(old[intro] + b"https://example.invalid/releases/download/v0.1.0/old.zip")
        with rejects("Download points to a different release"):
            version.check(copy)
        if "-preview." in version.STAGE_VERSION:
            intro.write_bytes(old[intro] + f"/releases/download/v{version.STAGE_VERSION}/old.zip".encode())
            with rejects("Download points to a different release"):
                version.check(copy)
        intro.write_bytes(old[intro])
        for bad in ("5.01.0", "5.1", "5.1.0-preview.0", "5.1.0-preview.1/", "5.1.0\n"):
            with patch.object(version, "STAGE_VERSION", bad), rejects("Invalid product version"):
                version.check(copy)
        version.check(copy)
    version.check(root)
    print("PASS server, badges, zip names, historical note, missing/duplicate fields, stale link, invalid versions")


if __name__ == "__main__":
    assert __debug__
    check(ROOT)
