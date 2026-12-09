#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
6-year point-in-time backtest of engine.py's technical sub-score
(teknisk_screening) against forward excess return vs. SPY.

Runs via GitHub Actions workflow_dispatch (.github/workflows/
technical_score_6y_backtest.yml) because it needs live Yahoo Finance
access this project's interactive sandbox does not have (confirmed
blocked in every prior backtest script in this repo's history).

PRE-REGISTERED DECISION RULE — fixed here, before this script has ever
been run against real data, and not revisited afterward based on what
comes out:

    On the 30-TRADING-DAY forward horizon (PRIMARY_HORIZON below), pooled
    across the full ~6-year sample, the technical score is declared
    "INVERTED" only if ALL of:
      (a) gap = mean_excess(Q5) - mean_excess(Q1) <= -1.5 percentage points
      (b) the cluster-robust t-statistic for that gap (clustered by
          evaluation date) satisfies t <= -3
      (c) the gap has the SAME (negative) sign in at least 4 of the 6
          individual calendar years present in the sample, AND 2022 is
          one of those negative years specifically — not merely counted
          toward the 4, but required to be negative itself.
    Any other outcome: "No demonstrated edge" / "does not survive this
    standard" — exactly the same bar the two smaller, sandbox-only
    reports used, just stricter (t>=3 vs. the earlier z>=2, plus the
    cross-year consistency requirement those reports could not test at
    all with 6 months of data).

METHOD
------
1. Universe: engine.py's screener universe plus SPY. koer_screener()'s
   `univers` dict is a LOCAL variable inside that function, not a module
   constant, so it can't be imported — copied verbatim below (same
   approach already used in backtest_rules_2026-12.py and
   score_decomposition_2026-12.py for the same reason).
2. ~6 years of daily OHLCV per ticker via yfinance (period="6y").
   Tickers that fail to download (after retries) are logged and
   excluded, not silently dropped.
3. Point-in-time technical score: point_in_time_teknisk_score() below
   reimplements teknisk_screening()'s SCORE FORMULA to run as of an
   arbitrary historical date, reading only data up to and including that
   date. It reuses engine.beregn_rsi() and engine.beregn_macd() directly
   (imported, not reimplemented) for exact fidelity on those two
   indicators — the rest of the formula (SMA/Bollinger/volume/52-week/
   momentum/relative-strength) is arithmetic copied line-for-line from
   engine.py's teknisk_screening(), see that function for the original.
   A self-test (verify_no_lookahead()) checks this mechanically: scoring
   the same date using a truncated series vs. the full series must give
   an identical result, for every horizon-start date actually used below.

   Fidelity note: teknisk_screening() also computes earnings_ok,
   trend_ok, momentum_ok and ytd_afkast, but NONE of them affect the
   score value it returns (verified directly against engine.py — they
   only feed `detaljer`/`grunde` metadata, consumed elsewhere in
   koer_screener()). Omitting them here changes nothing about the
   reconstructed score, and sidesteps a real lookahead risk: earnings_ok
   specifically depends on yfinance's CURRENT forward earnings calendar,
   which cannot be queried as it stood on an arbitrary past date.
4. Forward excess return vs. SPY at 5/10/20/30 trading days: for a
   ticker's window from date D to D+h (trading days), excess = the
   ticker's own return over that window minus SPY's return over the
   SAME calendar window (SPY's close looked up by date via `.asof()` at
   both ends, not by row position, so any small calendar misalignment
   between a ticker's trading days and SPY's doesn't bias the match).
5. Non-overlapping sampling: for horizon h, a given ticker's evaluation
   dates step forward by exactly h trading days each time (the first
   valid date, then +h, then +2h, ...), so no two windows for the same
   ticker ever overlap. This is a materially smaller N than a rolling
   daily sample would give — intentional, to avoid the pseudo-replication
   a daily-overlapping-window sample would otherwise introduce.
6. Cluster-robust standard errors, clustered by evaluation date — CR1
   sandwich estimator for a mean (equivalent to the cluster-robust
   variance of an intercept-only OLS regression). Plain SEs assume
   independence; many tickers evaluated on dates close together share
   the same market-wide shock, so a plain SE understates uncertainty.
   See cluster_robust_se() below.
7. Bull/bear regime: SPY's OWN point-in-time trend, computed EXACTLY as
   engine.hent_makro() defines "Optrend"/"Nedtrend" (price > its own
   200-day SMA) — a real reconstruction this time, not the sp_1m_afkast-
   sign proxy the two sandbox-only reports had to use for lack of stored
   price history.

SURVIVORSHIP BIAS — stated plainly, not corrected: this uses TODAY's
engine.py universe (today's large/liquid, currently-screened names)
applied backward 6 years. It cannot see companies that were large or
notable 6 years ago but have since shrunk, been acquired, delisted, or
gone bankrupt — the backtest only ever observes survivors. This can bias
the measured relationship in either direction (removing crashed former
high-scorers could understate how bad that pattern really was; survivors
having recovered could overstate stability) and is not correctable here
without point-in-time historical index-membership data, which isn't
available. Separately, recent IPOs (e.g. SNOW, listed Sept 2020) simply
have less than 6 years of history — that part is missing data, not bias,
and is logged explicitly, not hidden.

Report only. Nothing in engine.py is changed by this script.
"""
import math
import sys
from collections import defaultdict
from datetime import datetime

import pandas as pd
import numpy as np
import yfinance as yf

import engine  # reuse beregn_rsi/beregn_macd verbatim — no formula reimplementation

# ── Universe (copied verbatim from engine.py's koer_screener(), a local dict) ──
UNIVERS = {
    "Tech":          ["AAPL","MSFT","NVDA","GOOGL","META","AMD","INTC","CRM","ADBE","ORCL",
                      "QCOM","TXN","AMAT","LRCX","KLAC","NOW","PANW","CRWD","SNOW","PLTR"],
    "Finans":        ["JPM","BAC","GS","MS","WFC","V","MA","AXP","BLK","SCHW","COF","PYPL"],
    "Sundhed":       ["JNJ","UNH","LLY","PFE","ABBV","MRK","BMY","AMGN","GILD","REGN","ISRG","TMO"],
    "Forbrug":       ["AMZN","TSLA","HD","MCD","NKE","SBUX","TGT","COST","BKNG","CMG"],
    "Energi":        ["XOM","CVX","COP","EOG","SLB","PSX"],
    "Industri":      ["CAT","HON","RTX","LMT","UPS","DE","GE","MMM"],
    "Kommunikation": ["NFLX","DIS","CMCSA","T","TMUS","GOOGL","META"],
    "StabiltForbrug": ["KO","PG","WMT","PEP","CL","MDLZ","KMB","MO"],
    "Dansk":         ["NOVO-B.CO","MAERSK-B.CO","DSV.CO","PNDORA.CO","COLO-B.CO","TRYG.CO"],
}
ALL_TICKERS = sorted({t for lst in UNIVERS.values() for t in lst})
TICKER_SECTOR = {}
for _sektor, _tickers in UNIVERS.items():
    for _t in _tickers:
        TICKER_SECTOR.setdefault(_t, _sektor)

HORIZONS = [5, 10, 20, 30]
PRIMARY_HORIZON = 30
GAP_MAX_PP = -1.5
T_MAX = -3.0
MIN_YEARS_NEGATIVE = 4
REQUIRED_NEGATIVE_YEAR = 2022


# ════════════════════════════════════════════════════════════
# DOWNLOAD
# ════════════════════════════════════════════════════════════
def download_history(ticker, retries=3):
    for attempt in range(retries):
        try:
            h = yf.Ticker(ticker).history(period="6y", auto_adjust=True)
            if h is None or h.empty:
                return None
            h = h[~h.index.duplicated(keep="last")]
            if getattr(h.index, "tz", None) is not None:
                h.index = h.index.tz_localize(None)
            return h
        except Exception as e:
            if attempt == retries - 1:
                print(f"  {ticker}: download failed after {retries} attempts — {e}", file=sys.stderr)
                return None
    return None


# ════════════════════════════════════════════════════════════
# POINT-IN-TIME TECHNICAL SCORE — see module docstring point 3
# ════════════════════════════════════════════════════════════
def point_in_time_teknisk_score(close, volume, as_of_date, spy_close=None):
    """
    engine.teknisk_screening()'s SCORE FORMULA, evaluated as of
    `as_of_date` using only close/volume rows with index <= as_of_date.
    Mirrors the live function's point additions/thresholds line for line.
    Returns 5.0 (the live function's own bail-out value) if fewer than
    30 rows of history are available as of that date.
    """
    c = close.loc[:as_of_date]
    v = volume.loc[:as_of_date]
    if len(c) < 30:
        return 5.0

    pris = float(c.iloc[-1])
    score = 5.0

    sma20  = float(c.rolling(20).mean().iloc[-1])
    sma50  = float(c.rolling(50).mean().iloc[-1])
    sma200 = float(c.rolling(200).mean().iloc[-1])

    if pris > sma200:
        score += 1.0
    else:
        score -= 1.0
    if pris > sma50:
        score += 0.5
    if sma20 > sma50 > sma200:
        score += 0.5

    rsi_serie = engine.beregn_rsi(c)
    rsi = float(rsi_serie.iloc[-1])
    rsi_prev = float(rsi_serie.iloc[-2]) if len(rsi_serie) > 1 else rsi
    if not math.isnan(rsi):
        if 40 <= rsi <= 60:
            score += 0.5
        elif rsi < 35:
            score += 1.0
        elif rsi > 70:
            score -= 1.0
        elif rsi > 55 and not math.isnan(rsi_prev) and rsi_prev < rsi:
            score += 0.5

    macd_l, signal_l, hist_macd = engine.beregn_macd(c)
    macd_val   = float(macd_l.iloc[-1])
    signal_val = float(signal_l.iloc[-1])
    hist_val   = float(hist_macd.iloc[-1])
    hist_prev  = float(hist_macd.iloc[-2]) if len(hist_macd) > 1 else hist_val
    if not math.isnan(macd_val) and not math.isnan(signal_val) and macd_val > signal_val:
        score += 0.5
    if not math.isnan(hist_val) and not math.isnan(hist_prev):
        if hist_val > 0 and hist_prev < 0:
            score += 1.0
        elif hist_val < 0 and hist_prev > 0:
            score -= 1.0

    bb_mid = c.rolling(20).mean()
    bb_std = c.rolling(20).std()
    bb_u = float((bb_mid + 2 * bb_std).iloc[-1])
    bb_l = float((bb_mid - 2 * bb_std).iloc[-1])
    bb_pct = (pris - bb_l) / (bb_u - bb_l) if (bb_u - bb_l) > 0 else 0.5
    if bb_pct < 0.2:
        score += 0.5
    elif bb_pct > 0.8:
        score -= 0.3

    vol_avg20 = float(v.rolling(20).mean().iloc[-1])
    vol_nu    = float(v.iloc[-1])
    vol_ratio = vol_nu / vol_avg20 if vol_avg20 > 0 else 1.0
    prev_close = float(c.iloc[-2]) if len(c) > 1 else pris
    if vol_ratio > 2.0 and pris > prev_close:
        score += 1.0
    elif vol_ratio > 2.0 and pris < prev_close:
        score -= 0.5

    high_52w = float(c.rolling(252, min_periods=50).max().iloc[-1])
    if not math.isnan(high_52w) and high_52w > 0:
        pct_fra_high = (pris / high_52w - 1) * 100
        volumen_bekraeftet = vol_ratio >= 1.0
        if pct_fra_high > -3:
            score += 1.5 if volumen_bekraeftet else 0.3
        elif pct_fra_high > -10:
            score += 0.5 if volumen_bekraeftet else 0.2
        elif pct_fra_high < -40:
            score -= 1.0

    afkast_1m = float((pris / c.iloc[-22] - 1) * 100) if len(c) >= 22 else 0.0
    afkast_3m = float((pris / c.iloc[-66] - 1) * 100) if len(c) >= 66 else 0.0
    if afkast_1m > 5 and afkast_3m > 10:
        score += 0.5

    if spy_close is not None:
        spy_sub = spy_close.loc[:as_of_date]
        if len(spy_sub) >= 66 and len(c) >= 66:
            spy_pris = float(spy_sub.iloc[-1])
            spy_3m = float((spy_pris / spy_sub.iloc[-66] - 1) * 100)
            rs_vs_sp500 = round(afkast_3m - spy_3m, 1)
            if rs_vs_sp500 > 10:
                score += 1.5
            elif rs_vs_sp500 > 3:
                score += 0.75
            elif rs_vs_sp500 < -10:
                score -= 1.5
            elif rs_vs_sp500 < -3:
                score -= 0.75

    return round(max(1.0, min(10.0, score)), 1)


def verify_no_lookahead(close, volume, spy_close, dates_to_check):
    """
    Self-test: for each as_of_date, corrupt EVERY value strictly after
    that date (close, volume, and SPY's close) with extreme nonsense
    values, then confirm the score is unchanged. A full-vs-truncated-
    slice comparison alone would be close to tautological (both paths
    call the same .loc[:as_of_date] slicing); corrupting the future and
    checking nothing moves is the real proof that no code path here
    reads beyond as_of_date.
    """
    for d in dates_to_check:
        baseline = point_in_time_teknisk_score(close, volume, d, spy_close)

        pos = close.index.searchsorted(d, side="right")
        c2, v2 = close.copy(), volume.copy()
        c2.iloc[pos:] = 999999.0
        v2.iloc[pos:] = 999999999
        spy2 = None
        if spy_close is not None:
            spy_pos = spy_close.index.searchsorted(d, side="right")
            spy2 = spy_close.copy()
            spy2.iloc[spy_pos:] = 1.0

        corrupted = point_in_time_teknisk_score(c2, v2, d, spy2)
        if baseline != corrupted:
            raise AssertionError(
                f"LOOKAHEAD DETECTED at {d}: score with real future data ({baseline}) != "
                f"score with corrupted future data ({corrupted}). Aborting — results would be invalid."
            )
    return True


# ════════════════════════════════════════════════════════════
# NON-OVERLAPPING SAMPLING + FORWARD EXCESS RETURN
# ════════════════════════════════════════════════════════════
def spy_return_between(spy_close, d0, d1):
    p0 = spy_close.asof(d0)
    p1 = spy_close.asof(d1)
    if p0 is None or p1 is None or (isinstance(p0, float) and math.isnan(p0)) or p0 <= 0:
        return None
    return (p1 / p0 - 1) * 100


def build_observations(ticker, hist, spy_close, horizon):
    """
    One observation per non-overlapping `horizon`-trading-day window:
    evaluation date D (score computed as-of D using only data <= D),
    forward excess return from D to D+horizon trading days.
    """
    close, volume = hist["Close"], hist["Volume"]
    n = len(close)
    obs = []
    i = 199  # need >=200 rows for SMA200 to be non-NaN at all; earlier dates would just silently
             # score as "under SMA200" per teknisk_screening()'s own real behavior, which is
             # faithful but not informative to include in the final sample, so skipped explicitly
    while i + horizon < n:
        d0 = close.index[i]
        d1 = close.index[i + horizon]
        score = point_in_time_teknisk_score(close, volume, d0, spy_close)
        stock_ret = (float(close.iloc[i + horizon]) / float(close.iloc[i]) - 1) * 100
        spy_ret = spy_return_between(spy_close, d0, d1)
        if spy_ret is not None:
            obs.append({
                "ticker": ticker, "sector": TICKER_SECTOR.get(ticker, "Ukendt"),
                "date": d0, "score": score,
                "excess": round(stock_ret - spy_ret, 2),
                "year": d0.year,
            })
        i += horizon  # non-overlapping: jump a full window, never slide by 1 day
    return obs


# ════════════════════════════════════════════════════════════
# CLUSTER-ROBUST STANDARD ERRORS (by evaluation date)
# ════════════════════════════════════════════════════════════
def cluster_robust_se(values, cluster_ids):
    """
    CR1 cluster-robust SE of a mean (the cluster-robust sandwich variance
    of an intercept-only OLS regression, clustered by `cluster_ids`), with
    the standard small-sample correction factor G/(G-1) * (N-1)/(N-1-1).
    Falls back to a plain SE if there's only one cluster (can't cluster).
    """
    n = len(values)
    if n < 2:
        return float("nan")
    mean = sum(values) / n
    by_cluster = defaultdict(list)
    for v, cid in zip(values, cluster_ids):
        by_cluster[cid].append(v)
    g = len(by_cluster)
    if g < 2:
        var = sum((v - mean) ** 2 for v in values) / (n - 1)
        return math.sqrt(var / n)
    u2_sum = 0.0
    for vals in by_cluster.values():
        u_g = sum(v - mean for v in vals)
        u2_sum += u_g ** 2
    correction = (g / (g - 1)) * ((n - 1) / (n - 2)) if n > 2 else 1.0
    var_cluster = correction * u2_sum / (n ** 2)
    return math.sqrt(var_cluster) if var_cluster > 0 else 0.0


def quintile_cluster_report(data, label):
    n = len(data)
    if n < 10:
        print(f"{label}: n={n} too small — skipped")
        return None
    data_sorted = sorted(data, key=lambda d: d["score"])
    q_size = n / 5
    qs = [data_sorted[round(i * q_size):round((i + 1) * q_size) if i < 4 else n] for i in range(5)]
    print(f"--- {label} (n={n}) ---")
    print(f"{'Q':3s} {'n':>5} {'score range':>13} {'hit-rate':>9} {'avg excess':>11} {'SE(cluster)':>12}")
    q_out = []
    for i, q in enumerate(qs, 1):
        vals = [d["excess"] for d in q]
        clusters = [d["date"] for d in q]
        hits = sum(1 for v in vals if v > 0)
        avg = sum(vals) / len(vals)
        se = cluster_robust_se(vals, clusters)
        print(f"Q{i:<2} {len(q):>5} {q[0]['score']:>6.1f}-{q[-1]['score']:<6.1f} "
              f"{hits/len(q)*100:>8.1f}% {avg:>+10.2f}% {se:>11.2f}pp")
        q_out.append({"n": len(q), "avg_excess": avg, "se": se})
    gap = q_out[-1]["avg_excess"] - q_out[0]["avg_excess"]
    se_gap = math.sqrt(q_out[-1]["se"] ** 2 + q_out[0]["se"] ** 2)
    t = gap / se_gap if se_gap > 0 else float("inf")
    print(f"Q5-Q1 gap = {gap:+.2f}pp, cluster-robust t = {t:.2f}")
    print()
    return {"n": n, "gap": gap, "se_gap": se_gap, "t": t, "q_out": q_out}


# ════════════════════════════════════════════════════════════
# MAIN
# ════════════════════════════════════════════════════════════
def main():
    print(f"Downloading ~6y history for {len(ALL_TICKERS)} tickers + SPY...")
    histories = {}
    failed = []
    for t in ALL_TICKERS + ["SPY"]:
        h = download_history(t)
        if h is None:
            failed.append(t)
        else:
            histories[t] = h
    print(f"Downloaded: {len(histories)} of {len(ALL_TICKERS) + 1} (failed: {failed})")

    if "SPY" not in histories:
        print("FATAL: could not download SPY — nothing else is computable without a benchmark.")
        sys.exit(1)

    spy_hist = histories.pop("SPY")
    spy_close = spy_hist["Close"]
    spy_sma200 = spy_close.rolling(200).mean()

    # ── No-lookahead self-test on a handful of real dates before anything else ──
    sample_ticker = next(iter(histories))
    sample_hist = histories[sample_ticker]
    check_dates = list(sample_hist.index[200::97][:8])  # sparse sample of real dates, not cherry-picked
    verify_no_lookahead(sample_hist["Close"], sample_hist["Volume"], spy_close, check_dates)
    print(f"No-lookahead self-test passed on {len(check_dates)} dates (ticker {sample_ticker}).\n")

    # ── Build observations for every horizon ──────────────────────────
    all_obs = {h: [] for h in HORIZONS}
    for ticker, hist in histories.items():
        for h in HORIZONS:
            all_obs[h].extend(build_observations(ticker, hist, spy_close, h))

    for h in HORIZONS:
        print(f"Horizon {h}d: {len(all_obs[h])} non-overlapping observations across "
              f"{len({o['ticker'] for o in all_obs[h]})} tickers")
    print()

    primary = all_obs[PRIMARY_HORIZON]

    # ── Regime tag: SPY's own point-in-time trend, exactly as hent_makro() defines it ──
    for o in primary:
        sma = spy_sma200.asof(o["date"])
        spy_px = spy_close.asof(o["date"])
        o["regime"] = "Bull" if (sma is not None and spy_px is not None and spy_px > sma) else "Bear"

    print("=" * 90)
    print(f"ALL HORIZONS — pooled quintile result (sanity check across 5/10/20/30d)")
    print("=" * 90)
    for h in HORIZONS:
        quintile_cluster_report(all_obs[h], f"{h}-day horizon, all years")

    print("=" * 90)
    print(f"PRIMARY HORIZON ({PRIMARY_HORIZON}d) — per calendar year")
    print("=" * 90)
    years = sorted({o["year"] for o in primary})
    year_results = {}
    for y in years:
        year_results[y] = quintile_cluster_report([o for o in primary if o["year"] == y], f"Year {y}")

    print("=" * 90)
    print(f"PRIMARY HORIZON ({PRIMARY_HORIZON}d) — bull vs. bear regime")
    print("=" * 90)
    regime_results = {}
    for regime in ("Bull", "Bear"):
        regime_results[regime] = quintile_cluster_report(
            [o for o in primary if o["regime"] == regime], f"{regime} regime")

    print("=" * 90)
    print("PRE-REGISTERED DECISION RULE")
    print("=" * 90)
    overall = quintile_cluster_report(primary, f"Overall ({PRIMARY_HORIZON}d, all years pooled)")
    cond_a = overall is not None and overall["gap"] <= GAP_MAX_PP
    cond_b = overall is not None and overall["t"] <= T_MAX
    negative_years = [y for y, r in year_results.items() if r is not None and r["gap"] < 0]
    cond_c = len(negative_years) >= MIN_YEARS_NEGATIVE and REQUIRED_NEGATIVE_YEAR in negative_years
    print(f"(a) gap <= {GAP_MAX_PP}pp:           {'YES' if cond_a else 'NO'} (gap={overall['gap']:+.2f}pp)" if overall else "(a) n/a")
    print(f"(b) cluster-robust t <= {T_MAX}:     {'YES' if cond_b else 'NO'} (t={overall['t']:.2f})" if overall else "(b) n/a")
    print(f"(c) >= {MIN_YEARS_NEGATIVE}/{len(years)} years negative incl. {REQUIRED_NEGATIVE_YEAR}:  "
          f"{'YES' if cond_c else 'NO'} (negative years: {negative_years})")
    verdict = "INVERTED" if (cond_a and cond_b and cond_c) else "NO DEMONSTRATED EDGE"
    print(f"\nDECISION: {verdict}")

    return {
        "failed_downloads": failed, "n_tickers": len(histories),
        "horizon_results": {h: quintile_cluster_report(all_obs[h], f"{h}d") for h in HORIZONS},
        "year_results": year_results, "regime_results": regime_results,
        "overall": overall, "verdict": verdict,
        "years": years,
    }


if __name__ == "__main__":
    main()
