"""Which land `variants --lands` cuts or copies. The config is captured, not
simulated, so each case is about the choice and not about noise."""
import json
import os

import pytest

from conftest import FIXTURES, patch_everywhere


@pytest.fixture
def swept(mm, monkeypatch):
    """Land names in each swept config, for a list with utility lands first."""
    with open(os.path.join(FIXTURES, "landcosts.scry.json"),
              encoding="utf-8") as f:
        scry = json.load(f)
    # A commander the sweep can read a curve from; only cost and type matter.
    cmdr = "Realmwright"
    seen = []

    def capture(configs, *a, **kw):
        seen.extend([p["name"] for p in lands] for lands, _accels in configs)
        return [None] * len(configs)

    patch_everywhere(monkeypatch, "replicate_playsim_many", capture)

    def run(entries, deltas):
        seen.clear()
        mm.sweep_variants(cmdr, entries, scry, deltas, [0], 100)
        return list(seen)
    return run


UTILITY_FIRST = {"Crystal Vein": 1, "Phyrexian Tower": 1, "Island": 3}


def test_a_cut_takes_a_basic_before_a_utility_land(swept):
    one, two = swept(UTILITY_FIRST, [-1, -2])
    assert one == ["crystal vein", "phyrexian tower", "island", "island"]
    assert two == ["crystal vein", "phyrexian tower", "island"]


def test_a_cut_falls_back_when_the_basics_run_out(swept):
    (got,) = swept({"Crystal Vein": 1, "Island": 1}, [-2])
    assert got == []


def test_an_added_land_is_a_copy_of_a_basic(swept):
    (got,) = swept(UTILITY_FIRST, [2])
    assert got.count("island") == 5


def test_a_deck_with_no_basic_still_copies_an_untapped_land(swept):
    (got,) = swept({"Steam Vents": 1}, [1])
    assert got == ["steam vents", "steam vents"]
