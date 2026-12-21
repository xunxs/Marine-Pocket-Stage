"""Check the release archives without starting REAPER or reading user preferences."""
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from release_zip import VERSION, archive


def check_guards():
    with TemporaryDirectory() as folder:
        out = Path(folder)
        for key, data in (
            ("Profile/LangPack/custom.txt", b"sample"),
            ("Demo/Test.ReaperLangPack", b"sample"),
            ("Profile.ini", b"[reaper]\r\n LangPack =test\r\n"),
            ("REAPER/reaper-kb.ini", b"KEY"),
            ("Profile/user.ReaperKeyMap", b"KEY"),
        ):
            try:
                archive({key: data}, "blocked", out)
            except ValueError as error:
                assert key in str(error)
            else:
                raise AssertionError(key)
        assert not list(out.iterdir())


def check_files(out):
    for platform in ("Win64", "macOS"):
        for kind in ("Standalone", "Native", "Update"):
            path = out / f"{VERSION}{kind}_{platform}.zip"
            with ZipFile(path) as z:
                for name in z.namelist():
                    p = PurePosixPath(name.lower())
                    assert "langpack" not in p.parts and p.name != "reaper-kb.ini", name
                    assert p.suffix not in (".reaperlangpack", ".reaperkeymap"), name
                    if p.suffix == ".ini":
                        assert b"langpack" not in z.read(name).lower(), name
                if kind == "Standalone":
                    assert b"MarinePocketStage_Night" in z.read(path.stem + "/Profile.ini")
            print("PASS", path.name)


if __name__ == "__main__":
    check_guards()
    check_files(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build")
