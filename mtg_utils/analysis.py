"""Compute, no printing. The report_* wrappers only format what these return."""
import math
import random
import re

from mtg_utils.brackets import bracket_floor, game_changer, is_fast_mana
from mtg_utils.cards import (enters_tapped_turn, front,
                             front_name, has_land_back,
                             is_front_land, is_tapped_fetcher, land_face,
                             never_untapped)
from mtg_utils.castability import (PLAYSIM_MAX_TURNS, PLAYSIM_TURNS,
                                   at_least_in_draw, castable_faces,
                                   pip_string, pips_from_cost,
                                   playsim_report, probability)
from mtg_utils.decklist import apply_swaps, as_cmdrs, flat, repeatable_adds, too_many_copies
from mtg_utils.formats import says_illegal
from mtg_utils.parallel import pmap
from mtg_utils.formats import spec as format_spec
from mtg_utils.primer import parse_primer_links, unclosed_openers
from mtg_utils.profiles import (build_accel_profiles, build_land_profiles,
                                build_ritual_profiles)
from mtg_utils.roster import (OFF_ROSTER_RANK, PAIR_CYCLES, TRIPLE_CYCLES,
                              pair_from_type_line, roster_slot)

# ============================================================ verify
def verify(cmdr, entries, scry, fmt=None):
    """Counts, legality and colour identity. `fmt` defaults to Commander.

    The legality column is read from the FORMAT's own Scryfall key. Read as
    `legalities["commander"]` on a Standard Brawl list it says nothing useful
    in either direction: Sol Ring is Commander-legal and not Standard Brawl
    legal, and a card printed this year is legal in both.
    """
    legality = format_spec(fmt)["legality"]
    cmdrs = as_cmdrs(cmdr)
    names = flat(cmdr, entries)
    total = len(names)
    gc, now_gc, stale_gc, illegal, ci_bad = [], [], [], [], []
    unread = 0
    ident = set()
    for cn in cmdrs:
        if scry.get(cn.lower()):
            ident |= set(scry[cn.lower()]["color_identity"])
    lands = nonland = mdfc = 0
    mv_sum = 0.0
    truly, cond, turn_tap = [], [], []
    truly_n = truly_back_n = cond_n = turn_n = 0
    for n, q in list(entries.items()) + [(cn, 1) for cn in cmdrs]:
        c = scry.get(n.lower())
        if not c:
            illegal.append((n, "NOT FOUND"))
            unread += q
            continue
        if c["legalities"].get(legality) != "legal":
            illegal.append((n, c["legalities"].get(legality, "no such format")))
        if set(c["color_identity"]) - ident:
            ci_bad.append((n, "".join(c["color_identity"])))
        if c.get("game_changer"):
            gc.append(n)
        counts, stale = game_changer(n, c.get("game_changer"))
        if counts:
            now_gc.append(n)
        if stale:
            stale_gc.append(n)
        # An MDFC land back is classified with the front-face lands, because
        # build_land_profiles scores it off the same face: 35 of the 50
        # commander-legal ones enter tapped outright, and this header called
        # every one of them untapped (KNOWN_ISSUES.md #23). You may cast the
        # front instead, but both models already count the back as a land you
        # play, so its tapped-ness is read the same way. A commander's back is
        # left out: it is not in the library and no profile is built for it.
        back = n not in cmdrs and has_land_back(c)
        if is_front_land(c):
            lands += q
        elif n not in cmdrs:
            nonland += q
            mv_sum += float(front(c, "cmc", 0) or 0) * q
        if back:
            mdfc += q
        if is_front_land(c) or back:
            lf = land_face(c)
            t, cm, tfrom = enters_tapped_turn(lf, c)
            # Evolving Wilds does not enter tapped -- the basic it fetches
            # does -- so enters_tapped answers its own question correctly and
            # still leaves this header saying "untapped" about a land the
            # models score as tapped. The header exists to explain the models'
            # tapped-ness to whoever is reading the figures beside it, so the
            # two have to agree; one predicate, both call sites. A tapped fetcher
            # carries no turn clause, so `tfrom` stays None and it lands in
            # the truly-tapped bucket below, not the turn-conditional one.
            t = t or is_tapped_fetcher(lf, c)
            # The library only, as build_land_profiles is handed it.
            if never_untapped(lf, n, entries, scry):
                t, cm = True, None
            # The name is listed once; the COUNT is by quantity, so it is in
            # the same units as `lands` beside it in the header. They coincide
            # in singleton Commander -- basics are the only entries above one
            # and are never tapped -- so this changes no current output. The
            # two numbers were simply in different units.
            # Three buckets, not two. A land that is untapped early and
            # tapped late belongs in neither of the others: TRULY TAPPED
            # understates it on exactly the turns a tapped land costs the
            # most, and the conditional bucket would report it as untapped on
            # turn seven.
            if t and tfrom:
                turn_tap.append((n, tfrom))
                turn_n += q
            elif t:
                truly.append(n)
                truly_n += q
                truly_back_n += q if back else 0
            elif cm:
                cond.append((n, cm))
                cond_n += q
    fast = sorted(n for n in now_gc if is_fast_mana(n))
    return {"total": total, "lands": lands, "mdfc_land_backs": mdfc,
            "fast_mana": fast, "stale_game_changers": sorted(stale_gc),
            "bracket_cards": len(now_gc), "not_found": unread,
            "bracket_floor": (bracket_floor(len(now_gc), len(fast))
                              if legality == "commander" else None),
            "nonland": nonland, "avg_mv": mv_sum / nonland if nonland else 0,
            "game_changers": sorted(gc), "illegal": illegal,
            "too_many_copies": too_many_copies(cmdr, entries, scry),
            "ci_violations": ci_bad, "truly_tapped": truly,
            "conditional_tapped": cond,
            "turn_tapped": turn_tap,
            "truly_tapped_copies": truly_n,
            # How many of those copies are MDFC land backs. The header prints
            # the front-face and MDFC counts as disjoint numbers, so a tapped
            # count spanning both has to be able to say so.
            "truly_tapped_mdfc_copies": truly_back_n,
            "conditional_tapped_copies": cond_n,
            "turn_tapped_copies": turn_n}


# Arena grants wildcards by rarity, and they do not convert between rarities,
# so the cost of building a list there is FOUR numbers rather than one price.
# Ordered most-expensive-first, which is the order the constraint binds in.
ARENA_RARITIES = ("mythic", "rare", "uncommon", "common")


def wildcard_cost(cmdr, entries, scry):
    """Arena's answer to `own`: how many wildcards of each rarity a list costs.

    Pure compute; report_own only formats it.

    `own` and `contention` read a ManaBox export, which is PAPER. Arena has no
    equivalent -- there is no per-card ownership file to diff a list against --
    so the question that survives the translation is not "what do I still need
    to buy" but "what does this cost in wildcards", and that is a count by
    rarity over the list itself.

    Basics are excluded and counted separately: Arena grants them without
    limit, so a list is never short of them. That is the same exclusion the
    paper buy list makes, arrived at from the opposite direction -- there,
    because ManaBox does not track them.

    THE RARITY IS THE CACHED PRINTING'S, which is not necessarily the Arena
    printing's. A card reprinted at a different rarity costs a different
    wildcard, and `scry_fetch` stores whichever printing Scryfall returned for
    the name. Reported as a caveat rather than papered over: resolving the
    Arena printing is a search per card, which is what `write --arena` does
    and what this deliberately does not.
    """
    counts = {r: 0 for r in ARENA_RARITIES}
    other, unresolved = {}, []
    basics = 0
    for n, q in [(c, 1) for c in as_cmdrs(cmdr)] + sorted(entries.items()):
        c = scry.get(n.lower())
        if not c:
            # Named, never dropped: a card in no bucket is a card the total
            # does not cover and nobody thinks about.
            unresolved.append((n, q))
            continue
        if "Basic Land" in c.get("type_line", ""):
            basics += q
            continue
        r = (c.get("rarity") or "").lower()
        if r in counts:
            counts[r] += q
        else:
            # "special" and "bonus" exist on Scryfall and buy no wildcard.
            # Bucketed by their own name rather than folded into one of the
            # four, so a total that does not add up says why.
            other[r or "(no rarity)"] = other.get(r or "(no rarity)", 0) + q
    return {"counts": counts, "other": other, "basics": basics,
            "unresolved": unresolved,
            "total": sum(counts.values()) + sum(other.values())}


# ============================================================ reporting
def worst_lines(names, scry, lands, accels, sims, rng, top=5, deck_size=None,
                turns=PLAYSIM_TURNS):
    """Sources-model rows, worst first. Pure compute -- no printing, so a test
    can assert on the numbers instead of scraping stdout.

    deck_size is the LIBRARY, i.e. the deck minus its commanders: 99 for one
    commander and 98 for a partner or background pair. Defaults to len(names),
    which is exactly that, because `names` is already the non-commander
    multiset.

    `turns` is the horizon, and it has to be the SAME one the play simulation
    is given -- see the comment below. It is a parameter rather than the
    constant because seven turns is where a Commander game is decided, and a
    60-card 1v1 game is not a Commander game.
    """
    if deck_size is None:
        deck_size = len(names)
    return _measure_lines(line_candidates(names, scry, turns), lands, accels,
                          deck_size, sims, rng, top)


def line_candidates(names, scry, turns=PLAYSIM_TURNS):
    """{(turn, mv, sorted pips): [face labels]} -- the sources-model questions
    a decklist asks, in the order `_measure_lines` must ask them.

    RNG-free, so it is built once and shared by every replicate. The ORDER is
    part of the answer: one generator is threaded through the candidates in
    this order, so reordering them re-deals every row.
    """
    cand = {}
    for n in names:
        c = scry.get(n.lower())
        if not c or is_front_land(c) or has_land_back(c):
            continue
        for label, cost, mv in castable_faces(c):
            req = pips_from_cost(cost)
            if not req:
                continue
            turn = max(mv, len(req), 1)
            # The same limit the play simulation stops at, and deliberately so
            # rather than by coincidence: `analyse_mana` turns these rows into
            # the lines it hands to `playsim_report`, which drops any line
            # past `PLAYSIM_TURNS`. A row allowed through here that the
            # simulation would not measure becomes a line silently missing
            # from the table beside it.
            if turn > turns:
                continue
            cand.setdefault((turn, mv, tuple(sorted(req))), []).append(label)
    return cand


def _measure_lines(cand, lands, accels, deck_size, sims, rng, top=5):
    rows = []
    for (turn, mv, req), cards in cand.items():
        p = probability(lands, accels, deck_size, list(req), mv, turn, sims, rng)
        rows.append((p, turn, mv, req, sorted(set(cards))))
    rows.sort()
    return rows[:top] if top else rows


def commander_lines(cmdr, scry):
    """One play-sim line per commander -- a partner pair has two curves."""
    out = []
    for cn in as_cmdrs(cmdr):
        c = scry.get(cn.lower())
        if not c:
            continue
        out.append((f"{cn} on curve", int(front(c, "cmc", 0) or 0),
                    pip_string(pips_from_cost(front(c, "mana_cost", "")))))
    return out


def named_lines(wanted, cmdr, entries, scry, turns=PLAYSIM_TURNS):
    """Play-sim lines for cards the caller names, one per castable face.

    The worst-lines table prints five pip requirements and one card each, so
    the worst colour fault in a deck can belong to a card it never mentions.
    This is how to ask about that card directly (issue #27).

    Every name either becomes a line or RAISES. A card quietly left out gives
    a report that looks like the answer and is not, which is the failure this
    exists to fix.
    """
    in_deck = {front_name(n).lower(): n for n in flat(cmdr, entries)}
    lines = []
    for name in wanted:
        n = in_deck.get(front_name(name).lower())
        if n is None:
            raise SystemExit(
                f"--lines: {name!r} is not in the deck. Separate names with "
                f"';', and give a lone name containing a comma a trailing one.")
        c = scry.get(n.lower())
        if not c:
            raise SystemExit(f"--lines: no Scryfall entry for {n!r}, so its "
                             f"cost is unknown.")
        if is_front_land(c):
            raise SystemExit(f"--lines: {n!r} is a land. It is played, not "
                             f"cast, so it has no line to measure.")
        for label, cost, mv in castable_faces(c):
            req = pips_from_cost(cost)
            turn = max(mv, len(req), 1)
            if turn > turns:
                raise SystemExit(
                    f"--lines: {label} comes down on turn {turn}, and the play "
                    f"simulation stops at turn {turns}, so there is no figure "
                    f"to print for it. --turns moves that, up to "
                    f"{PLAYSIM_MAX_TURNS}.")
            if mv < turn:
                # A free spell is "castable" in every game, including those
                # with no mana on turn one, so its line would print above the
                # baseline it is supposed to be a subset of.
                raise SystemExit(f"--lines: {label} has mana value {mv}, so "
                                 f"there is no mana to measure.")
            # Both halves of an MDFC overflow the label column. Shortened for
            # these only: they are never worst lines, so the label cannot stop
            # matching one that is already in the table.
            if has_land_back(c):
                label = front_name(label)
            lines.append((f"{label} T{turn}", mv, pip_string(req)))
    return lines


# ============================================================ Monte Carlo noise
def split_budget(total, reps):
    """Divide a Monte Carlo budget across replicates, preserving the total.

    `--sims` and `--trials` are the budget for the whole measurement, not per
    replicate, so turning replicates on does not silently triple the work or
    change how precise the reported figure is. The mean of R replicates at
    T/R trials has exactly the variance of one run at T trials -- the error
    bar comes out of re-slicing the same work, not out of doing more of it.

    reps=1 returns [total], so a single-replicate run at a given seed is
    bit-identical to the code before replicates existed. That is what pins
    this as a re-slicing rather than a change of method.
    """
    if reps < 1:
        raise SystemExit(f"reps must be at least 1, got {reps}")
    base, extra = divmod(total, reps)
    if base < 1:
        raise SystemExit(
            f"cannot split a budget of {total} across {reps} replicates: each "
            f"would get fewer than one trial. Raise --sims/--trials or lower "
            f"--reps.")
    return [base + (1 if i < extra else 0) for i in range(reps)]


def mean_spread(values):
    """(mean, standard error of the mean) over replicate measurements.

    The spread reported is the wobble of the REPORTED figure, which is the
    mean of the replicates -- not the spread of the replicates themselves.
    The mean of R replicates moves 1/sqrt(R) as much as any one of them, so
    quoting the replicate spread would overstate the uncertainty of the
    printed number by exactly that factor. An error bar that is wrong in a
    plausible direction is worse than no error bar, which is the whole reason
    this repo does not let a number ship unlabelled.
    """
    n = len(values)
    m = sum(values) / n
    if n < 2:
        return m, 0.0
    var = sum((v - m) ** 2 for v in values) / (n - 1)
    return m, math.sqrt(var / n)


def replicate_playsim(lands, accels, deck_size, lines, trials, seed, reps,
                      turns=PLAYSIM_TURNS, rituals=None, jobs=1):
    """playsim_report over `reps` replicates, aggregated to (mean, spread).

    Shapes deliberately differ from playsim_report's, so a caller cannot read
    an aggregated figure as a raw one by accident:

        generic[turn] -> (mean, spread)
        lines[label]  -> (mean, turn, spread)

    `turns` stops the simulation early for a caller that only reads the first
    few. It cannot move a figure: the shuffle is what consumes the generator,
    and it draws the whole library's worth of bits however many turns are
    then played out -- so turns 1..n come out identical whether n or seven
    were asked for. It only stops playing turns nobody reads. A caller that
    lowers it below a line's own turn drops that line, exactly as asking for
    a line past turn seven has always dropped it.
    """
    return replicate_playsim_many([(lands, accels)], deck_size, lines, trials,
                                  seed, reps, turns, rituals, jobs)[0]


def _playsim_rep(lands, accels, deck_size, lines, trials, seed, turns,
                 rituals):
    return playsim_report(lands, accels, deck_size, lines, trials,
                          random.Random(seed), turns=turns, rituals=rituals)


def replicate_playsim_many(configs, deck_size, lines, trials, seed, reps,
                           turns=PLAYSIM_TURNS, rituals=None, jobs=1):
    """replicate_playsim for each (lands, accels) in `configs`, as one batch.

    One batch rather than a loop of calls so that every replicate of every
    configuration can be in flight at once when `jobs` > 1 -- the `variants`
    sweep is six configurations of three replicates, and a loop would never
    have more than three running.
    """
    budget = split_budget(trials, reps)
    per = pmap(_playsim_rep,
               [(lands, accels, deck_size, lines, t, seed + i, turns, rituals)
                for lands, accels in configs
                for i, t in enumerate(budget)], jobs)
    return [_aggregate_playsim(per[k * reps:(k + 1) * reps])
            for k in range(len(configs))]


def _aggregate_playsim(per):
    out = {}
    for side in ("play", "draw"):
        generic, labelled = {}, {}
        for t in per[0][side]["generic"]:
            generic[t] = mean_spread([r[side]["generic"][t] for r in per])
        for label in per[0][side]["lines"]:
            m, sp = mean_spread([r[side]["lines"][label][0] for r in per])
            labelled[label] = (m, per[0][side]["lines"][label][1], sp)
        out[side] = {"generic": generic, "lines": labelled}
    return out


def _worst_lines_rep(cand, lands, accels, deck_size, sims, seed):
    return _measure_lines(cand, lands, accels, deck_size, sims,
                          random.Random(seed), top=None)


def opening_hand_floor(lands, deck_size, hand=7):
    """How often the opening seven holds at most one land.

    `playsim` deals seven and never looks back, so every hand is kept --
    zero-land hands included. Real play mulligans, which makes every figure
    the play simulation reports a FLOOR rather than an estimate.

    This measures how big that floor is instead of leaving it to be
    inferred, and it is measured rather than simulated: the opening hand is
    a pure counting question, so it has an exact answer.

    Two reasons this is worth printing rather than describing. It is large --
    around one hand in seven on a 40-land deck. And it is DECK-DEPENDENT: a
    27-land list ships back nearly three times as many hands as a 40-land
    one, so the bias does not merely lower every number, it skews decks
    against each other. `calibrate` puts decks side by side in one table.

    "At most one land" is a deliberately crude keep rule, and the only one
    available without inventing a heuristic -- which is the failure
    KNOWN_ISSUES #13 records. Accelerants are not counted toward keepability
    on purpose: a hand of one land and a Sol Ring casts nothing on turn one.
    """
    return {"lands": lands, "hand": hand, "deck_size": deck_size,
            "p_none": 1.0 - at_least_in_draw(1, lands, hand, deck_size),
            "p_one_or_fewer": 1.0 - at_least_in_draw(2, lands, hand, deck_size)}


def analyse_mana(cmdr, entries, scry, sims, trials, seed=17, lines=None,
                 reps=3, turns=PLAYSIM_TURNS, jobs=1, extra_lines=()):
    """The whole section 6 measurement, as data. report_mana only prints it.

    `sims` and `trials` are totals across `reps` replicates -- see
    split_budget. Rows carry their spread as a sixth element.

    `turns` is the horizon for BOTH models, passed to each from here so they
    cannot hold different ones: a candidate row this allowed through that the
    simulation would not measure becomes a line silently missing from the
    table beside it.

    `extra_lines` (see named_lines) are measured after the chosen ones, out of
    the same simulated games, so adding one moves no other figure.
    """
    ncmdr = len(as_cmdrs(cmdr))
    names = flat(cmdr, entries)[ncmdr:]
    lands = build_land_profiles(names, scry)
    accels = build_accel_profiles(names, scry)
    # Rituals go to the play simulation ONLY. The sources model draws a hand
    # and asks which of those cards are sources; a ritual is not one on any
    # turn, and it has no turn ordering to attach "available on exactly this
    # turn" to. So the two models disagree by design on a deck running
    # rituals, and the sources-model row is the lower of the two -- which is
    # why every quoted figure has to say which model produced it.
    rituals = build_ritual_profiles(names, scry)
    v = verify(cmdr, entries, scry)
    # The library is the deck minus its commanders -- 98 for a partner pair,
    # not 99. Drawing from a library one card too large dilutes it with an
    # extra non-source and biases every figure the same way.
    deck_size = len(names)
    # top=None, then take the worst five from the AGGREGATE. Letting each
    # replicate pick its own top five would average different questions: the
    # fifth-worst line is not stable across seeds, so the mean of five rows
    # could mix a line measured three times with one measured once. The
    # candidate set itself is RNG-free -- it comes from the decklist -- so
    # every replicate returns the identical key set, and no extra work is
    # done: probability() is already called for every candidate before the
    # old top=5 slice threw most of them away.
    cand = line_candidates(names, scry, turns)
    acc = {}
    for rep in pmap(_worst_lines_rep,
                    [(cand, lands, accels, deck_size, s, seed + i)
                     for i, s in enumerate(split_budget(sims, reps))], jobs):
        for p, turn, mv, req, cards in rep:
            acc.setdefault((turn, mv, req), (cards, []))[1].append(p)
    rows = []
    for (turn, mv, req), (cards, ps) in acc.items():
        m, sp = mean_spread(ps)
        rows.append((m, turn, mv, req, cards, sp))
    # Sort on the first five fields only: that is the whole of the old
    # 5-tuple, so at reps=1 the ordering here is the ordering rows.sort()
    # produced before the spread was appended.
    rows.sort(key=lambda r: r[:5])
    all_rows, rows = rows, rows[:5]
    if lines is None:
        lines, seen = [], set()
        for p, turn, mv, req, cards, sp in rows:
            key = (mv, tuple(req))
            if key in seen:
                continue
            seen.add(key)
            lines.append((f"{cards[0]} T{turn}", mv, pip_string(req)))
        lines += commander_lines(cmdr, scry)
    # Results are keyed by label, so a named card that is already a worst line
    # keeps its one row.
    if extra_lines:
        lines = list({l[0]: l for l in [*lines, *extra_lines]}.values())
    res = replicate_playsim(lands, accels, deck_size, lines, trials, seed, reps,
                            turns=turns, rituals=rituals, jobs=jobs)
    # An MDFC back is a land you can play, so it counts toward keepability.
    floor = opening_hand_floor(v["lands"] + v["mdfc_land_backs"], deck_size)
    return {"verify": v, "lands": lands, "accels": accels, "rituals": rituals,
            "rows": rows, "all_rows": all_rows, "lines": lines, "sim": res,
            "floor": floor,
            "sims": sims, "trials": trials, "seed": seed, "reps": reps,
            "turns": turns}


def sweep_variants(cmdr, entries, scry, land_deltas, accel_deltas, trials,
                   seed=17, reps=3, jobs=1):
    """The `variants` count sweep, as data. report_variants only prints it.

    Returns {"rituals": [...], "rows": [(n lands, n accel, replicate_playsim
    result with one line, "cmdr"), ...]} in sweep order, land delta outer.
    """
    names = flat(cmdr, entries)[len(as_cmdrs(cmdr)):]
    base_lands = build_land_profiles(names, scry)
    accels = build_accel_profiles(names, scry)
    accels = [a for a in accels if not a.get("restricted")]
    # Held CONSTANT across the sweep, and not counted in the "N accel" label:
    # --accel varies how many accelerants the deck runs, and a ritual is not
    # one. Folding them into that count would make the config column disagree
    # with what the sweep actually varied.
    rituals = build_ritual_profiles(names, scry)
    # The LIBRARY, derived exactly as analyse_mana derives it: the deck minus
    # its commanders. This was a hard-coded 99, so every deck whose library is
    # not 99 cards was swept against a diluted one -- a 60-card Brawl list was
    # simulated as though 39 blank cards had been shuffled in, and its figures
    # came out roughly halved. Invisible on a 99-card list and visible on a
    # partner pair, whose library is 98; nothing in the sweep's own output
    # looks wrong either way, and it surfaced only because `mana` and this
    # table disagreed about the same line on the same deck.
    deck_size = len(names)
    # A real basic where there is one. The first untapped land alone could be
    # Crystal Vein, and the sweep then priced colourless lands.
    basic = min((p for p in base_lands if not p["tapped"] and p["colours"]),
                key=lambda p: not p["basic"], default=None)
    if basic is None and any(d > 0 for d in land_deltas):
        # dict(None) raises TypeError several frames later, which reads as a
        # crash rather than as "this deck has nothing to clone". Guards fail
        # loudly and by name here.
        raise SystemExit(
            "variants: cannot add lands to a deck with no untapped "
            "colour-producing land to copy. Drop the positive entries from "
            "--lands, or add one such land to the list first.")
    generic_rock = {"name": "generic rock", "kind": "accel", "colours": frozenset(),
                    "filter": None, "omni": None, "amount": 1, "cost": 2,
                    "tapped": False, "cond_tap": None, "restricted": False,
                    "creature": False, "mdfc": False}
    # Both columns of this table are read at the commander's own turn, so the
    # commander has to resolve and has to land inside the simulation. Neither
    # was checked: an unresolved name indexed an empty list, and a commander
    # past the last turn simulated had its line dropped by playsim_report and
    # then read back by label. Both raised bare -- IndexError and KeyError --
    # several frames from the cause, which reads as a broken simulator rather
    # than as a statement about the deck. Guards fail loudly and by name here.
    _cl = commander_lines(cmdr, scry)
    if not _cl:
        raise SystemExit(
            f"variants: no Scryfall entry for {cmdr!r}, so its curve is "
            f"unknown and both columns of this table are read at it. Check "
            f"the commander line of the decklist, or refresh the cache with "
            f"`fetch`.")
    _, cmv, _cpips = _cl[0]
    creq = pips_from_cost(_cpips)
    _cturn = max(cmv, len(creq), 1)
    if _cturn > PLAYSIM_TURNS:
        raise SystemExit(
            f"variants: {_cl[0][0].removesuffix(' on curve')} comes down on "
            f"turn {_cturn}, and the play simulation stops at turn "
            f"{PLAYSIM_TURNS}. Both columns here are read at the commander's "
            f"own turn, so there is no row left to print -- and quoting the "
            f"turn-{PLAYSIM_TURNS} figure under a 'commander on curve' "
            f"heading would be a different question wearing this one's label. "
            f"`mana` still covers turns one to {PLAYSIM_TURNS} for this deck.")
    configs = []
    for dl in land_deltas:
        for da in accel_deltas:
            if dl >= 0:
                lands = base_lands + [dict(basic) for _ in range(dl)]
            else:
                lands = list(base_lands)
                for _ in range(-dl):
                    drop = min((i for i, p in enumerate(lands)
                                if not p["tapped"] and not p["filter"]
                                and p.get("amount", 1) == 1
                                and len(p["colours"]) == 1),
                               key=lambda i: not lands[i]["basic"],
                               default=None)
                    if drop is None:
                        break
                    lands.pop(drop)
            configs.append((lands, accels + [dict(generic_rock)
                                             for _ in range(da)]))
    # Comparing configs is the entire purpose of this table, so a figure
    # without its wobble beside it cannot do the job: the question is always
    # whether one row differs from another.
    #
    # This table reads exactly two figures out of each simulation and both
    # are at the commander's turn, so playing out to turn seven every time was
    # five sixths of the turns simulated for nothing on a two-drop.
    res = replicate_playsim_many(
        configs, deck_size,
        [("cmdr", cmv, pip_string(creq))],
        trials, seed, reps, turns=_cturn, rituals=rituals, jobs=jobs)
    return {"rituals": rituals,
            "rows": [(len(l), len(a), r) for (l, a), r in zip(configs, res)]}


# Two-sided 95% Student-t multipliers by degrees of freedom. With three
# replicates the spread is itself estimated from three numbers, so the
# familiar 1.96 is far too tight -- the difference of two three-replicate
# means has df=4, which wants 2.78. Using 2.0 would call a comparison
# "MOVES" on noise noticeably often, and a false MOVES is the expensive
# direction: it sends someone to rebuild a manabase over nothing.
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447,
        7: 2.365, 8: 2.306, 10: 2.228, 15: 2.131, 20: 2.086, 30: 2.042}


def t95(df):
    """Two-sided 95% t multiplier for `df` degrees of freedom."""
    for k in sorted(_T95):
        if df <= k:
            return _T95[k]
    return 1.96


def compare_swap(cmdr, entries, scry, swaps, sims, trials, seed=17, reps=3,
                 jobs=1, turns=PLAYSIM_TURNS):
    """Measure a named swap: the same deck before and after, as data.

    `variants` sweeps COUNTS. It could not answer "what does swapping these
    three checklands for these three filter lands do", which is the question
    nearly every time a manabase is questioned -- so it was being answered by
    regex substitution against the raw .txt, outside the package and with no
    assertions.

    Both sides run through analyse_mana at the same seed, and the lines are
    chosen from the BASE deck and passed to the swapped deck explicitly.
    Letting each side pick its own worst five would compare different
    questions and could show a "change" that is only a change of subject.

    Each row carries the error of the DIFFERENCE, not of either side: the two
    measurements are independent, so the noise on the delta is the two
    spreads added in quadrature. `beyond_noise` compares the delta against
    that noise times the 95% t multiplier for df = 2*(reps-1) -- not against
    a flat 2 sigma, because with three replicates the noise estimate is
    itself built from three numbers and a flat multiplier over-calls.

    At reps=1 there is no spread to test against and nothing is ever
    reported as moving: one replicate cannot establish that anything changed,
    and saying so is better than dividing by a zero error bar.
    """
    # A swap target the cache cannot resolve builds no land profile and no
    # accelerant profile, so it is modelled as a card that produces nothing.
    # That reads as a catastrophic result -- "this swap cost you 12 points" --
    # rather than as the typo it is. Checked here rather than in the CLI so
    # it is reachable without a decklist or a network call.
    missing = sorted({add for _cut, add in swaps if not scry.get(add.lower())})
    if missing:
        raise SystemExit(
            f"--swap: no Scryfall entry for {missing}. An unresolved swap "
            f"target would be modelled as producing no mana, which reads as a "
            f"catastrophic result rather than as a misspelling.")
    base = analyse_mana(cmdr, entries, scry, sims, trials, seed, reps=reps,
                        jobs=jobs, turns=turns)
    after_entries = apply_swaps(cmdr, entries, swaps,
                                repeatable_adds(swaps, scry))
    after = analyse_mana(cmdr, after_entries, scry, sims, trials, seed,
                         lines=base["lines"], reps=reps, jobs=jobs,
                         turns=turns)

    crit = t95(2 * (reps - 1)) if reps > 1 else None

    def row(label, before_t, after_t):
        b, sb = before_t
        a, sa = after_t
        noise = math.sqrt(sb ** 2 + sa ** 2)
        moved = False if crit is None else abs(a - b) > crit * noise
        return {"label": label, "before": b, "after": a, "delta": a - b,
                "noise": noise, "beyond_noise": moved}

    # Sources model, matched by (turn, mv, req) rather than by row position:
    # the table is sorted, so comparing positionally compares different cards.
    #
    # Scaled to percent here, because the play-simulation rows below are
    # already percentages and both end up in the same column of the same
    # report. Two adjacent numbers in different units is the bug this repo
    # already had once, with tapped-land counts against land counts.
    #
    # A line is shown when it is among the worst five on EITHER side, and
    # looked up in every line both sides measured. Joining the two worst-fives
    # instead dropped each line the swap moved far enough to change rank --
    # the largest effects -- and reported it as absent from one deck.
    shown = {r[1:4] for r in [*base["rows"], *after["rows"]]}
    base_rows, after_rows = (
        {(t, mv, req): (p * 100, sp * 100)
         for p, t, mv, req, _c, sp in side["all_rows"]
         if (t, mv, req) in shown} for side in (base, after))
    cards = {(t, mv, req): c for p, t, mv, req, c, sp in base["all_rows"]}
    sources = []
    # `&` yields a SET, whose iteration order Python randomises per process,
    # so equal probabilities used to come out in a different order each run.
    # The key includes the key tuple itself to make the order total.
    for key in sorted(base_rows.keys() & after_rows.keys(),
                      key=lambda k: (base_rows[k][0], k)):
        turn, mv, req = key
        label = f"T{turn} " + pip_string(req)
        r = row(label, base_rows[key], after_rows[key])
        r["cards"] = cards[key]
        sources.append(r)

    play = []
    for label, mv, pipstr in base["lines"]:
        if label not in base["sim"]["play"]["lines"]:
            continue
        for side in ("play", "draw"):
            b, turn, sb = base["sim"][side]["lines"][label]
            a, _, sa = after["sim"][side]["lines"][label]
            play.append(dict(row(f"{label} (on {side})", (b, sb), (a, sa)),
                             side=side, turn=turn))
    return {"swaps": swaps, "base": base, "after": after,
            "entries_after": after_entries,
            "sources": sources, "play": play,
            # A key present on one side only means the swap changed which
            # spells exist, not just how well they cast. Reported, never
            # silently dropped.
            "sources_only_before": sorted(base_rows.keys() - after_rows.keys()),
            "sources_only_after": sorted(after_rows.keys() - base_rows.keys())}


def ceiling_audit(cmdr, entries, rows, capped, owned, scry, threshold=50.0,
                  sort="inclusion", completions=None, fmt=None):
    """Which cards above the inclusion bar for this commander are missing.

    Pure compute; report_ceiling only formats it.

    `sort` orders the reported rows; it does NOT select them. The bar stays on
    inclusion whichever way the table is sorted, because synergy is a
    difference of two inclusion rates and is at its noisiest exactly where
    inclusion is lowest -- a bar on synergy would promote fringe cards played
    in a handful of decks over the staples the audit exists to catch.

    Every name on both sides is reduced to its FRONT FACE before comparison.
    This is the whole reason the audit belongs in the package: run by hand it
    keyed the deck on the full DFC name while EDHREC returns front faces
    only, and reported a card as missing that was sitting in the list.
    edhtop16 has the opposite convention -- full "A // B" names -- so a
    comparison that handles only one of them is wrong against the other.

    `capped` is the list of EDHREC cardlists that came back at the display
    cap. It is carried through untouched: a card absent from a capped list is
    of UNKNOWN inclusion, not 0%, and nothing here may turn one into the
    other.

    `fmt` drops rows that are not legal in it, and COUNTS what it dropped.
    Both ranking sources are Commander populations -- neither says so
    anywhere in its payload -- so on any other format a majority of the rows
    above the bar are cards that cannot be registered. Dropped silently they
    would just be a shorter list; counted, the reader can see the filter ran.
    A row whose Scryfall record is missing, or carries no `legalities` block,
    is KEPT: silence is not evidence. The report already names the names
    Scryfall did not know separately, as NOT FOUND, and removing them here as
    well would turn one loud failure into a row that is simply absent. See
    formats.says_illegal.
    """
    have = {front_name(n).lower() for n in list(entries) + as_cmdrs(cmdr)}
    missing, illegal = [], []
    for r in rows:
        if r["inclusion"] < threshold:
            continue
        key = front_name(r["name"]).lower()
        if key in have:
            continue
        card = scry.get(key) or scry.get(r["name"].lower())
        if says_illegal(card, fmt):
            illegal.append(r["name"])
            continue
        price = (card or {}).get("prices", {}).get("usd")
        missing.append(dict(r, owned=owned.get(key, 0),
                            price=float(price) if price else None,
                            type_line=(card or {}).get("type_line", ""),
                            combos=(completions or {}).get(key, [])))
        missing[-1]["roster"] = land_roster_note(missing[-1], have)
    # A card with no synergy figure sorts LAST under --sort=synergy rather
    # than at zero. Unknown is not "no synergy": every --cedh row is unknown,
    # and floating them through the middle of the table on a 0.0 they were
    # never measured at is how the column would start lying.
    # Every sort here ends on the name, so the order is total and a rerun
    # prints the same table. Rows tie constantly -- a --cedh sample of six
    # decks puts a dozen cards at exactly 100%.
    if sort == "synergy":
        missing.sort(key=lambda r: (r.get("synergy") is None,
                                    -(r.get("synergy") or 0.0),
                                    -r["inclusion"], r["name"]))
    else:
        missing.sort(key=lambda r: (-r["inclusion"], r["name"]))
    return {"missing": missing, "threshold": threshold, "capped": capped,
            "sort": sort, "illegal": sorted(illegal), "format": fmt,
            "combo_rows": sum(1 for m in missing if m["combos"]),
            "considered": len(rows),
            "owned_count": sum(1 for m in missing if m["owned"] > 0),
            "buy_total": sum(m["price"] for m in missing
                             if m["price"] and not m["owned"])}


# Card type -> the substring an EDHREC cardlist header carries when it is the
# list for that type. Not identity: the header for Sorcery is "Sorceries",
# which does not contain "Sorcery" at all, so a naive `type in header` test
# silently bounds no sorcery on any page.
#
# The mapping is also the FILTER. A header matching none of these stems is a
# SELECTION across types rather than a type list, and no selection may bound
# anything. Three of them filter on something that is not inclusion at all --
# "New Cards" on recency, "High Synergy Cards" on synergy, "Game Changers" on
# the bracket list -- so absence from one says nothing whatever, and on the
# page floor.rec.json was captured from they stop at 8.2%, 73.9% and 74.5%.
# Read as display floors they would report Sol Ring, at 96.6% inclusion, as a
# card the population has abandoned.
#
# "Top Cards" is excluded for the other reason: it IS ranked on inclusion, so
# its floor (68.7% there) is a real bound -- and a uselessly weak one that
# would win the max below against every type list and swamp them all.
FLOOR_HEADER_STEMS = {"Artifact": "Artifact", "Battle": "Battle",
                      "Creature": "Creature", "Enchantment": "Enchantment",
                      "Instant": "Instant", "Land": "Land",
                      "Planeswalker": "Planeswalker", "Sorcery": "Sorcer"}


def display_floor_bound(type_line, floors):
    """The bound an EDHREC page supports for a card it did not rank, or None.

    A cardlist bounds a card only if the card would have been filed on it, so
    the answer is chosen from the lists whose header names a type this card
    has. Where more than one could hold it -- an Artifact Creature is a
    creature to EDHREC, but nothing in the payload says so -- the WEAKEST
    bound is the only safe one, so the highest floor wins. Taking the
    tightest would turn a guess about EDHREC's filing rules into a confident
    claim about the card.

    None means the page cannot say anything: it ranked no list this card
    could have appeared on. That is not the same as "below the floor" and
    must not be rendered as a number.

    EVERY face counts, which is the one place here that does not reduce to
    the front. Agadeem's Awakening is `Sorcery // Land -- Cave` and EDHREC
    files it under Lands, not Sorceries; nothing in the payload says which
    face it filed a modal card by, so both are candidates and the weaker
    bound wins. Bounding it on the front alone would quote the Sorceries
    floor for a card the page had ranked deeper, or not at all.
    """
    stems = [stem for t, stem in FLOOR_HEADER_STEMS.items()
             if t in (type_line or "")]
    cands = [f for header, f in (floors or {}).items()
             if any(stem in header for stem in stems)]
    if not cands:
        return None
    # Ties break on the header so the choice is total and a rerun names the
    # same list -- floors is a dict and two lists really can stop at the same
    # percentage.
    return max(cands, key=lambda f: (f["floor"], f["header"]))


def floor_audit(cmdr, entries, rows, floors, scry, threshold=50.0,
                sort="inclusion", exhaustive=False, sample=None):
    """What the population thinks of the cards this list ALREADY runs.

    Pure compute; report_floor only formats it. The inverse of ceiling_audit,
    and it exists because nothing in this repo priced a CUT -- every cut was
    therefore decided by hand, and by hand it put two cards on the block that
    were at 75.5% and 64.5% inclusion under the commander in question.

    Three groups, and the split is the whole point:

        below       ranked, and under the bar          -- cut candidates
        above       ranked, and at or over the bar     -- NOT cut candidates
        unranked    the page never ranked it; carries a BOUND, never a figure

    Every non-land, non-commander card in the list lands in exactly one of
    those (or in `unresolved`, if Scryfall has never heard of it), and that
    identity is ASSERTED here rather than printed for a reader to check --
    the same discipline deck_skeleton uses. A card that silently belonged to
    no group would read as a card nobody needs to think about.

    LANDS ARE EXCLUDED, not scored and hidden. EDHREC's land data reflects a
    budget population, so inclusion is the wrong instrument for them and
    `roster` is the right one; `ceiling` already says so on its land rows and
    repeating that judgement here would just be a second, weaker copy of it.

    `exhaustive` is the source distinction. edhtop16 counts whole decklists,
    so a card it does not rank was in zero of them -- a measured 0%, which
    belongs in `below` with a real ratio beside it. EDHREC ranks the top of
    each cardlist and stops, so absence there is a bound and can never be
    turned into a number. See mtg_utils/sources/ranking.py.

    `sample` is the denominator those zeroes are quoted against: how many
    decklists the source counted. Passed in rather than read off a ranked row,
    because a zero row is exactly the case where there might not BE one -- five
    tournament entries whose maindecks all came back empty pass the
    MIN_ENTRIES guard and rank nothing, and the denominator then fell to None
    and printed every card in the list at `0/None`.
    """
    have_cmdr = {front_name(n).lower() for n in as_cmdrs(cmdr)}
    ranked = {}
    for r in rows:
        key = front_name(r["name"]).lower()
        prev = ranked.get(key)
        # The max-inclusion branch guards HAND-BUILT rows, not anything either
        # parser emits: parse_commander_page already keys its dict on the
        # lowered front face and keeps the highest, and parse_edhtop16 counts
        # into a Counter over front faces, so a card reaches here once from
        # both. floor_audit takes `rows` from anywhere, which is the case this
        # covers -- it is not dedup a parser change could make load-bearing.
        if prev is None or r["inclusion"] > prev["inclusion"]:
            ranked[key] = r
    # Every edhtop16 row shares one denominator -- the entries counted -- so
    # the zero rows quote the same sample the ranked ones do. Falls back to a
    # ranked row's only when no sample was passed, which is every EDHREC
    # caller, where nothing is zeroed and the value is never read.
    pot = sample if sample is not None else (
        rows[0]["potential_decks"] if rows else None)

    # QUANTITY, not distinct names. `entries` is a Counter: `verify` sums it
    # to reach 100 and deck_skeleton asserts its identity against that total,
    # so a figure this report prints [checked] has to be in the same units or
    # it reconciles with nothing. Counted by name it read "94 cards ... 34
    # lands" against verify's "100 cards = 2 commanders + 60 non-land + 38
    # lands" on the same file -- the four duplicate basics dropped out of both
    # totals while the non-land half agreed exactly, which is the hardest
    # possible way for the discrepancy to be noticed.
    #
    # Summed per front face, because two decklist lines can reduce to one:
    # `Agadeem's Awakening` and `Agadeem's Awakening // Agadeem, the
    # Undercrypt` are the same card, and dropping the second line's quantity
    # would lose cards the same way again.
    #
    # `label` picks which spelling the row prints under when a list carries
    # more than one. The LONGEST wins, which is the full MDFC name -- taking
    # whichever the loop below reached first meant taking whichever sorted
    # first, and the front-face spelling is a PREFIX of the full one, so it
    # always won. That is the exact spelling the comment on the row says a
    # reader cannot search for. Sorted so a length tie breaks the same way on
    # every run rather than on decklist order.
    qty, label = {}, {}
    for name in sorted(entries):
        key = front_name(name).lower()
        if key not in have_cmdr:
            qty[key] = qty.get(key, 0) + entries[name]
            if len(name) > len(label.get(key, "")):
                label[key] = name

    below, above, unranked, lands, unresolved = [], [], [], [], []
    land_cards = unresolved_cards = 0
    seen = set()
    for name in sorted(entries):
        key = front_name(name).lower()
        if key in have_cmdr or key in seen:
            continue
        seen.add(key)
        q, name = qty[key], label[key]
        card = scry.get(key) or scry.get(name.lower())
        if not card:
            # Carries its quantity like every other group, so the line that
            # names these is in the same units as the line that counts them.
            unresolved.append({"name": name, "qty": q})
            unresolved_cards += q
            continue
        if is_front_land(card):
            lands.append(name)
            land_cards += q
            continue
        type_line = card.get("type_line", "")
        r = ranked.get(key)
        if r is None and exhaustive:
            r = {"name": name, "num_decks": 0, "potential_decks": pot,
                 "inclusion": 0.0, "synergy": None, "cardlist": "-"}
        if r is None:
            unranked.append({"name": name, "type_line": type_line, "qty": q,
                             "bound": display_floor_bound(type_line, floors)})
            continue
        # The DECKLIST's spelling, not the source's. This is the one report
        # whose rows are all cards the reader is holding, and they will look
        # each one up in their own list -- where an MDFC is written out in
        # full and EDHREC's front-face-only name is not what they will find.
        # (`ceiling` keeps the source's name for the mirror-image reason:
        # its rows are by definition not in the list.)
        row = dict(r, name=name, type_line=type_line, qty=q)
        (below if r["inclusion"] < threshold else above).append(row)

    counts = {"below": sum(r["qty"] for r in below),
              "above": sum(r["qty"] for r in above),
              "unranked": sum(u["qty"] for u in unranked),
              "lands": land_cards, "unresolved": unresolved_cards,
              # Re-summed from `entries`, NOT from sum(qty.values()): every
              # group total was drawn from the same qty[key] the loop read, so
              # checking one against the other compares a loop against its own
              # arithmetic. Derived here from the decklist instead, the check
              # compares the two traversals -- which is what would actually
              # diverge if a later edit gave the classification loop a path
              # that skips a card without filing it anywhere.
              "cards": sum(q for n, q in entries.items()
                           if front_name(n).lower() not in have_cmdr)}
    counts["nonland"] = counts["below"] + counts["above"] + counts["unranked"]
    parts = counts["nonland"] + counts["lands"] + counts["unresolved"]
    if parts != counts["cards"]:
        raise SystemExit(
            f"floor: {counts['cards']} non-commander cards but "
            f"{counts['below']} below + {counts['above']} above + "
            f"{counts['unranked']} unranked + {counts['lands']} lands + "
            f"{counts['unresolved']} unresolved = {parts}. A card in no group "
            f"is a card the report would not print and would not count.")

    # Ascending throughout: the most cuttable row first, which is the
    # ordering the command exists to produce. A card with no synergy figure
    # sorts LAST rather than at zero -- unknown is not "no synergy", every
    # --cedh row is unknown, and floating them to the top of a cut list on a
    # 0.0 they were never measured at is how the column would start lying.
    if sort == "synergy":
        def key_of(r):
            return (r.get("synergy") is None, r.get("synergy") or 0.0,
                    r["inclusion"], r["name"])
    else:
        def key_of(r):
            return (r["inclusion"], r["name"])
    below.sort(key=key_of)
    above.sort(key=key_of)
    # An unranked card with NO bound sorts last for the same reason: the page
    # said nothing about it, which is not evidence for cutting it.
    unranked.sort(key=lambda u: (u["bound"] is None,
                                 (u["bound"] or {}).get("floor", 0.0),
                                 u["name"]))
    # Every figure the report prints comes out of `counts`, in CARDS, so the
    # header, the block headings and the identity line cannot drift into
    # different units from each other. `lands` and `unresolved` stay lists of
    # NAMES beside it, because a caller wanting to name them should not have
    # to re-derive them from a total.
    return {"below": below, "above": above, "unranked": unranked,
            "lands": lands, "unresolved": unresolved, "counts": counts,
            "threshold": threshold, "sort": sort, "exhaustive": exhaustive,
            "considered": len(rows)}


# Skeleton buckets are NOT report_own's buckets, and the two must not be
# "deduplicated" into one list. `own` groups for SHOPPING -- it splits
# Equipment out because that is how a buy list reads, and it skips basics
# because ManaBox does not track them. A skeleton groups for SLOT BUDGETING,
# where Instants and Sorceries are different decisions (interaction versus
# value) and basics are most of the manabase. Same words, different job.
SKELETON_TYPES = ("Land", "Creature", "Artifact", "Enchantment", "Instant",
                  "Sorcery", "Planeswalker", "Battle")

CURVE_TOP = 7          # everything at or above this is one "7+" bucket


def type_bucket(type_line):
    """First matching type on the FRONT face, in SKELETON_TYPES order.

    Front face only: an MDFC whose front is a spell is a spell slot, and its
    land back is already counted separately by verify. Order matters --
    'Artifact Creature' is a creature slot, because that is the slot you
    are budgeting when you write down "10 creatures".
    """
    front = (type_line or "").split("//")[0]
    for t in SKELETON_TYPES:
        if t in front:
            return t
    return "Other"


def deck_skeleton(cmdr, entries, scry):
    """The slot budget: 100 = commanders + lands + non-land, plus the curve.

    Deciding land count, non-land count and the per-category budget BEFORE
    selecting cards is what prevents repeated rebuilds, and nothing printed
    it -- so every skeleton was hand arithmetic. Hand arithmetic has already
    shipped a header block reading "24 lands plus 75 non-land" for a
    100-card deck: the commander was missing from the sum and nothing caught
    it.

    So the identity is ASSERTED here, not printed for a reader to check. An
    inconsistent total raises, and names the cards that did not land in any
    bucket -- which in practice means a name Scryfall could not resolve,
    since `verify` skips those and they then belong to no category at all.

    Roles are TYPE-LINE categories, deliberately. Functional roles -- ramp,
    draw, interaction -- are what a skeleton really wants, and they are not
    inferrable without a heuristic this repo would have to invent. The one
    functional count here is measured rather than guessed: accelerants come
    from build_accel_profiles, the same gate the mana models use.
    """
    cmdrs = as_cmdrs(cmdr)
    v = verify(cmdr, entries, scry)
    parts = len(cmdrs) + v["lands"] + v["nonland"]
    if parts != v["total"]:
        missing = [n for n, why in v["illegal"] if why == "NOT FOUND"]
        raise SystemExit(
            f"skeleton: {v['total']} cards but "
            f"{len(cmdrs)} commander(s) + {v['lands']} lands + "
            f"{v['nonland']} non-land = {parts}. "
            f"{len(missing)} card(s) resolved to nothing and are in no "
            f"category: {missing or 'none -- and that is the surprising part'}")

    curve, types = {}, {}
    for n, q in entries.items():
        c = scry.get(n.lower())
        if not c:
            continue
        types[type_bucket(c["type_line"])] = \
            types.get(type_bucket(c["type_line"]), 0) + q
        if is_front_land(c):
            continue
        mv = int(float(front(c, "cmc", 0) or 0))
        key = CURVE_TOP if mv >= CURVE_TOP else mv
        curve[key] = curve.get(key, 0) + q

    names = flat(cmdr, entries)[len(cmdrs):]
    accels = [a for a in build_accel_profiles(names, scry)
              if not a.get("restricted")]
    return {"commanders": len(cmdrs), "lands": v["lands"],
            "mdfc_land_backs": v["mdfc_land_backs"], "nonland": v["nonland"],
            "total": v["total"], "avg_mv": v["avg_mv"],
            "curve": curve, "types": types, "accelerants": len(accels),
            "game_changers": len(v["game_changers"])}


# Print order of the `own` buy list. Planeswalker and Battle are buckets of
# their own: a catch-all "else" once filed every planeswalker under
# "Instants / Sorceries".
BUY_BUCKETS = ("Creatures", "Planeswalkers", "Equipment", "Artifacts",
               "Enchantments", "Instants / Sorceries", "Battles", "Lands",
               "Other")


def buy_list(cmdr, entries, scry, owned):
    """What the list holds that `owned` does not, bucketed for buying.

    Returns {"buckets": {bucket: [(name, usd or None, edhrec_rank)]},
    "total_usd": sum of the non-null prices}. Basics are never a buy line --
    ManaBox does not track them. A name the cache cannot resolve is skipped;
    the CLI has already printed it as NOT FOUND.
    """
    buckets = {}
    tot = 0.0
    for n in as_cmdrs(cmdr) + list(entries):
        if owned.get(n.lower(), 0) > 0:
            continue
        c = scry.get(n.lower())
        if not c:
            continue
        tl = c["type_line"]
        if "Basic Land" in tl:
            continue
        front_tl = tl.split("//")[0]
        if "Land" in front_tl:
            b = "Lands"
        elif "Equipment" in tl:
            b = "Equipment"
        elif "Creature" in front_tl:
            b = "Creatures"
        elif "Planeswalker" in front_tl:
            b = "Planeswalkers"
        elif "Artifact" in tl:
            b = "Artifacts"
        elif "Enchantment" in tl:
            b = "Enchantments"
        elif "Instant" in front_tl or "Sorcery" in front_tl:
            b = "Instants / Sorceries"
        elif "Battle" in front_tl:
            b = "Battles"
        else:
            b = "Other"
        price = c.get("prices", {}).get("usd")
        buckets.setdefault(b, []).append((n, price, c.get("edhrec_rank")))
        if price:
            tot += float(price)
    return {"buckets": buckets, "total_usd": tot}


def deck_base_name(name):
    """Strip a trailing bracketed tag: 'Muldrotha [Bracket 3 Temp]' -> 'muldrotha'."""
    return re.sub(r"[\[\(][^\]\)]*[\]\)]", "", name or "").strip().lower()


def is_temp(name):
    """'Muldrotha [Bracket 3 Temp]' is a Temp; 'Tempo Storm' is not. The word
    has to sit inside the bracketed tag deck_base_name strips."""
    return re.search(r"[\[\(][^\]\)]*\btemp\b[^\]\)]*[\]\)]", name or "",
                     re.IGNORECASE) is not None


def collapse_temps(use):
    """Section 2: a Temp is an alternative build of the SAME physical deck, so
    it does not compete for a card with its own main list. Counting both made
    every shared card look contended and turned an output into a phantom
    purchase line. Collapse a '[... Temp]' listing into the main it shares a
    base name with; a Temp with no main of its own stands alone.
    """
    mains = {deck_base_name(n) for n in use if not is_temp(n)}
    out = {}
    for name, cards in use.items():
        if is_temp(name) and deck_base_name(name) in mains:
            continue
        out[name] = cards
    return out


def primer_audit(text, cmdr, entries, scry):
    """Every `[[Card]]` in a primer, checked against Scryfall and the decklist.

    Pure compute; report_primer only formats it.

    Three findings, in the order they cost you something:

    `wrapped`   -- the link does not render at all. Nothing downstream sees a
                   card here, so this is the only finding that is invisible in
                   the rendered page rather than merely wrong in it.
    `not_found` -- Scryfall does not know the name. A typo in a link renders as
                   a dead link, and the primer still reads as if the card is in
                   the deck.
    `not_in_deck` -- a real card the list does not hold. Worth surfacing
                   because editing a decklist touches nothing in the prose
                   that discusses it -- but NOT necessarily a stale reference,
                   and the report no longer says it is: on the primer that
                   prompted the neutral heading, 21 of 21 were traps entries
                   arguing AGAINST the card or suggestions not yet adopted,
                   and none was stale. What a link means is the reader's call.

    A wrapped link is NOT also reported as not-found or not-in-deck even when
    its normalised name would qualify. One broken link is one problem, and
    listing it three times buries the other two.
    """
    links = parse_primer_links(text)
    have = {front_name(n).lower() for n in list(entries) + as_cmdrs(cmdr)}
    wrapped, not_found, not_in_deck = [], [], []
    for l in links:
        key = front_name(l["name"]).lower()
        if l["wrapped"]:
            wrapped.append(l)
            continue
        if not scry.get(key) and not scry.get(l["name"].lower()):
            not_found.append(l)
            continue
        if key not in have:
            not_in_deck.append(l)
    return {"links": links,
            "distinct": len({front_name(l["name"]).lower() for l in links}),
            "wrapped": wrapped,
            "unclosed": unclosed_openers(text, links),
            "not_found": not_found,
            "not_in_deck": not_in_deck,
            "ok": not (wrapped or not_found or not_in_deck
                       or unclosed_openers(text, links))}

def combo_completions(results, cmdr, entries):
    """Which cards NOT in the deck would complete a combo it already half-holds.

    Pure compute over a Commander Spellbook find-my-combos payload; the caller
    joins it onto whatever card list it is ranking.

    Keyed on the FRONT FACE, lowercased, because that is the key every ranking
    source here is already reduced to. Spellbook returns full names, so the
    third naming convention in this codebase joins to the other two only if it
    is normalised the same way.

    `also_missing` is not decoration. Spellbook's "almost included" means the
    deck is missing at least one piece, not exactly one, so a row annotated
    COMBO that in fact needs two more cards would be overstating a case the
    reader cannot check from the table. Sorted so the combos this one card
    finishes on its own come first.
    """
    have = {front_name(n).lower() for n in flat(cmdr, entries)}
    out = {}
    for v in (results or {}).get("almostIncluded", []):
        uses = [u["card"]["name"] for u in v.get("uses", []) if u.get("card")]
        templates = [t["template"]["name"] for t in v.get("requires", [])
                     if t.get("template")]
        missing = [u for u in uses if front_name(u).lower() not in have]
        present = [u for u in uses if front_name(u).lower() in have]
        produces = [f["feature"]["name"] for f in v.get("produces", [])
                    if f.get("feature")]
        for m in missing:
            out.setdefault(front_name(m).lower(), []).append({
                "with": present,
                "also_missing": [x for x in missing if x != m],
                "templates": templates,
                "produces": produces,
                # A template ("Permanent Castable for {C}") is a real piece
                # the deck has to supply. Left out of the count, a three-piece
                # line reads as a two-card combo.
                "pieces": len(uses) + len(templates),
            })
    for combos in out.values():
        combos.sort(key=lambda c: (len(c["also_missing"]), c["pieces"]))
    return out


def land_roster_note(row, deck_names):
    """What the roster already says about a ceiling row that is a land.

    EDHREC's land data reflects the population playing the commander, which is
    a budget population -- inclusion is the right tool for spells and the wrong
    one for lands. The roster already enumerates, per colour pair, every cycle
    slot best-first, so it answers the question inclusion cannot: is this land
    worse than what is already filling that slot.

    Returns None for anything the roster has no opinion about, and that is the
    important half. Gaea's Cradle and Urza's Saga are lands with no colour pair
    at all; annotating them "not on the roster" would put a warning on the best
    rows in the table.

    ANNOTATES, NEVER SUPPRESSES. A suppressed row is indistinguishable from a
    row that was never ranked, and a shorter table reads as less work to do --
    the same reason a capped cardlist is reported rather than dropped.
    """
    if "land" not in (row.get("type_line") or "").lower():
        return None
    slot = roster_slot(row["name"])
    key = (slot or {}).get("key") or pair_from_type_line(row.get("type_line"))
    if not key:
        return None
    # An any-colour row has a slot but no quality ordering, so it can be named
    # and not ranked. Everything off the roster entirely ranks BELOW every
    # cycle: a battle land is a downgrade to each dual it shares a pair with,
    # and it appears on no cycle to say so.
    rank = slot["rank"] if slot else OFF_ROSTER_RANK
    better = []
    if len(key) == 2 and rank is not None:
        for cycle, table in PAIR_CYCLES[:rank]:
            member = table.get(key)
            if member and member.lower() in deck_names:
                better.append((cycle, member))
    elif len(key) == 3 and rank:
        for member in TRIPLE_CYCLES.get(key, ())[:rank]:
            if member.lower() in deck_names:
                better.append(("Triome", member))
    return {"cycle": (slot or {}).get("cycle"), "key": key, "better": better,
            "on_roster": slot is not None}


def decisions_audit(decisions, cmdr, entries):
    """The decision notes, keyed for lookup, plus the two ways they go stale.

    Pure compute; report_ceiling only formats it.

    A note is a JUDGEMENT, not a measurement, and this repo does not store
    measurements -- `report_calibrate` says so in as many words. What makes a
    note storable is that it is falsifiable, and these are the two ways it
    falsifies:

    `readmitted` -- the note says CUT and the card is in the list. Someone
                    changed their mind, or added it back without seeing the
                    note. Either way the note is now arguing against the deck
                    it ships with.
    `stale`      -- the reason cites a card the deck no longer holds.
                    "Destroys your own Craterhoof Behemoth" stops being true
                    the moment Craterhoof is cut, and nothing about cutting
                    Craterhoof touches this line.

    That second one is the whole reason the reasons use [[...]]: a free-text
    reason cannot be checked at all, and an unfalsifiable note is exactly the
    stored row this repo refuses to quote.
    """
    have = {front_name(n).lower() for n in list(entries) + as_cmdrs(cmdr)}
    by_card, readmitted, stale = {}, [], []
    for d in decisions:
        key = front_name(d["card"]).lower()
        by_card.setdefault(key, []).append(d)
        if d["verdict"] in ("CUT", "TRAP") and key in have:
            readmitted.append(d)
        gone = [l["name"] for l in parse_primer_links(d["reason"])
                if front_name(l["name"]).lower() not in have]
        if gone:
            stale.append(dict(d, gone=gone))
    return {"decisions": decisions, "by_card": by_card,
            "readmitted": readmitted, "stale": stale}
