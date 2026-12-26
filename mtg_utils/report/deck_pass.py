"""The full deck pass, a few lines per deck. NETWORK: Scryfall on a cache
miss, Commander Spellbook every time, Scryfall's tags once a month, EDHREC's
average deck once a commander, Arena printings with `--arena`."""
import contextlib
import io
import os
from concurrent.futures import ThreadPoolExecutor

from mtg_utils.analysis import (analyse_mana, buy_list, commander_lines,
                                compare_swap, verify)
from mtg_utils.castability import PLAYSIM_TURNS
from mtg_utils.categories import category_changes, deck_categories
from mtg_utils.deck_pass import combo_changes, pass_failures, same_deck
from mtg_utils.decklist import (apply_swaps, flat, read_decklist,
                                repeatable_adds, write_arena_deck, write_deck)
from mtg_utils.formats import DEFAULT_FORMAT, deck_size
from mtg_utils.report.deck import bracket_line
from mtg_utils.report.mana import _swap_row
from mtg_utils.sources.arena import arena_printings
from mtg_utils.sources.collection import load_collection
from mtg_utils.sources.edhrec import edhrec_average
from mtg_utils.sources.scryfall import scry_fetch
from mtg_utils.sources.spellbook import spellbook
from mtg_utils.sources.tags import tag_fetch

NAMES_SHOWN = 5


def _names(names):
    more = len(names) - NAMES_SHOWN
    return ", ".join(names[:NAMES_SHOWN]) + (f" and {more} more" if more > 0
                                             else "")


def _mana(cmdr, entries, after, scry, swaps, budget):
    """The commander's own lines, and every line the swaps clearly moved."""
    labels = []
    for label, mv, _pips in commander_lines(cmdr, scry):
        if mv > budget["turns"]:
            print(f"  {label}: not measured, it costs {mv} and the play sim "
                  f"stops at turn {budget['turns']} (--turns)")
        else:
            labels.append(label)
    if not swaps:
        sim = analyse_mana(cmdr, after, scry, **budget)["sim"]
        for label in labels:
            play, draw = (sim[s]["lines"][label][0] for s in ("play", "draw"))
            print(f"  {label + ' (play sim)':44s} {play:6.1f}% on the play, "
                  f"{draw:.1f}% on the draw")
        return []
    c = compare_swap(cmdr, entries, scry, swaps, **budget)
    # The label carries the side, and the two models never share a row.
    own = {f"{l} (on {s})" for l in labels for s in ("play", "draw")}
    rows = ([("play sim", r) for r in c["play"]]
            + [("sources model", r) for r in c["sources"]])
    for model, r in rows:
        if r["label"] in own or r["beyond_noise"]:
            print(f"{_swap_row(r)}   {model}")
    # A cost only one of the two decks has cannot be compared, and a new one
    # is often the hardest spell in the list.
    new = {r[1:4]: r for r in c["after"]["all_rows"]}
    warnings = [f"new cost, {100 * new[k][0]:.1f}% by turn {k[0]} (sources "
                f"model): {_names(new[k][4])}" for k in c["sources_only_after"]]
    moved = sum(r["beyond_noise"] for _m, r in rows)
    if not moved:
        return warnings
    return warnings + [f"mana: {moved} of {len(rows)} lines moved beyond noise "
            f"(about 1 in 20 does by chance)"]


def _combo_check(asked, swaps):
    """`asked` holds the running lookups: the new list, then the old one."""
    try:
        now, was = asked[0].result(), asked[-1].result()
    except SystemExit:
        return ["combos not checked: Commander Spellbook did not answer"]
    c = combo_changes(was, now)
    print(f"  {'combos in the deck':44s} "
          + (f"{c['before']} -> {c['after']}" if swaps else f"{c['after']}"))
    return ([f"combo gained: {x}" for x in c["gained"]]
            + [f"combo lost: {x}" for x in c["lost"]])


def _average(cmdr, ids, cache, rec_cache):
    """{label: count} in EDHREC's average deck, or a reason there is none."""
    try:
        deck = edhrec_average(cmdr, rec_cache)
        if not deck:
            return "EDHREC did not send one for this commander"
        scry, nf = scry_fetch(list(deck), cache)
    except SystemExit as e:
        return str(e)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        # A reference column, so not even a damaged cache may stop the pass.
        return f"it could not be read ({e!r})"
    if nf:
        return f"Scryfall does not know {_names(nf)} in EDHREC's average deck"
    got = deck_categories(deck, scry, ids)["in"]
    return {label: sum(cards.values()) for label, cards in got.items()}


def _categories(entries, after, scry, swaps, tags, average, show):
    """What the cards do, before and after. Returns the losses, as lines."""
    date, ids = tags
    now = deck_categories(after, scry, ids)
    rows = category_changes(deck_categories(entries, scry, ids), now)
    avg = average if isinstance(average, dict) else None
    print(f"  {f'categories (Scryfall tags of {date})':44s} "
          + ("before  after" if swaps else "        cards")
          + ("  average deck" if avg else ""))
    losses = []
    for r in rows:
        print(f"    {r['label']:42s} "
              + (f"{r['before']:6d}" if swaps else " " * 6)
              + f"  {r['after']:5d}"
              + (f"  {avg[r['label']]:12d}" if avg else "")
              + (f"   {r['lost'].upper()}" if r["lost"] else ""))
        for side in ("out", "in"):
            if r[side]:
                print(f"      {side}: {', '.join(r[side])}")
        if show and now["in"][r["label"]]:
            print(f"      cards: {', '.join(sorted(now['in'][r['label']]))}")
        if r["lost"]:
            losses.append(f"{r['label']}: {r['lost']}, {r['before']} -> "
                          f"{r['after']}, out: {', '.join(r['out'])}")
    if show and now["none"]:
        print(f"    in none of these: {', '.join(now['none'])}")
    print("    A card can count in several. Lands and the commander are left out."
          + (f"\n    No average deck: {average}." if isinstance(average, str)
             else ""))
    return losses


def _write(out, cmdr, before, after, size, fmt, arena_cache):
    """Write `after` to `out` and read it back, or raise SystemExit.

    Built beside `out` and moved over it once it has read back, so a deck that
    fails leaves no half-checked file. The writers' own banner is swallowed:
    this report says the same thing in one line.
    """
    tmp = out + ".part"
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            if arena_cache:
                prints, missing = arena_printings(flat(cmdr, after), fmt,
                                                  arena_cache)
                if missing:
                    raise SystemExit("no importable Arena printing: "
                                     + ", ".join(missing))
                write_arena_deck(cmdr, after, tmp, prints,
                                 list(after - before), size=size, fmt=fmt)
            else:
                write_deck(cmdr, after, tmp, size=size, fmt=fmt)
                if not same_deck(cmdr, after, *read_decklist(tmp)):
                    raise SystemExit("the file does not read back as the deck")
        os.replace(tmp, out)
    except (AssertionError, OSError) as e:
        raise SystemExit(f"could not write {out}: {e}")
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _one(path, swaps, out, cache, owned, budget, fmt, size, bracket,
         arena_cache, tags, rec_cache, show, losses):
    """(failures, warnings) for one deck, printing its figures on the way.
    Adds the categories the swaps emptied or halved to `losses`."""
    try:
        cmdr, entries = read_decklist(path)
    except (OSError, UnicodeDecodeError) as e:
        return [f"cannot read the decklist, which must be UTF-8 text: {e}"], []
    if not cmdr:
        return ["no commander line"], []
    adds = [add for _cut, add in swaps]
    try:
        scry, _nf = scry_fetch(flat(cmdr, entries) + adds, cache)
        after = apply_swaps(cmdr, entries, swaps, repeatable_adds(swaps, scry))
    except SystemExit as e:
        return [str(e).removeprefix("--swap: ")], []
    v = verify(cmdr, after, scry, fmt)
    if v["bracket_floor"]:
        print(bracket_line(v))
    failures = pass_failures(v, size, fmt, bracket)
    # An add that a later swap cut again is in neither deck, so verify never
    # saw it, and the comparison cannot run without it.
    failures += [f"{n}: not found on Scryfall" for n in adds
                 if n.lower() not in scry and n not in after]
    warnings = []
    if v["stale_game_changers"]:
        warnings.append(f"the Scryfall cache has old Game Changer flags: "
                        f"{', '.join(v['stale_game_changers'])}")
    if failures:
        return failures, warnings
    print(f"  {v['total']} cards, legal, colours and copies ok")
    # Spellbook takes about a second an answer, as long as the simulation, so
    # it is asked about both lists while that runs, and EDHREC with it.
    with ThreadPoolExecutor(3) as ex:
        # EDHREC only has Commander decks.
        average = (ex.submit(_average, cmdr, tags[1], cache, rec_cache)
                   if tags and (fmt or DEFAULT_FORMAT) == DEFAULT_FORMAT
                   else None)
        asked = [ex.submit(spellbook, cmdr, deck, scry)
                 for deck in ([after, entries] if swaps else [after])]
        warnings += _mana(cmdr, entries, after, scry, swaps, budget)
        warnings += _combo_check(asked, swaps)
        if tags:
            losses += _categories(entries, after, scry, swaps, tags,
                                  average and average.result(), show)
    if owned is not None:
        buy = buy_list(cmdr, after, scry, owned)
        cards = [c for b in buy["buckets"].values() for c in b]
        if cards:
            unpriced = sum(not p for _n, p, _r in cards)
            warnings.append(
                f"not owned: {len(cards)}, ${buy['total_usd']:,.2f}"
                + (f" plus {unpriced} with no price" if unpriced else "")
                + f": {_names(sorted(n for n, _p, _r in cards))}")
    if out:
        try:
            _write(out, cmdr, entries, after, size, fmt, arena_cache)
        except SystemExit as e:
            return [str(e)], warnings
        print(f"  wrote {out}, read back ok")
    return [], warnings


def report_pass(decks, cache=None, fmt=None, size=None, bracket=None,
                sims=8000, trials=20000, seed=17, reps=3, jobs=1,
                arena_cache=None, turns=PLAYSIM_TURNS, rec_cache=None,
                tag_cache=None, show_categories=False):
    """Check each (path, swaps, out path or None). True when all of them pass.

    Only a broken rule fails a deck; everything else is a warning. A deck that
    fails writes nothing and the rest still run. `arena_cache` writes Arena
    imports instead of decklists.

    A category the swaps emptied or halved is repeated at the very end, because
    warnings further up got read past.
    """
    size = deck_size(fmt) if size is None else size
    budget = dict(sims=sims, trials=trials, seed=seed, reps=reps, jobs=jobs,
                  turns=turns)
    try:
        owned = load_collection()
    except SystemExit:
        owned = None
        print("\nWARNING: no collection export, so ownership is not checked "
              "(--collection PATH)")
    try:
        *tags, problem = tag_fetch(tag_cache)
        problem = problem and f"categories: {problem}"
    except SystemExit as e:
        tags, problem = None, f"categories not counted: {e}"
    failed, lost = [], []
    for path, swaps, out in decks:
        print(f"\n=== {path} ===", flush=True)
        for cut, add in swaps:
            print(f"  cut {cut}  ->  add {add}")
        losses = []
        failures, warnings = _one(path, swaps, out, cache, owned, budget, fmt,
                                  size, bracket, arena_cache, tags, rec_cache,
                                  show_categories, losses)
        lost += [f"{path}: {x}" for x in losses]
        for w in warnings:
            print(f"  WARN  {w}")
        for f in failures:
            print(f"  FAIL  {f}")
        if failures and out:
            print(f"  {out} not written")
        print(f"  {'FAILED' if failures else 'PASSED'}", flush=True)
        if failures:
            failed.append(path)
    print(f"\n{len(decks) - len(failed)} of {len(decks)} passed"
          + (f"; failed: {', '.join(failed)}" if failed else ""))
    for line in ([problem] if problem else []) + lost:
        print(f"WARNING: {line}")
    return not failed
