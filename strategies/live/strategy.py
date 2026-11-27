"""The frozen strategy of the paper test: Donchian 40/20 on the live candle set (v1.1), checked against the
preregistration (version, params). Any mismatch refuses to trade."""
import json
import os
import re

from ..backtest import journal
from ..data.sessions import candle_rule_tag
from ..examples.donchian import Donchian

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAPER_PREREG = os.path.join(ROOT, "strategies", "preregistration", "donchian_Si_H_paper.md")


class VersionMismatch(RuntimeError):
    pass


def read_prereg(path=PAPER_PREREG):
    return json.loads(re.search(r"```json\n(.*?)\n```", open(path, encoding="utf-8").read(), re.S).group(1))


def frozen(path=PAPER_PREREG):
    pre = read_prereg(path)
    p = {k: v for k, v in pre["params"].items() if k != "sizing"}
    s = Donchian(**p)
    if pre.get("candles") == "keep_mask":
        s.version_extra = candle_rule_tag()
    v = journal.version(s)
    if v != pre["version"]:
        raise VersionMismatch(f"strategy version {v} != preregistered {pre['version']}: refusing to trade")
    return s, pre
