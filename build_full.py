"""Build the blank-workspace edition from the published MCP 1.0.0 standalone ZIP."""
import argparse
from pathlib import Path
import re
import zipfile

from release_zip import ROOT, archive, digest

SOURCE_SHA = "d0a93f9de291d9042e56fcdf7631ac8e434dbfc05d60dc19abc0f7628dc9eb0d"
FULL = ROOT / "src/mcp/full"


def windows_text(text, encoding="utf-8-sig"):
    return text.replace("\r", "").replace("\n", "\r\n").encode(encoding)


def package(source, out):
    if digest(source.read_bytes()) != SOURCE_SHA:
        raise ValueError("Use MARINE_MCP_1.0.0_Standalone_Win64.zip from release mcp-v1.0.0")
    with zipfile.ZipFile(source) as z:
        files = {key.split("/", 1)[1]: z.read(key) for key in z.namelist()
                 if "/Demo/" not in key and not key.endswith("/SHA256SUMS.txt")}

    # Studio normally checks for a bundled template even if it never opens it.
    launcher = files.pop("Studio.cmd").decode("ascii").replace("\r", "")
    for part in (
        'set "MARINE_DEMO=0"\n',
        r"$demo=Join-Path $root 'Demo\MARINE_PocketStage_10Track_Template.rpp'; ",
        " -or !(Test-Path -LiteralPath $demo)",
        "if($env:MARINE_DEMO -eq '1'){$arg+=' '+$q+$demo+$q}; ",
    ):
        launcher = launcher.replace(part, "")
    if "demo" in launcher.lower():
        raise ValueError("Unexpected demo dependency")
    files["Start.cmd"] = windows_text(launcher, "ascii")
    files["Setup_MCP.cmd"] = windows_text((FULL / "Setup_MCP.cmd").read_text("ascii"), "ascii")
    files["AGENTS.md"] = (FULL / "connect.md").read_text("utf8").encode("utf8")
    intro = (FULL / "start.txt").read_text("utf8")
    files["从这里开始.txt"] = windows_text(intro)
    readme = files["README.txt"].decode("utf-8-sig")
    files["README.txt"] = windows_text(intro + "\n" + readme[readme.index("## 收起掌机"):])
    mcp = files["MCP.txt"].decode("utf-8-sig")
    files["MCP.txt"] = windows_text(intro + "\n" + mcp[mcp.index("## 第一次连接"):])
    for key in ("使用说明.txt", "Guide.html"):
        text = re.sub("独立版请先完整解压。Windows 用 .*?示例要保留修改请另存工程。",
                      "完整解压后用 Start.cmd 打开工作区。连接 AI 请见同目录的「从这里开始.txt」。",
                      files[key].decode("utf-8-sig"))
        files[key] = text.encode("utf8") if key == "Guide.html" else windows_text(text)
    for key in files:
        if (Path(key).suffix.lower() in (".rpp", ".mid", ".wav", ".mp3", ".reapeaks")
                or Path(key).name.lower() in ("session.txt", "client.json", "reaper.ini")):
            raise ValueError(key)
    archive(files, "MARINE_MCP_1.0.0_Full_Win64", out, include_guide=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "build/mcp-release")
    args = parser.parse_args()
    package(args.source, args.out)
