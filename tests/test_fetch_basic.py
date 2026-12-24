"""A fetch that says "basic" cannot find a dual.

`fetch_targets` reads which basic TYPES a fetch names, and the profile builder
then pays it the colours of every land in the deck carrying one of them. That
is right for Verdant Catacombs, which finds any Swamp or Forest card, and
wrong for a fetch that wants a basic: Bayou is a Swamp card and not a basic
one. See KNOWN_ISSUES.md #23.

Oracle text comes from `basicfetch.scry.json`, captured from Scryfall and
frozen. No golden deck reaches this: each one's basics cover the same colours
as its typed duals, so no snapshot moves either way.
"""
import json
import os
import random

import pytest

from conftest import FIXTURES

BASIC, BASIC_TYPED = "Evolving Wilds", "Riveteers Overlook"
TYPED = "Verdant Catacombs"


@pytest.fixture(scope="module")
def scry():
    with open(os.path.join(FIXTURES, "basicfetch.scry.json"),
              encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("fetch,others,colours", [
    # The only basic is an Island, so that is all either card can fetch.
    (BASIC, ["Bayou", "Island"], "U"),
    # Names Swamp, Mountain and Forest, but basic ones only. A gate on the
    # words "basic land card" passes the case above and fails this one.
    (BASIC_TYPED, ["Bayou", "Island"], ""),
    # "Basic Snow Land -- Swamp" does not start with "Basic Land".
    (BASIC, ["Bayou", "Snow-Covered Swamp"], "B"),
    (BASIC_TYPED, ["Bayou", "Snow-Covered Swamp"], "B"),
    # The branch this must not touch.
    (TYPED, ["Bayou", "Island"], "BG"),
    (BASIC, ["Bayou"], ""),
    # Taps for {C} itself, so it was never a fetch to begin with.
    ("Terminal Moraine", ["Bayou", "Island"], "C"),
], ids=["fetch-basic/a basic land card is not Bayou",
        "fetch-basic/a basic Swamp card is not Bayou",
        "fetch-basic/a snow-covered basic is a basic",
        "fetch-basic/a snow-covered basic Swamp is a Swamp",
        "fetch-basic/a Swamp or Forest card still is Bayou",
        "fetch-basic/a deck with no basics gives it nothing",
        "fetch-basic/Terminal Moraine is still not a fetch"])
def test_fetch_colours(mm, scry, fetch, others, colours):
    profs = {p["name"]: p
             for p in mm.build_land_profiles([fetch] + others, scry)}
    assert profs[fetch.lower()]["colours"] == frozenset(colours)


def test_it_reaches_a_reported_figure(mm, scry):
    """fetch-basic/the figure moves

    Ten fetches, four Bayou, 22 Island: a turn-one {B} has four sources, not
    fourteen. So the deck must measure the same as one whose fetches are
    blanks for black, which is what ten more Islands are.
    """
    def p(fetch):
        deck = [fetch] * 10 + ["Bayou"] * 4 + ["Island"] * 22
        lands = [dict(q, tapped=False)
                 for q in mm.build_land_profiles(deck, scry)]
        return mm.probability(lands, [], 99, ["B"], 1, 1, 4000,
                              random.Random(17))
    assert p(BASIC) == p("Island")
    assert p(TYPED) - p(BASIC) > 0.20
