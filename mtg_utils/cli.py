"""argparse wiring. Same subcommands, same flags, same argument names."""
import argparse
import os
import sys
import time

from mtg_utils import __doc__ as _BANNER
from mtg_utils.analysis import named_lines
from mtg_utils.castability import PLAYSIM_MAX_TURNS, PLAYSIM_TURNS
from mtg_utils.deck_pass import parse_plan
from mtg_utils.decklist import (decision_lines, flat, parse_swaps, read_decklist,
                                split_names, write_arena_deck, write_deck)
from mtg_utils.formats import DEFAULT_FORMAT, FORMATS, deck_size
from mtg_utils.parallel import default_jobs
from mtg_utils.report import (report_arena_wildcards, report_calibrate,
                              report_combos, report_contention,
                              report_ceiling, report_diff, report_floor,
                              report_mana,
                              report_own, report_pass, report_primer,
                              report_roster,
                              report_skeleton,
                              report_swap, report_variants, report_verify)
from mtg_utils.sources import collection
from mtg_utils.sources.arena import arena_printings
from mtg_utils.sources.edhrec import EDHREC_PAGES
from mtg_utils.sources.moxfield import moxfield_deck
from mtg_utils.sources.scryfall import scry_fetch

TESTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests")


def selftest():
    """Run the pytest suite. Still a subcommand, so the CLI contract holds.

    The assertions that used to live in this file are now pytest cases with
    their names kept verbatim, plus the golden suite that diffs this code's
    output against the frozen reference. Running it is no longer a one-second
    job -- it is the whole suite, including the Monte Carlo passes over three
    real decks -- but it is the same question: did anything move.

    pytest is the only dev dependency; the package itself is standard library
    only, so the import is deliberately late and the failure explicit.
    """
    try:
        import pytest
    except ImportError:
        raise SystemExit(
            "selftest runs the pytest suite: pip install pytest\n"
            "(mtg_utils itself needs nothing but the standard library)")
    if not os.path.isdir(TESTS_DIR):
        raise SystemExit(f"no tests/ directory at {TESTS_DIR} -- selftest needs "
                         "the repository, not just an installed package")
    return pytest.main([TESTS_DIR])


# ============================================================ CLI
def run():
    """main(), for the two entry points: output piped into `head` or a pager
    that closes early ends the run quietly instead of with a traceback."""
    try:
        main()
        sys.stdout.flush()
    except BrokenPipeError:
        # Python flushes stdout again at exit; point it somewhere that cannot
        # raise, or the traceback comes back from the interpreter's shutdown.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(1)


def _pass_decks(ap, a):
    """[(deck, swaps, out path or None)] for `pass`, checked before any runs.

    A clash found halfway through a batch would leave some decks written.
    """
    if bool(a.plan) == bool(a.target):
        ap.error("`pass` needs a decklist or --plan, and not both")
    if a.plan and (a.swap or a.out):
        ap.error("--plan holds the swaps, and --out names one file; use "
                 "--out-dir with it")
    if a.out and a.out_dir:
        ap.error("use --out or --out-dir, not both")
    if a.arena and not (a.out or a.out_dir):
        ap.error("--arena chooses what `pass` writes; add --out or --out-dir")
    for path in filter(None, (a.plan, a.target)):
        if not os.path.isfile(path):
            ap.error(f"no file at {path}")
    decks = parse_plan(a.plan) if a.plan else [(a.target, parse_swaps(a.swap))]
    if a.out_dir:
        outs = [os.path.join(a.out_dir, os.path.basename(p)) for p, _s in decks]
    else:
        outs = [a.out]
        if a.plan:
            outs = [None] * len(decks)
    # Lowered: a Mac's file system keeps A.txt and a.txt in one file.
    def same(path):
        return os.path.realpath(path).lower()
    taken = {same(p): p for p in [a.plan, *(p for p, _s in decks)] if p}
    for out in filter(None, outs):
        if same(out) in taken:
            ap.error(f"{out} would overwrite {taken[same(out)]}")
        taken[same(out)] = f"the file for another deck, {out}"
        if not a.out_dir and not os.path.isdir(os.path.dirname(out) or "."):
            ap.error(f"no folder at {os.path.dirname(out)}")
    if a.out_dir:
        try:
            os.makedirs(a.out_dir, exist_ok=True)
        except OSError as e:
            ap.error(f"cannot create {a.out_dir}: {e}")
    return [(p, s, o) for (p, s), o in zip(decks, outs)]


def main():
    ap = argparse.ArgumentParser(description=_BANNER,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fetch", "verify", "mana", "variants", "combos",
                                    "own", "contention", "moxfield", "write", "audit",
                                    "roster", "diff", "selftest", "calibrate", "ceiling",
                                    "floor", "skeleton", "primer", "pass"])
    ap.add_argument("target", nargs="?", default=None,
                    help="decklist path, or deck id for `moxfield`; unused by `selftest`")
    ap.add_argument("--cache", default="scry.json")
    # sims/trials are the budget for the WHOLE measurement, split across
    # --reps. Defaults are unchanged from before replicates existed, so the
    # default run does the same work and the reported mean is exactly as
    # precise as it was -- the error bar comes from re-slicing, not from
    # doing more.
    ap.add_argument("--sims", type=int, default=8000,
                    help="total sources-model sims, split across --reps")
    ap.add_argument("--trials", type=int, default=20000,
                    help="total play-sim trials, split across --reps")
    ap.add_argument("--reps", type=int, default=3,
                    help="replicates used to estimate the +/- on each figure")
    ap.add_argument("--seed", type=int, default=17,
                    help="base RNG seed; replicate i uses seed+i")
    # Output is identical at any value: each replicate owns its generator, so
    # which process runs it cannot change what it draws.
    ap.add_argument("--jobs", type=int, default=default_jobs(),
                    help="mana/variants: worker processes for the Monte "
                         "Carlo replicates (default: one per CPU); every "
                         "figure is identical at any value")
    ap.add_argument("--out", default=None)
    ap.add_argument("--decks", default="", help="comma-separated Moxfield ids")
    ap.add_argument("--lands", default="-2,0,2",
                    help="land count deltas, e.g. -2,0,2 (leading minus needs --lands=-2,0,2)")
    ap.add_argument("--accel", default="0,2", help="accelerant count deltas")
    ap.add_argument("--adds", default="",
                    help="write: card names the output must contain, 'A,B'; "
                         "if a name contains a comma, separate with ';' "
                         "instead -- a lone name needs a trailing one, "
                         "--adds='Ghalta, Primal Hunger;'")
    ap.add_argument("--cuts", default="",
                    help="write: card names the output must NOT contain; same "
                         "separator rule as --adds, and note that a mis-split "
                         "cut PASSES vacuously, so use ';' when in doubt")
    ap.add_argument("--arena-cache", default="arena.json",
                    help="write/pass --arena: on-disk cache of Arena printings, "
                         "one Scryfall search per card on a miss")
    ap.add_argument("--collection", default=None,
                    help="ManaBox CSV export read for ownership (own, roster, "
                         "ceiling, contention, audit, pass); defaults to "
                         "$MTG_COLLECTION")
    ap.add_argument("--rec-cache", default="edhrec.json",
                    help="ceiling/floor: on-disk cache for EDHREC / edhtop16 pages")
    ap.add_argument("--cedh", action="store_true",
                    help="ceiling/floor: use edhtop16 tournament data instead of "
                         "EDHREC. edhtop16 no longer accepts outside queries, "
                         "so this works only from an existing --rec-cache")
    ap.add_argument("--bar", type=float, default=50.0,
                    help="ceiling: inclusion %% above which a missing card is "
                         "reported; floor: the same line, read the other way "
                         "-- an in-deck card below it is a cut candidate")
    ap.add_argument("--no-combos", action="store_true",
                    help="ceiling: skip the Commander Spellbook cross-check "
                         "(on by default)")
    ap.add_argument("--sort", choices=["inclusion", "synergy"],
                    default="inclusion",
                    help="ceiling/floor: order the reported rows; the bar "
                         "stays on inclusion either way")
    ap.add_argument("--primer", default=None,
                    help="primer: path to the primer markdown to check")
    ap.add_argument("--swap", default="",
                    help="variants/pass: named swaps, 'Cut->Add,Cut2->Add2' "
                         "(use ';' between pairs if a name contains a comma)")
    # The format is what the 100-card assumption used to be, said out loud:
    # deck size, which Scryfall legality key to read, and how many players are
    # at the table. Default `commander`, so every existing invocation means
    # exactly what it meant.
    ap.add_argument("--format", default=DEFAULT_FORMAT, dest="fmt",
                    choices=sorted(FORMATS),
                    help="deck format: sets the expected deck size, the "
                         "legality key checked, and the table size the "
                         "play/draw framing assumes")
    ap.add_argument("--arena", action="store_true",
                    help="own: report wildcard cost by rarity instead of a "
                         "paper buy list; write/pass: emit an Arena import block")
    ap.add_argument("--turns", type=int, default=PLAYSIM_TURNS,
                    help=f"mana/pass: how far the play simulation runs "
                         f"(default {PLAYSIM_TURNS}, at most "
                         f"{PLAYSIM_MAX_TURNS}); a line landing later is not "
                         f"measured")
    ap.add_argument("--lines", default="",
                    help="mana: also measure these cards in the play "
                         "simulation, each at its own turn beside its "
                         "baseline, 'A;B'; same separator rule as --adds")
    # One spelling, no alias. argparse renders an aliased option differently
    # on 3.13 ("--colours, --colors COLOURS") than on 3.11 and 3.12
    # ("--colours COLOURS, --colors COLOURS"), and `--help` is one snapshot
    # checked on all three -- an alias makes it unsatisfiable. No other flag
    # here has one, which is why nothing tripped on it before.
    ap.add_argument("--colours", default="", dest="colours",
                    help="roster: walk these colours instead of the "
                         "commander's whole identity, e.g. --colours BRG; "
                         "narrows only, never widens")
    ap.add_argument("--size", type=int, default=None,
                    help="verify/write/pass: expected total cards including "
                         "commanders; defaults to the --format's size")
    ap.add_argument("--bracket", type=int, choices=[1, 2, 3, 4, 5], default=None,
                    help="verify/pass: the official bracket this deck is meant "
                         "for; exits 2 when its Game Changers rule that out "
                         "or a card is not found")
    ap.add_argument("--page", choices=EDHREC_PAGES, default=None,
                    help="ceiling/floor: read EDHREC's page for one bracket, "
                         "by EDHREC's own label, instead of all decks")
    ap.add_argument("--plan", default=None,
                    help="pass: a file of decks and their swaps, '[deck.txt]' "
                         "lines each followed by 'Cut -> Add' lines")
    ap.add_argument("--out-dir", default=None,
                    help="pass: write each deck here under its own file name")
    a = ap.parse_args()
    if a.bracket and a.fmt != "commander":
        ap.error("--bracket is a Commander rule; drop it or the --format")
    if a.page and a.cedh:
        ap.error("--page picks an EDHREC page and --cedh reads edhtop16; "
                 "use one of them (EDHREC's own cEDH page is --page=cedh)")
    # Checked here, before anything prints: under `audit` the verify block
    # runs first, and a horizon the simulation cannot hold would otherwise
    # fail after output that reads like a normal run.
    if not 1 <= a.turns <= PLAYSIM_MAX_TURNS:
        ap.error(f"--turns must be between 1 and {PLAYSIM_MAX_TURNS}, got "
                 f"{a.turns} -- the play simulation packs each hand into "
                 f"six-bit fields and cannot run further")
    if a.collection:
        collection.COLLECTION = a.collection
    size = a.size if a.size is not None else deck_size(a.fmt)

    if a.cmd == "selftest":
        sys.exit(selftest())
    if a.cmd == "calibrate":
        report_calibrate([x for x in a.decks.split(",") if x],
                         a.cache, a.sims, a.trials, user=a.target, fmt=a.fmt)
        return
    if a.cmd == "pass":
        sys.exit(0 if report_pass(
            _pass_decks(ap, a), a.cache, a.fmt, size, a.bracket, a.sims,
            a.trials, a.seed, a.reps, a.jobs,
            a.arena_cache if a.arena else None, a.turns) else 2)
    if not a.target:
        ap.error(f"`{a.cmd}` needs a target")

    if a.cmd == "moxfield":
        name, cmdrs, main = moxfield_deck(a.target)
        # One header, not two. This printed a bare "# {name} (fetched ...)"
        # here AND built a second, fuller one into the text below -- so stdout
        # carried both, and writing to --out still printed the bare one to the
        # terminal. The header that survives is the one carrying the deck id,
        # because that is the provenance a delta has to name.
        out = list(cmdrs) + [""]
        out += [f"{q} {n}" for n, q in sorted(main.items(), key=lambda x: x[0].lower())]
        header = (f"# {name}  (deck {a.target}, fetched "
                  f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})")
        text = header + "\n" + "\n".join(out) + "\n"
        if a.out:
            open(a.out, "w", encoding="utf-8").write(text)
            print(f"wrote {a.out}")
        else:
            print(text)
        return

    cmdr, entries = read_decklist(a.target)
    if not cmdr:
        ap.error(f"no commander line found in {a.target}")
    if a.cmd == "diff":
        ids = [x for x in a.decks.split(",") if x]
        if len(ids) != 1:
            ap.error("`diff` needs exactly one --decks <publicId>")
        sys.exit(0 if report_diff(cmdr, entries, ids[0]) else 2)
    # Parsed before the fetch so the cards a swap ADDS are looked up too --
    # they are not in the decklist, and measuring a swap against a card the
    # cache has never seen would silently model it as producing nothing.
    swaps = parse_swaps(a.swap)
    scry, nf = scry_fetch(flat(cmdr, entries) + [add for _cut, add in swaps],
                          a.cache)
    if nf:
        print("SCRYFALL NOT FOUND (front-face names only!):", nf)

    # Resolved before anything prints, for the same reason --turns is checked
    # early: under `audit` a refused name would otherwise surface after a
    # verify block that reads like a normal run.
    extra_lines = (named_lines(split_names(a.lines), cmdr, entries, scry, a.turns)
                   if a.cmd in ("mana", "audit") else ())

    if a.cmd in ("verify", "audit"):
        v = report_verify(cmdr, entries, scry, a.fmt, size, a.bracket)
        # `audit` goes on to its other reports and always exits 0.
        # A card nobody could look up might be a Game Changer, so a list
        # holding one has not been shown to fit.
        if a.cmd == "verify" and a.bracket and (
                v["bracket_floor"] > a.bracket or v["not_found"]):
            sys.exit(2)
    if a.cmd in ("mana", "audit"):
        report_mana(cmdr, entries, scry, a.sims, a.trials, a.seed,
                    reps=a.reps, turns=a.turns, fmt=a.fmt, jobs=a.jobs,
                    extra_lines=extra_lines)
    if a.cmd == "skeleton":
        report_skeleton(cmdr, entries, scry)
    if a.cmd == "primer":
        if not a.primer:
            ap.error("`primer` needs --primer <path to the primer>")
        # Non-zero on a finding, so this is usable as a pre-commit or CI
        # check. A validator that always exits 0 is a validator whose output
        # nobody reads twice.
        sys.exit(0 if report_primer(cmdr, entries, scry, a.primer,
                                    a.cache)["ok"] else 2)
    if a.cmd == "ceiling":
        report_ceiling(cmdr, entries, scry, a.cache, a.rec_cache, a.cedh,
                       a.bar, a.sort, not a.no_combos, a.target, a.fmt,
                       page=a.page)
    if a.cmd == "floor":
        # No --cache here, unlike `ceiling`: every card floor ranks is in the
        # decklist, so the fetch above already has its type line.
        report_floor(cmdr, entries, scry, a.rec_cache, a.cedh, a.bar, a.sort,
                     a.fmt, page=a.page)
    if a.cmd in ("roster", "audit"):
        report_roster(cmdr, entries, scry, a.cache, a.fmt, a.colours)
    if a.cmd == "variants":
        if swaps:
            report_swap(cmdr, entries, scry, swaps, a.sims, a.trials,
                        a.seed, a.reps, a.jobs)
        else:
            report_variants(cmdr, entries, scry,
                            [int(x) for x in a.lands.split(",")],
                            [int(x) for x in a.accel.split(",")], a.trials,
                            a.seed, a.reps, a.jobs)
    if a.cmd in ("combos", "audit"):
        # The cache is passed so the names sent to Spellbook are the full
        # `A // B` form it matches on -- see spellbook_name.
        report_combos(cmdr, entries, scry, a.fmt)
    if a.cmd in ("own", "audit"):
        # Two printers, one subcommand: `own` prices what is missing against a
        # paper collection, `own --arena` counts what the list costs in
        # wildcards. Neither answers the other's question.
        if a.arena:
            report_arena_wildcards(cmdr, entries, scry)
        else:
            report_own(cmdr, entries, scry)
    if a.cmd == "contention":
        report_contention(cmdr, entries, [x for x in a.decks.split(",") if x],
                          a.arena)
    if a.cmd == "write":
        if a.arena:
            # NETWORK on a cache miss: one search per distinct card. The
            # misses are reported BEFORE the write is attempted, so a list
            # with an unavailable card says which card rather than failing on
            # the first line that has no printing.
            prints, missing = arena_printings(flat(cmdr, entries), a.fmt,
                                              a.arena_cache)
            if missing:
                print(f"  NO IMPORTABLE ARENA PRINTING ({len(missing)}): "
                      f"{', '.join(missing)}")
            write_arena_deck(cmdr, entries, a.out or "final_deck_arena.txt",
                             prints, split_names(a.adds), split_names(a.cuts),
                             size=size, fmt=a.fmt)
        else:
            write_deck(cmdr, entries, a.out or "final_deck.txt",
                       split_names(a.adds), split_names(a.cuts),
                       size=size, fmt=a.fmt, notes=decision_lines(a.target))
