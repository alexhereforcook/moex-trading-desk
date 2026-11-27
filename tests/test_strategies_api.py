"""Strategies tab API: status table parsing, report/holdout lookup, no invented numbers."""
import json

import pytest

from app import strategies_api as A


def test_parse_status_and_detail(tmp_path, monkeypatch):
    status = tmp_path / "STATUS.md"
    status.write_text("# x\n\n| Key | Status | Since | Note |\n|---|---|---|---|\n"
                      "| donchian Si H | provisional | 2026-11-14 | note |\n| foo Si D | weird | - | - |\n| broken row | x | y | z |\n")
    rows = A.parse_status(str(status))
    assert [(r["slug"], r["status"]) for r in rows] == [("donchian_Si_H", "provisional"), ("foo_Si_D", "unknown")]
    rep = tmp_path / "reports"
    rep.mkdir()
    (rep / "donchian_Si_H.json").write_text(json.dumps({
        "passed": False, "regime_red_flag": False, "generated": "t", "metrics": {"sharpe": 1.2, "max_dd": -0.1},
        "checks": {"1_holdout": {"pass": True, "detail": ""}, "3_walk_forward": {"pass": True, "detail": "OOS Sharpe 0.83, WFE"}}}))
    monkeypatch.setattr(A, "STATUS", str(status))
    monkeypatch.setattr(A, "REPORTS", str(rep))
    monkeypatch.setattr(A, "PREREG", str(tmp_path / "none"))
    items = {i["slug"]: i for i in A.summary_list()}
    assert items["donchian_Si_H"]["checks_passed"] == 2 and items["donchian_Si_H"]["oos_sharpe"] == 0.83
    assert items["foo_Si_D"]["has_report"] is False and "sharpe" not in items["foo_Si_D"]   # nothing invented
    assert A.detail("foo_Si_D")["report"] is None
    with pytest.raises(KeyError):
        A.detail("nope_X_D")


def test_pooled_preregistration_does_not_break_the_list(tmp_path, monkeypatch):
    pre = tmp_path / "prereg"
    pre.mkdir()
    (pre / "single.md").write_text('```json\n{"strategy": "donchian", "ticker": "Si", "tf": "H", "version": "v", '
                                   '"holdout_start": "2025-11-13"}\n```\n')
    (pre / "paper.md").write_text('```json\n{"strategy": "donchian", "ticker": "Si", "tf": "H", "version": "v"}\n```\n')
    (pre / "pooled.md").write_text('```json\n{"strategy": "futoi_extreme", "tickers": ["Si", "RTS"], "tf": "D"}\n```\n')
    monkeypatch.setattr(A, "PREREG", str(pre))
    assert list(A._holdouts()) == ["donchian_Si_H"]


def test_real_repo_list_loads():
    items = A.summary_list()                     # the committed STATUS.md and preregistrations parse
    assert any(i["status"] == "wip" for i in items)


def test_latest_preregistration_version_is_shown_previous_kept():
    h = A._holdouts()
    d = h["donchian_Si_H"]
    assert d["prereg_file"].endswith("donchian_Si_H_v1.1.md") and d["frozen"]["version"] == "47a5ef7d25"
    assert d["previous"][0]["prereg_file"].endswith("donchian_si_h.md") and d["previous"][0]["result"]["verdict"] == "PASS"
