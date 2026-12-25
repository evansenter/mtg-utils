"""
mana_model.py — manabase and deck checks for Commander (and Brawl) decks.

Commander by default. `--format` selects Brawl or Standard Brawl, which sets
the deck size, the Scryfall legality key every check reads, and the table size
the play/draw framing assumes.

Two models, because they answer different questions -- every figure printed
says which one produced it:

  sources model   "can I make these pips"       -> castability.probability()
  play simulation "do I have N mana on turn N"  -> castability.playsim()

Mana sources are LANDS PLUS CHEAP ACCELERANTS (mana value <= 3 that tap for
mana) plus MDFC land backs. Lands-only understates castability badly -- on one
measured deck, {2}{R}{G}{W} on turn five was 36.4% lands-only and 53.5% once
the accelerants were counted -- so a lands-only figure is a statement about
land count, not about castability.

Offline once `fetch` has built the Scryfall cache: verify, mana, variants,
skeleton, own, write. roster and primer go to Scryfall on a cache miss, and
write --arena to Scryfall per card. ceiling, floor, combos, contention,
moxfield, diff, calibrate, and audit and pass (which run combos) reach the
network every time. Ownership reads a ManaBox CSV export: --collection.

Subcommands
-----------
  fetch       build/refresh the Scryfall cache for a decklist
  verify      count, legality, colour identity, Game Changers and the lowest
              official bracket they allow, average MV
  mana        sources model + play simulation, worst lines first, with the
              tapped-land classes and the mulligan floor
  roster      land roster walk: every cycle slot, IN / benched / buy
  skeleton    slot budget and curve: total = commanders + lands + non-land
  ceiling     EDHREC (or --cedh edhtop16) inclusion: what is above the bar
              and missing from the list, with ownership and price
  floor       the inverse of ceiling: what is IN the list and below the bar,
              so a cut has a number beside it. Lands excluded; see `roster`
  variants    opt-in land/accelerant sweep; slow, run when the base is unsettled
  combos      Commander Spellbook full-deck audit
  own         ownership vs ManaBox + grouped buy list; --arena counts
              wildcards by rarity instead, since Arena has no ownership file
  contention  copies owned vs Moxfield decks wanting the card (paper only)
  moxfield    fetch a live deck into decklist format
  write       write the final list and assert it back; --arena emits an
              Arena import block with each printing resolved
  diff        card-multiset diff of a local list against the LIVE Moxfield deck
  primer      check every [[Card]] link in a primer against the decklist
  pass        the whole check on one deck or a plan of several: applies the
              swaps, compares before and after, writes the new list, and
              exits 2 when a deck breaks a rule
  audit       verify + mana + roster + combos + own  (full pass, no variants)
  selftest    run the offline test suite (needs pytest and the repository)
  calibrate   re-measure every live deck into one table (never store the rows)

Decklist format: the commander block (one line, or two for a partner or
background pair), a blank line, then one entry per line as "N Card Name" or
bare "Card Name". Lines starting with # are ignored. A file with no blank
line reads its first line as the commander.

Names: a double-faced card may be written either way in a decklist. The three
external sources disagree with each other -- EDHREC answers in front faces,
Moxfield and Commander Spellbook in full "A // B", and Arena imports want the
front face -- so every comparison reduces both sides. See cards.front_name.
"""
# The docstring above is argparse's `description` and is therefore
# OUTPUT: cli.py passes it explicitly rather than relying on __doc__,
# which would silently become cli.py's own docstring instead.
#
# Everything public is re-exported here so `import mana_model` keeps
# working for anything that used the single file as a library.

from mtg_utils.brackets import (FAST_MANA, RULES_DATE, bracket_floor,
                                game_changer, is_fast_mana)
from mtg_utils.cards import (copy_limit, BASIC_TYPE_COLOUR, COLOURS, CONDITIONAL_TAP_MARKERS,
                             CONDITIONAL_TAP_PATTERNS, FETCH_BASIC, FETCH_TAPPED,
                             MANA_SYMBOLS, ORDINALS, TURN_TAP, WORDNUM,
                             enters_tapped, enters_tapped_turn, faces,
                             fetch_targets, fetches_basic, fetches_tapped, front,
                             front_name, has_land_back, is_basic, is_front_land,
                             is_tapped_fetcher, land_face,
                             mana_amount, tapped_from_turn)
from mtg_utils.profiles import (ACTIVATION_GATE, ADDITIONAL_COST,
                                COSTED_ABILITY, FILTER_LANDS, OMNI_TYPE,
                                RITUAL_ADD, TRIGGERED_EVENT, TRIGGERED_PHASE,
                                build_accel_profiles, build_land_profiles,
                                build_ritual_profiles, drop_restricted,
                                free_mana_text,
                                ritual_add, triggered_mana, unrestricted_mana)
from mtg_utils.castability import (PLAYSIM_MAX_TURNS, PLAYSIM_TURNS, _match,
                                   at_least_in_draw,
                                   castable, castable_faces, pip_string,
                                   pips_from_cost, playable_set, playsim,
                                   playsim_report, probability, tapped_at)
from mtg_utils.decklist import (DECISION, decision_lines, repeatable_adds,
                                too_many_copies, apply_swaps, as_cmdrs, by_front_face,
                                diff_multiset, flat,
                                parse_swaps, read_decisions, read_decklist,
                                split_names, write_arena_deck,
                                write_deck)
from mtg_utils.deck_pass import (combo_changes, parse_plan,
                                 pass_failures)
from mtg_utils.formats import (DEFAULT_FORMAT, FORMATS, deck_size, is_legal,
                               legality, says_illegal)
from mtg_utils.formats import spec as format_spec
from mtg_utils.primer import LINK_RE, parse_primer_links, unclosed_openers
from mtg_utils.roster import (ANY_COLOUR, FETCHLANDS, OFF_ROSTER_RANK,
                              PAIR_CYCLES, PREMIUM_SLOTS, TRIPLE_CYCLES, WUBRG,
                              identity_pairs, pair_from_type_line, pair_key,
                              roster_colours, roster_names, roster_slot,
                              roster_status, roster_walk)
from mtg_utils.analysis import (ARENA_RARITIES, CURVE_TOP, FLOOR_HEADER_STEMS,
                                SKELETON_TYPES,
                                BUY_BUCKETS, analyse_mana, buy_list,
                                ceiling_audit, collapse_temps,
                                combo_completions, commander_lines, is_temp,
                                compare_swap, deck_base_name, deck_skeleton, decisions_audit,
                                display_floor_bound, floor_audit,
                                land_roster_note, mean_spread, named_lines,
                                opening_hand_floor, primer_audit,
                                line_candidates, replicate_playsim,
                                replicate_playsim_many, split_budget,
                                sweep_variants, t95,
                                type_bucket, verify, wildcard_cost,
                                worst_lines)
from mtg_utils.sources import UA_BROWSER, UA_TOOL
from mtg_utils.sources.collection import COLLECTION, load_collection
from mtg_utils.sources.moxfield import (moxfield_deck, moxfield_user_decks,
                                        parse_moxfield)
from mtg_utils.sources.edhrec import (EDHREC_PAGES, PAGE_CAP, display_floors, edhrec_fetch,
                                      edhrec_slug, parse_commander_page)
from mtg_utils.sources.edhtop16 import (MIN_ENTRIES, edhtop16_commander_name,
                                        edhtop16_fetch, parse_edhtop16)
from mtg_utils.sources.ranking import (POPULATION, SOURCE_LABEL, fetch_ranking,
                                       page_note, page_too_thin,
                                       population_mismatch)
from mtg_utils.sources.arena import (PRINTING_FIELDS, arena_fetch,
                                     arena_printings, pick_arena_printing)
from mtg_utils.sources.scryfall import scry_fetch
from mtg_utils.sources.spellbook import (spellbook, spellbook_name,
                                         variant_says_illegal)
from mtg_utils.report import (report_arena_wildcards, report_calibrate,
                              report_combos, report_contention,
                              report_ceiling, report_diff, report_floor,
                              report_mana, report_own, report_pass, report_primer,
                              report_roster, report_skeleton, report_swap,
                              report_variants, report_verify)


# `hypergeometric` was renamed to `at_least_in_draw`. Everything here is
# re-exported so `import mana_model` keeps working as a library import, so a
# bare rename would give a caller a plain AttributeError several frames from
# the cause. This fails by name and says what to do instead -- and it
# deliberately does NOT alias the old name, because the whole point of the
# rename is that `hypergeometric` reads like a figure worth quoting.
def __getattr__(name):
    if name == "ritual_burst":
        raise AttributeError(
            "ritual_burst() was removed: nothing called it. The play "
            "simulation reads the burst inline in _playsim_core against its "
            "packed board, and that is the only implementation.")
    if name == "hypergeometric":
        raise AttributeError(
            "hypergeometric() is now at_least_in_draw(k, sources, cards_seen, "
            "deck). The name was changed because it described the maths rather "
            "than the question, and it is NOT a castability figure -- use "
            "probability() for the sources model or playsim() for the play "
            "simulation.")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
