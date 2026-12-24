"""`mana --lines`: measure a card the worst-lines table does not show.

The table prints five pip requirements with one card each. A card outside it
is not reported as fine, it is not reported at all, so `--lines` puts it in the
play simulation by name and refuses by name when it cannot (issue #27).
"""
import json
import os

import pytest

from conftest import FIXTURES, run_cli

FAST = ["--sims=60", "--trials=300", "--reps=1"]


def _deck(mm, deck):
    cmdr, entries = mm.read_decklist(os.path.join(FIXTURES, f"{deck}.txt"))
    with open(os.path.join(FIXTURES, f"{deck}.scry.json"), encoding="utf-8") as f:
        return cmdr, entries, json.load(f)


def _args(cmd, deck, *extra):
    return [cmd, os.path.join(FIXTURES, f"{deck}.txt"),
            f"--cache={os.path.join(FIXTURES, deck + '.scry.json')}",
            *FAST, *extra]


def test_a_hidden_colour_fault_can_be_asked_for(candidate, tmp_path):
    """lines/a named card gets a row, and nothing else moves

    Agadeem's Awakening is {B}{B}{B} on turn three, about 40 points under its
    baseline at full budget, and the default report never mentions it: a card
    with a land back is not a candidate for the worst-lines table.
    """
    row = "Agadeem's Awakening T3"
    plain = run_cli(candidate, _args("mana", "multi"), str(tmp_path))
    named = run_cli(candidate, _args("mana", "multi",
                                     "--lines=Agadeem's Awakening;Muldrotha, the Gravetide"),
                    str(tmp_path))
    assert row not in plain
    added = [l for l in named.splitlines() if l not in plain.splitlines()]
    assert [l.split("  ")[1] for l in added] == [
        row, "Muldrotha, the Gravetide T6"]
    # Only added: same games, so every line the plain run printed is intact.
    assert [l for l in named.splitlines() if l not in added] == plain.splitlines()


@pytest.mark.parametrize("deck", ["mono", "multi", "partner"])
def test_no_line_prints_above_its_baseline(mm, deck):
    """lines/a line is a subset of its baseline

    Both come from the same simulated games. Run over every spell in the deck
    that has a line, so a card shape that breaks the threading is in here.
    """
    cmdr, entries, scry = _deck(mm, deck)
    lines = []
    for n in entries:
        try:
            lines += mm.named_lines([n], cmdr, entries, scry)
        except SystemExit:
            continue
    assert len(lines) > 40
    a = mm.analyse_mana(cmdr, entries, scry, 60, 600, reps=1, extra_lines=lines)
    for side in ("play", "draw"):
        got = a["sim"][side]
        assert {l for l, _mv, _p in lines} <= set(got["lines"])
        for label, (pct, turn, _sp) in got["lines"].items():
            assert pct <= got["generic"][turn][0], label


@pytest.mark.parametrize("deck,name,why", [
    ("brawl", "Craterhoof Behemoth", "comes down on turn 8"),
    ("multi", "Lightning Bolt", "not in the deck"),
    ("multi", "Bayou", "is a land"),
    # Castable with no mana at all, so it would print 100% over a baseline
    # that is not.
    ("multi", "Lotus Petal", "has mana value 0"),
], ids=["lines/past the horizon", "lines/not in the deck", "lines/a land",
        "lines/a free spell"])
def test_a_card_with_no_line_is_refused_by_name(mm, deck, name, why):
    cmdr, entries, scry = _deck(mm, deck)
    with pytest.raises(SystemExit) as e:
        mm.named_lines([name], cmdr, entries, scry)
    assert name in str(e.value) and why in str(e.value)


def test_a_longer_horizon_admits_the_card(mm):
    """lines/--turns is the way past the refusal"""
    cmdr, entries, scry = _deck(mm, "brawl")
    assert mm.named_lines(["Craterhoof Behemoth"], cmdr, entries, scry,
                          turns=8) == [("Craterhoof Behemoth T8", 8, "{G}{G}{G}")]


def test_a_split_card_gets_a_line_per_half(mm):
    """lines/both halves, by either spelling of the name"""
    cmdr, entries, scry = _deck(mm, "multi")
    both = mm.named_lines(["Commit // Memory"], cmdr, entries, scry)
    assert [l for l, _mv, _p in both] == ["Commit T4", "Memory T6"]
    assert mm.named_lines(["commit"], cmdr, entries, scry) == both


def _hybrid(cost):
    return {"name": "Hybrid", "type_line": "Creature", "layout": "normal",
            "mana_cost": cost, "cmc": 3, "color_identity": [],
            "oracle_text": "", "legalities": {"commander": "legal"}}


@pytest.mark.parametrize("pair", ["W/U", "W/B", "U/B", "U/R", "B/R", "B/G",
                                  "R/G", "R/W", "G/W", "G/U"])
def test_a_hybrid_pip_survives_into_the_line(mm, pair):
    """lines/a hybrid pip is still a pip once the simulation parses it

    A dropped pip leaves the line equal to its baseline, which reads as "no
    land swap will help" and passes the subset test above.
    """
    cost = "{1}{%s}{%s}" % (pair, pair)
    (_label, _mv, pips), = mm.named_lines(
        ["Hybrid"], "Cmdr", {"Hybrid": 1}, {"hybrid": _hybrid(cost)})
    assert len(mm.pips_from_cost(cost)) == 2
    assert mm.pips_from_cost(pips) == mm.pips_from_cost(cost)


def test_a_hybrid_card_already_listed_is_measured_on_its_own_cost(mm):
    """lines/the named version of a worst line is the one measured"""
    cmdr, entries, scry = _deck(mm, "mono")
    entries = {**entries, "Hybrid": 1}
    scry = {**scry, "hybrid": _hybrid("{B/G}{B/G}{B/G}")}
    a = mm.analyse_mana(cmdr, entries, scry, 60, 300, reps=1,
                        extra_lines=mm.named_lines(["Hybrid"], cmdr, entries, scry))
    assert "Hybrid" in a["rows"][0][4]          # it is the worst line already
    assert [l for l, _mv, _p in a["lines"]].count("Hybrid T3") == 1
    # Mono-red, so only the few any-colour sources help: far under baseline.
    got, turn, _sp = a["sim"]["play"]["lines"]["Hybrid T3"]
    assert got < a["sim"]["play"]["generic"][turn][0] - 20


def test_a_card_already_listed_is_not_listed_twice(mm):
    """lines/a worst line named again is still one row"""
    cmdr, entries, scry = _deck(mm, "multi")
    base = mm.analyse_mana(cmdr, entries, scry, 60, 60, reps=1)["lines"]
    dupe = mm.named_lines(["Birds of Paradise"] * 2, cmdr, entries, scry)
    want = base + [l for l in dupe[:1] if l not in base]
    got = mm.analyse_mana(cmdr, entries, scry, 60, 60, reps=1,
                          extra_lines=base[:1] + dupe)["lines"]
    assert got == want


def test_audit_refuses_before_it_prints(candidate, tmp_path):
    """lines/a refused name does not follow a normal-looking verify block"""
    out = run_cli(candidate, _args("audit", "multi", "--lines=Nope"),
                  str(tmp_path))
    assert out.startswith("\n[exit --lines: 'Nope' is not in the deck"), out
