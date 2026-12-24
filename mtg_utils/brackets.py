"""The official Commander brackets, as far as a decklist can decide them.

Card counts set a FLOOR and nothing more. Mass land denial, two-card combos
and the intent to take extra turns also move a deck up, and none of them can
be read off a list, so the printer says they were not checked.

Source: magic.wizards.com, "Commander Brackets Beta Update - December 14,
2026". Scryfall's `game_changer` flag carries the Game Changers list but not
its categories, so Permanent Fast Mana is copied here. Update RULES_DATE with
it; the next announcement is due 2027-03-08.
"""
from mtg_utils.cards import front_name

RULES_DATE = "2026-12-14"

FAST_MANA = frozenset(n.lower() for n in (
    "Ancient Tomb", "Chrome Mox", "Gaea's Cradle", "Gemstone Caverns",
    "Grim Monolith", "Lion's Eye Diamond", "Mana Vault", "Mishra's Workshop",
    "Mox Amber", "Mox Diamond", "Mox Opal", "Serra's Sanctum"))

# bracket -> (most Game Changers, most of those that are fast mana)
LIMITS = {1: (0, 0), 2: (0, 0), 3: (3, 0), 4: (6, 3)}
TOP = 5


def is_fast_mana(name):
    return front_name(name).lower() in FAST_MANA


def bracket_floor(game_changers, fast_mana):
    """The lowest bracket whose card limits this many cards fit inside."""
    return next((b for b, (gc, fast) in sorted(LIMITS.items())
                 if game_changers <= gc and fast_mana <= fast), TOP)
