"""The official bracket floor in `verify`, and EDHREC's per-bracket pages.

Two different things share the word: `--bracket` is the rule, `--page` is
EDHREC's own label.
"""
import json
import os
import shutil
import types
from collections import Counter

import pytest

from conftest import FIXTURES, card, run_cli
from mtg_utils import cli


@pytest.mark.parametrize("gc,fast,want", [
    (0, 0, 1),
    (1, 0, 3), (3, 0, 3), (4, 0, 4), (6, 0, 4), (7, 0, 5),
    (1, 1, 4), (3, 3, 4), (4, 4, 5),        # fast mana alone moves it
])
def test_the_floor_at_each_boundary(gc, fast, want):
    from mtg_utils.brackets import bracket_floor
    assert bracket_floor(gc, fast) == want


def _verify(mm, *names, fmt=None, unflagged=()):
    scry = {n.lower(): card(name=n, type_line="Artifact", cmc=0,
                            color_identity=[], game_changer=n not in unflagged,
                            legalities={"commander": "legal",
                                        "standardbrawl": "legal"})
            for n in names}
    return mm.verify("Nobody", Counter(names), scry, fmt)


def test_fast_mana_is_counted_from_the_list(mm):
    v = _verify(mm, "Mox Amber", "Mana Vault", "Rhystic Study")
    assert v["fast_mana"] == ["Mana Vault", "Mox Amber"]
    assert v["bracket_floor"] == 4 and v["stale_game_changers"] == []


def test_a_record_older_than_the_rules_is_counted_and_named(mm):
    """Mox Amber joined the list on 2026-12-14; a cache from before says no."""
    v = _verify(mm, "Mox Amber", unflagged=("Mox Amber",))
    assert v["game_changers"] == [] and v["stale_game_changers"] == ["Mox Amber"]
    assert v["bracket_floor"] == 4


def test_no_bracket_outside_commander(mm):
    assert _verify(mm, "Mana Vault", fmt="standardbrawl")["bracket_floor"] is None


def _cli(mm, tmp_path, deck, *extra):
    return run_cli(mm, ["verify", os.path.join(FIXTURES, f"{deck}.txt"),
                        f"--cache={os.path.join(FIXTURES, deck + '.scry.json')}",
                        *extra], str(tmp_path))


def _exit_code(monkeypatch, *argv):
    """main() itself: run_cli turns an exit into output."""
    monkeypatch.setattr("sys.argv", ["mana_model.py", *argv])
    with pytest.raises(SystemExit) as e:
        cli.main()
    return e.value.code


def test_verify_exits_2_when_the_deck_is_over_its_bracket(monkeypatch, tmp_path,
                                                          capsys):
    scry = tmp_path / "scry.json"
    shutil.copyfile(os.path.join(FIXTURES, "multi.scry.json"), scry)
    code = _exit_code(monkeypatch, "verify",      # 7 Game Changers
                      os.path.join(FIXTURES, "multi.txt"),
                      f"--cache={scry}", "--bracket=4")
    assert code == 2
    assert "FOR BRACKET 4 ***" in capsys.readouterr().out


def test_verify_passes_a_bracket_the_deck_fits(mm, tmp_path):
    out = _cli(mm, tmp_path, "multi", "--bracket=5")
    assert "official bracket: 5, by card counts alone" in out
    assert "***" not in out


# --- EDHREC pages ------------------------------------------------------
PAIR = ["Tymna the Weaver", "Thrasios, Triton Hero"]
SLUG = "thrasios-triton-hero-tymna-the-weaver"


def _answers(monkeypatch, pages):
    """curl, answering from {url suffix: payload}; returns the URLs asked for."""
    import subprocess
    asked = []

    def fake(cmd, *a, **kw):
        asked.append(cmd[-1].split("/pages/", 1)[1])
        return types.SimpleNamespace(stdout=json.dumps(pages[asked[-1]]))
    monkeypatch.setattr(subprocess, "run", fake)
    return asked


def _page(name, decks):
    return {"container": {"json_dict": {
        "card": {"num_decks": decks},
        "cardlists": [{"header": "Artifacts", "cardviews": [
            {"name": name, "num_decks": 9, "potential_decks": 10,
             "synergy": 0.1}]}]}}}


def test_a_page_is_fetched_and_cached_apart_from_all_decks(mm, monkeypatch,
                                                           tmp_path):
    asked = _answers(monkeypatch, {
        f"commanders/{SLUG}.json": _page("Sol Ring", 900),
        f"commanders/{SLUG}/optimized.json": _page("Mana Vault", 40)})
    cache = str(tmp_path / "rec.json")
    for _ in range(2):          # the second pass is served from the cache
        every = mm.fetch_ranking(PAIR, cache)
        opt = mm.fetch_ranking(PAIR, cache, page="optimized")
        assert [r["name"] for r in every["rows"]] == ["Sol Ring"]
        assert [r["name"] for r in opt["rows"]] == ["Mana Vault"]
    assert len(asked) == 2
    assert mm.page_note(every) == ()
    (note,) = mm.page_note(opt)
    assert "40 decks" in note and "'optimized'" in note


def test_a_redirect_keeps_the_page(mm, monkeypatch):
    """The payload is EDHREC's, verbatim, for the pair in the wrong order."""
    wrong = "tymna-the-weaver-thrasios-triton-hero/optimized"
    asked = _answers(monkeypatch, {
        f"commanders/{wrong}.json": {"redirect": f"/commanders/{SLUG}/optimized"},
        f"commanders/{SLUG}/optimized.json": _page("Mana Vault", 40)})
    assert "container" in mm.edhrec_fetch(wrong)
    assert asked[-1] == f"commanders/{SLUG}/optimized.json"


@pytest.mark.parametrize("argv,why", [
    (["ceiling", "d.txt", "--cedh"], "unrecognized arguments: --cedh"),
    (["verify", "d.txt", "--bracket=3", "--format=standardbrawl"],
     "--bracket is a Commander rule"),
])
def test_flags_that_cannot_be_honoured_are_refused(monkeypatch, argv, why, capsys):
    assert _exit_code(monkeypatch, *argv) == 2
    assert why in capsys.readouterr().err


# --- caches older than the rules, and cards nobody could look up --------
def test_every_card_the_update_added_is_caught_in_an_old_cache(mm):
    v = _verify(mm, "Mana Drain", "Entomb", unflagged=("Mana Drain", "Entomb"))
    assert v["stale_game_changers"] == ["Entomb", "Mana Drain"]
    assert v["bracket_floor"] == 3


def test_a_card_the_update_removed_is_not_counted(mm):
    v = _verify(mm, "Consecrated Sphinx")       # still flagged in the cache
    assert v["stale_game_changers"] == ["Consecrated Sphinx"]
    assert v["bracket_cards"] == 0 and v["bracket_floor"] == 1


def test_an_unknown_card_fails_the_bracket_check(monkeypatch, tmp_path, capsys):
    """verify cannot say a list fits when it could not read all of it."""
    from conftest import patch_everywhere
    known = {"sol ring": card(name="Sol Ring", type_line="Artifact", cmc=1,
                              color_identity=[],
                              legalities={"commander": "legal"})}
    patch_everywhere(monkeypatch, "scry_fetch", lambda n, p=None: (known, []))
    deck = tmp_path / "d.txt"
    deck.write_text("Sol Ring\n\n1 Rhystic Studdy\n")
    assert _exit_code(monkeypatch, "verify", str(deck), "--bracket=5") == 2
    assert "1 card not found and not counted" in capsys.readouterr().out


@pytest.mark.parametrize("decks,quoted", [(4, False), (5, True)])
@pytest.mark.parametrize("cmd", ["ceiling", "floor"])
def test_a_thin_page_quotes_no_percentage(mm, monkeypatch, tmp_path, capsys,
                                          cmd, decks, quoted):
    import mtg_utils.report as report
    from conftest import load_fixture_collection, patch_everywhere
    _answers(monkeypatch, {f"commanders/{SLUG}/cedh.json":
                           _page("Sol Ring", decks)})
    patch_everywhere(monkeypatch, "load_collection", load_fixture_collection)
    scry = {"sol ring": card(name="Sol Ring", type_line="Artifact")}
    patch_everywhere(monkeypatch, "scry_fetch", lambda n, p=None: (scry, []))
    kw = {"combos": False} if cmd == "ceiling" else {}
    deck = Counter() if cmd == "ceiling" else Counter({"Sol Ring": 1})
    getattr(report, f"report_{cmd}")(PAIR, deck, scry, page="cedh", **kw)
    out = capsys.readouterr().out
    assert ("90.0%" in out) is quoted
    assert ("FEWER THAN 5 DECKS" in out) is not quoted


@pytest.mark.parametrize("argv", [["ceiling", "--no-combos"], ["floor"]])
def test_the_cli_reads_the_page_it_was_asked_for(mm, monkeypatch, tmp_path,
                                                 argv):
    """Dropped on the way, `--page` would quietly read the all-decks page."""
    from conftest import patch_everywhere
    asked = _answers(monkeypatch, {
        f"commanders/{SLUG}.json": _page("Sol Ring", 900),
        f"commanders/{SLUG}/optimized.json": _page("Sol Ring", 40)})
    scry = {n.lower(): card(name=n, type_line="Artifact")
            for n in (*PAIR, "Sol Ring")}
    patch_everywhere(monkeypatch, "scry_fetch", lambda n, p=None: (scry, []))
    deck = tmp_path / "d.txt"
    deck.write_text("\n".join(PAIR) + "\n\n1 Sol Ring\n")
    out = run_cli(mm, [argv[0], str(deck), "--page=optimized",
                       f"--rec-cache={tmp_path / 'rec.json'}", *argv[1:]],
                  str(tmp_path))
    assert asked == [f"commanders/{SLUG}/optimized.json"]
    assert "40 decks on EDHREC's 'optimized' page" in out
