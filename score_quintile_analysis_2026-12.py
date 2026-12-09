#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pre-registered test: does the screener's combined score predict 30-day
excess return vs. SPY? Uses data/ml_training_data.json (the full daily
screener log — every ticker scanned, not just recommended ones).

DECISION RULE — FIXED HERE, BEFORE ANY NUMBER BELOW IS COMPUTED, AND NOT
CHANGED AFTERWARD BASED ON WHAT THE DATA SHOWS:

    Let gap = mean_excess(Q5, top quintile) - mean_excess(Q1, bottom quintile)
    Let se_gap = sqrt(SE(Q5)^2 + SE(Q1)^2)   (SE of each quintile's mean)
    "Edge demonstrated" iff:  gap >= 2.0 (percentage points)
                              AND  gap / se_gap >= 2.0
    (gap/se_gap >= 2 is the usual rough stand-in for "the 95% CI of the
    gap excludes zero" — a two-standard-error separation.)
    Otherwise: report "No demonstrated edge". No exceptions, no second
    attempt with a different quintile cut, a different score formula, or
    a different de-duplication grain if this comes back negative.

This script does not change any threshold, weight or filter in engine.py.
It is report-only, run once, both for the raw score and for the same
examples filtered through the shipped rules (vurder_markedsforhold() +
the high-beta-growth exclusion), to see whether the current gating
preserves, weakens or has no bearing on the score/outcome relationship.

LIMITATIONS, stated up front rather than discovered by the reader:

1. "Combined score" here = engine.beregn_samlet(fundamental, teknisk,
   sentiment) — i.e. the 45/40/15 BASE formula only, called from engine.py
   itself so there is no risk of the formula drifting out of sync with
   the live code. It does NOT include insider/short bonus, momentum
   bonus, sector-rotation bonus, the downtrend sector adjustment, makro
   justering, or ML-model blending — none of those inputs are preserved
   in ml_training_data.json's stored features. This is an approximation
   of the live "samlet" score at the time of logging, not an exact replay.

2. Excess return vs. SPY uses the same sandbox-constrained proxy as
   backtest_rules_2026-12.py (confirmed again this session: no live
   network access, Yahoo Finance gets a 403 from the egress proxy).
   ml_training_data.json logs each day's SP500 trailing ~22-TRADING-day
   return ("sp_1m_afkast"); for a row logged on date D, the entry nearest
   (D + 30 CALENDAR days) stands in for "SPY's return from D to ~D+30".
   Two disclosed sources of noise: 22 trading days != 30 calendar days,
   and nearest-date matching when no exact date exists.

3. The "final rules configuration" filter applies vurder_markedsforhold()
   using each row's OWN logged vix/sp_1m_afkast (no date-join needed for
   that part) and the high-beta-growth ticker set — but the min-score
   gate inside it is evaluated against the reconstructed BASE score
   (limitation 1), not the live system's fully-adjusted score. An
   approximation of what the gate would have done that day, not an
   exact replay of what it actually did.

4. Quintile cuts are equal-SIZE (same count of observations per bucket
   after sorting by score), not equal-WIDTH. Scores cluster with many
   ties (rounded to 1 decimal), so a handful of tied observations at a
   bucket boundary land in whichever side the sort happens to place them
   — a standard, disclosed compromise for a discrete-ish score, not a
   data-dependent choice made to produce a particular result.
"""
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime, timedelta

import engine  # reuse beregn_samlet/vurder_markedsforhold/HOEJ_BETA_VAEKST_TICKERS/er_svagt_marked verbatim

DATA_DIR = "/home/user/AI-Aktie-R-dgiver/data"
GAP_MIN_PP = 2.0
Z_MIN = 2.0

with open(f"{DATA_DIR}/ml_training_data.json", encoding="utf-8") as f:
    ml_data = json.load(f)

# ── SPY-proxy return lookup (identical methodology to backtest_rules_2026-12.py) ──
macro_by_date = {}
_raw = defaultdict(list)
for x in ml_data:
    feat = x.get("features", {})
    vix, sp1m = feat.get("vix"), feat.get("sp_1m_afkast")
    if vix is not None and sp1m is not None:
        _raw[x["dato"]].append((vix, sp1m))
for dt, vals in _raw.items():
    macro_by_date[dt] = {
        "vix": statistics.median([v[0] for v in vals]),
        "sp_1m_afkast": statistics.median([v[1] for v in vals]),
    }

TOLERANCE_DAYS = 5
def spy_proxy_return(dato):
    target = datetime.strptime(dato, "%Y-%m-%d") + timedelta(days=30)
    best, best_dist = None, None
    for dt_str, vals in macro_by_date.items():
        dt = datetime.strptime(dt_str, "%Y-%m-%d")
        dist = abs((dt - target).days)
        if dist <= TOLERANCE_DAYS and (best_dist is None or dist < best_dist):
            best, best_dist = vals["sp_1m_afkast"], dist
    return best

# ── Row-level: reconstructed base score + excess return vs SPY ─────────
def _er_ugyldigt_tal(x):
    """True for None or NaN — JSON's NaN literal parses to float('nan'), which
    `is None` does not catch and which silently poisons every downstream sum/mean."""
    return x is None or (isinstance(x, float) and math.isnan(x))


rows = []
dropped_missing_fields = 0
dropped_no_spy = 0
for x in ml_data:
    feat = x.get("features", {})
    afkast_30d = x.get("afkast_30d")
    f, t, s = feat.get("fundamental"), feat.get("teknisk"), feat.get("sentiment")
    if any(_er_ugyldigt_tal(v) for v in (afkast_30d, f, t, s)):
        dropped_missing_fields += 1
        continue
    spy_ret = spy_proxy_return(x["dato"])
    if spy_ret is None:
        dropped_no_spy += 1
        continue
    score = engine.beregn_samlet(f, t, s)
    rows.append({
        "ticker": x["ticker"], "dato": x["dato"], "score": score,
        "afkast_30d": afkast_30d, "excess": round(afkast_30d - spy_ret, 2),
        "vix": feat.get("vix", 0) or 0,
        "sp_status": "Nedtrend" if (feat.get("sp_1m_afkast") or 0) < 0 else "Optrend",
    })

print(f"ml_training_data.json: {len(ml_data)} total rows")
print(f"Usable rows (has afkast_30d + fundamental/teknisk/sentiment + SPY-proxy match): {len(rows)}")
print(f"  dropped (missing label/features): {dropped_missing_fields}")
print(f"  dropped (no SPY-proxy within {TOLERANCE_DAYS}d): {dropped_no_spy}")
print()

# ── De-duplicate: one observation per (ticker, ISO calendar week) ──────
def iso_week(dato):
    y, w, _ = datetime.strptime(dato, "%Y-%m-%d").isocalendar()
    return (y, w)

by_ticker_week = defaultdict(list)
for r in rows:
    by_ticker_week[(r["ticker"], iso_week(r["dato"]))].append(r)

deduped = []
for (ticker, wk), group in by_ticker_week.items():
    sp_statuses = [g["sp_status"] for g in group]
    deduped.append({
        "ticker": ticker, "week": wk, "n_in_week": len(group),
        "score": statistics.mean([g["score"] for g in group]),
        "excess": statistics.mean([g["excess"] for g in group]),
        "afkast_30d": statistics.mean([g["afkast_30d"] for g in group]),
        "vix": statistics.mean([g["vix"] for g in group]),
        "sp_status": max(set(sp_statuses), key=sp_statuses.count),
    })

print(f"De-duplicated (ticker, ISO-week) observations: {len(deduped)} "
      f"(from {len(rows)} raw rows across {len({r['ticker'] for r in rows})} unique tickers)")
print()


def _stdev(vals):
    """Manual sample stdev — avoids a Python 3.11 statistics.stdev edge case
    with certain float inputs (AttributeError on Fraction conversion)."""
    n = len(vals)
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / (n - 1)
    return math.sqrt(var)


def quintile_report(data, label):
    data_sorted = sorted(data, key=lambda d: d["score"])
    n = len(data_sorted)
    if n < 10:
        print(f"{label}: n={n} too small for a 5-quintile split — skipped")
        return None
    q_size = n / 5
    quintiles = [data_sorted[round(i * q_size):round((i + 1) * q_size) if i < 4 else n] for i in range(5)]

    print(f"--- {label} (n={n}) ---")
    print(f"{'Quintile':9s} {'n':>5} {'score range':>13} {'hit-rate':>9} {'SE(hit)':>8} "
          f"{'avg excess':>11} {'SE(excess)':>11}")
    out = []
    for i, q in enumerate(quintiles, 1):
        nq = len(q)
        if nq < 2:
            print(f"Q{i:<8} {nq:>5}  -- too few observations --")
            out.append(None)
            continue
        hits = sum(1 for d in q if d["excess"] > 0)
        hit_rate = hits / nq
        se_hit = math.sqrt(hit_rate * (1 - hit_rate) / nq)
        excess_vals = [d["excess"] for d in q]
        avg_excess = statistics.mean(excess_vals)
        se_excess = _stdev(excess_vals) / math.sqrt(nq)
        score_range = f"{q[0]['score']:.1f}-{q[-1]['score']:.1f}"
        print(f"Q{i:<8} {nq:>5} {score_range:>13} {hit_rate*100:>8.1f}% {se_hit*100:>7.1f}pp "
              f"{avg_excess:>+10.2f}% {se_excess:>10.2f}pp")
        out.append({"n": nq, "hit_rate": hit_rate, "se_hit": se_hit,
                     "avg_excess": avg_excess, "se_excess": se_excess})

    q1, q5 = out[0], out[-1]
    if q1 is None or q5 is None:
        print(f"  DECISION: cannot evaluate — an end quintile is empty/too small -> NO DEMONSTRATED EDGE")
        print()
        return out

    gap = q5["avg_excess"] - q1["avg_excess"]
    se_gap = math.sqrt(q5["se_excess"] ** 2 + q1["se_excess"] ** 2)
    z = gap / se_gap if se_gap > 0 else float("inf")
    edge = (gap >= GAP_MIN_PP) and (z >= Z_MIN)
    verdict = "EDGE DEMONSTRATED" if edge else "NO DEMONSTRATED EDGE"
    print(f"  Q5-Q1 gap = {gap:+.2f}pp  (rule requires >= {GAP_MIN_PP}pp)")
    print(f"  z = gap/SE(gap) = {gap:+.2f} / {se_gap:.2f} = {z:.2f}  (rule requires >= {Z_MIN})")
    print(f"  DECISION: {verdict}")
    print()
    return out


def passes_final_rules(d):
    makro = {"vix": d["vix"], "sp_status": d["sp_status"]}
    mf = engine.vurder_markedsforhold(makro)
    if mf["blokeret"]:
        return False
    if d["score"] < mf["min_score"]:
        return False
    if d["ticker"] in engine.HOEJ_BETA_VAEKST_TICKERS and engine.er_svagt_marked(mf):
        return False
    return True


print("=" * 78)
print("RAW SCREENER SCORE (no rules applied)")
print("=" * 78)
quintile_report(deduped, "All de-duplicated (ticker, week) observations")

print("=" * 78)
print("FINAL RULES CONFIGURATION (vurder_markedsforhold + high-beta filter)")
print("=" * 78)
survivors = [d for d in deduped if passes_final_rules(d)]
print(f"Survivors: {len(survivors)} of {len(deduped)} ({len(deduped) - len(survivors)} excluded by current rules)")
print()
quintile_report(survivors, "Observations surviving the shipped rules")
