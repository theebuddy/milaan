import json
import os
from pathlib import Path

os.environ["MILAAN_DB"] = ":memory:"  # tests must never touch your own decisions

import pytest

from milaan.desk import Desk

ROOT = Path(__file__).parent.parent
PRACTICE = ROOT / "data/practice"


@pytest.fixture(scope="session")
def filled():
    """The practice inbox, read once. Tests get copies, so no test can disturb another."""
    desk = Desk(PRACTICE, ":memory:")
    desk.fill()
    return desk


@pytest.fixture
def desk(filled):
    copy = Desk(PRACTICE, ":memory:")
    filled.db.backup(copy.db)
    copy.documents = filled.documents
    return copy


@pytest.fixture(scope="session")
def answers():
    return json.loads((PRACTICE / "answers.json").read_text("utf-8"))


@pytest.fixture
def of_kind(answers):
    return lambda kind: next(i for i, a in answers.items() if a["kind"] == kind)
