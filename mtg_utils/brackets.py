"""The official Commander brackets, as far as a decklist can decide them.

Card counts set a FLOOR and nothing more. Mass land denial, two-card combos
and the intent to take extra turns also move a deck up, and none of them can
be read off a list, so the printer says they were not checked.

Source: magic.wizards.com, "Commander Brackets Beta Update - December 14,
2026". Scryfall's `game_changer` flag carries the Game Changers list but not
its categories, so Permanent Fast Mana is copied here. So are the cards that
update added and removed, because a Scryfall cache is never refreshed and one
from before the date still has the old flags. Update all of it together with
RULES_DATE; the next announcement is due 2027-03-08.
"""
from mtg_utils.cards import front_name

RULES_DATE = "2026-12-14"

FAST_MANA = frozenset(n.lower() for n in (
    "Ancient Tomb", "Chrome Mox", "Gaea's Cradle", "Gemstone Caverns",
    "Grim Monolith", "Lion's Eye Diamond", "Mana Vault", "Mishra's Workshop",
    "Mox Amber", "Mox Diamond", "Mox Opal", "Serra's Sanctum"))

ADDED = frozenset(n.lower() for n in (
    "Demonic Consultation", "Displacer Kitten", "Entomb", "Gemstone Caverns",
    "Griselbrand", "Mana Drain", "Mox Amber", "Mox Opal", "Sylvan Primordial",
    "Tainted Pact"))
REMOVED = frozenset(n.lower() for n in (
    "Biorhythm", "Coalition Victory", "Consecrated Sphinx", "Panoptic Mirror"))

# bracket -> (most Game Changers, most of those that are fast mana)
LIMITS = {1: (0, 0), 2: (0, 0), 3: (3, 0), 4: (6, 3)}
TOP = 5


def is_fast_mana(name):
    return front_name(name).lower() in FAST_MANA


def game_changer(name, flagged):
    """(counts today, the cached flag is out of date) for one card."""
    key = front_name(name).lower()
    now = (flagged or key in ADDED or key in FAST_MANA) and key not in REMOVED
    return now, now != bool(flagged)


def bracket_floor(game_changers, fast_mana):
    """The lowest bracket whose card limits this many cards fit inside."""
    return next((b for b, (gc, fast) in sorted(LIMITS.items())
                 if game_changers <= gc and fast_mana <= fast), TOP)
