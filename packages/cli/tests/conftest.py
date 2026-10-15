from __future__ import annotations

from pathlib import Path

import pytest

from fencepost_cli.classify import Classifier

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def classifier() -> Classifier:
    return Classifier()


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES
