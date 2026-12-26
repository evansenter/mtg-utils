"""The curve `verify` prints."""
import json
import os

import pytest

from conftest import DECKS, FIXTURES


@pytest.mark.parametrize("deck", DECKS)
def test_the_curve_counts_every_non_land_once(mm, deck):
    cmdr, entries = mm.read_decklist(os.path.join(FIXTURES, f"{deck}.txt"))
    with open(os.path.join(FIXTURES, f"{deck}.scry.json"), encoding="utf-8") as f:
        v = mm.verify(cmdr, entries, json.load(f))
    assert sum(v["curve"].values()) == v["nonland"] > 0
    assert (sum(v["curve"].values()) + v["lands"] + len(mm.as_cmdrs(cmdr))
            == v["total"])


def test_the_top_bucket_gathers_everything_above_it(mm):
    """`7+` is a bucket, not a slot, and copies count."""
    def c(type_line, cmc):
        return {"type_line": type_line, "cmc": cmc, "color_identity": [],
                "legalities": {"commander": "legal"}}
    scry = {"sol ring": c("Artifact", 1), "expropriate": c("Sorcery", 9),
            "blightsteel colossus": c("Artifact Creature — Golem", 12),
            "relentless rats": c("Creature — Rat", 3),
            "cmdr": c("Creature — Human", 2)}
    v = mm.verify("Cmdr", {"Sol Ring": 1, "Expropriate": 1,
                           "Blightsteel Colossus": 1, "Relentless Rats": 4},
                  scry)
    assert v["curve"] == {1: 1, 3: 4, mm.CURVE_TOP: 2}
