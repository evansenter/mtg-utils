"""Lands whose better half costs a permanent, or needs a land the deck lacks."""
import json
import os

import pytest

from conftest import FIXTURES
from mtg_utils.analysis import verify
from mtg_utils.profiles import build_land_profiles, drop_spent


@pytest.fixture(scope="module")
def scry():
    with open(os.path.join(FIXTURES, "landcosts.scry.json"), encoding="utf-8") as f:
        return json.load(f)


def profile(name, scry, *others):
    return next(p for p in build_land_profiles([name, *others], scry)
                if p["name"] == name.lower())


@pytest.mark.parametrize("name,colours", [
    ("Phyrexian Tower", "C"),           # {T}, Sacrifice a creature: Add {B}{B}
    ("Holdout Settlement", "C"),        # {T}, Tap an untapped creature ...
    ("Survivors' Encampment", "C"),
    ("Crystal Vein", "C"),              # {T}, Sacrifice this land: Add {C}{C}
    ("Lake of the Dead", "B"),          # {T}, Sacrifice a Swamp: Add {B}{B}{B}{B}
    ("Ancient Spring", "U"),            # {T}, Sacrifice this land: Add {W}{B}
])
def test_mana_that_spends_a_permanent_is_not_free(name, colours, scry):
    p = profile(name, scry)
    assert (p["colours"], p["amount"]) == (frozenset(colours), 1)
    assert not p["restricted"]


def test_a_land_that_spends_counters_is_unchanged(scry):
    # Its cost removes a counter; the sacrifice is in the effect, not the cost.
    p = profile("Gemstone Mine", scry)
    assert p["colours"] == frozenset("WUBRG") and p["amount"] == 1


def test_a_sacrifice_that_is_the_only_mana_is_kept():
    # Lotus Petal's text: no land is worded this way yet, and one that was
    # would otherwise be profiled as making nothing.
    txt = "{t}, sacrifice this artifact: add one mana of any color."
    assert drop_spent(txt) == txt


@pytest.mark.parametrize("others,tapped", [
    ([], True),
    (["Island"], True),
    (["Watery Grave"], True),             # an Island Swamp: neither type named
    (["Mountain"], False),
    (["Island", "Steam Vents"], False),   # a nonbasic Mountain counts
    (["Dryad of the Ilysian Grove"], False),   # lands are every basic type
    (["Realmwright"], False),                  # lands are the chosen type
    (["Multiversal Passage"], False),          # is itself the chosen type
    (["Blood Moon"], False),              # nonbasic lands are Mountains
    (["Lush Growth"], False),             # "a Mountain, Forest, and Plains"
    (["Swampbenders"], True),             # grants a type it does not name
    (["Akoum Hellkite"], True),           # "If that land is a Mountain" asks
])
def test_a_type_condition_reads_the_rest_of_the_deck(others, tapped, scry):
    # "unless you control a Mountain or a Forest"
    p = profile("Mistrise Village", scry, *others)
    assert p["tapped"] is tapped
    assert (p["cond_tap"] is None) is tapped


def test_urborg_makes_every_land_a_swamp(scry):
    # "unless you control an Island or a Swamp"
    assert profile("Drowned Catacomb", scry, "Mountain")["tapped"]
    assert not profile("Drowned Catacomb", scry,
                       "Urborg, Tomb of Yawgmoth")["tapped"]


def test_a_creature_can_make_your_lands_swamps(scry):
    assert not profile("Drowned Catacomb", scry, "Swampbenders")["tapped"]


@pytest.mark.parametrize("other,tapped", [("Island", True), ("Mountain", False)])
def test_the_mana_header_agrees_with_the_models(other, tapped, scry):
    v = verify("Not In The Cache", {"Mistrise Village": 1, other: 1}, scry)
    assert ("Mistrise Village" in v["truly_tapped"]) is tapped
    assert ("Mistrise Village" in [n for n, _ in v["conditional_tapped"]]) \
        is not tapped
