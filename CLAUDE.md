# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Most rules here exist because breaking them once produced a wrong answer. The
incident behind each one is in `KNOWN_ISSUES.md` #29. Read it before changing
or removing a rule.

## The rule that governs everything else

**No change may move a reported number unless moving it is the point of the change.**

A figure that is wrong by half a point still looks plausible, and someone acts
on it. `tests/test_golden.py` runs `verify`, `mana`, `roster`,
`variants` and `--help` over five frozen decks and asserts stdout is
byte-identical to `tests/fixtures/expected/`.

- **Refactoring?** The snapshots must not move. If they do, you changed
  behaviour: find out why before touching the snapshot.
- **Deliberately changing output?** Run
  `pytest tests/test_golden.py --regen-golden`, review the diff, and commit the
  moved snapshots *in the same commit* as the code, saying what moved and why.
  The flag blesses accidental changes just as happily.
- **Claiming a change preserves behaviour?** Run it and diff. Do not reason
  about the code.

`KNOWN_ISSUES.md` records what looked wrong and what was decided: **FIXED**,
**RESOLVED** (examined and kept on purpose) or **CHANGED** (a number moved on
purpose). Open problems are GitHub issues.

- When you decide NOT to do something, record it there, not in a commit message.
- Do not quietly "fix" a resolved entry while doing something else. Changing one
  on purpose is its own commit, with the snapshot diff shown.

## Commands

```bash
pytest                                   # whole suite, well under a minute, offline
PYTHONHASHSEED=0 pytest -q --durations=5 # exactly what CI runs
grep -rn "filter makes no black" tests/  # find a case by its label
pytest -k "filter and makes and no and black"   # -k needs and-joined tokens

python3 mana_model.py audit deck.txt --cache scry.json
python3 mana_model.py mana tests/fixtures/multi.txt --cache tests/fixtures/multi.scry.json
python3 mana_model.py variants deck.txt --swap="Clifftop Retreat->Rugged Prairie"
python3 mana_model.py verify deck.txt --format standardbrawl   # 60, not 100
python3 -m mtg_utils --help              # equivalent entry point
```

- Test names are the labels of the bugs they prevent. About half are parametrize
  ids; the rest are in docstrings, so `grep` finds either.
- `argparse` reads a leading minus as a flag: `--lands=-2,0,2`, never
  `--lands -2,0,2`.
- `--format` changes what a check MEANS: deck size, legality key, table size. It
  defaults to `commander`. `formats.py` is the whole table. Check a new key
  against a live record: a guessed one reads as "every card is illegal".
- Network subcommands: `ceiling`, `floor`, `calibrate`, `combos`, `diff`,
  `moxfield` and `pass`. `roster` and `primer` go out on a Scryfall cache miss. The rest run off the cache.

## Architecture

### Two models that answer different questions

Confusing these is the most consequential mistake available here. Any figure
quoted anywhere must say which model produced it.

- **Sources model** (`probability` in `castability.py`): "can I make these
  pips". Ignores sequencing and the cost of deploying an accelerant, so it
  **understates** whenever a spell's mana value is near the turn number.
- **Play simulation** (`playsim`): "do I have N mana on turn N". Plays a land a
  turn and deploys accelerants, reported on the play and on the draw.

They disagree by design on a deck running rituals; do not reconcile them.

- A ritual is **not** a mana source. Anything that counts accelerants uses
  `build_accel_profiles` only; `build_ritual_profiles` is disjoint from it and
  feeds `playsim` alone.
- Mana sources are lands **plus** accelerants of mana value ≤ 3 plus MDFC land
  backs. Restricted mana is flagged and excluded from generic totals.
- `at_least_in_draw()` counts cards in the draw. It is **not** a castability
  figure and is used for the opening-hand land count only.

### Compute is separate from printing

Functions in `analysis.py` and below return data; the `report_*` printers only
format it, so tests assert on numbers rather than stdout. New logic never goes
inside a printer.

Fetching is not computing: printers may call out. These do, and the list must
stay complete, because it is what gets grepped: `report_roster`, `report_own`,
`report_combos`, `report_diff`, `report_ceiling`, `report_floor`,
`report_calibrate`, `report_pass`. `report_calibrate` is the one printer that also
measures; leave it whole.

### castability.py is written for speed

It is the one file optimised rather than written plainly, and its oddities are
correctness constraints. Read #18 and #29 before touching it.

- **A cache key must hold everything the answer depends on.** If the SOLVER
  reads a field it belongs in `_sig_id`; if the loop around it reads anything
  else, draw order included, that belongs in the draw key.
- A hand is an integer, six bits per source signature. `castable` refuses to
  pack more than 63 sources.
- Caches may be dropped at any time. The interning tables (`_SIG_IDS`,
  `_SIG_DATA`, `_SIG_POW`) may not.
- `random.shuffle` and `random.sample` are reimplemented bit for bit. The loop
  that drains the rest of the generator is not dead code.
- Replicates run in worker processes (`parallel.pmap`), each with its own seed.
  One must never read state another wrote.
- Rewriting the solver? `tests/test_solver_equivalence.py` says whether the
  answer changed. The snapshots alone will not.

### Module map

`cards.py` → `profiles.py` → `castability.py` → `analysis.py` → `report/` →
`cli.py`, with these alongside:

| file | holds |
|---|---|
| `formats.py` | three facts per format; imports nothing |
| `brackets.py` | official bracket limits and the dated fast-mana list |
| `deck_pass.py` | the plan file, and what fails a `pass` |
| `categories.py` | what a card does, by Scryfall tag: ramp, removal, wipes... |
| `sources/tags.py` | the tag file `pass` counts with, one download a month |
| `sources/ranking.py` | the EDHREC fetch and guards `ceiling` and `floor` share; prints nothing |
| `sources/arena.py` | the `(SET) NUMBER` an Arena line needs; `pick_arena_printing` is pure so it can be tested |
| `report/mana.py` | `mana`, `variants`, the named swap: everything Monte Carlo |
| `report/deck.py` | `verify`, `roster`, `combos`, `primer`, `floor` |
| `report/own.py` | `own` and its Arena wildcards, `ceiling` |
| `report/live.py` | `diff`, `calibrate` |
| `report/deck_pass.py` | `pass` |

- A new printer must be added to `__all__` in `report/__init__.py`.
- Constants live with their consumer, not in a shared module.
- `mana_model.py` is the entry point and a shim: `import mana_model` exposes
  everything `mtg_utils` does.
- **A command, flag or library name goes only on purpose.** Removing one needs a
  `KNOWN_ISSUES.md` entry saying why and what replaces it, and a removed command
  names that replacement and exits 2 for one release (`REMOVED` in `cli.py`).
  Never rename one in passing. A new flag must default to what the tool already
  did.
- The `--help` banner is `mtg_utils.__doc__`. Do not switch it to `cli.py`'s own
  `__doc__`.

## Fixtures

**`tests/fixtures/` is frozen input. Never edit one; add a new one.** Its
`README.md` says what each file is for. Several look trimmable and are not:

- The five decks each cover a shape the others cannot fail: mono, multicolour,
  colourless (the only `{C}` pips), a partner pair (98-card library) and a
  60-card Standard Brawl list.
- Cardlist LENGTHS in `ceiling.rec.json` and `floor.rec.json` are signals.
- Caches pin prices and ranks that drift daily, so regenerating one changes
  output with no code change.
- To cover a card no deck runs, add a cache with no deck, like
  `fetchland.scry.json`. A sixth golden deck costs another `variants` sweep.

## Rules for tests

- The suite is offline and must stay so. `_no_network` refuses `curl`
  everywhere; a test wanting a canned response patches `subprocess.run` itself.
- **Patch a dependency by name with `patch_everywhere`**, never on the module
  you think owns it. The wrong module "succeeds" and calls the real thing.
- `scry_fetch` writes its cache back, so copy a fixture to tmp first. Ownership
  needs `load_fixture_collection`.
- **Mutation-check every new case.** Revert the code it guards, confirm the case
  fails, restore. Export `PYTHONDONTWRITEBYTECODE=1`, or a stale `.pyc` can hide
  the failure. Assert the positive case, not only the absence.
- **Fixture strings are verbatim Scryfall text**, never invented wording.
- Cases that look redundant usually are not. Make each able to fail alone.

## Constraints that will re-break if "modernised"

- **Standard library only.** `pytest` is the sole dev dependency.
- **Call Moxfield with `curl` and a full Chrome User-Agent.** `urllib` gets a
  403 whatever its headers. Behind a TLS-terminating proxy, so does `curl`.
- **Scryfall limits differ by endpoint.** `/cards/collection` takes 0.1–0.2s
  between calls; `/cards/search`, `rulings_uri` and `prints_search_uri` need
  about 0.5s plus backoff. Guard every search loop and assert the result count.
- **Scryfall's `legalities` is per CARD, not per printing.**
- **What a card does comes from Scryfall's tags, never from searching its
  text.** Tags are a tree: `tutor` and `draw` hold no cards themselves, only
  child tags do.
- **Reduce both sides of every name comparison with `front_name`.** EDHREC and
  Arena use front faces; Moxfield and Spellbook use `A // B`. Spellbook sent a
  front face drops the card and answers about a different deck.
- **Silence is not evidence.** Remove a row only on `says_illegal`, never on
  `not is_legal`.
- **EDHREC ranks a COMMANDER population in every format.** The warning
  (`population_mismatch`) prints above the first figure.
- **A card EDHREC does not rank is never 0%.** It is bounded by its cardlist's
  floor. Only a list named for a card type bounds anything
  (`FLOOR_HEADER_STEMS`; the Sorcery stem is `Sorcer` on purpose).
- **The EDHREC slug drops apostrophes; it does not hyphenate them.** A wrong
  slug returns 403, not 404.
- **A partner pair in the wrong order answers 200 with a redirect and no
  cards.** The slug sorts, `edhrec_fetch` follows the redirect, and the printers
  refuse a page that ranked nothing. Keep all three.
- **Do not reformat wholesale.** Formatting is its own commit.
- **Comments that explain why a line exists usually name a bug it prevents.**
  Delete one only after checking that bug can no longer happen, and move it with
  its code.

## Environment

The ManaBox export is `--collection`, else `$MTG_COLLECTION`, else the
`COLLECTION` default in `sources/collection.py`, an absolute path that does not
exist in CI. A missing file is a SystemExit.
