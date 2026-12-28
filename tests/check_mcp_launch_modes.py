"""Check generated MCP entries and probe selection without starting a child process."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch

MCP = Path(__file__).resolve().parents[1] / "src/mcp"
sys.path.insert(0, str(MCP))
import probe
from setup_client import launch, write_configs


class LaunchModes(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.profile = Path(root).resolve() / "临时 profile"
        self.folder = self.profile / "Scripts/MarineMCP"
        self.python = self.folder / ".venv/Scripts/python.exe"
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        self.server = self.folder / "server.py"
        self.config = self.folder / "client.json"
        prefix = ["-E", "-s", "-X", "utf8", str(self.server)]
        suffix = ["--profile", str(self.profile)]
        self.old = dict(command=str(self.python), args=prefix + suffix)
        self.new = dict(command=str(self.python), args=prefix + ["--on-demand"] + suffix)
        self.enterContext(patch.multiple(probe, HERE=self.folder, PROFILE=self.profile, PYTHON=self.python))
        self.start = self.enterContext(patch.object(probe, "stdio_client"))
        self.start.return_value.__aenter__.return_value = (None, None)

    def test_launch(self):
        self.assertEqual(launch(self.profile, self.python, self.server), self.new)
        self.assertEqual(launch(self.profile, self.python, self.server, on_demand=False), self.old)

    def check_configs(self, folder, name, entry):
        write_configs(folder, name, entry)
        data = json.loads((folder / "client.json").read_text("utf8"))
        toml = tomllib.loads((folder / "client.toml").read_text("utf8"))
        self.assertEqual(data, {"mcpServers": {name: entry}})
        self.assertEqual(toml, {"mcp_servers": {name: entry}})

    async def check_connect(self, entry, *args):
        with patch.object(probe, "ClientSession"):
            async with probe.connect(*args) as client:
                client.initialize.assert_awaited_once_with()
        self.start.assert_called_once_with(probe.StdioServerParameters(**entry))
        self.start.reset_mock()

    async def test_installed(self):
        for entry in (self.old, self.new):
            with self.subTest(args=entry["args"]):
                self.check_configs(self.folder, "marine", entry)
                await self.check_connect(entry)
                await self.check_connect(entry, self.profile)

    async def test_lab(self):
        with patch.object(probe, "HERE", MCP):
            entry = launch(self.profile, sys.executable, MCP / "server.py")
            self.assertEqual(entry["args"][-3:], ["--on-demand", "--profile", str(self.profile)])
            self.check_configs(self.profile.parent, "marine_lab", entry)
            await self.check_connect(entry, self.profile)

    async def test_report_launch_mode(self):
        for entry, mode in ((self.old, "full"), (self.new, "on_demand")):
            self.check_configs(self.folder, "marine", entry)
            saved = self.config.read_bytes()
            with patch.object(probe, "ClientSession"), patch("builtins.print") as display:
                async with probe.connect(show_version=True):
                    pass
            self.assertTrue(display.call_args.args[1].endswith("/ " + mode))
            self.assertEqual(self.config.read_bytes(), saved)

    async def test_stale(self):
        args = self.new["args"]
        for case in (
            self.new | dict(command=sys.executable),
            self.new | dict(args=args[:4] + ["other.py"] + args[5:]),
            self.new | dict(args=args[:-1] + [str(self.folder)]),
            self.new | dict(args=args[:5] + ["--on-demand"] + args[5:]),
            self.old | dict(args=self.old["args"] + ["--on-demand"]),
            self.old | dict(env={}),
            None,
        ):
            with self.subTest(entry=case):
                self.config.write_text(json.dumps({"mcpServers": {"marine": case}}), "utf8")
                with self.assertRaisesRegex(RuntimeError, "stale client.json"):
                    async with probe.connect():
                        self.fail("Unexpected connection")
                self.start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
