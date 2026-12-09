# Score-inversion decomposition (2026-12) — report

**Script:** `score_decomposition_2026-12.py`
**Data:** `data/ml_training_data.json`
**Run:** report-only. No threshold, weight or filter in `engine.py` was changed based on this output.

This follows up on `score_quintile_report_2026-12.md`, which found that the screener's base
combined score predicts 30-day excess return vs. SPY *backwards* (lowest-scoring quintile
beat SPY, highest-scoring quintile lagged it). Three specific objections were raised before
trusting that finding, and this report exists to answer them directly, not to act on the
inversion yet:

1. **It's been seen once, in data it was found in.** Finding a pattern and predicting it are
   not the same thing until it holds on data the analysis never touched.
2. **November 2026 had a real ~9% drawdown.** In a sharp-drop-then-recovery market, beaten-down
   names bounce almost regardless of why they were beaten down — that can imitate "low score
   beats high score" without being durable.
3. **A low score is not a buy signal.** The prior test showed the *group average* beat SPY; it
   said nothing about individual low-scorers, many of which are low-scoring because the company
   is genuinely weak.

## What this script does

**A.** Decomposes the combined score into 8 components (fundamental, technical, sentiment,
momentum = 1-month return, RSI, distance from 52-week high, volume ratio, VIX at signal time)
plus sector, and tests each one's own quintile relationship to excess return vs. SPY.

**B.** Addresses objection 1 directly: splits the 2,286 de-duplicated `(ticker, week)`
observations chronologically at the midpoint, derives each component's direction on the
**first half only**, and checks whether the **same direction, still significant**, shows up on
the **second half** — data the derivation never saw.

**C.** Addresses objection 2 directly: repeats the decomposition excluding the 76 observations
whose week fell in November 2026, to see what survives removing the drawdown period entirely.

Objection 3 is addressed by how the conclusion below is worded, not by a new test — see "What
this does not show."

## Limitations (same as the prior two reports, still apply)

- No live network access in this sandbox (confirmed blocked again). Excess return vs. SPY uses
  the same proxy as before (SP500's ~22-trading-day trailing return nearest the target +30-day
  date) — not an exact calendar-30-day return.
- "Combined score" = `engine.beregn_samlet(fundamental, teknisk, sentiment)`, the 45/40/15 base
  formula only — no insider/short/momentum/sector/makro/ML adjustments, none of which survive in
  the training log.
- "Momentum" = 1-month return (`afkast_1m`) specifically — the measure the live screener's own
  momentum bonus checks first. 3-month return exists in the data but wasn't named in the request.
- Quintiles are equal-size. Sector is categorical, so Part A reports it directly (no quintiles)
  and Part B's replication check for sector is adapted (best/worst sector in H1 vs. the H2
  median), not a forced quintile split.
- 520 of 2,286 observations (22.8%) carry tickers not in the current `engine.py` sector lists —
  reported as sector "Ukendt," excluded from sector-specific conclusions but included in every
  component test (which doesn't depend on sector attribution).

## Part A — full-sample decomposition (n=2,286)

| Component | Q1 excess | Q5 excess | gap (Q5−Q1) | z | Verdict |
|---|---|---|---|---|---|
| **score** | +3.11% | -1.27% | **-4.38%** | -6.17 | Inverted, significant |
| fundamental | +3.35% | +0.59% | -2.76% | -3.07 | Inverted, significant |
| **teknisk** | +3.45% | -0.78% | **-4.23%** | -5.60 | Inverted, significant |
| sentiment | +3.00% | +2.08% | -0.91% | -0.98 | Inverted, not significant |
| momentum (1M) | +2.21% | -1.50% | -3.70% | -4.00 | Inverted, significant |
| RSI | +1.92% | +1.12% | -0.80% | -1.16 | Inverted, not significant |
| distance from 52w high | +2.43% | +0.47% | -1.96% | -2.62 | Inverted, significant |
| volume ratio | +1.88% | +0.75% | -1.13% | -1.28 | Inverted, not significant |
| VIX at signal time | -0.40% | +2.32% | +2.72% | +4.09 | **Normal direction**, significant |

Candidate drivers (own gap negative, |z| ≥ 2): **fundamental, teknisk, momentum, distance from
52-week high**.

Sector (best/worst, excluding `Ukendt` and `StabiltForbrug` at n=5 — too small to read):
Energi +4.78%, Sundhed +4.25% at the top; Tech -2.92% at the bottom.

## Part B — strict out-of-sample check (chronological split)

Half 1: weeks 2026-W23 to W31 (n=1,143). Half 2: weeks 2026-W31 to W45 (n=1,143) — half 2
includes the November drawdown.

| Component | H1 gap (z) | H2 gap (z) | Replicates? |
|---|---|---|---|
| **score** | -5.17% (-4.70) | -5.24% (-5.37) | **YES** |
| fundamental | -1.93% (-1.26) | -0.07% (-0.06) | H1 had no clear direction |
| **teknisk** | -5.68% (-4.03) | -4.36% (-4.60) | **YES** |
| sentiment | ~0.00% (-0.00) | -1.75% (-1.78) | H1 had no clear direction |
| momentum (1M) | -5.41% (-3.50) | -1.88% (-1.85) | NO — weakened below significance |
| RSI | -1.31% (-1.31) | -0.54% (-0.57) | H1 had no clear direction |
| distance from 52w high | -3.26% (-2.94) | -0.47% (-0.47) | NO — weakened below significance |
| volume ratio | -2.55% (-1.73) | +0.36% (+0.38) | H1 had no clear direction (and flips sign) |
| VIX | +0.90% (+0.99) | +3.07% (+3.25) | H1 had no clear direction |

**Only `score` and `teknisk` replicate on genuinely unseen second-half data.** Everything else
either showed no clear direction in the first half to begin with, or weakened below significance
in the second — including VIX's full-sample "normal-direction" finding, which turns out to not
exist in the first half at all and only appears in the second half (which contains the November
stress period). This is close to a textbook example of objection 2: a relationship that looks
real in the full sample but is actually confined to one specific market phase.

Sector (adapted check): Energi was the best-performing sector in H1 (+8.19%) and remained above
the H2 median (+2.96% vs. +0.60%) — directionally consistent, though this single comparison isn't
a quintile-style significance test.

## Part C — excluding the November 2026 drawdown (76 of 2,286 observations)

| Component | Full gap (z) | Ex-Nov gap (z) | Survives? |
|---|---|---|---|
| **score** | -4.38% (-6.17) | -4.70% (-6.47) | **SURVIVES** |
| fundamental | -2.76% (-3.07) | -3.05% (-3.30) | SURVIVES |
| **teknisk** | -4.23% (-5.60) | -4.64% (-6.01) | **SURVIVES** |
| sentiment | -0.91% (-0.98) | -1.14% (-1.19) | Does not survive (wasn't significant anyway) |
| momentum (1M) | -3.70% (-4.00) | -4.31% (-4.53) | SURVIVES |
| RSI | -0.80% (-1.16) | -1.21% (-1.71) | Does not survive (wasn't significant anyway) |
| distance from 52w high | -1.96% (-2.62) | -2.33% (-3.04) | SURVIVES |
| volume ratio | -1.13% (-1.28) | -0.81% (-0.89) | Does not survive (wasn't significant anyway) |
| VIX | +2.72% (+4.09) | +2.47% (+3.51) | SURVIVES |

Removing November doesn't just fail to kill the inversion — every component that was significant
stays significant, with the gap slightly *larger* for most of them. The inversion is not a
November-bounce artifact on its own.

## The answer to the question actually asked

**Combining both tests:** a component "has a real, tested finding to build on" here only if it
passes *both* Part B (chronological replication) *and* Part C (survives ex-November). By that
standard:

- **`score`** (the combined score) — passes both.
- **`teknisk`** (the technical sub-score, 40% of the combined formula) — passes both.
- fundamental, momentum, distance from 52-week high — survive ex-November (Part C) but do **not**
  clearly replicate out-of-sample (Part B): either no clear signal in the first half, or the
  signal weakened below significance in the second. Suggestive, not confirmed to this standard.
- sentiment, RSI, volume ratio — not significant in the full sample to begin with.
- VIX — significant in the full sample and survives ex-November, but Part B shows this is
  specifically because of an H2-only effect, not a stable property. This is the component where
  the two checks disagree, and it's exactly the kind of result objection 2 predicted: real-looking
  in aggregate, actually tied to a specific stretch of time.

So: **yes, the combined score's inversion — and specifically its technical sub-component — holds
up under both the out-of-sample chronological split and the November exclusion.** That clears the
bar that was set before trusting it.

## What this does not show (objection 3)

This does not say "buy low-`teknisk`-score stocks," and nothing here is being turned into a rule.
The test measures what the *average* of a group did; it says nothing about any individual low
scorer, most of which are low-scoring for a real reason (weak trend, poor momentum, bad RSI
positioning) and are not individually safer to buy than a high scorer. What this result actually
points to is narrower and more useful: the **technical scoring formula itself** — which blends
trend, RSI, MACD, Bollinger position, volume, and proximity to 52-week highs into a single
teknisk score — appears to be systematically rewarding stocks that are already extended and about
to mean-revert over the next 30 days, more than it's identifying stocks poised to keep
outperforming. That's a hypothesis about *why* this component inverts, worth investigating
directly (e.g. decomposing `teknisk_screening()`'s own internal signals the same way this script
decomposed the combined score) — not something this report resolves, and not something that
changes anything in `engine.py`.

As instructed: report only. No change to any live scoring logic.
