# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## The rule that governs everything else

**No change may move a reported number unless moving it is the point of the change.**

Almost every function here encodes a bug that once shipped a wrong figure into a
document someone acted on. A refactor that shifts a probability by half a point
is worse than no refactor, because the number still looks plausible. The golden
suite exists to make that impossible by accident:
`tests/test_golden.py` runs `verify`, `mana`, `roster`, `skeleton`, `variants`
and `--help` over **five** frozen decks and asserts stdout is byte-identical to
committed snapshots in `tests/fixtures/expected/`. `variants` is snapshotted at
`--trials=2000` rather than the default, because it sweeps six configurations and
at full budget would cost the suite more than everything else in it together.

- **Refactoring?** The snapshots must not move. If they do, you changed
  behaviour — find out why before touching the snapshot.
- **Deliberately changing output?** Regenerate with
  `pytest tests/test_golden.py --regen-golden`, review the diff, and commit the
  moved snapshots *in the same commit* as the code, saying what moved and why.
  That flag rewrites the definition of correct output from the current code, so
  it will just as happily bless an accidental change — only reach for it when
  moving the number is the point.
- **Claiming a change is behaviour-preserving?** Run it and diff. Do not reason
  about the code.

`KNOWN_ISSUES.md` is the durable record of things that look wrong. Every entry
in it is now marked **FIXED**, **RESOLVED** or **CHANGED** — resolved meaning
the behaviour was examined and deliberately kept, with the reasoning written
down; changed meaning a reported number was moved on purpose, with what moved
written down beside it. Open problems are GitHub issues, not entries here.

#21 and #22 came out of the first run of this toolchain on a deck it had
never seen — a 60-card Standard Brawl list. #21 moved numbers on three
fixtures and supersedes one row of #13; #22 is what that same run deliberately
did NOT change.

Its job did not end when the list emptied. It exists because "a finding that
lives only in scrollback is a finding that gets rediscovered", so when you
decide NOT to do something, record it there rather than in a commit message
nobody greps. #13 (conditional accelerants), #14 (no mulligan model), #18
(where the Monte Carlo optimisation stops, and the faster ideas that were
measured and rejected), #20 (what `floor` can and cannot say about a card
the ranking page never ranked), #22 (what the format-awareness pass
deliberately left alone), #24 (what the 2026-09 audit left alone), #25
("any combination of" read as one mana) and #26 (three-Island conditions and
counter lands) are all
that shape: deliberate limitations,
priced and kept.

Do not quietly "fix" a resolved entry while doing something else — several are
resolved *because* changing them would move numbers. Changing one on purpose is
welcome, as its own commit, with the snapshot diff shown.

## Commands

```bash
pytest                                   # whole suite, well under a minute, offline
python3 mana_model.py selftest           # same thing via the CLI contract
PYTHONHASHSEED=0 pytest -q --durations=5 # exactly what CI runs
```

Selecting a single case. Test names are deliberately the labels of the bugs they
prevent, and many contain spaces, which `-k` cannot parse as a substring:

```bash
pytest "tests/test_castability.py::test_filter_makes_no_black"          # node id
pytest "tests/test_roster.py::test_pair_cycle_has_its_members[roster/ABUR dual has 10 members]"
pytest -k "filter and makes and no and black"   # -k needs and-joined tokens
grep -rn "filter makes no black" tests/         # find which file a label is in
```

Roughly half the labels are parametrize ids (visible in `--collect-only`); the
rest live in the test's docstring because the label is not a legal Python
identifier. `grep` finds either.

Running the tool:

```bash
python3 mana_model.py audit deck.txt --cache scry.json
python3 mana_model.py mana tests/fixtures/multi.txt --cache tests/fixtures/multi.scry.json
python3 mana_model.py variants deck.txt --swap="Clifftop Retreat->Rugged Prairie"
python3 mana_model.py skeleton deck.txt --cache scry.json
python3 mana_model.py ceiling deck.txt --bar 65      # network; --cedh reads cache only
python3 mana_model.py floor deck.txt --bar 50        # network; ceiling's inverse
python3 -m mtg_utils --help              # equivalent entry point

# not Commander
python3 mana_model.py verify deck.txt --format standardbrawl   # 60, not 100
python3 mana_model.py roster deck.txt --format standardbrawl --colours BRG
python3 mana_model.py own deck.txt --arena                     # wildcards
python3 mana_model.py write deck.txt --arena --out arena.txt   # network
```

`--format` is the one flag that changes what a check MEANS rather than what it
measures: deck size, the Scryfall legality key, and the table size the
play/draw framing assumes. It defaults to `commander`, so every invocation
that predates it means exactly what it meant. `mtg_utils/formats.py` is the
whole table, three entries, each with its key checked against a live record --
Scryfall spells historic Brawl `brawl` and the 60-card format `standardbrawl`,
there is no `historicbrawl` key at all, and a guessed key reads as "every card
is illegal" rather than as a mistake. Commander Spellbook spells the same
formats differently again, so each entry carries a second key for it.

`ceiling`, `floor`, `calibrate`, `combos`, `contention`, `diff`, `moxfield`,
`pass` and `write --arena` are the network subcommands; `roster` and `primer` also go
out on a Scryfall cache miss. Everything else runs off the Scryfall cache.

`argparse` reads a leading-minus value as a flag, so sweeps need `=`:
`--lands=-2,0,2`, never `--lands -2,0,2`.

## Architecture

### Two models that answer different questions

Getting these confused is the most consequential mistake available here.

- **Sources model** (`probability` in `castability.py`) — "can I make these
  pips". Draws `7 + turn - 1` cards, requires a land and `turn` sources, solves
  pip payment including filter-land pairing. Ignores sequencing and the cost of
  deploying an accelerant, so it **understates** whenever a spell's mana value
  is near the turn number.
- **Play simulation** (`playsim`) — "do I have N mana on turn N". Draws, plays a
  land a turn, deploys accelerants, reads off available mana. Reports on the
  play and on the draw separately, because you are on the draw three turns in
  four at a four-player table.

The two models **disagree by design on a deck running rituals**. A ritual is a
one-shot burst in `playsim` only — `build_ritual_profiles` builds it, `kind` is
`"ritual"` and never `"accel"`, it contributes its NET off a payability check
against the board that turn, and the sources model counts it at zero because it
has no turn ordering to attach "available on exactly this turn" to. So the
play-simulation row is the higher of the two on those decks, and that is not a
bug to reconcile. `KNOWN_ISSUES.md` #15 has the model and its residuals.

Any figure quoted anywhere must say which model produced it.
`at_least_in_draw()` (renamed from `hypergeometric()`, which is not aliased and
raises) counts cards in the draw and is **not** a castability figure — it is
used for the opening-hand land count and nothing else.

A ritual is **not** a mana source and must never be counted as one. Anything
that counts accelerants — the `accelerants counted:` line, `skeleton`, the
`variants --accel` sweep — counts `build_accel_profiles` only, and the two
builders are disjoint by construction. `mana` prints the ritual line only when
the deck runs one, so a ritual-free deck's output is byte-identical to what it
was before rituals existed and the colourless fixture stays a live control on
the gate.

Mana sources are lands **plus** accelerants of mana value ≤ 3 plus MDFC land
backs — lands-only understates castability badly. Restricted mana ("spend this
mana only to cast Dwarf spells") is flagged by `build_accel_profiles` and
excluded from generic totals.

### Compute is separate from printing, and it is load-bearing

`verify`, `analyse_mana`, `sweep_variants`, `compare_swap`, `roster_walk`,
`buy_list`, `worst_lines`, `commander_lines`, `parse_moxfield`,
`diff_multiset` and `collapse_temps` return data. The `report_*` wrappers in
`report/` only format it. This is what lets tests assert on numbers instead of
scraping stdout — preserve it. New logic goes in `analysis.py` or below, never
inside a printer.

**Fetching is not computing.** Printers are the I/O boundary and several of
them call out: `report_roster`, `report_own`, `report_contention`, `report_combos`,
`report_diff`, `report_ceiling`, `report_floor`, `report_calibrate` and `report_pass` all fetch;
so does `write --arena`, through `arena_printings` in the CLI rather than in a
printer.
That is by design and is not the thing the split protects — what must stay below
the printers is *measurement*, so a test can assert on a number without scraping
stdout. This list is meant to be exhaustive: it is what gets grepped to answer
"which printers touch the network", so a new fetching printer belongs in it.

`report_calibrate` is the one printer that also **measures** — its per-deck loop
is analysis living in a printer. It is network-only, so no offline test could
verify a split of it; left whole deliberately.

`report_ceiling` is the near miss to watch. It fetches twice — the ranking page
through `fetch_ranking`, then Scryfall directly for the above-bar cards, which
are by definition not in the decklist — but hands every judgement to
`ceiling_audit`. Keep it that way: the front-face matching is exactly the logic
that needs an offline test. `report_floor` fetches once, through the same
`fetch_ranking`, and needs no Scryfall call at all, because every card it ranks
is already in the decklist.

### castability.py is written for speed, and the reasons are load-bearing

`mana` spends nearly all its time in one file, so `castability.py` is the one
place here optimised rather than written plainly. Everything below is a
correctness constraint wearing a performance hat — undo any of it and the
snapshots move.

**Every cache is keyed on things that are provably irrelevant to the answer.**
`castable` is memoised on `(hand, sorted pips)`. `mv` is deliberately absent:
it is spent entirely on the `total < mv` check and never consulted again. The
pips are **sorted** because the answer is a bipartite matching, which does not
care what order they arrive in. `probability` caches per DRAW as well, but only
while nothing is truncated — past `max_combos` the answer depends on which 250
combinations the generator picked, which is a different question every time.
The draw key keeps the codes in the order they were DRAWN, because
`playable_set` drops the source drawn first out of an all-tapped combination:
sorted, it answered one draw with another's result and moved a figure by
eleven points on a deck with a karoo in it.

The rule that generalises: if the SOLVER reads a field it belongs in
`_sig_id`, and if the loop around it reads anything else — draw order included
— that belongs in the draw key. A cache here keyed on less than the answer
depends on does not fail, it answers confidently and wrongly.

**A hand is an integer**, six bits per source signature counting how many are
in play, so the simulation grows one by addition. Six bits counts to 63; a hand
is a dozen sources. `castable` takes a list from anywhere, so it refuses to
pack one longer than that and solves it directly — a count that carried into
the next signature's field would key as a different hand.

**The caches are bounded** by a watermark, because they are per-process and
`calibrate` walks a whole collection. Dropping them costs time, never
correctness. The interning tables (`_SIG_IDS`, `_SIG_DATA`, `_SIG_POW`) are
**not** dropped: every key in flight is built from indices into them.

**`random.shuffle` and `random.sample` are reimplemented, bit for bit.** They
skip work the models throw away — the 85 cards of a 99-card shuffle nobody
looks at, the `sample` result list filtered on the next line — while drawing
the identical bits. A partial shuffle still has to *drain* the rest of the
generator or every later trial desynchronises; that drain is not dead code.
`tests/test_rng_equivalence.py` asserts both the cards dealt and the generator
state left behind, against the stdlib, over a shared generator.

Two measurements worth keeping in mind before optimising further. Well over
half of what `mana` now costs is those draws themselves, which cannot be
reduced without changing the numbers — `KNOWN_ISSUES.md` #18 has the per-deck
table and the method, and a warning that the obvious ways of pricing them
overstate. And batching `getrandbits` into blocks — the obvious next idea —
was measured **2.7x slower** than calling it per draw, so the per-call version
is not there for want of trying.

What IS free is the replicates. Each owns its generator (`seed + i`), so
`parallel.pmap` runs them in worker processes and hands results back in
submission order; the CLI defaults `--jobs` to one per CPU and the library to
1. The golden suite goes through the CLI, so it pins the parallel path to the
committed bytes; `tests/test_parallel.py` compares the two directly. Anything
that makes a replicate read state another replicate wrote breaks that, and a
cache that changes an ANSWER (rather than a time) would too.

`tests/test_solver_equivalence.py` keeps the pre-rewrite solver verbatim and
compares the two over generated hands. If you rewrite the solver again, that
is the test that will tell you whether you changed the answer, because the
golden snapshots only exercise the hands five particular decks happen to deal.

### Module map

`cards.py` → `profiles.py` → `castability.py` → `analysis.py` → `report/` →
`cli.py`, with `decklist.py`, `formats.py`, `roster.py`, `primer.py`,
`parallel.py` and `sources/` alongside. `formats.py` sits at the bottom with `cards.py` and
imports nothing: it is three facts per format and every layer above reads it.
`brackets.py` holds the official bracket limits and the dated fast-mana list,
which Scryfall does not carry. `sources/arena.py` resolves the
`(SET) NUMBER` an Arena import line needs, and is the one source module whose
SELECTION rules matter more than its fetch -- `pick_arena_printing` is pure so
they can be tested without the network. `sources/ranking.py` sits above
`edhrec.py` and `edhtop16.py` and picks between them: `ceiling` and `floor` read the same two endpoints through
the same slug and name rules, so the fetch and the "no response" guard live
there rather than once per printer. It prints nothing — both printers emit
their header between the fetch and their remaining guards, and `ceiling`'s
bytes are snapshotted.

`report/` is a package, split by the QUESTION each printer answers:

| file | printers |
|---|---|
| `report/mana.py` | `mana`, `variants`, the named swap — everything Monte Carlo |
| `report/deck.py` | `verify`, `skeleton`, `roster`, `combos`, `primer`, `floor` — what is in the 100 |
| `report/own.py` | `own`, `arena_wildcards`, `contention`, `ceiling` — ownership and acquisition |
| `report/live.py` | `diff`, `calibrate` — the live Moxfield account |
| `report/deck_pass.py` | `pass` — every check on one deck or a plan; what fails it is decided in `deck_pass.py` |

`report/__init__.py` re-exports every printer, so `from mtg_utils.report
import report_mana` does not depend on which file it was filed under. A new
printer must be added to `__all__` there or it is invisible to the CLI; a test
enforces that. Constants
live with their consumer rather than in a shared constants module.

`mana_model.py` at the root is the entry point and a compatibility shim:
`mtg_utils` re-exports everything the original single file exposed, so
`import mana_model` still works as a library import.

**The CLI surface only grows.** Existing subcommands, flags and argument names
do not change or disappear — anything already in use keeps working. Adding a
subcommand or a flag is fine and has happened (`ceiling`; `--reps`, `--seed`,
`--swap`, `--rec-cache`, `--cedh`, `--bar`, `--format`, `--size`, `--colours`,
`--turns`, `--arena`, `--arena-cache`, `--lines`, `--bracket`, `--page`,
`--plan`, `--out-dir`), and costs one `--help`
snapshot. Renaming or removing one is not.

A flag that changes DEFAULT behaviour is a different thing from a flag that
adds a mode, and none of the ones above does: every one defaults to what the
tool already did. That is why the four Commander golden snapshots are
byte-identical across all of them, and it is the cheapest available proof that
a format-aware pass did not quietly re-answer the Commander question. Any new
flag should be able to claim the same.

The same rule covers the library surface, with one worked example: when
`hypergeometric` was renamed to `at_least_in_draw` it was deliberately **not**
aliased, because the old name was the problem. Instead `mtg_utils.__getattr__`
raises a message naming the replacement, and `mana_model.py` carries a
delegating `__getattr__` so that message is reachable through the shim at all —
`from mtg_utils import *` copies names at import time, so the package's own
`__getattr__` is never consulted for a `mana_model.<name>` lookup.

The `--help` banner is `mtg_utils.__doc__`, passed to argparse explicitly. Do
not switch it to `__doc__` inside `cli.py`; that silently replaces the whole
banner with a different module's docstring, and `--help` is snapshot-tested.

## Fixtures

`tests/fixtures/` holds five decks — mono-colour, multicolour, colourless, a
partner pair and a 60-card Standard Brawl list — plus frozen Scryfall caches, a
ManaBox export, the `ceiling.*` captures for EDHREC and edhtop16,
`floor.rec.json`, `brawl.arena.json`, and `fetchland.scry.json` and
`landcosts.scry.json`, caches with no deck beside them. **They are frozen inputs. Never edit one; add a new one.**

The Brawl deck is the only fixture that is not Commander, and it is what makes
a format claim falsifiable at all: four 100-card Commander decks cannot fail a
hard-coded 100 or a legality key read off the wrong format. It also carries the
only DFC commander, the only five-colour identity on a three-colour build, the
only gated and taxed lands (the Verge cycle, `{1}, {T}: Add one mana of any
color`) and the only turn-conditional tap. `DECK_EXTRA` in `tests/conftest.py`
passes `--format=standardbrawl` for it and for nothing else.

A cache with no deck is the cheap way to add coverage: `fetchland.scry.json`
exists because every fetch in the five decks is an untapped one, so the family
that fetches TAPPED had no committed card at all and a wrong verdict on it
moved no snapshot. A sixth golden deck would have cost the suite another
`variants` sweep; the cases read the cache directly instead. Reach for that
shape whenever the gap is "no fixture card exercises this branch" rather than
"no fixture deck has this shape".

The partner pair is not decoration either: it is the only shape with two
commanders and a 98-card library, which is where "1 commander" and a hard-coded
99 both used to be wrong — and it caught the hard-coded 99 in the `variants`
sweep exactly as it was meant to.

The colourless deck is not optional. A mono deck exercises no filter lands, a
multicolour deck exercises no colourless-utility path, and **neither has a `{C}`
pip to get wrong**. A `{C}` parsing bug once survived a two-shape regression
pass, and it did not produce a wrong number — it produced an *empty* table,
which read as "no colour constraints". Hence
`test_colourless_worst_lines_is_not_empty`: two empty tables compare equal.

The caches pin `prices.usd` and `edhrec_rank`, which `roster`, `own` and
`ceiling` print and which drift daily. Regenerating a cache changes output with
no code change.

`ceiling.rec.json` keeps its `Creatures` cardlist at exactly 50 entries on
purpose — that length *is* the display-cap signal, so trimming the list retires
`test_a_full_cardlist_is_marked_capped` without failing it.

`floor.rec.json` is a second, fuller capture of the same commander page
(2026-08-16), projected to the fields the floor path reads. It exists because
`ceiling.rec.json` carries three cardlists and `floor` needs fourteen: EVERY
cardlist length in it is a signal, because the length is what sets that list's
display floor, and those floors are the entire content of a `floor` row for an
unranked card. Trimming any list there moves a printed bound. It also carries
the four cardlists that are selections rather than types — `New Cards`,
`High Synergy Cards`, `Top Cards`, `Game Changers` — whose real depths of 8.2%,
73.9%, 68.7% and 74.5% are what
`test_a_selection_cardlist_never_bounds_anything` asserts against.
`ceiling.scry.json` is a deliberate projection: each card keeps only the fields
the ceiling path reads, because the full records ran to 1.2 MB to price a dozen
rows. Values in both are verbatim.

Three traps the harness already handles, which any new test must too.
`scry_fetch` writes its cache file back whenever it fetched anything (copy to
tmp first), and `load_collection` reads a real file, so patch the function
(`load_fixture_collection` in conftest) rather than pointing it at a path.

**Patch a dependency by NAME, not on the module you think owns it.** A
module-level function resolves in the globals of the module that DEFINES it,
so `monkeypatch.setattr(mtg_utils.report, "spellbook", fake)` binds a name on
the package that `report_combos` never reads. The patch "succeeds", the
assertions run, and the real networked function is called — a test that
quietly starts making requests and passes anyway. `patch_everywhere` in
`tests/conftest.py` patches across `sys.modules` and asserts it matched
something; use it, and never encode which file a printer currently lives in.

The third is newer and cost a green-but-meaningless test: **a cache key that
does not match what the code asks for sends the suite to the network, and
everything still passes.** `edhtop16_fetch` keys on `edhtop16/{first}/{name}`,
a fixture built at `first=30` missed at the default `first=100`, and the case
ran against 100 live entries instead of the 6 committed ones. It happened
again to five `roster --colours` tests, whose walk looked up two cards the
brawl cache never held. `_no_network` in `tests/conftest.py` is now autouse and
refuses `curl` for the whole suite, so a miss fails the test that missed; a
test that wants a canned response patches `subprocess.run` itself.

## Rules for tests

- **Mutation-check every new case.** Revert the code it guards, confirm the case
  fails, restore. Clear `__pycache__` between steps, or export
  `PYTHONDONTWRITEBYTECODE=1`: a mutation the same byte length as the original
  (`+= q` for `+= 1`) restored within the same second leaves a stale `.pyc`
  that Python considers valid, and the run silently uses the wrong bytecode.
  That reads as "the test didn't catch it" and can get a perfectly good test
  rewritten. A test that passes the moment it is written has not been shown to
  test anything. Watch for the shapes that can never fail: a canary the rule
  doesn't apply to (a colourless card can't violate colour identity), a substring that still
  matches with the code removed, a case that only reads its own fixture, and a
  check that only ever asserts an empty result. Assert the positive case, not
  only the absence.
- **Fixture strings are verbatim Scryfall text.** A case for the MDFC land backs
  once used invented wording no printed card uses; it passed while the real
  cards were misclassified.
- **Cases that look redundant usually are not — but make each one able to
  fail alone.** `collection/sums quantities across printings` and
  `collection/no double count` guard two different bugs; they used to assert
  the same value on the same row, so no mutation could fail one without the
  other. They now assert on different rows.
- The suite is fully offline and must stay that way. Anything needing Scryfall
  or Moxfield needs a fixture.

## Constraints that will re-break if "modernised"

- **Standard library only** for the package. `pytest` is the sole dev
  dependency, imported lazily inside the `selftest` subcommand.
- **Moxfield must be called with `curl` and a full Chrome User-Agent.** `urllib`
  returns 403 regardless of headers — client fingerprinting, established by
  controlled A/B testing. Behind a TLS-terminating proxy even `curl` gets a
  Cloudflare 403, since the fingerprint the edge sees is the proxy's.
- **Scryfall rate limits differ by endpoint.** `/cards/collection` tolerates
  0.1–0.2s; `/cards/search` 429s at that rate and needs ~0.5s plus backoff.
  `rulings_uri` and `prints_search_uri` are search calls and inherit the
  stricter limit. Guard every search loop and assert the result count.
  `sources/arena.py` is a search per card and follows both rules.
- **Scryfall's `legalities` is per CARD, not per printing.** It is an
  oracle-level field repeated identically on every printing record, so no
  filter can use it to choose between two printings of the same card. What it
  can do is reject the card. `pick_arena_printing` says so where it is easy to
  assume otherwise, and the Arena fixture cannot exercise that rule at all —
  which the case says out loud rather than leaving to be assumed.
- **Three external sources, three name conventions, and no two agree.** EDHREC
  answers in FRONT faces, Moxfield and Commander Spellbook in full `A // B`,
  and an Arena import line wants the front face. Every comparison reduces both
  sides through `front_name`, and every one of those reductions is there
  because a card sitting in the deck was reported as missing without it —
  `ceiling`, `floor`, `diff` and `combos` each had that bug separately.
  Spellbook is the sharpest: sent a front face it does not fail, it drops the
  card, re-derives the deck's colour identity from what is left, and answers
  confidently about a different deck.
- **Both ranking sources are COMMANDER populations, in every format.** Neither
  says so in its payload. `population_mismatch` is the warning, and it is
  printed above the first figure rather than under the table — a caveat below
  the numbers is one the reader meets after believing them.
- **Silence is not evidence.** Wherever a row is REMOVED from a report the rule
  is `says_illegal`, never `not is_legal`: a record that has no `legalities`
  block said nothing, and dropping it looks exactly like dropping a banned
  card. Two live cases in this repo — a name Scryfall did not know, which is
  reported separately, and `ceiling.scry.json`, whose projected records carry
  no `legalities` at all. Read as illegal, four rows vanish from a Commander
  report about a Commander deck and every assertion around them still passes.
- **The EDHREC slug drops apostrophes; it does not hyphenate them.** A general
  punctuation-to-hyphen "cleanup" of `edhrec_slug` breaks it, and breaks it
  confusingly: `y-shtola-nights-blessed` returns **403**, not 404, so the
  failure reads as a block rather than as a bad slug.
- **A non-canonical EDHREC slug answers 200, not 404.** A partner pair in the
  wrong order returns `{"redirect": "/commanders/..."}` with no cardlists.
  Parsed as a page that ranks zero cards, the audit reports nothing missing —
  a silent all-clear for a deck nobody checked. The slug sorts, `edhrec_fetch`
  follows the redirect, and `report_ceiling` refuses to print an all-clear from
  a page that ranked nothing. Keep all three.
- **Not every EDHREC cardlist is a card type, and only a type list bounds
  anything.** `New Cards`, `High Synergy Cards` and `Game Changers` filter on
  recency, synergy skew and the bracket list rather than on inclusion, so
  absence from one says nothing at all — and they stop at 8.2%, 73.9% and 74.5%
  on the captured page against roughly 5–6% for Instants, Sorceries and the
  rest. Treating one as a display floor puts Sol Ring "below 74.5%" and ranks
  it the safest cut in the deck. `Top Cards` is ranked on inclusion and so is a
  real bound, excluded because at 68.7% it would win the weakest-bound rule
  against every type list and swamp them. `FLOOR_HEADER_STEMS` in `analysis.py` is that filter,
  and it is also why the Sorcery stem is `Sorcer`: the header is `Sorceries`,
  which does not contain the word `Sorcery`, so an identity match bounds no
  sorcery on any page and does it silently.
- **Absence means opposite things on the two ranking sources.** EDHREC ranks
  the top of each cardlist and stops, so an absent card is of unknown
  inclusion, bounded by that list's floor and never rendered as a figure.
  edhtop16 counts whole decklists, so an absent card was in zero of them — a
  measured 0% that must be printed with its denominator. Applying either rule
  to the other source is wrong: one understates the only source that can say
  "nobody plays this", the other invents a number for every card a page merely
  stopped short of.
- **The two ranking sources disagree about card names, in opposite
  directions.** EDHREC returns front faces only (`Agadeem's Awakening`);
  edhtop16 returns full names (`Sink into Stupor // Soporific Springs`).
  Everything is reduced to the front face on both sides. A comparison written
  for one source is wrong against the other, and the symptom is an in-deck card
  reported as missing.
- **edhtop16 commander names go through `json.dumps` as GraphQL variables.**
  Hand-built backslash escaping breaks on apostrophes, which most popular cEDH
  commanders have. A partner pair is ONE commander there, `" / "`-joined and
  sorted; querying one half returns a commander with zero entries, which reads
  as "no cEDH data" rather than "wrong name".
- **edhtop16's API is closed to outside queries**, though its llms.txt still
  calls it public. Do not replay the site's own saved queries to get around it.
- **Do not reformat wholesale.** A repo-wide formatter run buries the real diff.
  If you want formatting, it is its own commit and you say so.
- **Comments that explain why a line exists usually name a bug it prevents.**
  Delete one only after verifying the failure it describes can no longer occur.
  When moving code, check the comment block moved with it — blocks separated by
  a blank line are easy to strand.

## Environment

The ManaBox export is `--collection`, else `$MTG_COLLECTION`, else the
`COLLECTION` default in `sources/collection.py` — an absolute path that does
not exist in CI or in most sandboxes, and a missing file is a SystemExit.
Anything touching ownership (`own`, `contention`, `roster`) needs it patched
in tests — see `load_fixture_collection` in `tests/conftest.py`.
