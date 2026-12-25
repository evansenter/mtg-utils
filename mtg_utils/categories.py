"""What a deck's cards DO, by Scryfall's community tags. Computes, no printing.

Tags and never a text search: throwaway text searches missed Toxic Deluge and
Massacre Wurm as board wipes and counted Enlightened Tutor as enchantment
removal.
"""
from mtg_utils.cards import is_front_land

# label -> (tags counted, tags taken away, tags that win a card back). Each tag
# stands for everything under it in Scryfall's tree.
#
# Ramp spells are tagged as tutors because they search for a land. Counted, they
# would hide the loss of every real tutor in a green deck. Nearly every edict is
# also tagged as spot removal, but it does not let you pick the creature, and it
# has a row of its own.
CATEGORIES = {
    "ramp": (("ramp",), (), ()),
    "card draw": (("draw",), (), ()),
    "targeted removal": (("spot-removal",), ("removal-sacrifice",), ()),
    "edicts": (("removal-sacrifice",), (), ()),
    "board wipes": (("sweeper",), (), ()),
    "artifact/enchantment removal": (
        ("removal-artifact", "removal-enchantment"), (), ()),
    "graveyard hate": (("hate-graveyard",), (), ()),
    "counterspells": (("counterspell",), (), ()),
    "protection": (("protection",), (), ()),
    "tutors": (("tutor",), ("tutor-land",),
               ("tutor-card", "tutor-creature", "tutor-artifact",
                "tutor-enchantment", "tutor-instant", "tutor-sorcery",
                "tutor-planeswalker", "tutor-permanent", "tutor-legendary",
                "tutor-nonland", "tutor-mv")),
    "recursion": (("recursion",), (), ()),
}


def category_ids(tags):
    """Scryfall's tag rows -> {label: set of oracle ids}.

    A tag this file names that Scryfall no longer has is an error. Skipped, its
    category would read 0 for every deck.
    """
    by_id = {t["id"]: t for t in tags}
    by_slug = {t["slug"]: t for t in tags}

    def tree(slugs):
        ids, seen, todo = set(), set(), []
        for s in slugs:
            if s not in by_slug:
                raise SystemExit(f"Scryfall has no {s!r} tag any more; fix "
                                 f"CATEGORIES in mtg_utils/categories.py")
            todo.append(by_slug[s]["id"])
        while todo:
            i = todo.pop()
            if i in seen or i not in by_id:
                continue
            seen.add(i)
            ids |= {x["oracle_id"] for x in by_id[i]["taggings"]}
            todo += by_id[i]["child_ids"]
        return ids
    return {label: tree(have) - (tree(drop) - tree(keep))
            for label, (have, drop, keep) in CATEGORIES.items()}


def _oracle_id(c):
    # A reversible card carries it on each face and not on the card.
    return c.get("oracle_id") or next(
        (f["oracle_id"] for f in c.get("card_faces") or []
         if f.get("oracle_id")), None)


def deck_categories(entries, scry, ids):
    """{"in": {label: {name: copies}}, "none": [names]}, lands left out.

    `entries` is the library, so the commander is in no category: it cannot be
    swapped out, and EDHREC's average deck lists it apart too. `none` is every
    other card, which is how a card too new to be tagged shows up.
    """
    got, none = {label: {} for label in ids}, []
    for n, q in entries.items():
        c = scry.get(n.lower())
        if c and is_front_land(c):
            continue
        oid = _oracle_id(c) if c else None
        labels = [label for label, have in ids.items() if oid in have]
        for label in labels:
            got[label][n] = q
        if not labels:
            none.append(n)
    return {"in": got, "none": sorted(none)}


def category_changes(before, after):
    """One row per category: counts, the cards it has fewer or more copies of,
    and `lost`, which is "none left", "halved" or None."""
    rows = []
    for label, now in after["in"].items():
        was = before["in"][label]
        b, a = sum(was.values()), sum(now.values())
        rows.append({
            "label": label, "before": b, "after": a,
            "out": sorted(n for n in was if now.get(n, 0) < was[n]),
            "in": sorted(n for n in now if was.get(n, 0) < now[n]),
            "lost": ("none left" if b and not a
                     else "halved" if a < b and 2 * a <= b else None)})
    return rows
