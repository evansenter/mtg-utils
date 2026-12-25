"""One commander's EDHREC ranking, as `ceiling` and `floor` both read it.

The two are the same question asked in opposite directions -- what is above
the bar and absent, what is in the list and below it -- so the fetch, the slug
rules and the "no response" guard live here rather than once per printer.

Nothing here prints. Both printers emit their header line between the fetch
and their remaining guards, so hoisting those guards up here would move the
header relative to the failure it explains -- and `ceiling`'s bytes are
snapshotted.

EDHREC ranks the TOP of each cardlist and stops. A card it does not rank is of
UNKNOWN inclusion, bounded only by how deep that list went (`floors` says how
deep, per list), and must never be reported as 0%.
"""
from mtg_utils.formats import spec as format_spec
from mtg_utils.sources.edhrec import (display_floors, edhrec_fetch, edhrec_slug,
                                      parse_commander_page)

# Below this many decks a per-card percentage is noise dressed as data: at
# four decks every card is 25%, 50%, 75% or 100%.
MIN_DECKS = 5


def population_mismatch(fmt=None):
    """Lines warning that the ranking population is not the deck's format.

    Returns () when the format IS Commander, which is every existing caller.

    Prints nothing -- like everything else in this module, it returns the
    text and lets the printer place it. Both printers emit their header
    between the fetch and their remaining guards, and `ceiling`'s bytes are
    snapshotted.

    This is worth a warning rather than a footnote because the failure is
    silent and confident. Fetched for a Standard Brawl commander during the
    session that prompted it, the page recommended Enchantress's Presence,
    Sythis, Starfield of Nyx and three more at 27-57% inclusion, and NOT ONE
    of them is legal in the format. Read by hand and labelled, a cross-format
    ranking is a useful archetype signal; run as a recommendation engine it
    produces a list of unplayable cards with confident percentages beside
    them.
    """
    spec = format_spec(fmt)
    if spec["legality"] == "commander":
        return ()
    return (f"  POPULATION IS COMMANDER, NOT {spec['label'].upper()}: "
            f"EDHREC ranks the COMMANDER population and has no "
            f"{spec['label']} page.",
            "  Read these rows as an archetype signal, not as a "
            "recommendation for this format.")


def page_note(rank):
    """Lines saying which bracket page a ranking came from, () for all decks."""
    if not rank.get("page"):
        return ()
    n = rank["page_decks"]
    return (f"  {n if n is not None else 'unknown number of'} decks on "
            f"EDHREC's '{rank['page']}' page. That is EDHREC's own label, not "
            f"the official bracket.",)


def page_too_thin(rank):
    """A line refusing a bracket page with too few decks to quote, or None.

    One deck puts every card in it at 100%.
    """
    n = rank.get("page_decks")
    if not rank.get("page") or n is None or n >= MIN_DECKS:
        return None
    return (f"  FEWER THAN {MIN_DECKS} DECKS -- no percentage is quoted from "
            f"this page. Drop --page for all decks.")


def fetch_ranking(cmdrs, rec_cache=None, *, page=None):
    """Commander(s) -> the population's ranking, as one bundle.

    NETWORK unless `rec_cache` already holds the page. Raises SystemExit when
    the endpoint gave nothing back, which is the one guard that sits at the
    same point in both printers -- before either has printed a line.

    Returns:
        label       the slug the report names in its header
        rows        parse_commander_page rows, front-face keyed
        capped      cardlist headers that came back at the display cap
        floors      {header: {header, entries, ranked, floor, capped}}.
                    `ranked` is the depth a bound rests on and the one a
                    caller must quote -- see display_floors
        page        the EDHREC bracket page read, None for all decks, and
        page_decks  how many decks that page counts
    """
    slug = edhrec_slug(cmdrs)
    if page:
        slug = f"{slug}/{page}"
    data = edhrec_fetch(slug, rec_cache)
    if data is None:
        raise SystemExit(
            f"EDHREC: no page for slug {slug!r}. Note apostrophes are "
            f"DROPPED, not hyphenated -- a wrong slug 403s rather than "
            f"404s, so this can read as a block.")
    rows, capped = parse_commander_page(data)
    return {"label": slug, "rows": rows, "capped": capped,
            "floors": display_floors(data), "page": page,
            "page_decks": ((data.get("container") or {}).get("json_dict") or {}
                           ).get("card", {}).get("num_decks")}
