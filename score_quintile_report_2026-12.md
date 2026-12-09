# Score-vs-outcome test (2026-12) — report

**Script:** `score_quintile_analysis_2026-12.py`
**Data:** `data/ml_training_data.json` (full daily screener log, not just recommendations)
**Run:** report-only. No threshold, weight or filter in `engine.py` was changed based on this output.

## Decision rule (fixed before any number below was computed)

> Let `gap = mean_excess(Q5) - mean_excess(Q1)` and `se_gap = sqrt(SE(Q5)^2 + SE(Q1)^2)`.
> **Edge demonstrated** iff `gap >= 2.0` percentage points **AND** `gap / se_gap >= 2.0`.
> Otherwise: **"No demonstrated edge."** No second attempt with a different quintile cut,
> score formula, or de-duplication grain if this comes back negative.

## Method and limitations (stated up front)

1. **"Combined score"** = `engine.beregn_samlet(fundamental, teknisk, sentiment)` — the 45/40/15
   base formula only, called from `engine.py` itself (no reimplementation, no formula drift).
   Does **not** include insider/short bonus, momentum bonus, sector-rotation bonus, the downtrend
   sector adjustment, makro justering, or ML-model blending — none of those are preserved in
   `ml_training_data.json`'s stored features. This is an approximation of the live score at
   logging time, not an exact replay.
2. **Excess return vs. SPY** reuses the sandbox-constrained proxy from `backtest_rules_2026-12.py`
   (no live network access — confirmed blocked again this session): each row's logged
   ~22-trading-day SP500 trailing return, matched to the entry nearest `(date + 30 calendar days)`.
   Two disclosed sources of noise: 22 trading days ≠ 30 calendar days, and nearest-date matching.
3. **"Final rules configuration"** applies `vurder_markedsforhold()` (fed by each row's own logged
   VIX/`sp_1m_afkast`) and the high-beta-growth ticker filter — but the min-score gate inside it is
   evaluated against the reconstructed base score (limitation 1), approximating what the gate would
   have done, not an exact replay of what it actually did that day.
4. **Quintiles are equal-size**, not equal-width; a few tied scores at a boundary land on whichever
   side the sort places them — a disclosed, non-data-dependent compromise.
5. A real bug was fixed before computing anything: 129 rows had a literal JSON `NaN` in
   `afkast_30d` (same bug class as the earlier ABBV fix), which an `is None` check alone doesn't
   catch and which silently poisons every downstream mean. Filtered out explicitly; this is a
   data-cleaning fix, not a methodology change, and was done before any result was inspected.

## De-duplication

One observation per `(ticker, ISO calendar week)` — score and excess return averaged across that
ticker's occurrences within the week. 11,553 usable raw rows (182 unique tickers) de-duplicate to
**2,286** `(ticker, week)` observations — notably fewer than the ~4,700 rough estimate in the
request; the real count is reported as-is rather than adjusted to match the estimate.

## Results

### Raw screener score, no rules applied (n=2,286)

| Quintile | n | score range | hit-rate | SE(hit) | avg excess vs SPY | SE(excess) |
|---|---|---|---|---|---|---|
| Q1 (lowest) | 457 | 4.7–7.1 | 60.4% | 2.3pp | **+3.11%** | 0.50pp |
| Q2 | 457 | 7.1–7.8 | 60.4% | 2.3pp | +2.37% | 0.53pp |
| Q3 | 458 | 7.8–8.4 | 58.5% | 2.3pp | +1.88% | 0.82pp |
| Q4 | 457 | 8.4–9.1 | 53.6% | 2.3pp | +0.25% | 0.52pp |
| Q5 (highest) | 457 | 9.1–9.9 | 47.0% | 2.3pp | **-1.28%** | 0.50pp |

Q5−Q1 gap = **-4.38pp**, z = gap/SE(gap) = **-6.18**.

**Decision: NO DEMONSTRATED EDGE** — the pre-registered rule requires the gap to be ≥ +2.0pp in
the top-beats-bottom direction; here the gap is large and highly significant but in the
**opposite** direction (bottom beats top), so it does not satisfy the rule as written.

### Final rules configuration applied (n=1,299 of 2,286 survive; 987 excluded)

| Quintile | n | score range | hit-rate | SE(hit) | avg excess vs SPY | SE(excess) |
|---|---|---|---|---|---|---|
| Q1 (lowest) | 260 | 7.5–8.2 | 54.2% | 3.1pp | **+1.64%** | 0.67pp |
| Q2 | 260 | 8.2–8.6 | 58.1% | 3.1pp | +2.10% | 0.94pp |
| Q3 | 259 | 8.6–9.0 | 53.7% | 3.1pp | +0.17% | 0.66pp |
| Q4 | 260 | 9.0–9.3 | 49.2% | 3.1pp | -0.52% | 0.57pp |
| Q5 (highest) | 260 | 9.3–9.9 | 45.0% | 3.1pp | **-1.73%** | 0.74pp |

Q5−Q1 gap = **-3.37pp**, z = **-3.37**.

**Decision: NO DEMONSTRATED EDGE** — same reason; the current rules narrow the inverse gap
somewhat (-4.38pp → -3.37pp) but do not reverse its direction, and it remains highly significant.

## The honest headline

The pre-registered, one-directional test says **no demonstrated edge** — correctly, since the
rule asks "does high score beat low score by ≥2pp with real separation from zero," and the answer
here is no.

But that masks the more important, separate observation: there **is** a strong, statistically
robust relationship — it runs **backwards**. The lowest-scoring quintile outperformed SPY by
+3.11% on average (60.4% hit rate); the highest-scoring quintile underperformed by -1.28% (47.0%
hit rate), with hit rate declining monotonically across all five quintiles on both measures. This
is not a one-ticker artifact — Q1 and Q5 each contain 75 distinct tickers, with 29 tickers
appearing in *both* buckets at different times, pointing to a time-varying effect (e.g. chasing
recent technical/momentum strength that then mean-reverts over the next 30 days) rather than a
fixed set of permanently mis-scored names. The current rules dampen this inversion slightly but
do not fix it.

This script does not change anything based on that observation, per the request's "report only"
and "do not tune" instructions. It is flagged here as the clear next thing worth investigating —
most plausibly by decomposing which of the base formula's technical/momentum components are
driving the inversion — rather than something this report resolves.
