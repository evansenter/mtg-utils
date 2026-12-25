"""The full deck pass: what it reads and what fails it. Printing and fetching
live in report/deck_pass.py."""
import os
import re
from collections import Counter

from mtg_utils.cards import faces, front, front_name
from mtg_utils.decklist import DECISION, as_cmdrs, by_front_face
from mtg_utils.formats import spec as format_spec


def parse_plan(path):
    """[(deck path, [(cut, add), ...]), ...] from a plan file.

        [muldrotha.txt]
        Negate -> Spore Frog

    One swap per line, so a comma in a card name needs no separator rule.
    Deck paths are relative to the plan. Every problem stops the run by line
    number: a line skipped quietly is a swap nobody notices was not made.
    """
    decks, seen = [], {}
    base = os.path.dirname(path)
    with open(path, encoding="utf-8-sig") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            where = f"{path} line {n}"
            if line.startswith("[") and line.endswith("]"):
                deck = os.path.join(base, line[1:-1].strip())
                if not os.path.isfile(deck):
                    raise SystemExit(f"{where}: no decklist at {deck}")
                real = os.path.realpath(deck)
                if real in seen:
                    raise SystemExit(f"{where}: {line} is already on line "
                                     f"{seen[real]}. Put its swaps together.")
                seen[real] = n
                decks.append((deck, []))
                continue
            cut, arrow, add = (x.strip() for x in line.partition("->"))
            if not cut or not add or "->" in add:
                raise SystemExit(f"{where}: cannot read {line!r} as "
                                 f"'[deck.txt]' or 'Cut -> Add'")
            if not decks:
                raise SystemExit(f"{where}: a swap before any [deck.txt] line")
            decks[-1][1].append((cut, add))
    if not decks:
        raise SystemExit(f"{path}: no [deck.txt] line, so nothing to check")
    return decks


# "A deck can have any number of cards named Rat Colony." / "... up to seven
# cards named Seven Dwarves." The two wordings on Scryfall, 2026-12-25.
COPY_RULE = re.compile(
    r"a deck can have (?:any number of|up to (\w+)) cards named")
_NUMBERS = {w: i for i, w in enumerate(
    "two three four five six seven eight nine ten eleven twelve".split(), 2)}


def copy_limit(card):
    """How many copies one deck may hold, None for no limit."""
    if "Basic" in (front(card, "type_line") or ""):
        return None
    for f in faces(card):
        m = COPY_RULE.search((f.get("oracle_text") or "").lower())
        if m:
            return _NUMBERS.get(m.group(1), 1) if m.group(1) else None
    return 1


def too_many_copies(cmdr, entries, scry):
    """[(name, copies, limit)], the commander counted with the deck."""
    copies, label = by_front_face(
        Counter(as_cmdrs(cmdr)) + Counter(entries))
    out = []
    for key, n in sorted(copies.items()):
        card = scry.get(label[key].lower()) or scry.get(key)
        limit = copy_limit(card) if card else 1
        if limit is not None and n > limit:
            out.append((label[key], n, limit))
    return out


def pass_failures(v, copies, size, fmt=None, bracket=None):
    """Every broken rule in a `verify` result, as lines. [] is a pass."""
    out = []
    if v["total"] != size:
        out.append(f"{v['total']} cards, should be {size}")
    out += [f"{n} copies of {name}, limit {limit}"
            for name, n, limit in copies]
    label = format_spec(fmt)["label"]
    for name, why in v["illegal"]:
        out.append(f"{name}: not found on Scryfall" if why == "NOT FOUND"
                   else f"{name}: {why.replace('_', ' ')} in {label}")
    out += [f"{name}: outside the commander's colours ({ci})"
            for name, ci in v["ci_violations"]]
    if bracket and v["bracket_floor"] and v["bracket_floor"] > bracket:
        out.append(f"bracket {v['bracket_floor']} by Game Changers and fast "
                   f"mana, over the {bracket} asked for")
    return out


def _combos(results):
    """{variant: 'A + B'} for the combos already in a deck."""
    out = {}
    for c in results.get("included", []):
        pieces = [u["card"]["name"] for u in c.get("uses", [])]
        pieces += [t["template"]["name"] for t in c.get("requires", [])]
        out[c.get("id") or tuple(sorted(pieces))] = " + ".join(pieces)
    return out


def combo_changes(before, after):
    """Two Spellbook answers as counts, plus the combos gained and lost."""
    b, a = _combos(before), _combos(after)
    return {"before": len(b), "after": len(a),
            "gained": sorted(a[k] for k in a.keys() - b.keys()),
            "lost": sorted(b[k] for k in b.keys() - a.keys())}


def decision_lines(path):
    """The CUT / TRAP / DEFER notes in a decklist, as written."""
    with open(path, encoding="utf-8") as f:
        return [l.strip() for l in f if DECISION.match(l.strip())]


def same_deck(cmdr, entries, other_cmdr, other_entries):
    key = lambda n: front_name(n).lower()
    return ([key(c) for c in as_cmdrs(cmdr)] == [key(c) for c in other_cmdr]
            and by_front_face(entries)[0] == by_front_face(other_entries)[0])
