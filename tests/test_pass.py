"""`pass`: what fails a deck, what only warns, and what gets written."""
import json
import os
import re
import shutil
from collections import Counter

import pytest

from conftest import (FIXTURES, card, load_fixture_collection,
                      patch_everywhere)
from mtg_utils import cli
from mtg_utils.categories import category_ids
from mtg_utils.cards import copy_limit
from mtg_utils.deck_pass import parse_plan
from mtg_utils.decklist import too_many_copies

QUICK = ["--sims=30", "--trials=30", "--reps=1", "--jobs=1"]


def _named(name, text="", type_line="Creature — Rat"):
    return card(name=name, oracle_text=text, type_line=type_line)


# --- copies ------------------------------------------------------------
@pytest.mark.parametrize("c,limit", [
    (_named("Sol Ring", type_line="Artifact"), 1),
    (_named("Island", type_line="Basic Land — Island"), None),
    (_named("Rat Colony", "Rat Colony gets +1/+0 for each other Rat you "
            "control.\nA deck can have any number of cards named Rat Colony."),
     None),
    (_named("Seven Dwarves", "A deck can have up to seven cards named Seven "
            "Dwarves."), 7),
    (_named("Nazgûl", "A deck can have up to nine cards named Nazgûl."), 9),
])
def test_how_many_copies_a_card_allows(c, limit):
    assert copy_limit(c) == limit


def test_copies_are_counted_across_spellings_and_the_commander():
    scry = {n.lower(): _named(n) for n in ("Cmdr", "Fire // Ice", "Fire")}
    scry["seven dwarves"] = _named(
        "Seven Dwarves", "A deck can have up to seven cards named Seven Dwarves.")
    deck = Counter({"Cmdr": 1, "Fire // Ice": 1, "Fire": 1, "Seven Dwarves": 8})
    assert too_many_copies("Cmdr", deck, scry) == [
        ("Cmdr", 2, 1), ("Fire // Ice", 2, 1), ("Seven Dwarves", 8, 7)]


# --- the plan file -----------------------------------------------------
def _plan(tmp_path, text):
    for n in ("a.txt", "b.txt"):
        (tmp_path / n).write_text("Cmdr\n\n1 X\n")
    p = tmp_path / "plan.txt"
    p.write_text(text)
    return str(p)


def test_a_plan_reads_decks_swaps_and_comments(tmp_path):
    got = parse_plan(_plan(tmp_path, "# notes\n[a.txt]\n"
                           "Ghalta, Primal Hunger -> Sol Ring\n\n[b.txt]\n"))
    assert got == [(str(tmp_path / "a.txt"),
                    [("Ghalta, Primal Hunger", "Sol Ring")]),
                   (str(tmp_path / "b.txt"), [])]


@pytest.mark.parametrize("text,why", [
    ("[a.txt]\nNegate, Spore Frog\n", "line 2: cannot read"),
    ("[a.txt]\nA -> B -> C\n", "line 2: cannot read"),
    ("[a.txt]\nNegate ->\n", "line 2: cannot read"),
    ("Negate -> Spore Frog\n[a.txt]\n", "line 1: a swap before"),
    ("[a.txt]\n[nope.txt]\n", "line 2: no decklist"),
    ("[a.txt]\n[./a.txt]\n", "line 2: [./a.txt] is already on line 1"),
    ("# nothing\n", "nothing to check"),
])
def test_a_plan_that_cannot_be_read_stops_the_run(tmp_path, text, why):
    with pytest.raises(SystemExit) as e:
        parse_plan(_plan(tmp_path, text))
    assert why in str(e.value)


# --- the command -------------------------------------------------------
NOTE = "# CUT: Sol Ring -- too good, see [[Mana Crypt]]"


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Run `pass` over copies of the fixture decks: (exit code, output)."""
    with open(os.path.join(FIXTURES, "oracle_tags.jsonl"),
              encoding="utf-8") as f:
        ids = category_ids([json.loads(l) for l in f])
    fakes = {"answer": lambda deck: [], "owned": load_fixture_collection,
             "tags": lambda: ("2026-12-25", ids, None),
             "ids": ids,
             "average": lambda: {"Toxic Deluge": 1, "Island": 9}}
    patch_everywhere(monkeypatch, "tag_fetch", lambda path=None: fakes["tags"]())
    patch_everywhere(monkeypatch, "edhrec_average",
                     lambda cmdr, path=None: fakes["average"]())

    def fake_spellbook(cmdr, entries, scry=None):
        return {"included": fakes["answer"](entries)}
    patch_everywhere(monkeypatch, "spellbook", fake_spellbook)
    patch_everywhere(monkeypatch, "load_collection",
                     lambda path=None: fakes["owned"]())
    for f in ("multi.txt", "partner.txt", "multi.scry.json"):
        shutil.copyfile(os.path.join(FIXTURES, f), tmp_path / f)
    monkeypatch.chdir(tmp_path)

    def go(*argv, cache="multi.scry.json"):
        monkeypatch.setattr("sys.argv", ["mana_model.py", "pass", *argv,
                                         f"--cache={cache}", *QUICK])
        with pytest.raises(SystemExit) as e:
            cli.main()
        got = capsys.readouterr()
        return e.value.code, got.out + got.err
    go.fakes = fakes
    return go


def _edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_a_sound_deck_passes_and_writes_nothing_unasked(run, tmp_path):
    before = sorted(os.listdir(tmp_path))
    code, out = run("multi.txt")
    assert code == 0 and "PASSED" in out and "1 of 1 passed" in out
    assert "Muldrotha, the Gravetide on curve (play sim)" in out
    # Shown without --bracket, and does not fail the deck.
    assert "official bracket: 5, by card counts alone (" in out
    assert sorted(os.listdir(tmp_path)) == before


def test_a_swap_is_written_and_old_notes_are_dropped(run, tmp_path, mm):
    with open(tmp_path / "multi.txt", "a", encoding="utf-8") as f:
        f.write(NOTE + "\n")
    original = (tmp_path / "multi.txt").read_bytes()
    code, out = run("multi.txt", "--swap=Negate->Island", "--out=new.txt")
    assert code == 0, out
    assert "wrote new.txt, read back ok" in out
    _c, was = mm.read_decklist("multi.txt")
    cmdr, now = mm.read_decklist("new.txt")
    assert cmdr == ["Muldrotha, the Gravetide"]
    assert was - now == Counter({"Negate": 1})
    assert now - was == Counter({"Island": 1})
    assert "#" not in (tmp_path / "new.txt").read_text(encoding="utf-8")
    assert (tmp_path / "multi.txt").read_bytes() == original
    assert not (tmp_path / "new.txt.part").exists()


@pytest.mark.parametrize("old,new,extra,why", [
    ("1 Negate\n", "", [], "99 cards, should be 100"),
    ("1 Negate\n", "1 Sol Ring\n", [], "2 copies of Sol Ring, limit 1"),
    ("1 Negate\n", "1 Negatee\n", [], "Negatee: not found on Scryfall"),
    ("1 Negate\n", "1 Lightning Bolt\n", [],
     "Lightning Bolt: outside the commander's colours (R)"),
    ("1 Negate\n", "1 Ancestral Recall\n", [],
     "Ancestral Recall: banned in Commander"),
    ("1 Negate\n", "1 Negate\n", ["--swap=Nope->Island"], "cannot cut 'Nope'"),
    ("1 Negate\n", "1 Negate\n", ["--bracket=4"], "over the 4 asked for"),
])
def test_a_broken_rule_fails_and_writes_nothing(run, tmp_path, monkeypatch,
                                                old, new, extra, why):
    import json
    scry = json.loads((tmp_path / "multi.scry.json").read_text(encoding="utf-8"))
    for n, ci, leg in (("Lightning Bolt", "R", "legal"),
                       ("Ancestral Recall", "U", "banned")):
        scry[n.lower()] = card(name=n, type_line="Instant", cmc=1,
                               mana_cost="{%s}" % ci, color_identity=[ci],
                               legalities={"commander": leg})
    patch_everywhere(monkeypatch, "scry_fetch", lambda n, p=None: (scry, []))
    _edit(tmp_path / "multi.txt", old, new)
    code, out = run("multi.txt", "--out=new.txt", *extra)
    assert code == 2
    assert why in out and "FAILED" in out and "new.txt not written" in out
    assert not (tmp_path / "new.txt").exists()


def test_a_file_that_does_not_read_back_fails(run, tmp_path, monkeypatch):
    def lossy(cmdr, entries, path, *a, **kw):
        with open(path, "w", encoding="utf-8") as f:
            f.write("Muldrotha, the Gravetide\n\n1 Island\n")
    patch_everywhere(monkeypatch, "write_deck", lossy)
    code, out = run("multi.txt", "--out=new.txt")
    assert code == 2 and "does not read back" in out
    assert not [f for f in os.listdir(tmp_path) if f.startswith("new")]


def test_combos_gained_and_lost_only_warn(run):
    def combo(i, *names):
        return {"id": i, "uses": [{"card": {"name": n}} for n in names]}
    run.fakes["answer"] = lambda deck: (
        [combo("1", "Negate", "Sol Ring")] if deck["Negate"]
        else [combo("2", "Island", "Sol Ring"), combo("3", "Island", "Opt")])
    code, out = run("multi.txt", "--swap=Negate->Island")
    assert code == 0
    assert "1 -> 2" in out
    assert "WARN  combo lost: Negate + Sol Ring" in out
    assert "WARN  combo gained: Island + Sol Ring" in out


# --- categories --------------------------------------------------------
NO_WIPES = "--swap=Toxic Deluge->Island;Cyclonic Rift->Island"


def _row(out, label):
    """The numbers and any flag on one category's line."""
    (line,) = [l for l in out.splitlines() if l.startswith(f"    {label}  ")]
    return re.split(r"\s{2,}", line.strip())[1:]


def test_losing_a_category_warns_and_is_the_last_line(run, tmp_path):
    code, out = run("multi.txt", NO_WIPES, "--out=new.txt")
    assert code == 0 and (tmp_path / "new.txt").exists()
    assert _row(out, "board wipes") == ["2", "0", "1", "NONE LEFT"]
    assert "      out: Cyclonic Rift, Toxic Deluge\n" in out
    assert _row(out, "counterspells") == ["8", "8", "0"]
    assert out.splitlines()[-1] == (
        "WARNING: multi.txt: board wipes: none left, 2 -> 0, "
        "out: Cyclonic Rift, Toxic Deluge")


def test_a_plan_repeats_every_decks_losses_at_the_end(run, tmp_path):
    shutil.copyfile(tmp_path / "multi.txt", tmp_path / "b.txt")
    (tmp_path / "plan.txt").write_text(
        "[multi.txt]\nToxic Deluge -> Island\n[b.txt]\nNegate -> Island\n")
    _code, out = run("--plan=plan.txt")
    assert out.splitlines()[-2:] == [
        "2 of 2 passed",
        "WARNING: multi.txt: board wipes: halved, 2 -> 1, out: Toxic Deluge"]


def test_a_card_that_joins_a_category_is_named(run, tmp_path):
    _edit(tmp_path / "multi.txt", "1 Negate\n", "1 Island\n")
    _code, out = run("multi.txt", "--swap=Island->Negate")
    assert "      in: Negate\n" in out
    assert "WARNING" not in out


def test_without_swaps_there_is_one_count_and_no_loss(run):
    code, out = run("multi.txt")
    assert code == 0 and _row(out, "board wipes") == ["2", "1"]
    assert "WARNING" not in out and "cards: " not in out


def test_categories_names_every_card(run):
    _code, out = run("multi.txt", "--categories")
    assert "      cards: Cyclonic Rift, Toxic Deluge\n" in out
    assert "    in none of these: Propaganda, " in out


def test_no_tags_only_warns_and_says_so_last(run):
    def down():
        raise SystemExit("Scryfall's tag file did not download")
    run.fakes["tags"] = down
    code, out = run("multi.txt")
    assert code == 0 and "board wipes" not in out
    assert out.splitlines()[-1] == ("WARNING: categories not counted: "
                                    "Scryfall's tag file did not download")


def test_a_problem_with_the_tags_is_said_last(run):
    run.fakes["tags"] = lambda: ("2026-11-01", run.fakes["ids"], "too old")
    code, out = run("multi.txt")
    assert code == 0 and _row(out, "board wipes") == ["2", "1"]
    assert out.splitlines()[-1] == "WARNING: categories: too old"


@pytest.mark.parametrize("average,why", [
    (lambda: None, "EDHREC did not send one"),
    (lambda: {"Not A Card": 1}, "Scryfall does not know Not A Card"),
    # An edhrec.json cut short once ended the whole plan.
    (lambda: json.loads("{"), "it could not be read (JSONDecodeError("),
    (lambda: "x" in None, "it could not be read (TypeError("),
    (lambda: [].items(), "it could not be read (AttributeError("),
])
def test_no_average_deck_leaves_the_column_out(run, monkeypatch, average, why):
    import mtg_utils.report.deck_pass as dp
    real = dp.scry_fetch
    patch_everywhere(monkeypatch, "scry_fetch", lambda names, path=None: (
        ({}, names) if names == ["Not A Card"] else real(names, path)))
    run.fakes["average"] = average
    code, out = run("multi.txt")
    assert code == 0 and _row(out, "board wipes") == ["2"]
    assert f"No average deck: {why}" in out


def test_the_average_deck_is_not_asked_for_outside_commander(run, tmp_path):
    cache = tmp_path / "multi.scry.json"
    scry = json.loads(cache.read_text(encoding="utf-8"))
    for c in scry.values():
        c["legalities"]["brawl"] = "legal"
    cache.write_text(json.dumps(scry), encoding="utf-8")
    def asked():
        raise AssertionError("EDHREC only has Commander decks")
    run.fakes["average"] = asked
    code, out = run("multi.txt", "--format=brawl")
    assert code == 0 and _row(out, "board wipes") == ["2"]
    assert "average deck" not in out.lower()


def test_spellbook_being_down_only_warns(run):
    def down(deck):
        raise SystemExit("find-my-combos failed")
    run.fakes["answer"] = down
    code, out = run("multi.txt")
    assert code == 0 and "WARN  combos not checked" in out


def test_unowned_cards_and_old_flags_only_warn(run):
    code, out = run("multi.txt")
    assert code == 0
    assert "WARN  not owned: " in out
    assert "old Game Changer flags: Mana Drain" in out


def test_no_collection_only_warns(run):
    def missing():
        raise SystemExit("no export")
    run.fakes["owned"] = missing
    code, out = run("multi.txt")
    assert code == 0 and "ownership is not checked" in out
    assert "not owned" not in out


@pytest.mark.parametrize("moves", [True, False])
def test_a_mana_figure_that_moved_only_warns(run, monkeypatch, moves):
    row = {"label": "T3 BB", "before": 80.0, "after": 60.0, "delta": -20.0,
           "noise": 1.0, "beyond_noise": moves}
    patch_everywhere(monkeypatch, "compare_swap",
                     lambda *a, **kw: {"sources": [row], "play": [],
                                      "after": {"all_rows": []},
                                      "sources_only_after": []})
    code, out = run("multi.txt", "--swap=Negate->Island")
    assert code == 0
    assert ("WARN  mana: 1 of 1 lines moved" in out) is moves
    assert ("sources model" in out) is moves


def test_one_bad_deck_does_not_stop_the_others(run, tmp_path):
    _edit(tmp_path / "multi.txt", "1 Negate\n", "1 Negate\n1 Island\n")
    shutil.copyfile(os.path.join(FIXTURES, "multi.txt"), tmp_path / "good.txt")
    (tmp_path / "plan.txt").write_text("[multi.txt]\n[good.txt]\n"
                                       "Negate -> Island\n")
    code, out = run("--plan=plan.txt", "--out-dir=new")
    assert code == 2
    assert "1 of 2 passed; failed: multi.txt" in out
    assert os.listdir(tmp_path / "new") == ["good.txt"]


def test_arena_writes_an_import(run, tmp_path, monkeypatch):
    asked = []

    def printings(names, fmt=None, cache=None, today=None):
        asked.append(fmt)
        return ({n.split(" // ")[0].lower(): {"set": "fdn", "collector_number": "1"}
                 for n in names}, [])
    patch_everywhere(monkeypatch, "arena_printings", printings)
    code, out = run("multi.txt", "--swap=Negate->Island", "--out=new.txt",
                    "--arena")
    assert code == 0, out
    lines = (tmp_path / "new.txt").read_text(encoding="utf-8").splitlines()
    assert lines[:2] == ["Commander", "1 Muldrotha, the Gravetide (FDN) 1"]
    assert asked == ["commander"]


def test_a_card_not_on_arena_fails(run, tmp_path, monkeypatch):
    patch_everywhere(monkeypatch, "arena_printings",
                     lambda *a, **kw: ({}, ["Sol Ring"]))
    code, out = run("multi.txt", "--out=new.txt", "--arena")
    assert code == 2 and "no importable Arena printing: Sol Ring" in out
    assert not (tmp_path / "new.txt").exists()


@pytest.mark.parametrize("argv,why", [
    ([], "needs a decklist or --plan"),
    (["multi.txt", "--plan=plan.txt"], "needs a decklist or --plan"),
    (["--plan=plan.txt", "--swap=A->B"], "--plan holds the swaps"),
    (["--plan=plan.txt", "--out=x.txt"], "--plan holds the swaps"),
    (["multi.txt", "--out=x.txt", "--out-dir=new"], "not both"),
    (["multi.txt", "--arena"], "add --out"),
    (["nope.txt"], "no file at nope.txt"),
    (["multi.txt", "--out=no/x.txt"], "no folder at no"),
    (["multi.txt", "--out=multi.txt"], "would overwrite multi.txt"),
    (["multi.txt", "--out-dir=."], "would overwrite multi.txt"),
    (["--plan=plan.txt", "--out-dir=new"], "would overwrite the file for another"),
])
def test_a_run_that_cannot_work_stops_before_writing(run, tmp_path, argv, why):
    (tmp_path / "sub").mkdir()
    shutil.copyfile(tmp_path / "multi.txt", tmp_path / "sub" / "MULTI.txt")
    (tmp_path / "plan.txt").write_text("[multi.txt]\n[sub/MULTI.txt]\n")
    before = (tmp_path / "multi.txt").read_bytes()
    code, out = run(*argv)
    assert code == 2 and why in out
    assert (tmp_path / "multi.txt").read_bytes() == before
    assert not (tmp_path / "new").exists()


# --- found in review ---------------------------------------------------
def _scry(tmp_path, monkeypatch, *cards):
    """Serve the multi cache plus `cards`, only for names actually asked for."""
    import json
    scry = json.loads((tmp_path / "multi.scry.json").read_text(encoding="utf-8"))
    extra = {c["name"].lower(): c for c in cards}

    def fetch(names, path=None):
        got = {n.lower() for n in names}
        return {**scry, **{k: c for k, c in extra.items() if k in got}}, []
    patch_everywhere(monkeypatch, "scry_fetch", fetch)


def _spell(name, cost, cmc, text="", ci="B"):
    return card(name=name, type_line="Creature — Rat", mana_cost=cost, cmc=cmc,
                oracle_text=text, color_identity=[ci],
                legalities={"commander": "legal"})


def test_a_card_swapped_in_and_out_again_is_looked_up(run, tmp_path,
                                                      monkeypatch):
    _scry(tmp_path, monkeypatch, _spell("Typhoid Rats", "{B}", 1.0))
    code, out = run("multi.txt",
                    "--swap=Negate->Typhoid Rats,Typhoid Rats->Island")
    assert code == 0, out


def test_an_unknown_card_swapped_in_and_out_fails_only_its_deck(run, tmp_path):
    (tmp_path / "plan.txt").write_text(
        "[multi.txt]\nNegate -> Typoid Rats\nTypoid Rats -> Island\n")
    import mtg_utils.report.deck_pass as dp
    real = dp.scry_fetch
    dp.scry_fetch = lambda names, path=None: real(
        [n for n in names if n != "Typoid Rats"], path)
    try:
        code, out = run("--plan=plan.txt")
    finally:
        dp.scry_fetch = real
    assert code == 2 and "Typoid Rats: not found on Scryfall" in out
    assert "0 of 1 passed" in out


def test_another_copy_is_fine_when_the_card_allows_it(run, tmp_path,
                                                      monkeypatch):
    _scry(tmp_path, monkeypatch, _spell(
        "Rat Colony", "{1}{B}", 2.0,
        "A deck can have any number of cards named Rat Colony."))
    _edit(tmp_path / "multi.txt", "1 Negate\n", "1 Rat Colony\n")
    code, out = run("multi.txt", "--swap=Swan Song->Rat Colony", "--out=new.txt")
    assert code == 0, out
    assert "2 Rat Colony" in (tmp_path / "new.txt").read_text(encoding="utf-8")


def test_another_copy_of_an_ordinary_card_fails(run):
    code, out = run("multi.txt", "--swap=Negate->Sol Ring")
    assert code == 2 and "the deck already has it" in out


def test_a_new_hard_cost_is_reported(run, tmp_path, monkeypatch):
    _scry(tmp_path, monkeypatch, _spell("Phyrexian Obliterator", "{B}{B}{B}{B}",
                                        4.0))
    code, out = run("multi.txt", "--swap=Negate->Phyrexian Obliterator")
    assert code == 0
    line = next(l for l in out.splitlines() if "new cost" in l)
    assert "WARN" in line and "Phyrexian Obliterator" in line and "%" in line


def test_scryfall_failing_on_one_deck_does_not_stop_the_others(
        run, tmp_path, monkeypatch):
    import json
    scry = json.loads((tmp_path / "multi.scry.json").read_text(encoding="utf-8"))
    calls = []

    def flaky(names, path=None):
        calls.append(1)
        if len(calls) == 1:
            raise SystemExit("Scryfall /cards/collection failed after retries")
        return scry, []
    patch_everywhere(monkeypatch, "scry_fetch", flaky)
    shutil.copyfile(tmp_path / "multi.txt", tmp_path / "good.txt")
    (tmp_path / "plan.txt").write_text("[multi.txt]\n[good.txt]\n")
    code, out = run("--plan=plan.txt")
    assert code == 2 and "FAIL  Scryfall /cards/collection failed" in out
    assert "1 of 2 passed; failed: multi.txt" in out


@pytest.mark.parametrize("swap", [[], ["--swap=Negate->Island"]])
@pytest.mark.parametrize("turns,measured", [("5", False), ("6", True)])
def test_a_commander_past_the_horizon_says_so(run, swap, turns, measured):
    """Muldrotha costs six."""
    code, out = run("multi.txt", f"--turns={turns}", *swap)
    assert code == 0
    assert ("Muldrotha, the Gravetide on curve: not measured" in out) \
        is not measured


def test_a_deck_file_that_cannot_be_read_fails_only_itself(run, tmp_path):
    """Saved as Latin-1, an accented name is not valid UTF-8."""
    for n in ("good.txt", "good2.txt"):
        shutil.copyfile(tmp_path / "multi.txt", tmp_path / n)
    (tmp_path / "bad.txt").write_bytes(
        "Muldrotha, the Gravetide\n\n1 Lim-Dûl's Vault\n".encode("latin-1"))
    (tmp_path / "plan.txt").write_text("[good.txt]\n[bad.txt]\n[good2.txt]\n")
    code, out = run("--plan=plan.txt", "--out-dir=new")
    assert code == 2
    assert "FAIL  cannot read the decklist" in out and "UTF-8" in out
    assert "2 of 3 passed; failed: bad.txt" in out
    assert sorted(os.listdir(tmp_path / "new")) == ["good.txt", "good2.txt"]


def test_a_plan_that_is_not_utf8_says_so(tmp_path):
    p = tmp_path / "plan.txt"
    p.write_bytes("[a.txt]\nLim-Dûl's Vault -> Opt\n".encode("latin-1"))
    (tmp_path / "a.txt").write_text("Cmdr\n\n1 X\n")
    with pytest.raises(SystemExit) as e:
        parse_plan(str(p))
    assert "UTF-8" in str(e.value)


def test_spellbook_is_asked_while_the_mana_runs(run, monkeypatch):
    """Both lists and the simulation have to be in flight at the same time, or
    the barrier breaks and the run fails."""
    import threading
    together = threading.Barrier(3, timeout=5)

    def ask(deck):
        together.wait()
        return []
    run.fakes["answer"] = ask

    def compare(*a, **kw):
        together.wait()
        return {"sources": [], "play": [], "after": {"all_rows": []},
                "sources_only_after": []}
    patch_everywhere(monkeypatch, "compare_swap", compare)
    code, out = run("multi.txt", "--swap=Negate->Island")
    assert code == 0 and "0 -> 0" in out
