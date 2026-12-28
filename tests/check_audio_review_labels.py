"""Observe both reviews at an actual HTTP receiver and a custom callback."""
from __future__ import annotations

import asyncio
import copy
import json

from check_audio_evidence import BOUNDS, LEVEL, TASK, Feedback, Host, receiver, run_listen_adjust


MARK = "SyntheticReview494"
PATHS = (
    f"参照 /Volumes/合成/{MARK}.RPP的轮次",
    f"备份见《/mnt/项目/{MARK}/》",
    f"听感参考 /studio/{MARK}/take",
    f"目录：/Users/有人/测试空间/{MARK}/",
    f"比较 /{MARK} 的动静",
    f"对照/Volumes/Foley/{MARK}/stems",
    f"参照/Volumes/New Project/{MARK}/",
    f"素材位于/Volumes/My Drive/Live Session/{MARK}/，听听尾音。",
    f"参考/New Drive/Local Shows/{MARK}",
    f"试听{MARK}.rpp的前段",
    f"Note (file:///Media/My%20Shows/{MARK})",
    f"参考「//example.invalid/合成/{MARK}」",
    rf"参考 \\example.invalid\音色\{MARK}.RPP的原声",
    rf"Project = D:\Session\{MARK}\test",
    f"提示\n~/Music/{MARK}/\n继续",
)
LABELS = ("Wet/Dry", "Cut / Boost", "A/B/C", "低/中/高", "截止频率 / 反馈 (%)",
          "音量/声像/宽度", "L / R / Mid / Side", "调高 1/4 和 1/8 拍重复之间的对比",
          "对照 1/4 和 1/8 与 1/16 的节拍",
          "Mix A/B", "Shelf (dB/oct)", "Input 1/2 → 3/4", "Peak.rppMode")


async def main():
    failures = []
    with receiver() as (server, http):
        for transport in ("callback", "http"):
            counts = {"trials": 0, "leaked": 0, "lost_labels": 0, "missing_evidence": 0}
            cases = [(location, name) for location in ("name", "key", "value", "reason") for name in PATHS]
            for number, (location, text) in enumerate(cases + [("label", x) for x in LABELS]):
                counts["trials"] += 1
                host = Host()
                name = text if location in ("name", "label") else "Wet/Dry"
                host.receipt["changes"][0]["name"] = host.candidate["changes"][0]["name"] = name
                key = text if location in ("key", "label") else "label"
                value = text if location in ("value", "label") else "M/S"
                reason = text if location in ("reason", "label") else "L/R"
                cue = {"detail": [{"section": "verse", key: value}], "goal": "比较高低频"}
                original = copy.deepcopy((cue, host.receipt, host.candidate))
                server.received.clear()
                server.answer = lambda ctx, clips: (
                    dict(decision="select", select_round=1) if ctx["round"] else
                    dict(decision="continue", values=[0, .25], reason=reason))

                class Callback:
                    def analyze(self, wav, ctx):
                        assert wav == host.wav
                        server.received.append((copy.deepcopy(ctx), [None], 0))
                        return Feedback(**server.answer(ctx, []))

                result = await run_listen_adjust(host, TASK, http if transport == "http" else Callback(),
                                                 context=cue, ranges=BOUNDS, max_rounds=1)
                assert (cue, host.receipt, host.candidate) == original
                assert host.listens == [0, 1] and len(server.received) == 2
                assert host.actions == [{"proposal": {"round": 1, "values": [0., .25]}}, {"select_round": 1}]
                assert result["state"] == "compared" and result["selected_round"] == 1
                assert result["rounds"][0]["feedback"]["reason"] == reason
                issues = set()
                for n, (ctx, clips, _) in enumerate(server.received):
                    assert ctx["round"] == n and len(clips) == 1
                    assert ctx["goal"] == cue["goal"] and ctx["detail"][0]["section"] == "verse"
                    if MARK in json.dumps(ctx, ensure_ascii=False):
                        issues.add("leaked")
                    slots = ctx.get("slots")
                    if not slots:
                        issues.add("missing_evidence")
                        continue
                    wet = slots[1]
                    assert (wet["param_ref"], wet["unit"], wet["before"], wet["slot"]) == ("p", "normalized", 1., 2)
                    assert ctx["history"][-1]["float"] == LEVEL
                    if n:
                        assert ctx["history"][-1]["values"] == [0., .25]
                        assert ctx["history"][-1]["planned"][1] == {"after": .25}
                    if location != "name" and wet["name"] != name:
                        issues.add("lost_labels")
                    if location == "label" and (ctx["detail"] != cue["detail"] or
                                                n and ctx["history"][0]["feedback"]["reason"] != reason):
                        issues.add("lost_labels")
                if issues:
                    failures.append((transport, number, location, sorted(issues)))
                    for issue in issues:
                        counts[issue] += 1
            print(transport, counts, "two reviews and first candidate selected in every trial")
    assert not failures, failures


if __name__ == "__main__":
    asyncio.run(main())
