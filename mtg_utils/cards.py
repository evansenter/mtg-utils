"""Card plumbing: faces, DFC handling, tapped classification, mana production."""
import re

COLOURS = "WUBRG"


# Colourless is a real mana type a source can produce AND a real pip a cost can
# demand ({C} on Thought-Knot Seer). Filtering produced_mana to WUBRG alone made
# Ancient Tomb and Sol Ring look like they produced nothing a cost could want.
MANA_SYMBOLS = COLOURS + "C"


BASIC_TYPE_COLOUR = {"plains": "W", "island": "U", "swamp": "B",
                     "mountain": "R", "forest": "G"}


# "enters tapped" markers that are NOT a real cost in a four-player game, or
# that depend on a board state you usually control. Reported separately from
# the truly-tapped count.
CONDITIONAL_TAP_MARKERS = (
    "unless you have two or more opponents",   # battlebond
    "unless you control two or fewer other",   # fastland
    "unless you control a",                    # checkland / Mines of Moria
    "unless you control an",                   # The Lonely Mountain
    "unless you control two or more other",
)


# The life figure VARIES and must never be hard-coded. "you may pay 2 life" was
# the shockland's number standing in for the whole class, so The Black Gate
# ("you may pay 3 life") fell through to TRULY TAPPED -- a wrong verdict that
# looked right, and it shipped in a calibration table. The 15 MDFC land backs
# that pay 3 were misclassified the same way. That is not every MDFC: the other
# 35 commander-legal land backs carry no life clause and really do enter tapped.
CONDITIONAL_TAP_PATTERNS = (
    r"you may pay \d+ life",
    r"unless you pay \d+ life",
)


WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


# The FIFTH "enters tapped" class, and the mirror image of every marker above:
# untapped EARLY and tapped LATE.
#
#   Starting Town  "This land enters tapped unless it's your first, second,
#                   or third turn of the game."
#
# Nothing in CONDITIONAL_TAP_MARKERS matches that, so it fell through to TRULY
# TAPPED -- which understates the deck, and understates it hardest in the
# early turns where a tapped land actually costs something. It is also not
# fixable by adding the string to the marker tuple: that would report the land
# as never tapped, which is wrong in the other direction from turn four
# onward. The class needs a turn, so the classifier returns one.
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
            "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}
# The clause lists the turns on which the land enters UNTAPPED, so the answer
# is one past the LAST of them. Anchored on "turn of the game" so it cannot
# match "unless it's your turn" or any other conditional that happens to name
# an ordinal.
TURN_TAP = re.compile(r"unless it'?s your ([^.]*?) turn of the game")


# ============================================================ card plumbing
def faces(card):
    return card.get("card_faces") or [card]


def land_face(card):
    for f in faces(card):
        if "Land" in f.get("type_line", card.get("type_line", "")):
            return f
    if "Land" in card.get("type_line", "").split("//")[0]:
        return card
    return None


def front_name(name):
    """A card NAME reduced to its front face: 'A // B' -> 'A'.

    `front()` takes a Scryfall card object. This takes the string, which is
    what a decklist, a ManaBox export and every external ranking source hand
    you, and it is the join key between them — they do not agree on the
    convention:

        decklist   "Agadeem's Awakening // Agadeem, the Undercrypt"
        EDHREC     "Agadeem's Awakening"                    front face only
        Spellbook  "Sink into Stupor // Soporific Springs"   full name

    so a comparison written against one source is wrong against another.
    Reducing both sides is the only thing that works, and doing it by hand at
    each call site is how a card sitting in the deck got reported as missing.
    That bug is the reason this lives in cards.py rather than in whichever
    module noticed it last.

    Does not lower-case: some callers key a cache, some build an API
    identifier that wants the real capitalisation. Say `.lower()` where you
    mean it.
    """
    return (name or "").split(" // ")[0].strip()


def front(card, key, default=None):
    if card.get(key) is not None:
        return card[key]
    fs = card.get("card_faces") or []
    return fs[0].get(key, default) if fs else default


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


def is_front_land(card):
    return "Land" in card["type_line"].split("//")[0]


def has_land_back(card):
    return (not is_front_land(card)) and land_face(card) is not None


def tapped_from_turn(txt):
    """The first turn this land enters TAPPED, or None if it has no such clause.

    "unless it's your first, second, or third turn of the game" names the
    turns it enters UNTAPPED, so the answer is one past the last of them: 4.

    The LAST ordinal in the clause, not the first and not the count of them.
    A card worded "unless it's your first or second turn" is a 3 and a card
    worded "unless it's your third turn" -- which nothing prints today -- is a
    4; counting the words would answer 3 for the second one.
    """
    m = TURN_TAP.search(txt or "")
    if not m:
        return None
    turns = [ORDINALS[w] for w in re.findall(r"[a-z]+", m.group(1))
             if w in ORDINALS]
    return max(turns) + 1 if turns else None


def enters_tapped_turn(face, card=None):
    """(tapped, conditional-marker, first-tapped-turn) for a land face.

    Three outcomes, not two, and the third is a real printed class rather than
    a generalisation for its own sake:

        (False, None, None)      never tapped
        (False, "<marker>", None) tapped unless a condition you usually meet
        (True, None, None)       truly tapped
        (True, None, 4)          untapped on turns 1-3, tapped from turn 4

    The turn is what makes the last one representable at all. Both models know
    which turn they are asking about, so honouring it is cheap -- and the two
    alternatives are wrong in opposite directions: TRULY TAPPED understates
    the early turns where a tapped land costs the most, and a conditional
    marker would report the land as untapped on turn seven.
    """
    txt = (face.get("oracle_text") or "").lower()
    if "enters tapped" not in txt and "enters the battlefield tapped" not in txt:
        return False, None, None
    # Collect EVERY matching marker, literal and pattern, then return the
    # longest as the evidence string. Longest-wins is load-bearing twice over:
    # "unless you control a" is a PREFIX of "unless you control an", so tuple
    # order alone made The Lonely Mountain report the wrong matched text, and
    # the life-payment patterns must report the text they actually matched
    # ("you may pay 3 life") rather than a canned constant.
    hits = [m for m in CONDITIONAL_TAP_MARKERS if m in txt]
    for pat in CONDITIONAL_TAP_PATTERNS:
        hits += re.findall(pat, txt)
    if hits:
        return False, max(hits, key=len), None
    # Tested AFTER the markers, so a card carrying both is read as
    # conditional. No printed card carries both; the order is written down
    # rather than left to whichever branch came first, the same way
    # triggered_mana's phase-before-event order is.
    return True, None, tapped_from_turn(txt)


def enters_tapped(face, card=None):
    """(tapped, conditional-marker). The two-value form, kept verbatim.

    `card` is unused and kept optional: every call site passes one, and
    mtg_utils re-exports this, so dropping the parameter would break any
    script that still calls enters_tapped(face, card).

    A turn-conditional land answers (True, None) here -- tapped, with no
    marker -- which is exactly what it answered before the third class
    existed. Callers that must not lose the turn use enters_tapped_turn; this
    one is kept so a caller that never knew about it is not silently told the
    land is never tapped.
    """
    tapped, cond, _from = enters_tapped_turn(face, card)
    return tapped, cond


# "unless you control a Mountain or a Forest" -- a condition naming nothing but
# basic land types, which is the one kind a decklist can rule out for certain.
_BASIC_TYPES = "|".join(BASIC_TYPE_COLOUR)
TYPE_CONDITION = re.compile(
    rf"unless you control an? ({_BASIC_TYPES})(?: or an? ({_BASIC_TYPES}))?\.")


# Any card, land or not, that can hand a land a type its type line lacks:
# Dryad of the Ilysian Grove, Realmwright, Multiversal Passage.
GRANTS_TYPE = re.compile(r"every basic land type|choose a basic land type")

# The same for one named type: "Each land is a Swamp" (Urborg), "Lands you
# control are Swamps" (Swampbenders), "Nonbasic lands are Mountains" (Blood
# Moon). Not "If that land is a Mountain", which asks and grants nothing.
GRANTS_NAMED_TYPE = (r"(?<!if that )\blands? (?:you control )?(?:is|are) "
                     r"(?:an? )?(?:\w+, )*(?:and )?(?:{})s?\b")


def never_untapped(face, name, deck_names, scry):
    """True when nothing else in the deck supplies a type this land asks for.

    Mistrise Village in a mono-blue deck always enters tapped, and reading the
    wording alone called it conditional, which both models score as untapped.
    A deck with even one such card keeps the conditional reading: how often it
    is in play is not priced, the same as any checkland.
    """
    m = TYPE_CONDITION.search((face.get("oracle_text") or "").lower())
    if not m:
        return False
    wanted = [t for t in m.groups() if t]
    grants = re.compile(GRANTS_NAMED_TYPE.format("|".join(wanted)))
    for other in deck_names:
        card = scry.get(other.lower())
        if not card or other.lower() == name.lower():
            continue
        texts = [(f.get("oracle_text") or "").lower() for f in faces(card)]
        if any(GRANTS_TYPE.search(t) or grants.search(t) for t in texts):
            return False
        lf = land_face(card)
        if not lf:
            continue
        types = (lf.get("type_line") or "").lower()
        if any(t in types for t in wanted):
            return False
    return True


def fetch_targets(txt):
    out = set()
    if "search your library for a" not in txt:
        return out
    for t, c in BASIC_TYPE_COLOUR.items():
        if t in txt:
            out.add(c)
    if not out and "basic land card" in txt:      # Prismatic Vista
        out = set(BASIC_TYPE_COLOUR.values())
    return out


# Three wordings name what a fetch can find, and the word "basic" is what
# separates them:
#
#   Verdant Catacombs   "...for a Swamp or Forest card"         finds Bayou
#   Evolving Wilds      "...for a basic land card"              does not
#   Riveteers Overlook  "...for a basic Swamp, Mountain, or
#                        Forest card"                           does not
#
# The third names types AND wants a basic, so testing for "basic land card"
# alone would leave the whole Streets of New Capenna cycle finding duals.
FETCH_BASIC = "search your library for a basic "


def fetches_basic(txt):
    """True when the land this text fetches has to be a basic."""
    return FETCH_BASIC in txt


def is_basic(face):
    """True for a basic land, snow-covered ones included.

    Read as a word of the type line, not a prefix: Snow-Covered Swamp is a
    "Basic Snow Land", which "Basic Land" does not match.
    """
    return "Basic" in face.get("type_line", "").split()


# The land a fetch clause finds can arrive TAPPED, and the wording is the only
# thing that says so. Two phrasings are printed:
#
#   Verdant Catacombs  "...put it onto the battlefield, then shuffle."
#   Evolving Wilds     "...put it onto the battlefield tapped, then shuffle."
#   Terminal Moraine   "...put that card onto the battlefield tapped, ..."
#
# so the pronoun varies and the word after "battlefield" does not.
FETCH_TAPPED = "onto the battlefield tapped"


def fetches_tapped(txt):
    """True when the land this text fetches arrives tapped.

    A gate on the wording, nothing more: it says what the FETCH does, not what
    the fetcher is worth. Terminal Moraine carries the clause and is an
    ordinary untapped land. Ask is_tapped_fetcher, which reads both halves.
    """
    return FETCH_TAPPED in txt


def is_tapped_fetcher(face, card=None):
    """A land that makes no mana of its own and hands you a TAPPED land.

    Evolving Wilds and Terramorphic Expanse produce nothing at all and fetch a
    basic that enters tapped, so what you have on the turn you play one is
    exactly what an unconditionally tapped land gives you: nothing. They were
    scored as untapped any-colour sources, because "a fetchland is never
    tapped" was written as a universal and holds only of the ones that fetch
    UNTAPPED -- Verdant Catacombs, Prismatic Vista, the whole Onslaught and
    Zendikar cycle. See KNOWN_ISSUES.md #23 for what that moved.

    The no-mana half of the gate is what keeps the two families apart.
    Terminal Moraine taps for {C} the turn it lands and its fetch sits behind
    an activated `{2}, {T}, Sacrifice` cost, so it is an untapped land that
    happens to carry the clause.

    That gate MIRRORS the one build_land_profiles uses to decide a land is a
    fetch at all -- deliberately, so a card cannot be a fetch there and not a
    fetch here -- but it is written out again rather than shared, because the
    profile builder has already computed `pm` and its own `fetch_targets` by
    the time it needs this answer. Mirrored is not shared: the two agree on
    every card printed today (checked over the whole commander-legal pool),
    and keeping them agreeing is a manual obligation on whoever edits either.
    A test pins the boundary card, Terminal Moraine, on both sides.

    `card` is consulted for produced_mana only when the face carries none,
    matching build_land_profiles: a land face on a DFC has its own entry, a
    single-faced card has it at the top level.
    """
    pm = [x for x in (face.get("produced_mana")
                      or (card or {}).get("produced_mana") or [])
          if x in MANA_SYMBOLS]
    if pm:
        return False
    txt = (face.get("oracle_text") or "").lower()
    return bool(fetch_targets(txt)) and fetches_tapped(txt)


def mana_amount(txt):
    """Largest number of mana a single 'Add ...' clause produces. Ancient Tomb
    is {C}{C} and counts as two sources for the quantity question."""
    best = 1
    low = (txt or "").lower()
    for m in re.finditer(r"add ([^.;\n]*)", low):
        clause = m.group(1)
        # An "Add" clause lists ALTERNATIVES separated by commas and "or"; the
        # land produces ONE of them. Counting symbols across the whole clause
        # credited every dual land with 2 mana and Jetmir's Garden with 3,
        # which inflated every play-simulation figure in a multicolour deck.
        # Concatenated symbols WITHIN one alternative are real: Ancient Tomb
        # "Add {C}{C}" is 2, Azorius Chancery "Add {W}{U}" is 2.
        for alt in re.split(r",|\bor\b", clause):
            n = len(re.findall(r"\{[wubrgc]\}", alt))
            if not n:
                wm = re.match(r"\s*(one|two|three|four|five|six)\s+mana", alt)
                n = WORDNUM[wm.group(1)] if wm else 0
            best = max(best, n)
    return max(best, 1)
