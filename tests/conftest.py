from __future__ import annotations

import pytest

from clusterproof.backends.fake import FakeBackend
from clusterproof.models import ClusterReport
from clusterproof.profiles import Profile, load_profile
from clusterproof.runner import check_cluster


@pytest.fixture
def profile() -> Profile:
    return load_profile("h100-sxm-8")


def run_scenario(scenario: str) -> ClusterReport:
    """A single-node run of one fake scenario, as `clusterproof check --scenario` does it."""
    return check_cluster([("localhost", FakeBackend(scenario))], load_profile("h100-sxm-8"))
