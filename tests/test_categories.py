"""Category counts: which cards land where, and what `pass` says about it.

`oracle_tags.jsonl` is a cut of Scryfall's real tag file, so the tree the counts
walk is the real one.
"""
import gzip
import json
import os
import subprocess
from collections import Counter

import pytest

from conftest import FIXTURES
from mtg_utils.categories import (category_changes, category_ids,
                                  deck_categories)
from mtg_utils.sources import tags as tags_mod
from mtg_utils.sources.edhrec import edhrec_average
from mtg_utils.sources.tags import MAX_AGE_DAYS, tag_fetch


@pytest.fixture(scope="module")
def rows():
    with open(os.path.join(FIXTURES, "oracle_tags.jsonl"), encoding="utf-8") as f:
        return [json.loads(l) for l in f]


@pytest.fixture(scope="module")
def ids(rows):
    return category_ids(rows)


@pytest.fixture(scope="module")
def scry():
    with open(os.path.join(FIXTURES, "categories.scry.json"),
              encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("name,want", [
    # The four that text searches missed, and the one they got wrong.
    ("Toxic Deluge", ["board wipes"]),
    ("Massacre Wurm", ["board wipes"]),
    ("Chandra's Ignition", ["board wipes"]),
    ("Force of Vigor", ["targeted removal", "artifact/enchantment removal"]),
    ("Enlightened Tutor", ["tutors"]),
    ("Swords to Plowshares", ["targeted removal"]),
    ("Diabolic Edict", ["edicts"]),
    ("Rest in Peace", ["graveyard hate"]),
    # Finds only a land, so it is ramp and not a tutor.
    ("Cultivate", ["ramp"]),
    # Finds a land or a creature, so it is both.
    ("Archdruid's Charm", ["ramp", "targeted removal",
                           "artifact/enchantment removal", "tutors"]),
    # Lands, whatever they are tagged.
    ("Polluted Delta", []),
    ("Bojuka Bog", []),
    # A spell with a land on the back is a spell.
    ("Bala Ged Recovery", ["recursion"]),
])
def test_a_card_lands_in_the_right_categories(ids, scry, name, want):
    got = deck_categories({name: 1}, scry, ids)
    assert [label for label, cards in got["in"].items() if cards] == want
    assert got["none"] == []


def test_a_card_nobody_has_tagged_is_named(ids):
    new = {"new card": {"type_line": "Instant", "oracle_id": "not-tagged-yet"}}
    assert deck_categories({"New Card": 1}, new, ids)["none"] == ["New Card"]


def test_a_reversible_card_is_read_off_its_face(ids, scry):
    c = {"type_line": "Sorcery", "card_faces": [
        {"oracle_id": scry["toxic deluge"]["oracle_id"]}]}
    got = deck_categories({"X": 1}, {"x": c}, ids)
    assert got["in"]["board wipes"] == {"X": 1}


def test_a_tag_scryfall_dropped_stops_the_count(rows):
    """Skipped, it would read as 0 board wipes in every deck."""
    with pytest.raises(SystemExit, match="sweeper"):
        category_ids([r for r in rows if r["slug"] != "sweeper"])


def _deck(**cards):
    return {"in": {"wipes": cards}, "none": []}


@pytest.mark.parametrize("was,now,lost", [
    ({"A": 1}, {}, "none left"),
    ({"A": 1, "B": 1}, {"A": 1}, "halved"),
    ({"A": 1, "B": 1, "C": 1}, {"A": 1}, "halved"),
    ({"A": 1, "B": 1, "C": 1}, {"A": 1, "B": 1}, None),
    ({"A": 4}, {"A": 2}, "halved"),
    ({"A": 1}, {"B": 1}, None),
    ({}, {}, None),
    ({}, {"A": 1}, None),
])
def test_what_counts_as_a_loss(was, now, lost):
    (row,) = category_changes(_deck(**was), _deck(**now))
    assert row["lost"] == lost
    assert row["out"] == sorted(Counter(was) - Counter(now))
    assert row["in"] == sorted(Counter(now) - Counter(was))


# --- the tag file ------------------------------------------------------
@pytest.fixture
def served(rows, monkeypatch):
    """Scryfall answering with the fixture; set `up` to False to break it."""
    state = {"up": True, "asked": 0}
    body = gzip.compress("\n".join(json.dumps(r) for r in rows).encode())
    index = json.dumps({"updated_at": "2026-12-25T10:00:34.732+00:00",
                        "jsonl_download_uri": "https://x/tags.gz"}).encode()

    def curl(cmd, **kw):
        state["asked"] += 1
        out = body if cmd[-1].endswith(".gz") else index
        return subprocess.CompletedProcess(cmd, 0 if state["up"] else 22,
                                           out if state["up"] else b"")
    monkeypatch.setattr(subprocess, "run", curl)
    monkeypatch.setattr(tags_mod.time, "sleep", lambda s: None)
    return state


def test_the_tags_are_downloaded_once_a_month(served, ids, tmp_path):
    cache, day = str(tmp_path / "tags.json"), 86400
    assert tag_fetch(cache, now=0) == ("2026-12-25", ids, None)
    assert served["asked"] == 2
    assert tag_fetch(cache, now=MAX_AGE_DAYS * day) == ("2026-12-25", ids, None)
    assert served["asked"] == 2
    tag_fetch(cache, now=MAX_AGE_DAYS * day + 1)
    assert served["asked"] == 4


def test_an_old_copy_is_used_when_scryfall_is_down(served, ids, tmp_path):
    cache = str(tmp_path / "tags.json")
    tag_fetch(cache, now=0)
    served["up"] = False
    assert tag_fetch(cache, now=10 ** 9) == (
        "2026-12-25", ids, "using the tags of 2026-12-25: Scryfall's tag file "
        "did not download")
    with pytest.raises(SystemExit, match="did not download"):
        tag_fetch(str(tmp_path / "none.json"))


def test_a_renamed_tag_is_reported_even_with_an_old_copy(served, rows, ids,
                                                         tmp_path, monkeypatch):
    """Taken for a failed download, it was never reported again."""
    cache = str(tmp_path / "tags.json")
    tag_fetch(cache, now=0)
    monkeypatch.setattr(tags_mod, "_get", lambda url: (
        gzip.compress("\n".join(json.dumps(r) for r in rows
                                if r["slug"] != "sweeper").encode())
        if url.endswith(".gz") else
        b'{"updated_at": "2027-02-01", "jsonl_download_uri": "x.gz"}'))
    date, got, problem = tag_fetch(cache, now=10 ** 9)
    assert (date, got) == ("2026-12-25", ids)
    assert "no 'sweeper' tag any more" in problem


@pytest.mark.parametrize("body", [
    gzip.compress(b"{}")[:12], b"<html>", gzip.compress(b"")[:10] + b"\xff" * 9],
    ids=["cut short", "not gzip", "damaged"])
def test_a_damaged_download_is_reported(monkeypatch, body):
    monkeypatch.setattr(tags_mod, "_get", lambda url: (
        body if url.endswith(".gz") else
        b'{"updated_at": "2027-02-01", "jsonl_download_uri": "x.gz"}'))
    with pytest.raises(SystemExit, match="could not be read"):
        tag_fetch()


def test_a_cache_that_cannot_be_opened_is_not_fatal(served, ids, tmp_path):
    date, got, problem = tag_fetch(str(tmp_path))
    assert (date, got) == ("2026-12-25", ids)
    assert problem.startswith("could not save the tags: ")


def test_tags_that_cannot_be_saved_are_still_used(served, ids, tmp_path):
    date, got, problem = tag_fetch(str(tmp_path / "missing" / "tags.json"))
    assert (date, got) == ("2026-12-25", ids)
    assert problem.startswith("could not save the tags: ")


@pytest.mark.parametrize("spoil", [
    lambda d: json.dumps({**d, "spec": {}}), lambda d: "{", lambda d: "[]",
    lambda d: json.dumps({"spec": d["spec"], "ids": d["ids"]}),
    lambda d: json.dumps({**d, "ids": {}})],
    ids=["other categories", "cut short", "not ours", "no date", "no ids"])
def test_a_cache_that_does_not_fit_is_replaced(served, ids, tmp_path, spoil):
    cache = tmp_path / "tags.json"
    tag_fetch(str(cache), now=0)
    cache.write_text(spoil(json.loads(cache.read_text())))
    assert tag_fetch(str(cache), now=0) == ("2026-12-25", ids, None)
    assert served["asked"] == 4


# --- EDHREC's average deck ---------------------------------------------
def test_the_average_deck_is_read_by_copies(tmp_path):
    cache = tmp_path / "rec.json"
    cache.write_text(json.dumps({"average-decks/muldrotha-the-gravetide": {
        "deck": {"commander": ["Muldrotha, the Gravetide"],
                 "cards": {"Artifact": [["Sol Ring", 1]],
                           "Land": [["Forest", 6]]}}}}))
    assert (edhrec_average(["Muldrotha, the Gravetide"], str(cache))
            == Counter({"Sol Ring": 1, "Forest": 6}))


def test_no_average_deck_is_none(tmp_path):
    cache = tmp_path / "rec.json"
    cache.write_text(json.dumps({"average-decks/x": {"container": {}}}))
    assert edhrec_average("X", str(cache)) is None
