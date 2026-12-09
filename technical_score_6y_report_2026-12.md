# 6-year technical-score backtest — pre-registration and methodology

**Scripts:** `technical_score_6y_backtest_2026-12.py` (analysis), run by
`.github/workflows/technical_score_6y_backtest.yml` (`workflow_dispatch`, manual trigger only).
**Status of this document:** pre-registration + methodology, written *before* the workflow has
been run against real data. The numeric results live in `technical_score_6y_report_2026-12.txt`,
committed by the workflow itself once triggered — that file, not this one, is the actual report.
This document exists so the decision rule and methodology are on record before any number exists,
exactly as requested.

## Why this needs GitHub Actions, not the sandbox

This project's interactive sandbox has no live network access — every prior backtest script in
this repo (`backtest_rules_2026-12.py`, `score_quintile_analysis_2026-12.py`,
`score_decomposition_2026-12.py`) confirmed Yahoo Finance returns a 403 from the sandbox's egress
proxy. GitHub Actions runners have real internet access, so this is the first analysis in this
series that can use actual multi-year daily price history instead of the ~6-month log the sandbox
had stored locally.

## Pre-registered decision rule (fixed before any run)

On the **30-trading-day** forward horizon, pooled across the full ~6-year sample, the technical
score is declared **"INVERTED"** only if **all** of:

1. `gap = mean_excess(Q5) - mean_excess(Q1) <= -1.5` percentage points
2. the **cluster-robust** t-statistic for that gap (clustered by evaluation date) satisfies `t <= -3`
3. the gap has the **same (negative) sign in at least 4 of the 6** individual calendar years in
   the sample, **and 2022 is one of those negative years specifically** — not merely counted
   toward the 4, required to be negative itself.

Any other outcome: **"No demonstrated edge."** This is not revisited after seeing results — it's
a stricter version of the bar the two smaller, sandbox-only reports used (those used a plain
z>=2 with no cross-year consistency check, because 6 months of data couldn't support one).

## Method summary (full detail in the script's own docstring)

- **Universe:** `engine.py`'s screener universe (copied verbatim — `koer_screener()`'s `univers`
  is a local variable, not importable) plus SPY, ~6 years daily via yfinance.
- **Point-in-time technical score:** `teknisk_screening()`'s score formula reimplemented to run
  as of an arbitrary historical date using only data up to and including that date. Reuses
  `engine.beregn_rsi`/`engine.beregn_macd` directly for exact fidelity on those two indicators.
  Verified in this session with synthetic data two ways: (1) scoring identically whether the
  series is pre-truncated or sliced internally, and (2) — the real proof — corrupting every value
  strictly after the evaluation date with extreme nonsense and confirming the score doesn't move.
  Both checks pass and the second one is baked into the script itself as `verify_no_lookahead()`,
  which runs automatically before the real analysis and aborts if it ever fails.
- **Fidelity note:** `teknisk_screening()` also computes `earnings_ok`/`trend_ok`/`momentum_ok`/
  `ytd_afkast`, but none of them affect the score it returns (checked directly against `engine.py`
  — they're metadata consumed elsewhere). Omitting them changes nothing about the reconstructed
  score and avoids a real lookahead risk, since `earnings_ok` depends on yfinance's *current*
  forward earnings calendar, which can't be queried as it stood on an arbitrary past date.
- **Forward excess return** at 5/10/20/30 trading days: the ticker's own return over the window
  minus SPY's return over the *same calendar window* (SPY's close looked up by date at both ends,
  not by row position).
- **Non-overlapping sampling:** verified in this session on synthetic data — each ticker's
  evaluation dates for horizon *h* are exactly *h* trading days apart, never closer.
- **Cluster-robust SEs, by evaluation date** (CR1 sandwich estimator for a mean). Verified in this
  session on synthetic data: inflates correctly under injected within-date correlation (0.17 →
  0.54 in a constructed example with a shared per-date shock), and collapses to the plain SE when
  clusters are singletons (sanity check).
- **Bull/bear regime:** SPY's own point-in-time trend, computed exactly as `engine.hent_makro()`
  defines it (price > its own 200-day SMA) — a real reconstruction this time, not the
  `sp_1m_afkast`-sign proxy the sandbox-only reports had to use for lack of stored price history.
- **End-to-end pipeline check:** run in this session against two synthetic 6-year, 6-sector
  datasets built the same shape as the real data — one with a deliberately injected, consistent
  inversion across all 6 years including a synthetic "2022," one with pure noise. The pipeline
  correctly returned "INVERTED" for the first and "NO DEMONSTRATED EDGE" for the second — the
  decision-rule logic recovers a known ground truth in both directions, not just one.

## Survivorship bias — flagged, not corrected

This uses **today's** `engine.py` universe (today's large/liquid, currently-screened names)
applied backward 6 years. It cannot see companies that were large or notable 6 years ago but have
since shrunk, been acquired, delisted, or gone bankrupt — the backtest only ever observes
survivors. This can bias the measured relationship in either direction: removing crashed former
high-scorers could *understate* how bad that pattern really was; survivors having recovered could
*overstate* stability. Not correctable here without point-in-time historical index-membership
data, which isn't available. Separately, recent IPOs (e.g. SNOW, listed September 2020) simply
have less than 6 years of history within the window — that's missing data, not bias, and the
script logs which tickers failed to download or returned unusually short history rather than
hiding it.

## What this script does not do

It does not change `engine.py` or any live scoring, regardless of what the real run finds —
report only, as instructed. If `technical_score_6y_report_2026-12.txt` isn't present next to this
file yet, the workflow hasn't been run — trigger it manually from the Actions tab
(`workflow_dispatch`) to produce the real numbers.
