# Known issues — found during the repo migration

Entries marked FIXED have been dealt with since; RESOLVED means the behaviour
was examined and deliberately kept, with the reasoning recorded; CHANGED means
a reported number was moved on purpose, with what moved written down beside it.
**Open problems are GitHub issues, not entries here.**

The file's job does not end when the list empties. It exists because a finding
that lives only in scrollback gets rediscovered — so a decision NOT to do
something belongs here too, not in a commit message nobody greps. #13, #14,
#18, #20, #22, #24, #25 and #26 are that shape, and #15 and #21 are the other one: a limitation that
was priced, kept, and later revisited deliberately, with the earlier entry left
standing — #21 supersedes one row of #13's table and says so at the top of both.
#17 carries a residual of the same kind inside an otherwise-fixed entry, with
the four repairs considered and why each was worse.

Everything up to #20 was found while moving `mana_model.py` into `mtg_utils/`,
and every one was left exactly as it was, because **fixing any of them would
change a reported number** and the migration's whole contract was that no output
moves. #21 onward were found later, running the toolchain on a deck it had never
seen: a 60-card Standard Brawl list.

They are recorded here rather than in a chat message because a finding that
lives only in scrollback is a finding that gets rediscovered.

Each entry says what it costs and which direction it moves the number, so the
decision to fix or keep is yours to make deliberately. Several are arguably
correct-as-designed; they are listed because the behaviour is surprising, not
because it is definitely wrong.

Verified empirically against the committed fixtures, not asserted from reading.

---

## 1. The play simulation never spends the mana it uses to deploy accelerants — FIXED

`playsim`, the four-pass deployment loop.

Each pass recomputes total available mana from `online()` and deploys any
accelerant whose `cost` is at or below that total. Nothing is deducted. Two
untapped lands can therefore deploy Sol Ring *and* a two-drop rock in the same
turn, and the Sol Ring's own mana immediately counts toward the next pass, so a
third can follow.

**Cost:** inflates every play-simulation figure, and inflates it most in exactly
the decks that lean on accelerants. This is the largest single item on this
list.

**Fixed.** The loop tracks mana spent this turn and compares each candidate
against what is left, not against the board total.

The chain is deliberately preserved where it is real: an untapped non-creature
rock is online the turn it enters, so a Sol Ring cast off two lands leaves
1 + 2 = 3 available, and one-cost rocks that tap for one genuinely pay for each
other up to the four-pass cap. Deducting the cost is the whole change; it is not
a ban on deploying more than one thing.

Measured after the accelerant-gate fix had already removed the worst phantom
sources, so the remaining movement is modest — every line down, mean -0.4 to
-1.1 points, largest -1.8 (Reality Smasher T5, 81.2% -> 79.4%).

---

## 2. One-shot rituals are counted as permanent, repeatable mana sources — FIXED

`build_accel_profiles`, the second filter:

```python
if not re.search(r"\{t\}[^:]*:\s*add", txt) and "add " not in txt:
    continue
```

The `"add " not in txt` arm admits any card of mana value ≤ 3 whose oracle text
contains "add", regardless of whether it is a permanent or has a tap ability.

Measured on the committed multicolour fixture:

```
Dark Ritual        type=Instant  mv=1  -> counted as a source, amount=3
```

A one-mana instant is modelled as a permanent producing three mana **every turn
from the moment it is drawn**.

**Cost:** inflates both models in any deck running rituals. The multicolour
fixture contains Dark Ritual, so the committed snapshots embed this behaviour.

**Fixed**, and the survey found three distinct things being counted, not one:

- **Token reminder text.** An Offer You Can't Refuse and Deadly Dispute carry
  "Add one mana of any color" inside a Treasure's *parenthetical reminder
  text*; Warping Wail the same via an Eldrazi Scion. An Offer is a counterspell
  and its Treasures go to the **opponent**. Unambiguous.
- **Deferred, conditional mana.** Mana Drain adds `{C}` at your next main
  phase, and only if it countered something.
- **Real rituals.** Dark Ritual at `amount=3`, Seething Song at `amount=5`.

The rule is now: a **permanent** with an **activated ability that adds mana**,
matched against oracle text with parentheticals stripped. The cost deliberately
need not be `{T}` — Ashnod's Altar and Phyrexian Altar add mana off a sacrifice
and are real repeatable sources that a `{T}`-only rule silently drops. The strip
is applied to the accelerant gate only, never to lands, where an ABUR dual's
entire ability is reminder text.

Rituals are therefore not counted at all. That understates a ritual-heavy deck,
which is the deliberate trade: both models answer "what sources are available on
turn N", and a ritual is not one. Modelling a genuine one-shot burst would need
a new concept in both models and was not attempted.

Measured, matched line-by-line rather than by row position (the table is sorted,
so positional comparison compares different cards): **every line on every deck
moved down**, from -0.1 to -9.1 points. Muldrotha's commander line went 83.9% ->
74.8%. Accelerant counts fell 22->20, 18->14, 25->24 and 16->13.

**Any stored figure predating this is invalid for a deck running rituals or
Treasure-makers**, and the shift is larger than the ~3-point band the
quantity/colour diagnostic uses.

**Superseded in part by #15**, which models a ritual as a one-shot burst in the
play simulation. Nothing above is edited: this entry is the record of why the
number moved the *first* time, and the thing it removed — a permanent,
repeatable source producing its full amount every turn — is not coming back.
What #15 revisits is the sentence saying a genuine burst "was not attempted".

---

## 3. Restricted mana is modelled for accelerants but not for lands — FIXED

`build_accel_profiles` sets a `restricted` flag from `"spend this mana only"`.
`build_land_profiles` has no such flag, and neither model looks for one on a
land.

Measured on the colourless fixture:

```
Eldrazi Temple  "{T}: Add {C}.  {T}: Add {C}{C}. Spend this mana only to cast
                 colorless Eldrazi spells."
                -> amount=2, no `restricted` key at all
```

So Eldrazi Temple contributes two unrestricted mana to every line, including
lines that are not Eldrazi spells. The same applies to any land with conditional
output.

**Cost:** inflates colourless and tribal decks specifically. Note this is the
mirror of a bug the project already fixed once for accelerants — the reasoning
in `build_accel_profiles`' docstring applies verbatim to lands.

**Fixed**, and the survey found the *colour* half mattered more than the amount.
Scryfall puts one ability per line and the restriction rides on the line it
restricts, so dropping those lines leaves exactly the mana that pays for
anything:

| land | was | now |
|---|---|---|
| Eldrazi Temple | `{C}`, amount 2 | `{C}`, amount 1 |
| Cavern of Souls | **WUBRGC**, amount 1 | `{C}`, amount 1 |
| Unclaimed Territory | **WUBRGC**, amount 1 | `{C}`, amount 1 |
| Plaza of Heroes | WUBRGC | WUBRGC — unchanged, correctly |

Cavern and Unclaimed Territory were the damaging pair: their any-colour mana
only casts one creature type, and counting it as free colour gave a **mono-red
deck five colours**. Plaza keeps its colours because its third ability is
genuinely any-colour, merely conditional on board state — a condition the model
does not price, exactly as it does not price a checkland's.

A land whose every ability is restricted is flagged and dropped by both models,
mirroring a restricted rock. None of the fixtures has one; a synthetic case
covers it.

Movement: mono and colourless only (multi and partner have no restricted land),
every line down, largest -3.3 (Faithless Looting T1, 92.3% -> 89.0%).

---

## 4. The `verify` printer hard-codes "1 commander" — FIXED

`mtg_utils/cli.py`, the `verify` branch:

```python
print(f"  {v['total']} cards = 1 commander + {v['nonland']} non-land "
      f"+ {v['lands']} lands  ...")
```

`total` counts both commanders of a partner pair; the sentence claims one.
Measured on a synthetic partner deck:

```
printed: 100 cards = 1 commander + 8 non-land + 90 lands
         1 + 8 + 90 = 99, but total is 100
```

**The data is right and only the sentence is wrong** — `verify()` returns the
correct `total`, and the ported test `verify/arithmetic closes` asserts
`total == 2 + lands + nonland`. It is the format string that lies.

**Cost:** the header block of a partner deck's primer does not add up — which is
the exact failure mode the "make it arithmetically self-consistent" rule exists
to prevent.

**Fixed.** The count is `len(as_cmdrs(cmdr))` and the noun is pluralised. A
partner-pair fixture was added first, so the wrong arithmetic is in the git
history as a committed snapshot rather than only as a description of it. The
output change is one line on one deck shape; single-commander output is
byte-identical.

---

## 5. Deck size is hard-coded to 99 — FIXED

`analysis.py` twice, `report.py` once:

```python
probability(lands, accels, 99, ...)
playsim_report(lands, accels, 99, ...)
```

A partner or background deck has 98 non-commander cards, not 99. The simulation
draws from a library one card larger than the real one.

**Cost:** small and optimistic — it dilutes the library with one extra
non-source, biasing a partner deck's figures.

**Fixed.** The library size is now `len(names)`, the non-commander multiset,
threaded through `worst_lines`, `analyse_mana` and `report_calibrate`. On the
partner fixture 33 reported figures moved by a mean of +0.30 points, range
-0.1 to +1.0, none by more than a point; two rows of the worst-lines table
swapped rank as a result. Not every figure moved upward, because a smaller
library also changes the RNG draw sequence — the systematic effect is upward,
the per-line jitter is noise. Single-commander decks are byte-identical: their
library was already 99.

---

## 6. Omni-typing is applied to every source, not only to lands — FIXED

`castable`:

```python
omni = set(p["omni"] for p in sources if p.get("omni")) - {None}
def cols(p):
    return set(p["colours"]) | omni
```

Urborg, Tomb of Yawgmoth makes every *land* a Swamp. Here it makes every
*source* produce black, including mana rocks and dorks. Verified:

```
colourless rock + Urborg pays {B}{B}: True
```

**Cost:** overstates coloured availability in any deck running Urborg or
Yavimaya alongside colourless accelerants.

**Fixed.** The omni colour is applied to sources of kind `land` only.

No fixture output moved — at 8000 sims and 20000 trials the four committed
decks show no measurable difference, so this one is asserted directly rather
than through a snapshot. A real bug the golden suite happens not to exercise is
precisely the case that needs its own test, and it is mutation-checked.

---

## 7. Tapped-land counts are per entry; land counts are per quantity — FIXED

`verify` appends a land's **name** to `truly_tapped` / `conditional_tapped` once
per entry, while incrementing `lands` by the entry's **quantity**. The `mana`
header then prints both in one sentence:

```
=== MANA BASE (37 front-face lands + 3 MDFC land-backs, 3 truly tapped) ===
```

37 counts copies; 3 counts distinct cards. In Commander singleton they coincide
for everything except basics, which is why it has never bitten — but the two
numbers in that sentence are in different units.

**Fixed.** `verify` now returns `truly_tapped_copies` and
`conditional_tapped_copies` alongside the name lists, and the header prints the
copy count, so both numbers are in copies. The name lists still list each card
once. No fixture output moved, because the two agree in a singleton deck — a
test asserts they agree on all four fixtures, so a future fixture that breaks
the assumption is noticed rather than silently changing a header.

---

## 8. `scry_fetch` never caches a `not_found` — RESOLVED, keeping the behaviour

A name Scryfall cannot resolve is returned to the caller and is not written to
the cache, so every later run asks about it again.

**Cost:** none to correctness, and it is the right behaviour for a typo about to
be corrected. It is the wrong behaviour for a name that will never resolve, and
in `calibrate` — which walks every deck — it means a repeated round trip per
run.

**Resolved by keeping it, deliberately.** Caching a negative would make a name
permanently unfindable in that cache, and the two reasons a lookup fails are a
typo (fixed in the next run) and a card too new for Scryfall (findable in the
next run). Both want a retry. The cost is one round trip per unresolvable name
per run, against a failure mode where a real card stays invisible until someone
thinks to delete the cache. Pinned by a test as behaviour, and now stated as a
decision rather than left as an open question.

---

## 9. `report_variants` has a latent `TypeError` — FIXED

```python
basic = next((p for p in base_lands if not p["tapped"] and p["colours"]), None)
...
lands = base_lands + [dict(basic) for _ in range(dl)]
```

If no untapped colour-producing land exists, `basic` is `None` and `dict(None)`
raises `TypeError: 'NoneType' object is not iterable`.

**Checked, and it does not fire on any of the fixtures**, including the
colourless one: Wastes produce `{C}`, and `frozenset({'C'})` is truthy. It needs
a deck whose entire manabase is tapped or produces nothing.

**Fixed.** A positive `--lands` delta with no untapped colour-producing land to
clone now raises `SystemExit` naming the problem and the two ways out, instead
of a `TypeError` several frames later that reads as a crash.

---

## 10. `enters_tapped(face, card)` never uses `card` — FIXED

Every call site passes one. Harmless, and worth a moment's thought before
removing in case the second argument was meant to carry the whole-card context
that a land-back check would need.

**Fixed by making it optional** rather than removing it. `mtg_utils` re-exports
`enters_tapped`, so dropping the parameter would break any script still calling
`enters_tapped(face, card)`. Every call site keeps working and the signature no
longer demands an argument nothing reads.

---

## 11. The sources model assumes any drawn source is deployable — RESOLVED, by design

`probability` picks `turn` sources out of everything seen and asks whether they
can pay the cost. It does not model the one-land-per-turn rule, nor the mana
spent casting an accelerant.

So four lands plus a Sol Ring "have" five mana on turn five, without ever paying
the one to cast the Sol Ring.

**Resolved as by design.** This is the sources model's stated idealisation, not
a defect: it answers "can I make these pips", and the play simulation exists
precisely because it does not answer "do I have N mana on turn N". Both the
README and CLAUDE.md say so in those terms, and `report_mana` prints both models
side by side. Recorded so the optimism is explicit and nobody quotes a
sources-model figure as an on-curve number.

---

## 12. `moxfield` prints its header twice — FIXED

`cli.py` prints `# {name} (fetched ...)` to stdout, then builds a second,
slightly different header (`# {name} (deck {id}, fetched ...)`) into the text it
emits or writes. Printing to stdout shows both; writing to `--out` still prints
the first to the terminal.

**Cost:** cosmetic. The file written by `--out` contains exactly one header, so
`read_decklist` is unaffected.

**Fixed.** The bare header is gone; the one that survives carries the deck id,
because that is the provenance a delta has to name. Writing to `--out` now
prints only `wrote <path>`.

---

## 13. Conditional accelerants are counted as unconditional — RESOLVED, then PARTLY CHANGED by #21

> **Superseded in part.** Mox Opal, the first row of the table below, is no
> longer counted: its mana sits behind `Activate only if you control three or
> more artifacts`, which #21 now reads. Chrome Mox and Mox Diamond are
> untouched and the resolution below still stands for them — neither carries a
> clause any parser can see. The reasoning here is what #21 was written
> against, so it is left standing rather than edited.

Found while fixing #2 and #3, by sweeping the fixtures for counted sources whose
availability has a cost or condition the model does not read:

| card | condition |
|---|---|
| Mox Opal | metalcraft — dead until you control three artifacts |
| Chrome Mox | imprint — produces the colour of an exiled card, or nothing |
| Mox Diamond | discards a **land** to enter, so it converts a land into a rock |

Each is counted as a full, unconditional source.

**Resolved as a documented limitation, not fixed.** This is the same family as
the checkland downside the README already declines to price: the model does not
invent probabilities for board states. Inventing one here would repeat a failure
this project has already had — a play simulation once hard-coded tap
probabilities of 0.25/0.30/0.05 for three conditional lands, and those made-up
numbers moved a reported commander-on-curve figure by about five points.

Mox Diamond is the sharpest of the three, because its cost is a land: the model
gains a source and does not lose the land that paid for it. Worth saying out
loud when a deck runs it.

### Not an issue: Lotus Petal and other self-sacrificing sources

The sweep also turned up Lotus Petal, whose mana ability sacrifices it. It looks
like the ritual case from #2 and is not: both models read the mana available on
**one** turn, and a Petal on the battlefield genuinely provides one mana that
turn. Dark Ritual was excluded because an Instant is never on the battlefield to
be read at all, not because it is one-shot. Counted, correctly.

Commander's Sphere and Mind Stone also match "sacrifice this", but theirs is a
DRAW ability, not the mana one — a rule keyed on that phrase alone would have
dropped two ordinary rocks.

---

## 14. No mulligan is modelled — RESOLVED, documented and measured

`playsim` deals seven and never looks back, so every opening hand is kept,
zero-land hands included. Real play mulligans, so **every play-simulation
figure is a floor**, not an estimate.

Measured exactly over the committed fixtures — the share of opening sevens a
real player ships back:

| deck | lands (incl. MDFC backs) | P(0 lands) | P(<=1 land) |
|---|---|---|---|
| mono | 36 | 3.7% | 20.1% |
| multi | 40 | 2.3% | 14.4% |
| colourless | 27 | 9.9% | 38.2% |
| partner | 39 | 2.5% | 15.2% |

**Cost:** understates every play-simulation figure, and unevenly. The share
moves with land count, so a 27-land deck is penalised nearly three times as
hard as a 40-land one — which means it skews decks *against each other*, not
just the level of each. `calibrate` prints decks side by side in one table.

**Resolved by stating it with its size rather than by modelling it.** `mana`
now prints this deck's own figure below the play simulation, computed exactly
with `at_least_in_draw` — the opening hand is a counting question, so it has
an exact answer.

Modelling an actual mulligan is deliberately not attempted. It needs a keep
heuristic, and inventing one is precisely the failure #13 records: a play
simulation once hard-coded tap probabilities of 0.25/0.30/0.05 for three
conditional lands, and those made-up numbers moved a reported
commander-on-curve figure by about five points. A London mulligan with a
"keep 2-5 lands" rule is defensible and standard, but it is a modelling
choice that would move every number in the repo, and it should arrive as its
own commit with the snapshot diff shown.

---

## 15. One-shot rituals were not counted at all — CHANGED, the number moved on purpose

The residual left over from #2. That entry removed rituals-as-permanent-sources
and, having no concept of a one-turn burst to replace it with, counted them at
zero. Zero is wrong in the other direction, and by more than the ~3-point band
the quantity/colour diagnostic uses: a Dark Ritual in hand with an untapped
Swamp genuinely does give you three mana on turn one.

The line #2 drew was a claim about the data structure, not about the question:

> Dark Ritual was excluded because an Instant is never on the battlefield to be
> read at all, not because it is one-shot.

The play simulation advertises "do I have N mana on turn N". Lotus Petal and
Dark Ritual are both one-shot and both net-positive on exactly one turn, and
only one of them was counted — because only one of them is a permanent.

**What is modelled now**, in the play simulation only:

- A ritual is a non-permanent of mana value ≤ 3 whose oracle text carries a
  clause that IS a sentence and is nothing but mana symbols — "Add {B}{B}{B}."
- Its contribution is the **net**: Dark Ritual +2, Seething Song +2, Cabal
  Ritual +1. Gross is the shape of the #2 bug.
- It fires only if its own cost is payable, in the right colours, off sources
  already online that turn — so it is worth less in a deck that cannot reliably
  make its colour, which is what the play simulation exists to measure.
- One per turn, read from hand after accelerant deployment, so it can never
  fund a rock and never compounds.
- The card's own cost is ignored, consistent with the rest of the model, which
  prices mana available and not cards spent.

**The sources model still counts rituals at zero, deliberately.** It has no
turn ordering to attach "available on exactly this turn" to. So the two models
disagree by design on a ritual deck, and the sources-model row is the lower of
the two — one more reason a quoted figure must say which model produced it.

**What moved** (20,000 trials, 3 reps, seed 17; on the play):

| deck | line | before | after |
|---|---|---|---|
| multi | Muldrotha, the Gravetide on curve | 74.9% | 78.0% |
| multi | Memory T6 | 72.3% | 75.0% |
| multi | Counterspell T2 `{U}{U}` | 54.7% | 54.7% |
| mono | Etali, Primal Storm T6 | 80.9% | 83.5% |
| mono | Big Score T4 | 90.4% | 91.1% |
| mono | Magda, Brazen Outlaw on curve (T2) | 92.8% | 92.8% |
| partner | Tymna the Weaver on curve | 84.5% | 85.4% |
| partner | Eternal Witness T3 | 75.3% | 75.5% |
| colourless | *(no ritual in the deck)* | — | — |

Every move is upward, which is the only direction a burst can move a figure,
and the largest is +3.1. The rows that did not move say as much as the ones
that did: **Counterspell T2** needs `{U}{U}` and a black burst pays neither
pip, while its generic baseline beside it moved 92.7 → 93.2; **Magda on curve**
is turn two and Seething Song costs three; every turn-one line on every deck is
unchanged. The colourless deck runs no ritual and its snapshot is byte-identical
— `mana` prints the ritual line only when there is one, so a ritual-free deck
still produces exactly the bytes it produced before this existed, which keeps
that fixture a live control on the gate.

Note that **mono moved**, and the issue proposing this expected it not to. It
runs Seething Song, which is a ritual by exactly the reading that admits Dark
Ritual, and the issue names it as one two paragraphs above saying mono is
unaffected. Admitting it is correct; the expectation was the error.

**Known residuals, priced and kept:**

- **The sources that pay for the ritual are not spent.** The burst is added to
  the board rather than swapped for the sources it cost, so every source that
  paid for it keeps its own colours on top of the mana it made. The bound is
  **up to the ritual's mana value**, and it is the GENERIC portion of the cost
  that carries it: `pips_from_cost("{2}{R}")` is one red pip, so Seething Song
  is gated on a single red source and the other two are arbitrary. Off Island,
  Island, Mountain the model holds `{U}{U}{R}` plus a two-red burst and will
  pay a double-blue cost, where reality is five red and three tapped lands —
  two surplus coloured units, off basics, with no dual involved. Dark Ritual is
  the benign end: its whole cost is the pip it is gated on, so the source it
  spends produces the colour the burst produces anyway. It costs nothing on
  `mono`, whose surplus units are red in a red deck, which is why the fixtures
  do not show it. Modelling the payment properly means choosing WHICH sources
  are tapped — a search, inside the trial loop, for a fraction of a pip.
- **Mana already spent deploying an accelerant is still available to the
  burst.** The gate reads the board from `online()`, which is not reduced by
  `spent`, so on a turn that deployed a rock the ritual can be paid for with
  mana the rock already consumed. This is the convention the reading itself
  uses rather than a new departure from it: `out[t].append(srcs)` has never
  deducted `spent` either, which is the residual #1 left behind when it fixed
  the deployment DECISION. Tightening only the gate would make the ritual
  stricter than the figure it feeds — the line would be refused a mana the
  same turn's reported total still counts — so the two move together or not at
  all.
- **A held ritual is available on every turn it is held.** It is re-read from
  hand each turn and never lands on the battlefield, so it cannot compound; but
  turn five's reading assumes you did not fire it on turn one. That is the
  right reading of a per-turn question and of how a ritual is actually played —
  firing it on sight would model casting Dark Ritual into an empty hand — and
  it is the one place where "one-shot" is not literally simulated.
- **The ritual is chosen by net, not by the line being measured.**
  The burst is read once per turn, before any line is evaluated, and takes
  the largest castable net. On a hand holding two rituals of different colours
  that can pick the one paying nothing toward the pips: Dark Ritual (net 2) and
  Pyretic Ritual (net 1) off Swamp, Mountain, Mountain gives `{B}{R}{R}` plus
  two black against a `{R}{R}{R}` line that the smaller burst would have paid,
  and the line reads uncastable when it is castable. Understates only, which is
  the direction this model errs on purpose; no fixture runs two rituals, so
  nothing committed here is affected. Choosing per line means moving the
  decision into `playsim_report` and searching inside the trial loop — the same
  bill the payment residual above declines to pay.
- **Treasure engines are still excluded.** Pitiless Plunderer and Warren
  Soultrader are an understatement in the same direction and stay out: their
  "add" text is a Treasure's reminder, and the rate at which they make one is a
  board state, which is what #13 declines to invent.

---

## 16. Restricted mana is read per line for lands and per card for accelerants — FIXED

The return leg of #3, and it was created by the fix for it. #3 taught
`build_land_profiles` to drop restricted mana one ORACLE LINE at a time, via
`unrestricted_mana`. `build_accel_profiles` was left on the substring test it
had always used:

```python
"restricted": "spend this mana only" in txt,
```

which is a whole-card verdict. One restricted line anywhere condemns the card,
and both models then drop it entirely.

The two shapes are printed on the same cards, so the divergence is not
theoretical:

```
Cavern of Souls (LAND)          {T}: Add {C}.
                                {T}: Add one mana of any color. Spend this
                                     mana only to cast a creature spell of
                                     the chosen type...
Delighted Halfling (CREATURE)   {T}: Add {C}.
                                {T}: Add one mana of any color. Spend this
                                     mana only to cast a legendary spell...
```

Identical two-line shape. The land was counted as a `{C}` source. The creature
was excluded from the accelerant list altogether — a one-mana dork, in the
multi fixture, invisible to every figure the tool reports.

**Cost:** understates any deck running a partly-restricted accelerant, and
understates it in the direction that matters least visibly. The free half of
Delighted Halfling's ability is colourless, so what it moves is the QUANTITY
question — the generic baseline and the on-curve line — while the colour lines
its restricted half could pay for move only by the free half. A missing
colourless source does not make a colour line look bad; it makes the deck look
one land short.

### Still per card: what the mana may be SPENT on

The flag is per line now. The consumption is not. `castability` either drops a
profile whole (`restricted`) or spends its colours freely; there is no third
option, no notion of "this mana pays only for spells matching X". So the free
lines' colours are all a partly-restricted card ever contributes.

The multi fixture is where that shows. Delighted Halfling's restricted half is
*legendary spells only*, and `Muldrotha, the Gravetide` is a Legendary Creature
— so the one line in that report its restricted half genuinely could pay for is
the commander line, and that is exactly the line it is not counted for. The
observed movement there (78.0 → 79.5 on the play) is the free colourless half
and nothing else.

Not a regression — the card went from invisible to a `{C}` source, which is
strictly closer — and not attempted here. Pricing it means threading the pip
requirement and the spell's characteristics down to the profile, which is the
turn-and-context coupling the sources model deliberately does not have. Written
down because the direction is conservative, and **an understatement nobody
records is one that gets rediscovered as a bug**.

**Fixed** by lifting the per-line logic into `drop_restricted`, called by both
builders, so the two paths cannot drift again. The `restricted` flag now means
"no line of this card produces mana with no strings attached", which is what
both models already assumed it meant.

Getting the flag right is only half of it. `produced_mana` lists what a card
CAN make without saying what it may be spent on — Delighted Halfling's is all
five colours plus `{C}` — so a card counted unrestricted while keeping that set
would hand a legendary-only ability to every pip in the deck. The colours are
replaced by the free lines' colours, exactly as the land path already did.

| card | was | now |
|---|---|---|
| Delighted Halfling | excluded (restricted) | `{C}`, amount 1, counted |
| Fíli and Kíli, Joyous | excluded (restricted) | unchanged — every line is restricted |
| every land | — | unchanged, byte for byte |

One gap was closed on the way in, because sharing the code moved it onto a path
where it was newly reachable. `unrestricted_mana` reads colours off `{w..c}`
symbols and the literal `"any color"`, and real cards are worded past both —
Gilded Lotus taps for "three mana of any one color", Reflecting Pool for "one
mana of any type that a land you control could produce". A free line worded
that way returns **no colours with a non-zero amount**: a source that counts
toward the generic total and can pay no pip. On the accelerant path
`if not pm: continue` used to make an empty colour set impossible, so this
would have been new surface. `drop_restricted` now falls back to
`produced_mana` there — over-broad on colour, right on quantity, never the
empty inconsistency.

Neither of those two cards carries a restricted line, so no fixture reaches it
and no number moves. Widening `unrestricted_mana` to read those wordings
properly is the other repair, and it would move land figures, so it belongs in
its own commit.

Movement: the multicolour fixture only, 13 counted accelerants -> 14, every
figure up. Largest +2.6 (Memory T6 sources model, 68.6% -> 71.2%); the
generic baseline moves +1.7 on the play and +1.4 on the draw; the colour
lines it cannot pay for move by less than the error bar (T2 `{U}{U}` 73.5% ->
73.3%, T1 `{B}` 81.1% -> 81.0%), which is the shape a colourless source
should have.

The play-simulation halves of those figures are quoted against #15's
snapshot, not the one before it — this landed on top of the ritual work and
the two touch the same table. The sources-model figures are untouched by
#15, rituals being play-simulation only, so those two numbers mean the same
thing before and after. #15's own line ("rituals counted... dark ritual +2")
is still printed above them.

### Found while fixing it: the max_combos non-bias test was a coin flip

`test_250_is_not_biased_against_exhaustive` asserts the truncated figure sits
within one point of the exhaustive one, at `SIMS=4000`, on three fixed seeds.
The PAIRED difference at that budget has an sd of about 0.0066 across seeds, so
one point is 1.5 sd — the test passed because those three seeds happened to
land inside it, not because 250 is unbiased. Counting Delighted Halfling put
one more source in the turn-7 hand and seed 17 came out at exactly 0.0100.

Raised to 20000 sims for that test alone (2.1s total for the case — three
seeds, two `probability` calls each — up from 0.4s). The sd falls to 0.0034,
the three seeds sit at 0.0033 / 0.0010 / 0.0005, and over 30 seeds the
truncated figure lands above exhaustive 15 times and below it 15 times. The
tolerance was **not** loosened; the measurement was made precise enough for it
to mean something. 250 is genuinely non-biasing — that was never in doubt, only
untested.

---

## 17. `--adds` / `--cuts` split on commas, which are in card names — FIXED

`mtg_utils/cli.py`, the `write` branch:

```python
[x for x in a.adds.split(",") if x],
[x for x in a.cuts.split(",") if x])
```

Comma is the only separator, and roughly every legendary creature has a comma
in its name. `--adds "Ghalta, Primal Hunger"` becomes two names, `Ghalta` and
`Primal Hunger`, neither of which is a card. `write_deck` then asserts and
fails with

```
AssertionError: MISSING ADD: Ghalta
```

which reads as a typo in a name that was spelled correctly. The assertion is
checking the deck it wrote; it has no way to know the name it was handed had
already been cut in half.

`--swap` already solved this: `parse_swaps` accepts `;` and lets it WIN when
present. `--adds` and `--cuts` never got the escape hatch, so the same name
could be swapped in but not added.

**Cost on `--adds`:** no wrong number — the assertion catches it — but the
flag is unusable for a large class of card names and the error points at the
wrong thing.

**Cost on `--cuts` is worse, and is the half worth remembering.** A cut
asserts *absence*. Split in half, neither `Ghalta` nor `Primal Hunger` is in
the deck, so the assertion passes — **vacuously**. The check reports success
without having checked anything, which is the silent-all-clear shape this repo
has been bitten by before (a non-canonical EDHREC slug answering 200 with no
cardlists, and the audit reporting nothing missing).

**Fixed** by giving all three flags one separator rule, `split_names`, built on
the `_sep` helper `parse_swaps` now shares. `;` wins when present, `,`
otherwise, so every existing invocation splits on the same character it did.

**It is not purely a separator change, though**, and the distinction matters to
anyone tracking down why an invocation that used to report success now fails.
The old split kept whitespace: `--cuts "Sol Ring, Island"` produced `Sol Ring`
and `' Island'`, and the leading space made the second match nothing in the
read-back — **another vacuous pass**. `split_names` strips each segment, so
that cut is now genuinely checked and can legitimately start failing. That is
the direction you want and it is part of the same fix, but it does mean
"nothing observable changed for existing callers" would be too strong a claim
for any spec written with spaces after its commas.

Costs one `--help` snapshot: `--adds` and `--cuts` had no help text at all, and
an escape hatch nobody can find is not an escape hatch. Both entries now state
the rule, and `--cuts` states the vacuous pass.

### Not fixed: a lone comma'd name still needs a trailing `;`

`;` only wins when it is PRESENT, so one name with a comma and no semicolon
anywhere still splits. The idiom is a trailing separator —
`--adds="Ghalta, Primal Hunger;"` — with the empty segment dropped. Both forms
are pinned as cases, because the trailing `;` looks like a typo and is exactly
the sort of thing a later tidy-up removes.

**Deliberately not fixed, because every fix considered was worse:**

- *Detect the mis-split and refuse*, the way `parse_swaps` does. `parse_swaps`
  can only do that because a pair has an `->` in it to validate against; a bare
  name has no structure to check.
- *Validate the names against the deck.* Decidable for `--adds`, whose names
  must be present — and not for `--cuts`, whose names must be absent, which is
  the case that needs it. A guard that covers the safe half of an asymmetric
  pair is worse than none: it makes the unguarded half look guarded.
- *Make the flags repeatable* (`action="append"`). Does not actually help —
  each occurrence still has to be split on something, so a comma inside one
  occurrence splits exactly as before.
- *Stop splitting on commas.* Breaks every existing invocation, and the CLI
  surface only grows.

The residual is a lone name, in a flag that is checking a deck the user just
wrote by hand, with the idiom in `--help` one line away. Priced and kept.

**The next thing to try is not a fifth fix — it is making it loud.** All four
options above try to *decide* whether a name was halved, which is the part
that cannot be done. An advisory does not have to decide. When a spec contains
a comma and no `;`, print one line to stderr naming the segments it produced —

```
--cuts: split on comma into 2 names: Urborg / Tomb of Yawgmoth
```

— and split exactly as before. It moves no number, no snapshot and no split;
it just refuses to be silent at the moment the mistake is made. The cost is
that it cannot tell a halved name from a legitimate two-name spec, so it fires
on `--cuts "Sol Ring,Island"` too. That noise is arguably worth paying on
`--cuts` specifically, whose failure mode is a *pass*, and not on `--adds`,
which already fails loudly with `MISSING ADD`.

Not done here because it is a behaviour addition rather than a repair to
either reported finding, and it belongs in its own commit where the asymmetry
between the two flags can be argued on its own terms. Recorded because it is
the first option considered that does not require solving the undecidable
part, and it would otherwise be rediscovered.

---

## 18. The Monte Carlo core is optimised, and where it stops — RESOLVED, measured

`mana` on the four fixture decks went 27.7s to 6.2s, and `variants` 83.0s to
15.4s, with every snapshot byte-identical. Measured end to end against the
merged tree -- not against the branch point, which had moved under this work
four times over; earlier drafts of this entry quoted the older figures and
read as freshly measured when they were not, and re-measuring after each merge
is the only thing that stops that. `castability.py` is now the one file here
written for speed rather than plainly, so the reasoning belongs somewhere
greppable rather than in four commit messages.

**What was actually slow.** Not the maths. The models asked the same question
over and over: twenty Mountains are twenty separate dicts with identical
contents, so a hand the solver had already answered arrived looking new. Four
calls in five are now answered from a memo, and most draws never enumerate a
combination at all. The rest was building things to take them apart again —
`playsim` assembled a list of source profiles per turn per trial so
`playsim_report` could immediately reduce it to a total and a key.

**Where it stops, and why that is not a to-do.** Well over half of what remains
is the random draws themselves: 6.4 to 7.3 million `getrandbits` calls per deck,
fixed by the definition of the measurement. Drawing one bit differently moves
every figure, so that half is not available. Measured, per deck, on warm caches
-- "the draws alone" counts each call's bit width during an untimed pass and
then times a bare loop making exactly those calls:

| deck | `analyse_mana` | the draws alone | calls |
|---|---|---|---|
| mono | 0.80s | 0.49s (62%) | 6,612,822 |
| multi | 0.98s | 0.55s (57%) | 7,336,742 |
| colourless | 0.74s | 0.47s (64%) | 6,405,848 |
| partner | 1.00s | 0.54s (54%) | 7,331,243 |

The share rose from the 45–52% an earlier draft of this entry recorded, and it
rose because the rest got faster, not because the draws got slower: the call
counts are unchanged, since changing one would change a number. Worth knowing
before optimising: a Python-level no-op call costs *more* than `getrandbits`
does (0.66s against 0.62s over 7.3M calls), so anything that replaces one C
call with one Python call is already behind before it does any work.

The obvious next idea is batching: `getrandbits(32*N)` really does return
exactly what N calls to `getrandbits(32)` return, little-endian, so a block
could be drawn once and sliced. It was tried. **It is 2.7x slower** — the
Python-level buffer bookkeeping costs more than the C call it removes. The
per-call version is not there for want of looking.

**What it cost.** Memory. The caches are per-process and did not exist before;
a four-deck run peaks at 75 MB against about 11 MB baseline. They are bounded
by a watermark set above what one deck's full measurement needs, so a single
run keeps every hit and `calibrate` cannot grow without limit. Dropping a cache
costs time and never correctness, which is what makes the crude bound safe.

**What it cost once, in the wrong direction.** A cache keyed on less than the
answer depends on. `_DRAW_MEMO` keyed a draw on the SORTED codes of what was
drawn, but `playable_set` drops the source drawn FIRST out of a combination in
which everything is tapped -- so two draws of the same sources in a different
order can differ, and whichever arrived first answered for both. On a deck
holding a tapped source of two mana (a karoo; Azorius Chancery, Golgari Rot
Farm) it moved the reported figure by eleven points, on every seed tried.

Caught in review, not by the suite. The four fixtures did not show it, and the
reason is worth writing down because it is not the reassuring one: `multi`
carries Golgari Rot Farm and `colourless` carries Worn Powerstone, so the
ingredient WAS present in the committed decks -- they were simply never dealt
a hand where it changed a printed figure. "The snapshots did not move" was
true and proved nothing.

The fix is to key on the drawn codes in draw ORDER, which is what the loop
reads, and it is faster than the sorted key rather than slower -- building the
tuple no longer sorts it. `tests/test_solver_equivalence.py` now keeps the
pre-rewrite `probability` verbatim beside the new one and compares the whole
draw layer over decks built to reach the case, which is the check that was
missing: `castable` order-independence was pinned, and the truncation that
happens BEFORE it is not order-independent at all.

**What it risks.** `random.shuffle` and `random.sample` are reimplemented to
skip work the models throw away. That couples this repo to two stdlib
algorithms — but it *already was* coupled, because the snapshots are Monte
Carlo means drawn through them; a CPython that changed either would have moved
the numbers before, silently. Now `tests/test_rng_equivalence.py` asserts the
equivalence directly, so that change fails by name instead. Reverting the
reimplementation is a legitimate call if it ever drifts; reverting it and
keeping the snapshots is not.

**Not attempted, deliberately.** Nothing that trades an approximation for
speed: no reduced `--sims` default, no early termination once a proportion
looks settled, no sharing draws between candidate lines. Each would be a real
speedup and each changes a reported number, which makes it a modelling change
that must arrive as its own commit with the snapshot diff shown — the rule at
the top of CLAUDE.md, not an exception to it.

**And one that would NOT change a number, declined anyway.** `variants` sweeps
six configurations against the same seed and the same 99-card library, and a
Fisher-Yates shuffle permutes positions without looking at what it is moving —
so all six draw the identical permutation, six times over. Sharing it is sound,
and five sixths of the dealing a `variants` run does is repeated work — the
largest single win left anywhere in the repo.

An earlier draft priced it at 1.07s of a 2.1–2.8s run. That figure is retired
rather than updated, because the tree it was taken on is two merges gone and
the attempts to re-take it were not sound: pricing the deals by replaying the
generator calls in a bare loop, or by a calibrated per-call rate, both put the
deals at 90–210% of the run they live inside, which is arithmetic saying the
method is wrong, not that the deals are free. The honest bound is the structure
above plus the run itself, which is 2.4–6.0s per fixture deck. Anyone taking
this on gets the real number for free, by measuring before and after.

It was declined on legibility. Taking it means `_playsim_core` gains a third
mode — consume a deal you were handed, rather than draw one — in the hottest
loop here, and it means inverting `report_variants` so all six configurations
are in flight at once against one deal stream, with six interleaved
accumulators where there is now an obvious `for each config: measure it`. The
current loop is correct at a glance. That one would not be, and this is a
repository whose entire thesis is that a plausible-looking number is more
dangerous than an obvious error. One second on a command whose own docstring
says "Slow; opt-in" does not buy that.

For whoever revisits it, the analysis is done and the shape is known. Deal the
positions rather than the cards: `_playsim_core` builds
`list(range(nL + nA + nR)) + [-1] * rest` and shuffles it, but shuffling
`range(deck_size)` gives the same permutation and lets each configuration
classify a position itself (`p < nL` a land, `p < nL + nA` an accelerant,
`p < nL + nA + nR` a ritual, else a spell), which drops the `-1` sentinel and
makes the shared path fall out rather than fork. The
aggregation has to stay `100.0 * hits / trials` per replicate and then
`mean_spread` over replicates in index order, or the floats move in the last
place. And it needs one new test the repo does not have: that a shuffle's
permutation is independent of what is being shuffled. That is the invariant the
whole idea rests on, it is true of Fisher-Yates, and it is five lines to pin —
but unpinned it is exactly the assumption that stays true until someone makes
the shuffle look at the deck.

---

## 19. `variants` crashed on a commander past turn seven — FIXED

```
python3 mana_model.py variants deck.txt --cache=scry.json
KeyError: 'cmdr'
```

`report_variants` asks `replicate_playsim` for one line, the commander on
curve, then reads it back by label. `playsim_report` drops any line whose turn
is past the seven it simulates, so for a commander of mana value eight or more
the label was never in the result and the read raised a bare `KeyError` with
nothing in it naming the commander, its mana value, or the limit. Reproduced on
Emrakul, the Aeons Torn, and verified to predate the optimisation pass — it
raised identically at 4db2aa5.

The same two lines hid a second one. `commander_lines` skips a name Scryfall
cannot resolve, so `_cl[0]` on an empty list raised `IndexError: list index out
of range`. The CLI prints SCRYFALL NOT FOUND and carries on, so a typo'd
commander line reaches this code routinely.

**Cost:** the command was unusable on those decks, and failed in a way that
read as a bug in the simulator rather than as a statement about the deck.

**Fixed by raising, not by simulating further.** Both columns of the sweep are
read at the commander's own turn, so once that turn is off the end there is no
row left to print — this is not a table with one column missing. Quoting the
turn-seven figure under a "commander on curve" heading would have been a
different question wearing this one's label, which is the exact failure the
rule at the top of CLAUDE.md exists to prevent. So both guards fail loudly and
by name, matching the "cannot add lands to a deck with no untapped
colour-producing land to copy" guard a dozen lines above them, and they fire
before the sweep spends 240,000 trials finding out.

`mana` was checked before the message was written to say so: it handles such a
deck without raising, dropping the commander line and reporting the rest, so
"`mana` still covers turns one to seven for this deck" is advice that holds.
The test asserts that too, because a message that recommends something broken
is worse than one that recommends nothing.

The limit itself is now `PLAYSIM_TURNS` in `castability.py`, the default for
both `playsim_report` and `replicate_playsim`. It was a bare 7 in three places
— the simulation, the cap `report_variants` applies, and this guard — and a
guard holding a different number from the thing it guards is how the crash
comes back.

**Not changed:** what `variants` does for a commander inside turn seven, and
what any other command does for one outside it. `mana`, `skeleton` and
`compare_swap` were all checked against a mana-value-15 commander and all
complete.

---

## 20. `floor` prices a cut against a display floor, not against zero — RESOLVED, documented

`floor` reports the cards that ARE in the list, ascending by inclusion, so a
cut has a number beside it. Most of them do not have one. On the partner
fixture, 28 of 60 non-land cards are not ranked on the EDHREC page at all, and
for those the report prints a **bound** rather than a figure.

That is the honest answer and it is also a weak one, so the limitation is
recorded here rather than left to be rediscovered as a bug.

**What the bound is.** EDHREC prints the top of each cardlist and stops, and
each list stops somewhere different. Read off one live commander page,
2026-08-16 — the page `tests/fixtures/floor.rec.json` was captured from:

| list | rows | lowest shown |
|---|---|---|
| Instants | 42 | 5.06% |
| Enchantments | 11 | 5.34% |
| Sorceries | 15 | 5.36% |
| Lands | 48 | 5.41% |
| Battles | 1 | 5.44% |
| Mana Artifacts | 16 | 5.44% |
| Utility Artifacts | 6 | 5.55% |
| Creatures | 50 | 5.80% |
| Planeswalkers | 2 | 5.82% |
| Utility Lands | 11 | 6.02% |

All ten type lists, so the table is the page rather than a selection from it.
The four selection lists sit far above them and bound nothing; see below.

So absence tells you `<=5.3%` for an enchantment and only `<=5.8%` for a
creature, where the number is the point the 50-row cap fell rather than the
point the population stopped. `display_floors` reads the depths off the page
fetched in that run; they are never pinned in code, because they move.

**Why the bound is not tightened.** The obvious tightening — assume EDHREC
files a card on the one list its primary type names, and quote that list's
floor — was rejected. Nothing in the payload says which face or which type a
page filed a modal or multi-type card by: `Sorcery // Land` is filed under
Lands, an Artifact Creature under Creatures. `display_floor_bound` therefore
takes the WEAKEST bound over every list the card could be on. A tighter number
here would be a claim about EDHREC's filing rules wearing the costume of a
claim about the card.

**Why four of the page's cardlists bound nothing at all.** `New Cards`,
`High Synergy Cards` and `Game Changers` filter on recency, synergy skew and
the bracket list rather than on inclusion, so absence from one says nothing
whatever; on the captured page they stop at 8.21%, 73.87% and 74.47%. Read as
display floors they would report Sol Ring, at 96.6% inclusion, as "below
74.5%" and rank it the safest cut in the deck. `Top Cards` is ranked on
inclusion and its 68.67% is a real bound, excluded because it would win the
weakest-bound rule against every type list and swamp them. Only a
cardlist whose header names a card type is allowed to bound anything, and
`test_a_selection_cardlist_never_bounds_anything` asserts the four real depths
so the case cannot pass by testing a list that happens to be absent.

**Not fixed, deliberately: there is no deeper endpoint.** EDHREC's per-type
pages go further down than the commander page does, at one request per type
per commander. That is 8–13 extra fetches on a rate-limited endpoint to
sharpen numbers that are all, already, below any bar anyone sets. The bound as
printed says "this card is in the bottom few percent"; the sharper number
would say which bottom few percent, which no cut decision turns on.

**Lands are excluded rather than bounded.** EDHREC land data reflects a budget
population, so inclusion is the wrong instrument; `roster` already walks every
cycle slot best-first and `ceiling` annotates its land rows against that walk.
Excluded and counted, never silently absent — a shorter table reads as less
work to do.

**Rows above the bar are printed rather than counted away.** This is the
incident the command was written after: four cuts proposed in one session with
the inclusion figure pulled for none of them, two of which were at 75.5% and
64.5% under that commander and went back in a day later. A row above the bar
is not a finding, but if it is omitted its absence from the table is
indistinguishable from "safe to cut" — which is the belief that caused the
incident. Every non-land card the report could resolve therefore appears in
exactly one of three blocks, and `floor_audit` asserts that identity rather
than printing arithmetic for a reader to check. A name Scryfall does not know
is in none of them — it is filed before its type line is read, so it is neither
excluded as a land nor bounded — and is counted and named separately.


---

## 21. Mana behind a board condition or a mana cost was counted as free — CHANGED, the numbers moved on purpose

`build_land_profiles` / `build_accel_profiles`, through `drop_restricted`.

Only one of the three ways a mana ability can carry a string attached was
modelled. Scryfall puts one ability per line and the string rides on the line
of the ability it attaches to, so all three are the same rule with three
spellings — and only the first was read:

| shape | example | was scored as |
|---|---|---|
| `Spend this mana only ...` | Eldrazi Temple | correctly, a 1 |
| `Activate only if ...` | Blazemire Verge, Mox Opal | an unconditional `{B}{R}` dual; a free any-colour rock |
| `{1}, {T}: Add ...` | Hidden Grotto, Conduit Pylons, Crystal Grotto | a free five-colour source, with the `{1}` nowhere |

All three now go through one filter, `free_mana_text`, and a COSTED line is
then priced back in at its **net** by `costed_net`: what it adds less what it
costs, and only when that is positive. Hidden Grotto's `{1}, {T}: Add one mana
of any color` nets zero and stays out -- it converts a mana, it does not make
one. A Signet's `{1}, {T}: Add {W}{U}` nets one, of its two colours.

**The first version dropped every costed line, and no fixture could show what
that did.** The Signet cycle's ONLY mana ability is costed, so every
colour-pair Signet came back with no free line, was flagged restricted and fell
out of the accelerant count entirely -- the most common rock in Commander,
silently uncounted. Arcane Signet, the only Signet in any fixture, costs
nothing to activate, so the suite stayed green. Caught on review before it
merged; `test_a_signet_is_still_an_accelerant` is the guard.

**Residual, kept:** a Signet's colours are credited as if the mana spent to
activate it came from nowhere in particular. With a Mountain and an Azorius
Signet the real options are {R} or {W}{U}; the model also allows {R}{W}. That is
the filter-land shape, which this repo models properly only for the ten
Shadowmoor names in `FILTER_LANDS`. Direction: overstates colour slightly, on
fewer mana than `main` credited the same card (one, not two).

**What moved.** The brawl fixture hardest, because the Verge cycle and the
taxed any-colour lands are Standard staples and it runs six of them: the
commander's on-curve line falls 80.2% → 57.1% on the play, and the two
off-colour one-drops fall 41% → 12%, which is the honest reading of a BRG deck
whose only white source is one Starting Town. Mono and colourless move too, and
for one card each: Mox Opal, which #13 named and could not then fix.

**Direction: this now UNDERSTATES where it used to overstate**, and that is a
deliberate choice rather than an accident of the implementation.

- A Verge's gated half is real mana in a deck with twelve Swamps and Mountains.
  Pricing it needs a probability for a board state, and neither model has a
  representation for a colour that is sometimes there — a profile carries a
  fixed colour set, and the sources model solves a bipartite matching over it.
- The alternative, counting it when the deck runs "enough" qualifying lands,
  needs a threshold nobody can derive. That is exactly the failure #13 records:
  a play simulation once hard-coded tap probabilities of 0.25/0.30/0.05 for
  three conditional lands and moved a commander-on-curve figure by five points
  on invented numbers.
- Every other unpromisable source here is excluded rather than discounted —
  restricted mana, event-triggered accelerants — so excluding these is the
  consistent call, and it leaves every figure a floor, which is what the
  mulligan note (#14) already says every play-simulation figure is.

**Not changed, deliberately: a LIFE payment is still free.** Starting Town's
`{T}, Pay 1 life: Add one mana of any color` still counts, so the deck's only
white source is a land that costs a life to use it. That is the same call this
repo already makes for the shockland conditional tap, where "you may pay 2 life"
is read as *not* a real cost. Life is a cost neither model prices, and it is now
not priced in both directions rather than in one.

**Not changed: a timing restriction is not a gate.** `Activate only as a
sorcery` says when the mana can be made, not whether. Both models ask what mana
is available on your own turn, so the filter matches `only if` and not `only`.

**A filter land is skipped entirely**, as it already was: every filter land
reads `{U/B}, {T}: Add {U}{U}, {U}{B}, or {B}{B}`, which is an activation cost
carrying a mana symbol and would match the new rule exactly. Their colours come
from the pairing table rather than from the text, so `build_land_profiles`
never sends them through the drop. `test_a_filter_land_is_untouched` is the
guard: without it, every filter land in the repo silently becomes a
zero-colour source.

**The `restricted` flag now means "no free mana line at all"** rather than
"every line says spend this mana only". The `restricted, excluded:` line in
`mana` therefore names Mox Opal beside Fíli and Kíli — both are cards whose
mana this model will not promise, which is what the line has always meant.


---

## 22. What the format-awareness pass deliberately did NOT change — RESOLVED, documented

Recorded because each of these was considered, has a cost, and would otherwise
be rediscovered as an oversight.

### `own --arena` prices the CACHED printing's rarity

Arena grants wildcards by rarity, and rarity varies by printing: Abrade is
uncommon in SOA, FDN and AKR and common in LCI and VOW. `scry_fetch` stores
whichever printing Scryfall returned for the name, so a card reprinted at a
different rarity is priced at the wrong wildcard.

Resolving it exactly is a `unique=prints` search per card at ~0.5s, which is
what `write --arena` already does and what an ownership summary should not.
The report says which rarity it read and points at the command that resolves
it. Direction: unknown per card, and it is a count rather than a probability,
so nothing compounds.

### A LIFE payment is still free mana

Starting Town's `{T}, Pay 1 life: Add one mana of any color` counts, so a BRG
deck's only white source is a land that costs a life every time. This is the
same call the repo already makes for the shockland conditional tap, where "you
may pay 2 life" is read as *not* a real cost. Life is a cost neither model
prices; it is now not priced in both directions rather than in one. Changing it
would move every conditional-tap figure in the four Commander fixtures, which
is a different commit.

### `--turns` is on `mana` only

`variants` and `--swap` still run to `PLAYSIM_TURNS`. `variants` reads exactly
two figures and both are at the commander's own turn, so a horizon shorter than
that turn would empty the table rather than shorten it -- and it already
refuses a commander past turn seven by name. `--swap` compares two runs of
`analyse_mana` and would need the horizon threaded through `compare_swap` to
both sides; that is a real change and there is no measurement asking for it
yet.

### `calibrate` takes ONE format for the whole run

It names a Moxfield account or a list of ids and there is nowhere per-deck to
put a format. Mixing formats in one table would put decks measured at different
deck sizes and against different legality keys under one heading, which is
exactly the comparison the table exists to make safe. Run it once per format.

### EDHREC is still the only ranking source

It has no Standard Brawl population and there is no other endpoint to add.
`ceiling` and `floor` therefore WARN and, for `ceiling`, filter -- rather than
refuse. Refusing was the other option the report proposed and it is worse: the
cross-format ranking is a real archetype signal when it is read as one, and the
warning is what makes that reading available. Direction: the rows that survive
the legality filter are still Commander inclusion rates, and no number on that
page is about the format the deck is in.

### `roster`'s cycle tables are still Commander's cycle tables

`--format` filters them; it does not add the cycles a Standard-legal manabase
actually wants. The walk therefore reports what the Commander roster has to say
about a Brawl deck, minus the illegal rows, and on the brawl fixture that is
29 of 119 names. A Standard roster is a new data table, not a filter, and
nothing has measured what belongs in it.

### `write --arena` names every card by its front face, and only a transform card has been checked

The brawl fixture's one double-faced card is its commander, a `transform`
layout. Whether Arena's importer wants the front face or the full `A // B` for
a SPLIT or AFTERMATH card (`Fire // Ice`, `Commit // Memory`), an adventure or
an MDFC has not been checked against Arena itself, and the two plausible rules
disagree. No fixture holds one. If an import rejects such a line, the fix is a
layout-keyed rule in `write_arena_deck` -- and it wants a fixture holding one
of each layout before it is written, not a guess from memory.

### `ceiling` filters Commander-illegal rows under the DEFAULT format

Added on the follow-up audit rather than by the pass itself, and recorded
because it is the one place the "every flag defaults to what the tool already
did" claim is not exactly true. `ceiling_audit` applies `says_illegal` for
whatever format is in force, and with no `--format` that is Commander -- so a
row Scryfall marks as not Commander-legal (a banned card still ranked on the
page) is dropped from a Commander report, with a count printed. That was not
the behaviour before #21. It is kept: a banned card is not a card anyone can
add, the drop is counted rather than silent, and no golden snapshot covers
`ceiling`, so nothing moved that a snapshot would show. Direction: a Commander
`ceiling` table can be shorter than it was, by exactly the printed count.

`combos` used to do the same to IN-DECK combos, and that one was a bug and is
fixed: see the next section.

### `combos` filters suggestions, never what the deck already holds

Found on the follow-up audit. `report_combos` applied the format's legality
filter to `included` as well as `almostIncluded`, on every format including
the default. A Commander list holding one banned piece of an infinite printed
"1 combo not legal in Commander, dropped." and then "in-deck combos: 0" -- the
reassuring wrong answer `spellbook_name` exists to prevent, reached by a
different road. Every piece of an in-deck combo is in the list, so its legality
is `verify`'s question, which is the same reason `floor` warns rather than
filters. **Fixed**: only `almostIncluded` is filtered, and the dropped line now
says "suggestion" rather than "combo".

### The Arena printing tie-break was not total

Found on the follow-up audit. `pick_arena_printing` keyed on (released, set),
and its comment said that made the order total. It does not within ONE set:
basics carry several numeric printings per set, and Foundations prints
Phyrexian Arena at both 180 and 728. `max` returned whichever the search
listed first, which decided four lines of the brawl import (three HOB basics
and Phyrexian Arena, which took the 728 variant). **Fixed**: the lowest
collector number breaks the tie, because it is the main-set printing. Both
printings of every affected card import, so no written file was invalid --
only not reproducible from a fresh fetch.

### Energy is priced as one mana in an activation cost

`costed_net` counts every non-`{T}`/`{Q}` symbol in a cost as one mana paid,
and `{E}` is one of them. Aether Hub's `{T}, Pay {E}: Add one mana of any
color` therefore nets zero and the land reads as a `{C}` source. Kept: the
models do not track energy, so the any-colour line cannot be promised, and
dropping it errs downward. No fixture holds an energy land.

---

## 23. Every fetchland was scored untapped, including the ones that are not — CHANGED, the number moved on purpose

`build_land_profiles`:

```python
"tapped": False if kind == "fetch" else tapped,
```

`kind` is `"fetch"` for any land that produces no mana of its own and whose
text searches the library for a land, and that is three different cards under
one label:

| card | oracle text | correct |
|---|---|---|
| Verdant Catacombs | `...put it onto the battlefield, then shuffle.` | untapped |
| Evolving Wilds | `...put it onto the battlefield **tapped**, then shuffle.` | **tapped** |
| Bad River | `**This land enters tapped.**` + an untapped fetch | **tapped** |

Evolving Wilds and Terramorphic Expanse produce no mana at all and hand you a
tapped basic, so the turn you play one you have exactly what an
unconditionally tapped land gives you: nothing. They were counted as untapped
any-colour sources.

The third row was not in the report that raised this and is the same bug from
the other side. Bad River and the rest of the Mirage cycle *do* enter tapped,
`enters_tapped` says so correctly, and the hard-coded `False` threw that
verdict away — so the line was wrong in two independent ways at once, and a
fix written as "set tapped from the fetch wording" would have repaired one and
kept the other. It is `tapped or is_tapped_fetcher(...)` for that reason.

**Cost:** overstates any deck running one, and overstates it in the direction
that reads as reassurance. Hand-priced by the issue on a live 36-land UBG
deck: the commander line 52.5 → 51.3% on the play, and a `{B}{B}{G}{G}`
four-drop 48.4 → 45.0%. Worse than the points, the inflated base made `mana`
print *"close to baseline, quantity problem, no land swap will help"* — the
sentence that kept the manabase from being looked at.

### The suite could not have caught it

```python
def test_fetch_never_tapped(profs):
    assert profs["wooded foothills"]["tapped"] is False
```

The case asserted the code's universal claim on the one family for which the
claim holds. It passed, and it passes with the bug in place. It is the third
decorative case this repo has found in itself and the most expensive, because
it was not merely uninformative — its *name* said the universal had been
checked. Renamed to `profiles/untapped fetch is not tapped`, which is what it
actually covers.

Nor did the fixtures help. Between them the five decks hold Prismatic Vista,
Verdant Catacombs, Wooded Foothills and six more (the Brawl deck runs none),
and **every one of them fetches untapped**. So no golden snapshot moves for
this fix, and that is the finding rather than the reassurance: a snapshot
suite is blind to a card shape it contains no card of.

### What moved

- **No committed snapshot.** Verified by running, not by reasoning: the whole
  suite is byte-identical across all five decks: 862 passed on the base
  this landed on, 875 with the thirteen new cases and nothing else moved.
- **Any deck holding a tapped-fetch land.** Both models, downward, by roughly
  what one tapped land costs — which is the whole point of the change.
- **The `truly tapped` count in the `mana` header, and the `tap` column in
  `calibrate`.** `verify` classified these lands with `enters_tapped`, which
  answers its own question correctly (Evolving Wilds does not enter tapped;
  the basic it fetches does) and left the header calling a land untapped on
  the same page as a simulation scoring it tapped. Both now ask
  `is_tapped_fetcher`. One predicate, two call sites, deliberately — the land
  and accelerant restriction rules drifted apart exactly this way (#16).

### Priced and kept

- **Fabled Passage is read as tapped, full stop.** It fetches tapped and then
  untaps *if you control four or more lands*, which is a board state, which is
  what #13 declines to invent a probability for. Tapped is the right reading
  for the early turns the models weigh hardest and an understatement from
  about turn five. The alternative is not "model it properly" but "guess", and
  guessing is what moved a commander figure five points once already.
- **`fetch_targets` matches a basic TYPE, not a basic CARD — since CHANGED
  (issue #29), the number moved on purpose.** *"Search your library for a
  Swamp or Forest card"* really can find Bayou, so scanning the deck for a
  matching type line is right for Verdant Catacombs. It was wrong for every
  fetch that says *basic*, which was paid the colours of the deck's typed
  duals too. `fetches_basic` now gates the scan on the wording. The issue
  proposed gating on *"basic land card"*; that misses the Streets of New
  Capenna cycle (*"a basic Swamp, Mountain, or Forest card"*), and matching
  the found land on a `Basic Land` prefix misses snow-covered basics, so
  neither is what was done. What moved: any deck with such a fetch and a typed
  dual making a colour its reachable basics do not, always downward. No
  committed snapshot, which shows only that the five decks are blind to it.
  Of 33 EDHREC average decks checked on 2026-12-24 one moved, by up to 0.8
  points on a `{G}{G}` line in the sources model. `basicfetch.scry.json`
  holds the cases.
- **A fetch still costs nothing to crack.** No life, no shuffle, no card. That
  has always been true and is not what this entry changed.
- **The header agreed with the models on FRONT-FACE lands only — since
  CHANGED (issue #30).** `verify` classified tapped-ness inside `if
  is_front_land(c)`, so an MDFC land back reached neither list while
  `build_land_profiles` scored it off the same face: **35 of the 50
  commander-legal MDFC land backs enter tapped outright**, and the header
  called every one untapped. It now classifies the back too. No model figure
  moves; the models always had it right. Two decisions, both deliberate:
  `truly tapped` counts across both land counts beside it and says how many
  are land backs when any are (`4 truly tapped, 1 of them MDFC land-back`),
  and a back you might never play is counted anyway, because both models
  already count it as a land you play. What moved: `mana` on `mono`, `multi`
  and `partner` gained a `conditional, not counted:` line per MDFC (all of
  them the pay-3-life kind), `colourless` and `brawl` run none and are
  byte-identical, and the `tap` column in `calibrate` now includes tapped land
  backs. No fixture deck runs a tapped one, so `mdfc.scry.json` holds the case.

---

## 24. What the 2026-09 audit deliberately did NOT change — RESOLVED, documented

A whole-repo audit (structure, tests, performance, anything decorative) made
the changes in its own commits: replicates in worker processes, the suite made
offline by construction, measurement moved out of three printers, three small
bugs, the stale `--help` banner. These are what it looked at and left, so the
next pass does not rediscover them.

### A Battlebond land in a two-player format is read as untapped

`CONDITIONAL_TAP_MARKERS` treats *"unless you have two or more opponents"* as a
condition you usually meet, which is true at a four-player table and false in
every 1v1 game: in Brawl and Standard Brawl the land always enters tapped, and
`formats.py` already knows the table is two players. Not fixed because nothing
reaches it -- none of the cycle is on Arena, so neither Brawl format can
register one -- and a fix is a format branch inside the tapped classifier, which
feeds both models. Overstates, on a deck that cannot exist today. The day one is
printed on Arena, this becomes a real number.

### The library surface was not trimmed

`mtg_utils/__init__.py` re-exports about seventy names so `import mana_model`
works as the single file did, and the only known consumer is this test suite.
Kept, per the rule in CLAUDE.md that the surface only grows. Two leftovers of
that rule were also kept rather than broken: `enters_tapped(face, card=None)`
takes a `card` it never reads, and `at_least_in_draw` still defaults `deck=99`,
though every caller passes the library size. The one removal was
`ritual_burst`, which nothing called -- the play simulation reads the burst
inline, so the function could return None with the whole suite green. It went
the way `hypergeometric` did: `mtg_utils.__getattr__` says why.

### Comments were not thinned wholesale

About half the package is prose. Most of it names the bug a line prevents,
which is the convention here, and some is changelog narration ("in this
commit", "used to"). A pass to separate the two would touch every file, bury
any real diff beside it, and needs a human reading each one against the bug it
names -- CLAUDE.md asks for exactly that before a why-comment is deleted. Worth
doing as its own commit, not as a side effect.

### Duplicated parsing that could move numbers

The "Add ..." clause is read four ways (`cards.mana_amount`,
`profiles.unrestricted_mana`, `profiles.costed_net`, `profiles.ritual_add`), and
the fetch gate is written twice on purpose (#23). Unifying either is the kind
of refactor the golden suite exists to police, and on the fixtures they agree
-- which, as #18 records, proves less than it sounds. Left for a change whose
point is unifying them, with the snapshots as the check.

### `calibrate` is not parallelised

It fetches each deck from Moxfield and measures it at one replicate, serially.
The measuring could go through `pmap` like `mana`, but it is interleaved with
network fetches and a rate-limit sleep, the printer is network-only and has no
offline test (see "Compute is separate from printing"), and it is run rarely.
Not worth restructuring code nothing can check.

### `FILTER_LANDS` is a list of names

Ten names, the whole Shadowmoor/Eventide cycle. It could be derived from the
oracle shape, which would catch a future reprint-style filter, but the list is
complete for every filter land printed and deriving it is a change to what a
land profile says. Kept.

---

## 25. The 2026-12 audit: `--swap` hid its largest effects — CHANGED

`compare_swap` joined the worst five colour lines of the deck before with the
worst five after. A line the swap moved far enough to change rank was in only
one of the two lists, so it was printed as "line only in the BASE deck, not
compared" although both decks had measured it. The lines most likely to be
dropped were the ones the swap moved most. A line is now shown when it is in
the worst five on either side, and looked up in everything both sides measured.

What moved: the `printers/swap.txt` snapshot only. Two "not compared" lines
became rows (`T3 {G}{G}` 80.7 -> 84.0, `T1 {W}` 81.7 -> 80.7) and the count of
lines went from 18 to 20. No figure already printed changed.

The same audit made name comparison go through the front face in `--swap`,
`--adds`, `--cuts`, `roster` and `contention`. No snapshot moved.

### Left alone: "in any combination of" is read as one mana

`cards.mana_amount` reads *"add three mana in any combination of {R} and/or
{G}"* as 1. Reading it as 3 would credit Orcish Lumberjack, which sacrifices a
Forest each time, with three mana every turn: a larger error in the direction
this repo avoids. It needs the sacrifice priced first. Understates.

---

## 26. Lands were credited with mana the deck could not count on — CHANGED

Two readings of a land's text that ignored what the ability or the deck needs.

**A mana ability that spends a permanent was free (#45).** Phyrexian Tower's
`{T}, Sacrifice a creature: Add {B}{B}` made it a two-mana {B}{C} land every
turn. A land now loses an ability that sacrifices something or taps a creature,
as long as another ability still makes mana. Tower and Crystal Vein are one
{C}, Holdout Settlement and Survivors' Encampment are {C}, and Lake of the Dead
is one {B} rather than four. Accelerants are untouched: Ashnod's Altar is a
source on purpose.

**A type condition ignored the deck (#46).** Mistrise Village ("unless you
control a Mountain or a Forest") was untapped in a mono-blue deck. It is now
truly tapped when no other land in the library has a named type and no card
grants one (Urborg, Swampbenders, Blood Moon), in both models and in the `mana`
header.

### Left alone

- **"Three or more other Islands"** (Mystic Sanctuary and its cycle) stays
  truly tapped. In a deck full of Islands it is often untapped by turn four, so
  this understates it. Doing better needs the simulation to count land types.
- **Counters** (Gemstone Mine, Saprazzan Skerry, the Vivid lands) are not
  priced. These lands keep their mana for good. Overstates in long games.
- **Other conditions** (a legendary creature, a basic, a planeswalker) are read
  from the wording alone, as before.

---

## 27. `variants --lands` cut and copied utility lands — CHANGED

The sweep cut the first untapped land making one mana of one colour, and copied
the first untapped land making any. In decklist order that is often a {C}
utility land, so the sweep changed the land count and left the colours alone.
It now takes a real basic first and falls back to the old rule without one
(#51).

What moved: the rows of the `variants` snapshots where the land count changes,
and no row where it does not. The `brawl` fixture shows why. Cutting two lands
read 56.9% for the commander on curve against 56.0% for the deck as built, so
fewer lands looked harmless; it now reads 51.2%. Adding two reads 61.6%, not
56.9%.

A multicolour deck has several basics and the sweep still takes the first one
listed, so which colour it cuts depends on the decklist's order.

---

## 28. `--cedh` and edhtop16 were removed — CHANGED

`ceiling --cedh` and `floor --cedh` read tournament inclusion from edhtop16,
which closed its API to outside queries in late 2026. After that the flag could
only answer for a commander already in someone's `--rec-cache`, so it was
removed on purpose, as the one exception to "the CLI surface only grows".
`--page cedh` reads EDHREC's own cEDH page instead. That page is what EDHREC
labels cEDH, not tournament entries.

Going with it: `sources/edhtop16.py`, `MIN_ENTRIES` (now `MIN_DECKS`, which
guards EDHREC's bracket pages), and `floor`'s rule that an unranked card was a
measured 0%. That rule was right only for a source that counts whole decklists.
EDHREC stops partway down each list, so an unranked card there is a bound. If a
whole-decklist source ever returns, it needs the old rule back.

`report_ceiling`, `report_floor` and `fetch_ranking` take the options after
`rec_cache` by keyword only, so an old positional call is a TypeError rather
than a table read at a 0% bar.

No EDHREC figure moved.

---

## 29. Why the rules in `CLAUDE.md` exist — RESOLVED, documented

`CLAUDE.md` loads into every session, so in 2026-12 it was cut down to the rules
themselves. What follows is the text it carried until then, moved here unedited:
the incident or measurement behind each rule. Where the two disagree,
`CLAUDE.md` is current.

### The governing rule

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

### The CLI and library surface

**The CLI surface only grows.** Existing subcommands, flags and argument names
do not change or disappear — anything already in use keeps working. Adding a
subcommand or a flag is fine and has happened (`ceiling`; `--reps`, `--seed`,
`--swap`, `--rec-cache`, `--bar`, `--format`, `--size`, `--colours`,
`--turns`, `--arena`, `--arena-cache`, `--lines`, `--bracket`, `--page`,
`--plan`, `--out-dir`), and costs one `--help`
snapshot. Renaming or removing one is not. `--cedh` is the one exception: its
source closed, and the user chose to drop it (`KNOWN_ISSUES.md` #28).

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

### Fixtures

`tests/fixtures/` holds five decks — mono-colour, multicolour, colourless, a
partner pair and a 60-card Standard Brawl list — plus frozen Scryfall caches, a
ManaBox export, the `ceiling.*` captures for EDHREC,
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
everything still passes.** It happened to a ranking case, which ran against
100 live entries instead of the 6 committed ones. It happened
again to five `roster --colours` tests, whose walk looked up two cards the
brawl cache never held. `_no_network` in `tests/conftest.py` is now autouse and
refuses `curl` for the whole suite, so a miss fails the test that missed; a
test that wants a canned response patches `subprocess.run` itself.

### Rules for tests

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

### Constraints that will re-break if "modernised"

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
- **EDHREC ranks a COMMANDER population, in every format,** and does not say so
  in its payload. `population_mismatch` is the warning, and it is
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
- **A card EDHREC does not rank is never 0%.** It ranks the top of each cardlist
  and stops, so an absent card is of unknown inclusion, bounded by that list's
  floor and never rendered as a figure.
- **EDHREC returns front faces only** (`Agadeem's Awakening`). Both sides are
  reduced to the front face; the symptom of missing one is an in-deck card
  reported as missing.
- **Do not reformat wholesale.** A repo-wide formatter run buries the real diff.
  If you want formatting, it is its own commit and you say so.
- **Comments that explain why a line exists usually name a bug it prevents.**
  Delete one only after verifying the failure it describes can no longer occur.
  When moving code, check the comment block moved with it — blocks separated by
  a blank line are easy to strand.

---

## 30. Four commands and the decision notes were removed — CHANGED

A review of how the tool is really used (2026-12) found these unused, or doing
what another command already did. For one release each removed command prints its
replacement and exits 2; after that, drop `REMOVED` from `cli.py`.

| gone | use instead | why |
|---|---|---|
| `write`, `--adds`, `--cuts` | `pass --out`, with `--arena` for an import | `pass` wrote a byte-identical file and also checked it against the whole deck |
| `fetch` | any command that reads the deck, such as `verify` | they all fill the cache |
| `selftest` | `pytest` | it only called it |
| `contention` | nothing | how many decks want a card no longer decides anything |
| `# CUT:`, `# TRAP:`, `# DEFER:` notes | nothing | nobody wrote them |

A list that still has the notes loads as before, because every `#` line has
always been ignored. `pass --out` no longer copies them.

From the library: `collapse_temps`, `is_temp`, `deck_base_name`,
`report_contention`, `DECISION`, `decision_lines`, `read_decisions` and
`decisions_audit`; `write_deck`'s `expect_adds`, `expect_cuts` and `notes`;
`write_arena_deck`'s `expect_cuts`; and `report_ceiling`'s `decklist`. Both
writers take `size` and `fmt` by keyword only, so an old positional call is a
TypeError.

`ceiling` now defaults to a 20% bar, because at 50% it usually found nothing
missing. `floor` stays at 50%. `--bar` still sets either one.

`CLAUDE.md` used to say the command surface only grows. It now says a removal
needs an entry here.

---

## 31. `pass` counts what the cards do, and `skeleton` is gone — CHANGED

`pass` now counts ramp, removal, board wipes and so on, before and after the
swaps. Two cuts that each looked fine had once emptied a category between them.

- **Tags, not card text.** Text searches missed Toxic Deluge, Massacre Wurm and
  Chandra's Ignition as board wipes and called Enlightened Tutor enchantment
  removal. Scryfall's tags get all of them right.
- **A warning, never a failure.** `pass` fails a deck only for a broken rule, and
  having no board wipe is legal. The warnings are repeated at the very end because
  ones further up got read past.
- **Land-searchers are not tutors.** Scryfall tags Cultivate as a tutor. Counted,
  a green deck could lose every real tutor and still read 9.
- **Edicts are not targeted removal**, although 405 of the 461 are tagged so. A
  modal card that is really both counts only as an edict.
- **The whole tag file, not searches.** Scryfall cuts a search off at 1,000
  characters, so one deck needed over 30.

`skeleton` said itself that it could not count roles. Its curve moved into
`verify`, whose snapshots moved for that reason alone. Its type counts are gone.
From the library: `deck_skeleton`, `report_skeleton`, `type_bucket` and
`SKELETON_TYPES`.
