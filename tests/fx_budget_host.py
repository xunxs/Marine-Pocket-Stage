"""Windows-only isolated host fixture for check_mcp_fx_budget.py."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from time import perf_counter
from unittest.mock import patch

import win32api
import win32process

import check_mcp as core
from check_mcp_writes import review
from build_lab import rack_output

ROOT = core.ROOT
EXE = Path(os.environ.get("MARINE_TEST_EXE") or Path(os.environ["ProgramFiles"]) / "REAPER (x64)/reaper.exe")
DLL = ROOT / "build/reaper_marine_read.dll"
LOCK = Path(os.environ["MARINE_TEST_LOCK"]).resolve(strict=True)


def owned():
    owner = os.environ["MARINE_TEST_OWNER"]
    assert ROOT == Path(os.environ["MARINE_TEST_ROOT"]).resolve()
    assert LOCK.name == "REAPER.lock" and LOCK == Path(os.environ["MARINE_TEST_LOCK"])
    assert LOCK.is_file() and LOCK.read_text("utf8") == owner
    assert re.fullmatch(r"(A3|G3) pid=\d+ utc=\S+ suite=budget sha=[a-f0-9]{40}", owner)
    assert owner.split()[1][4:] == os.environ["MARINE_TEST_PID"]


def seed(size):
    lines = ['<REAPER_PROJECT 0.1 "7.86/x64" 0', '  MASTERMUTESOLO 0', '  SAMPLERATE 48000 1 0']
    for i in range(1, size+1):
        name = {1: "Bus", 2: "Voice", 3: "Relay", 8: "Remote"}.get(i, f"Track {i}")
        lines += ["  <TRACK", f'    NAME "{name}"', "    NCHAN 4"]
        if i == 2:
            lines += ["    <ITEM", "      POSITION 0", "      LENGTH 4", "      FADEIN 1 0",
                      "      FADEOUT 1 0", '      <SOURCE WAVE', '        FILE "kick.wav"', "      >", "    >"]
        lines.append("  >")
    return "\n".join(lines + [">", ""])


class Host(core.Bridge):
    host = True

    def __init__(self, profile, qa, proc, action, probe, emit):
        super().__init__(profile)
        self.profile, self.qa, self.proc, self.log = profile, qa, proc, emit
        self.rpp = profile.parent / "lab.rpp"
        self.action = self.file.parent / "Read.lua"
        self.original = self.action.read_bytes()
        self.counted = probe.encode()
        self.metrics = profile / "a3.metrics"
        self.instrumented = False
        self.previous = self.identity = None
        self.plans = 0
        assert proc.args == [EXE, "-newinst", "-nosplash", "-cfgfile", profile/"reaper.ini", self.rpp]
        assert self.action.read_text("utf8") == action
        self.files = [(p, sha256(p.read_bytes()).digest()) for p in (self.rpp, profile.parent/"kick.wav")]
        self.bind()

    def paths(self):
        owned()
        folder, ini, file, hwnd, version = self.qa("a3 paths").split("|")
        assert self.proc.poll() is None
        assert Path(folder).samefile(self.profile) and Path(ini).samefile(self.profile/"reaper.ini")
        assert Path(file).samefile(self.rpp) and version == "7.86/x64"
        assert win32process.GetWindowThreadProcessId(int(re.search(r"[\da-fA-F]+$", hwnd)[0], 16))[1] == self.proc.pid

    def bind(self):
        self.instrument(False)
        self.paths()
        if self.binding:
            self.qa("review")
            self.binding = None
        for ro in (True, False):
            self.paths()
            self.qa("bind" if ro else "review")
            assert int(self.file.read_text("ascii").split()[0]) == self.proc.pid
            d = super().query("project")
            assert d["saved"] and d["name"] == "lab.rpp" and d["read_only"] == ro and not d.get("auto_approve")
            self.project = d["project_ref"]
            self.paths()
            self.log(event="bound", pid=self.proc.pid, read_only=ro, version=d["reaper_version"],
                     ini=str(self.profile/"reaper.ini"), rpp=str(self.rpp), tracks=d["track_count"])
            if ro:
                self.qa("bind")
                self.binding = None
        self.plans = 0

    def _exchange(self, pid, addr, message):
        assert pid == self.proc.pid and self.proc.poll() is None
        assert message.split()[1] in {b"project", b"tracks", b"fx", b"routes", b"batch"}
        self.request = len(message)
        raw = super()._exchange(pid, addr, message)
        self.response = len(raw)
        self.plans += int(b'"plan_id":' in raw)
        return raw

    def instrument(self, active):
        owned()
        self.instrumented = active
        self.action.write_bytes(self.counted if active else self.original)
        if self.metrics.exists():
            self.metrics.unlink()

    def query(self, command, project):
        assert project == self.project
        result = super().query(command, project)
        if self.instrumented:
            self.probe = json.loads(self.metrics.read_text("ascii"))
        return result

    def peak(self):
        mem = win32process.GetProcessMemoryInfo(self.proc._handle)
        assert mem["PagefileUsage"] < 2*1024**3 and win32api.GlobalMemoryStatusEx()["AvailPhys"] > 2*1024**3
        return mem["PeakWorkingSetSize"]

    def unchanged(self):
        owned()
        assert self.qa("a3 same") == "same"
        assert not review(self.proc.pid)
        assert not list(self.file.parent.glob("Render-*")) and not (self.rpp.parent/"Media").exists()
        assert all(sha256(p.read_bytes()).digest() == digest for p, digest in self.files)
        assert self.file.read_text("ascii") == self.binding

    def stage(self, s):
        self.instrument(False)
        if self.plans >= 44:
            self.bind()
        self.paths()
        assert self.file.read_text("ascii") == self.binding
        start = perf_counter()
        costs = []

        def run(cmd):
            self.peak()
            elapsed = float(self.qa("a3 "+cmd))
            costs.append(elapsed)
            if elapsed > 400:
                raise RuntimeError("fixture segment exceeded 400 ms", cmd, elapsed)
            self.peak()

        old = self.previous
        if not old:
            run("start")
        if old and old.fault == "offline" and not s.fault:
            run("online")
        if old and s.alias != old.alias:
            for i in range(0, old.n, 24):
                run(f"alias {s.alias or 'clear'} {i} {min(old.n, i+24)-1}")
        if old and old.route != s.route:
            run("route "+s.route)
        if s.layout == "routes":
            before = old.sends if old else 0
            if s.sends < before:
                run("route none")
                before = 0
            for i in range(before, s.sends, 24):
                run(f"send {min(s.sends-i, 24)}")
        if old and s.reverse != old.reverse:
            assert old.layout == s.layout == "remote"
            run("reverse" if s.reverse else "restore")
        if s.fault == "offline":
            run("offline")
        if old and s.n > old.n:
            previous = old.per
            if old.reverse and not s.reverse:
                previous.insert(8, previous.pop(1))
            if s.nested and not old.nested:
                run("rack")
                previous[2] += 3
            extra = [str(i) for i, count in enumerate(s.per) for _ in range(count-previous[i])]
            for i in range(0, len(extra), 10):
                run("grow "+",".join(extra[i:i+10]))
        self.previous = s
        setup_ms = round((perf_counter()-start)*1000, 3)
        rows = super().query("tracks 0 256 - - identity", self.project)["tracks"]
        self.ids = {int(r["number"]): r["track_ref"] for r in rows}
        assert len(self.ids) == len(s.per)-1 and rows[s.roles[1]-1]["name"] == "Voice"
        fact = self.qa("a3 snapshot").split("|")
        total, containers, trims, parameters, offline, chunks, edges, parent, revision, dirty, play, self.params = map(int, fact[:12])
        self.value, self.search = float(fact[12]), "Threshold"
        identity = (fact[13], fact[15], fact[16], self.value)
        if self.identity:
            assert self.identity == identity
        self.identity = identity
        self.fx = self.ids[s.roles[1]] + "_fx_" + fact[13].strip("{}").replace("-", "")
        per = list(map(int, fact[14].split(",")))
        self.log(event="fixture", platform="reaper", pid=self.proc.pid, **s.describe(), per=per,
                 setup_ms=setup_ms, segments=len(costs), host_setup_ms=round(sum(costs), 3),
                 host_max_segment_ms=max(costs, default=0), peak_working_set=self.peak(),
                 total=total, container_count=containers, trim_count=trims, all_params=parameters,
                 target_params=self.params, target_value=self.value, target_fader=float(fact[17]),
                 neighbor_fader=float(fact[18]), parent=parent, edges=edges, bus_receives=int(fact[19]),
                 offline=offline, state_bytes=chunks, revision=revision, dirty=dirty, undo=fact[20], redo=fact[21])
        assert per == s.per and total == s.n and play == 0 and edges == s.sends
        assert containers == 2*int(s.nested) and trims == int(s.nested)
        assert parent == int(s.route == "parent") and offline == int(s.fault == "offline")
        assert self.value == .5
        self.unchanged()


@contextmanager
def isolated(layout, action, probe, emit):
    owned()
    size = 200 if layout == "wide" else 8
    copy = shutil.copyfile

    def startup(src, dest, *a, **kw):
        if src != ROOT/"tests/mcp_fixture.lua":
            return copy(src, dest, *a, **kw)
        profile = dest.parents[1]
        assert dest.name == "__startup.lua" and not dest.exists()
        assert profile.resolve().parents[1] == ROOT/"build" and profile.parent.name.startswith("MCP-qa-")
        assert (profile/"UserPlugins/reaper_marine_read.dll").read_bytes() == DLL.read_bytes()
        assert "\nmode=4\n" in (profile/"reaper.ini").read_text("utf8")
        (profile/"no-fixture").touch(exist_ok=False)
        (profile.parent/"lab.rpp").write_text(seed(size), "utf8")
        path, text = rack_output()
        asset = profile/"Effects"/path
        asset.parent.mkdir(parents=True, exist_ok=True)
        assert not asset.exists()
        asset.write_bytes(text.encode())
        anchor = "local function run(cmd)\n"
        body = src.read_text("utf8")
        assert body.count(anchor) == 1
        fixture = (ROOT/"tests/fx_budget_host.lua").read_text("utf8")
        hook = "local a3=(function()\n" + fixture + "\nend)()\n" + anchor
        hook += '  if cmd:sub(1,3)=="a3 " then return a3(cmd:sub(4)) end\n'
        dest.write_text(body.replace(anchor, hook), "utf8")
        return dest

    proc = None
    try:
        with patch.object(shutil, "copyfile", startup), core.host(EXE, DLL, None, size=size, audio=True) as env:
            profile, qa, proc = env
            api = Host(profile, qa, proc, action, probe, emit)
            try:
                yield api
                api.paths()
                assert api.file.read_text("ascii") == api.binding
                qa("review")
                assert not api.file.exists()
            finally:
                api.instrument(False)
                assert api.action.read_bytes() == api.original
    finally:
        if proc:
            assert proc.poll() is not None
            emit(event="exit", pid=proc.pid, returncode=proc.returncode)
        owned()
