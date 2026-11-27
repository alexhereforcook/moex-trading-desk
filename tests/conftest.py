"""Session guard: tests must never write into the real paper-trading folder (strategies/paper/)."""
import os

import pytest

PAPER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "strategies", "paper")


def _snapshot():
    if not os.path.isdir(PAPER):
        return None
    return {f: os.path.getmtime(os.path.join(PAPER, f)) for f in os.listdir(PAPER)}


@pytest.fixture(autouse=True, scope="session")
def real_paper_folder_untouched():
    before = _snapshot()
    yield
    assert _snapshot() == before, "a test wrote into strategies/paper/ (use a tmp paper_dir)"
