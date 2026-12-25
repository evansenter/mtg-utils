"""Ported from `selftest`: read_decklist, write_deck, diff_multiset."""
import os
from collections import Counter

import pytest

from conftest import FIXTURES, deck_args, run_cli


# --- read_decklist -----------------------------------------------------
# The front door for eight subcommands, previously untested. A partner deck
# read as one commander is a silent 99-card deck whose second commander's
# colours report as identity violations.
@pytest.fixture
def dl(tmp_path):
    def _dl(text):
        p = tmp_path / f"deck{abs(hash(text)) % 10**8}.txt"
        p.write_text(text, encoding="utf-8")
        return str(p)
    return _dl


def test_read_skips_hash_header(mm, dl):
    """read/skips # header"""
    c, e = mm.read_decklist(dl("# deck abc, fetched now\nAtraxa\n\n3 Forest\nSol Ring\n"))
    assert c == ["Atraxa"]


def test_read_quantity_parsed(mm, dl):
    """read/quantity parsed"""
    c, e = mm.read_decklist(dl("# deck abc, fetched now\nAtraxa\n\n3 Forest\nSol Ring\n"))
    assert e["Forest"] == 3


def test_read_bare_line_is_one(mm, dl):
    """read/bare line is one"""
    c, e = mm.read_decklist(dl("# deck abc, fetched now\nAtraxa\n\n3 Forest\nSol Ring\n"))
    assert e["Sol Ring"] == 1


def test_read_partner_pair(mm, dl):
    """read/partner pair"""
    c, e = mm.read_decklist(dl("Tymna the Weaver\nThrasios, Triton Hero\n\n1 Sol Ring\n"))
    assert c == ["Tymna the Weaver", "Thrasios, Triton Hero"]


def test_read_partner_body_intact(mm, dl):
    """read/partner body intact"""
    c, e = mm.read_decklist(dl("Tymna the Weaver\nThrasios, Triton Hero\n\n1 Sol Ring\n"))
    assert sum(e.values()) == 1


def test_read_no_blank_line_falls_back(mm, dl):
    """read/no blank line falls back"""
    c, e = mm.read_decklist(dl("Magda, Brazen Outlaw\n1 Sol Ring\n2 Mountain\n"))
    assert c == ["Magda, Brazen Outlaw"]


def test_read_fallback_body(mm, dl):
    """read/fallback body"""
    c, e = mm.read_decklist(dl("Magda, Brazen Outlaw\n1 Sol Ring\n2 Mountain\n"))
    assert sum(e.values()) == 3


# --- write_deck output contract --------------------------------------
# A delivered .txt once did not contain a swap the message described, and
# was imported to Moxfield in good faith. These asserts must RAISE, not warn.
@pytest.fixture
def good():
    return Counter({f"Card {i}": 1 for i in range(99)})


@pytest.fixture
def short():
    return Counter({f"Card {i}": 1 for i in range(98)})


@pytest.fixture
def quiet(capsys):
    def _quiet(fn):
        result = fn()
        capsys.readouterr()
        return result
    return _quiet


def test_write_deck_valid_100(mm, good, quiet, tmp_path):
    """write_deck/valid 100"""
    assert quiet(lambda: mm.write_deck("Cmdr", good, str(tmp_path / "a.txt"))) == 100


def test_write_deck_rejects_99_cards(mm, short, quiet, tmp_path):
    """write_deck/rejects 99 cards"""
    with pytest.raises(AssertionError):
        quiet(lambda: mm.write_deck("Cmdr", short, str(tmp_path / "b.txt")))


def test_write_deck_rejects_missing_add(mm, good, quiet, tmp_path):
    """write_deck/rejects missing add"""
    with pytest.raises(AssertionError):
        quiet(lambda: mm.write_deck("Cmdr", good, str(tmp_path / "c.txt"),
                                    expect_adds=["Nonexistent Card"]))


def test_write_deck_rejects_surviving_cut(mm, good, quiet, tmp_path):
    """write_deck/rejects surviving cut"""
    with pytest.raises(AssertionError):
        quiet(lambda: mm.write_deck("Cmdr", good, str(tmp_path / "d.txt"),
                                    expect_cuts=["Card 0"]))


MDFC = "Agadeem's Awakening // Agadeem, the Undercrypt"


@pytest.mark.parametrize("held,cut", [
    (MDFC, "Agadeem's Awakening"),
    ("Agadeem's Awakening", MDFC),
    ("Sol Ring", "sol ring"),
], ids=["write/cut by front face of a full name",
        "write/cut by full name of a front face",
        "write/cut in another case"])
def test_a_surviving_cut_is_caught_however_it_is_spelled(mm, short, quiet,
                                                         tmp_path, held, cut):
    """Compared verbatim, a cut spelled another way matched nothing and the
    check PASSED with the card still in the file."""
    short[held] = 1
    with pytest.raises(AssertionError, match="CUT STILL PRESENT"):
        quiet(lambda: mm.write_deck("Cmdr", short, str(tmp_path / "f.txt"),
                                    expect_cuts=[cut]))


def test_an_add_is_found_by_its_front_face(mm, short, quiet, tmp_path):
    """write/add by front face"""
    short[MDFC] = 1
    assert quiet(lambda: mm.write_deck(
        "Cmdr", short, str(tmp_path / "g.txt"),
        expect_adds=["Agadeem's Awakening"])) == 100


def test_write_deck_idempotent(mm, good, quiet, tmp_path):
    """write_deck/idempotent

    Writing twice must not duplicate. A swap script run twice silently
    duplicated a card.
    """
    path = str(tmp_path / "e.txt")
    quiet(lambda: mm.write_deck("Cmdr", good, path))
    assert quiet(lambda: mm.write_deck("Cmdr", good, path)) == 100


# --- and the same contract reached through the CLI flag ---------------
@pytest.mark.parametrize("spec", [
    "Urborg, Tomb of Yawgmoth;Sol Ring",
    "Urborg, Tomb of Yawgmoth;",
], ids=["write/--adds with a comma'd name beside another",
        "write/--adds with a comma'd name alone"])
def test_write_adds_accepts_a_card_name_containing_a_comma(mm, tmp_path, spec):
    """End to end, because the two halves were both fine on their own: --adds
    split on ',' in cli.py, write_deck asserted on whatever names it was
    handed, and neither could see that a name had been halved on the way
    through. 'Urborg, Tomb of Yawgmoth' is in the multicolour fixture, so this
    used to die on `MISSING ADD: Urborg` -- a card the user never typed.

    Both forms are pinned because the second is the one that looks wrong. A
    lone name needs a trailing ';' to switch the separator over, since ';'
    only wins when it is PRESENT; the empty segment it leaves is dropped. That
    is the documented idiom and it is easy to "tidy away", so it is a case.

    Asserted on the exit code and the written file rather than on the flag
    parsing, which test_split_names covers: the failure being guarded is the
    CLI wiring, and the wiring is only visible from outside.
    """
    out = str(tmp_path / "written.txt")
    got = run_cli(mm, deck_args("multi", "write",
                                [f"--out={out}", f"--adds={spec}"]),
                  str(tmp_path))
    assert "[exit" not in got, got
    assert "read back: " in got, got
    with open(out, encoding="utf-8") as f:
        assert any(l.strip() == "1 Urborg, Tomb of Yawgmoth"
                   for l in f), "the add is not in the written deck"


def test_write_cuts_still_checks_a_comma_d_name(mm, tmp_path):
    """write/--cuts on a comma'd name still checks

    The mirror of the case above, and the one that matters more. A cut asserts
    ABSENCE, so a mis-split cut passes VACUOUSLY: neither 'Urborg' nor 'Tomb of
    Yawgmoth' is in the deck, write_deck's `assert not any(...)` holds, and the
    check reports success having verified nothing.

    So this asserts the FAILURE. 'Urborg, Tomb of Yawgmoth' IS in the
    multicolour fixture and `write` does not remove anything, so a cut naming
    it must be caught -- and that is precisely the assertion that goes vacuous
    under the old comma-only split. A passing run here would mean the check had
    stopped checking.

    Without this, split_names(a.cuts) could be reverted on its own and every
    other case in this file would still pass: the wiring is per-flag, and the
    --adds case only exercises the --adds half of it.
    """
    out = str(tmp_path / "cut.txt")
    with pytest.raises(AssertionError, match="CUT STILL PRESENT"):
        run_cli(mm, deck_args("multi", "write", [
            f"--out={out}", "--cuts=Urborg, Tomb of Yawgmoth;"]), str(tmp_path))


# --- write_deck with two commanders -----------------------------------
@pytest.fixture
def two():
    return Counter({f"Card {i}": 1 for i in range(98)})


def test_write_deck_partner_pair_is_100(mm, two, quiet, tmp_path):
    """write_deck/partner pair is 100"""
    assert quiet(lambda: mm.write_deck(["Tymna the Weaver", "Thrasios, Triton Hero"],
                                       two, str(tmp_path / "p.txt"))) == 100


def test_write_deck_partner_round_trips(mm, two, quiet, tmp_path):
    """write_deck/partner round-trips"""
    p = str(tmp_path / "p.txt")
    quiet(lambda: mm.write_deck(["Tymna the Weaver", "Thrasios, Triton Hero"], two, p))
    rc, re_ = mm.read_decklist(p)
    assert rc == ["Tymna the Weaver", "Thrasios, Triton Hero"]


def test_write_deck_partner_body_round_trips(mm, two, quiet, tmp_path):
    """write_deck/partner body round-trips"""
    p = str(tmp_path / "p.txt")
    quiet(lambda: mm.write_deck(["Tymna the Weaver", "Thrasios, Triton Hero"], two, p))
    rc, re_ = mm.read_decklist(p)
    assert sum(re_.values()) == 98


# --- diff_multiset -----------------------------------------------------
# lastUpdatedAtUtc moves on a description edit, so the multiset is the only
# honest test of whether a delta's base is still the base.
def test_diff_only_local(mm):
    """diff/only local"""
    ol, ov, cc = mm.diff_multiset("A", Counter({"Sol Ring": 1, "Island": 9}),
                                  ["A"], Counter({"Sol Ring": 1, "Island": 8,
                                                  "Swamp": 1}))
    assert ol == [("Island", 1)]


def test_diff_only_live(mm):
    """diff/only live"""
    ol, ov, cc = mm.diff_multiset("A", Counter({"Sol Ring": 1, "Island": 9}),
                                  ["A"], Counter({"Sol Ring": 1, "Island": 8,
                                                  "Swamp": 1}))
    assert ov == [("Swamp", 1)]


def test_diff_commander_same(mm):
    """diff/commander same"""
    ol, ov, cc = mm.diff_multiset("A", Counter({"Sol Ring": 1, "Island": 9}),
                                  ["A"], Counter({"Sol Ring": 1, "Island": 8,
                                                  "Swamp": 1}))
    assert cc is None


def test_diff_identical_body(mm):
    """diff/identical body"""
    ol, ov, cc = mm.diff_multiset("A", Counter({"X": 1}), ["B"], Counter({"X": 1}))
    assert (ol, ov) == ([], [])


def test_diff_commander_change_flagged(mm):
    """diff/commander change flagged"""
    ol, ov, cc = mm.diff_multiset("A", Counter({"X": 1}), ["B"], Counter({"X": 1}))
    assert cc == (["A"], ["B"])


# --- diff_multiset: front faces ----------------------------------------
# Measured against a live Moxfield deck that was byte-for-byte the delivered
# list. All four reported "differences" were the same three cards written two
# ways -- Moxfield returns the full `A // B` form, the file carries the front
# face -- and `diff` is the step the output contract names as the confirmation
# before anything is built on a change. A confirmation that cries wolf on
# every DFC list is one the reader learns to skim.
DFC = "Esper Origins // Summon: Esper Maduin"
ADVENTURE = "Ishgard, the Holy See // Faith & Grief"


def test_diff_a_dfc_written_two_ways_is_not_a_difference(mm):
    """diff/DFC spelled two ways is one card"""
    ol, ov, cc = mm.diff_multiset(
        "A", Counter({"Esper Origins": 1, "Island": 9}),
        ["A"], Counter({DFC: 1, "Island": 9}))
    assert (ol, ov, cc) == ([], [], None)


def test_diff_an_adventure_written_two_ways_is_not_a_difference(mm):
    """diff/adventure spelled two ways is one card"""
    ol, ov, cc = mm.diff_multiset(
        "A", Counter({"Ishgard, the Holy See": 1}),
        ["A"], Counter({ADVENTURE: 1}))
    assert (ol, ov, cc) == ([], [], None)


def test_diff_a_dfc_commander_written_two_ways_is_not_a_change(mm):
    """diff/DFC commander spelled two ways is the same commander

    The commander is the one row a reader cannot dismiss: `COMMANDER DIFFERS`
    on a deck whose commander did not change reads as a delta applied to the
    wrong list.
    """
    ol, ov, cc = mm.diff_multiset(
        "Terra, Magical Adept", Counter({"Island": 1}),
        ["Terra, Magical Adept // Esper Terra"], Counter({"Island": 1}))
    assert cc is None


def test_diff_still_reports_a_real_difference_under_a_dfc_name(mm):
    """diff/a real difference survives front-facing

    The normalisation must not swallow differences as well as spellings: this
    is the same shape as the case above, one copy short on the live side.
    """
    ol, ov, cc = mm.diff_multiset(
        "A", Counter({"Esper Origins": 2}),
        ["A"], Counter({DFC: 1}))
    assert (ol, ov) == ([("Esper Origins", 1)], [])


def test_diff_reports_each_sides_own_spelling(mm):
    """diff/rows print the fullest spelling of the side they came from

    A row names a card the reader will look up -- in their file, or on
    Moxfield -- so it has to be written the way that side writes it.
    """
    ol, ov, cc = mm.diff_multiset(
        "A", Counter({"Ishgard, the Holy See": 1}),
        ["A"], Counter({DFC: 1}))
    assert ol == [("Ishgard, the Holy See", 1)]
    assert ov == [(DFC, 1)]


def test_diff_a_list_holding_both_spellings_prints_the_full_one(mm):
    """diff/both spellings on one side collapse under the full name

    A list really can carry the same card under both spellings -- a hand-added
    line beside one `write` emitted -- and that is two copies of one card, not
    two cards. The row has to say so under a name the reader can search for,
    and the front face is a PREFIX of the full name, so taking whichever was
    seen first takes the short one every time. That is the exact spelling
    their file does not hold.
    """
    ol, ov, cc = mm.diff_multiset(
        "A", Counter({"Esper Origins": 1, DFC: 1}), ["A"], Counter())
    assert ol == [(DFC, 2)]


# --- verify and write, over a real list --------------------------------
def _multi(tmp_path, old="", new="", tail=""):
    with open(os.path.join(FIXTURES, "multi.txt"), encoding="utf-8") as f:
        text = f.read()
    path = tmp_path / "deck.txt"
    path.write_text((text.replace(old, new) if old else text) + tail,
                    encoding="utf-8")
    return [str(path), f"--cache={os.path.join(FIXTURES, 'multi.scry.json')}"]


def test_verify_flags_a_second_copy(mm, tmp_path):
    """100 cards, all legal, two of them Sol Ring: this read as a sound deck."""
    argv = _multi(tmp_path, "1 Negate\n", "1 Sol Ring\n")
    out = run_cli(mm, ["verify", *argv], str(tmp_path))
    assert "*** TOO MANY COPIES: Sol Ring (2, limit 1) ***" in out


def test_verify_says_nothing_about_basics(mm, tmp_path):
    out = run_cli(mm, ["verify", *_multi(tmp_path)], str(tmp_path))
    assert "COPIES" not in out


def test_write_keeps_the_decision_notes(mm, tmp_path):
    note = "# CUT: Mana Crypt -- too fast for this table"
    argv = _multi(tmp_path, tail=f"# just a comment\n{note}\n")
    new = tmp_path / "new.txt"
    out = run_cli(mm, ["write", *argv, f"--out={new}"], str(tmp_path))
    assert "kept 1 CUT/TRAP/DEFER note\n" in out
    assert new.read_text(encoding="utf-8").endswith(f"\n\n{note}\n")
    assert mm.read_decklist(str(new)) == mm.read_decklist(argv[0])
    # Written over itself, the notes are read before the file is replaced.
    run_cli(mm, ["write", *argv, f"--out={argv[0]}"], str(tmp_path))
    assert note in (tmp_path / "deck.txt").read_text(encoding="utf-8")
