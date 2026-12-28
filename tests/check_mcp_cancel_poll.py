"""状态重查不依赖 sleep。用确定性的虚拟时钟检查每轮发出前的取消。"""
import argparse
import asyncio
from pathlib import Path
import sys
from unittest.mock import patch

from check_mcp_cancel import PLAN, PROJECT, STATUS


class Clock:
    """某轮回执返回后，下一次检查剩余间隔时已经过了 251 毫秒。"""
    def __init__(self, target):
        self.target = target
        self.now = 0
        self.reads = []
        self.after = None

    def perf_counter(self):
        if self.after is not None:
            self.after += 1
            if self.after == 3:  # 回执限时检查、计算 due、检查剩余间隔
                self.now += .251
                self.after = None
        return self.now

    def query(self, cmd, *, deadline):
        assert cmd == STATUS and self.now < deadline <= self.now + .25
        self.reads.append(self.now)
        self.after = 0
        state = "authorized" if len(self.reads) > self.target else "awaiting_confirmation"
        return dict(state=state, idempotency_key="K", plan_id=PLAN, project_ref=PROJECT)


async def test(target, cancel, before):
    clock = Clock(target)

    async def check():
        if cancel and len(clock.reads) >= target:
            raise asyncio.CancelledError

    async def unexpected(delay):
        raise AssertionError(("不应进入休眠", delay))

    with patch.object(server, "time", clock), patch.object(server.asyncio, "sleep", unexpected):
        try:
            result = await server._wait_status(
                clock, dict(idempotency_key="K", wait_ms=3500, full=True), check_cancelled=check)
        except asyncio.CancelledError:
            assert cancel and not before and len(clock.reads) == target
        else:
            assert (not cancel or before) and result["state"] == "authorized"
            assert len(clock.reads) == target + 1
    print("跳过休眠", target, "取消" if cancel else "正常", "查询", len(clock.reads))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--before", action="store_true", help="要求复现 WT03 的额外重查")
    opts = parser.parse_args()
    sys.path.insert(0, str(opts.root.resolve(strict=True) / "src/mcp"))
    import server
    for n in (1, 2, 3):
        for cancel in (False, True):
            asyncio.run(test(n, cancel, opts.before))
