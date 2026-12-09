#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Decomposition of the score/outcome inversion found in
score_quintile_analysis_2026-12.py, run in response to three specific
objections raised about that finding:

  1. Finding a pattern in data you then act on is not the same as having
     predicted it. It's been seen once. It needs to hold on data it
     wasn't found in before it's trusted.
  2. November 2026 contained a real drawdown (~9%). In a sharp-drop-then-
     recovery market, beaten-down names tend to bounce almost regardless
     of why they were beaten down — that can look exactly like "low score
     beats high score" without being a durable pattern.
  3. A low score is not a buy signal on its own — plenty of low scores are
     low because the company is genuinely bad. The prior test shows the
     GROUP average beat SPY; it does not show every low-scorer is a buy.

This script does three things, report-only, and changes nothing in
engine.py:
  A. Decomposes the combined score into its components (fundamental,
     teknisk, sentiment, momentum, RSI, distance from 52-week high,
     volume ratio, sector, VIX) and tests each one separately against
     excess return vs SPY, to find which ones carry the inverted signal.
  B. A strict chronological out-of-sample check: split at the midpoint,
     derive each component's direction on the first half only, then
     check whether that SAME direction (not just "a" direction) shows up
     on the second half, which the derivation never saw.
  C. Repeats the full decomposition excluding every (ticker, week)
     observation whose week fell in the identified November 2026
     drawdown, to see whether anything survives removing that period.

Nothing here is iterated on after seeing results. The out-of-sample split
point, the November date range, and the "replicates" criterion are all
fixed below, before any table is printed.

LIMITATIONS (same as the prior two scripts, repeated because they still
apply):
  - No live network access in this sandbox (confirmed blocked again this
    session) — excess return vs SPY uses the same proxy as before:
    ml_training_data.json's logged ~22-trading-day SP500 trailing return,
    matched to the entry nearest (date + 30 calendar days). Two disclosed
    sources of noise: 22 trading days != 30 calendar days; nearest-date
    matching.
  - "Combined score" = engine.beregn_samlet(fundamental, teknisk,
    sentiment) — the 45/40/15 base formula, called from engine.py itself.
    Does not include insider/short/momentum/sector/makro/ML adjustments,
    none of which survive in the training log.
  - "Momentum" is mapped to afkast_1m (1-month return) specifically, the
    standard short-horizon momentum measure, and the one the live
    screener's own "strong momentum" bonus checks first. afkast_3m exists
    in the data but wasn't named in the request, so it isn't tested here.
  - Quintiles are equal-SIZE, not equal-width, for the same reason as
    before: scores and several components cluster with ties.
  - Sector is categorical, not ordinal, so "quintile direction" isn't a
    coherent concept for it. Part A reports its breakdown directly
    (one row per sector). Part B's strict direction-replication test is
    adapted for sector: whether the single best- and worst-performing
    sector in half 1 are still above/below the all-sector median in half 2
    — the closest honest analogue, not a forced quintile split.
"""
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime, timedelta

import engine  # reuse beregn_samlet — no formula reimplementation

DATA_DIR = "/home/user/AI-Aktie-R-dgiver/data"

# ── Fixed in advance: November 2026 drawdown window, OOS split rule ────
NOV_START, NOV_END = "2026-11-01", "2026-11-30"
MIN_Z_FOR_DIRECTION = 2.0  # same bar as the prior script's significance threshold

with open(f"{DATA_DIR}/ml_training_data.json", encoding="utf-8") as f:
    ml_data = json.load(f)

# ── Ticker -> sector, verbatim from engine.py's univers dict (same as backtest_rules_2026-12.py) ──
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
TICKER_SECTOR = {}
for sektor, tickers in UNIVERS.items():
    for t in tickers:
        TICKER_SECTOR.setdefault(t, sektor)

# ── SPY-proxy return lookup (identical methodology to the prior two scripts) ──
macro_by_date = {}
_raw = defaultdict(list)
for x in ml_data:
    feat = x.get("features", {})
    vix, sp1m = feat.get("vix"), feat.get("sp_1m_afkast")
    if vix is not None and sp1m is not None:
        _raw[x["dato"]].append((vix, sp1m))
for dt, vals in _raw.items():
    macro_by_date[dt] = {"vix": statistics.median([v[0] for v in vals]),
                          "sp_1m_afkast": statistics.median([v[1] for v in vals])}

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

def _invalid(x):
    return x is None or (isinstance(x, float) and math.isnan(x))

# ── Row-level records ───────────────────────────────────────────────────
COMPONENT_FIELDS = {
    "fundamental": "fundamental",
    "teknisk":     "teknisk",
    "sentiment":   "sentiment",
    "momentum":    "afkast_1m",
    "rsi":         "rsi",
    "dist_52w_high": "pct_fra_52w_high",
    "vol_ratio":   "vol_ratio",
    "vix":         "vix",
}

rows = []
dropped = 0
for x in ml_data:
    feat = x.get("features", {})
    afkast_30d = x.get("afkast_30d")
    needed = [afkast_30d, feat.get("fundamental"), feat.get("teknisk"), feat.get("sentiment")]
    if any(_invalid(v) for v in needed):
        dropped += 1
        continue
    spy_ret = spy_proxy_return(x["dato"])
    if spy_ret is None:
        dropped += 1
        continue
    ticker = x["ticker"]
    rec = {
        "ticker": ticker, "dato": x["dato"],
        "score": engine.beregn_samlet(feat["fundamental"], feat["teknisk"], feat["sentiment"]),
        "excess": afkast_30d - spy_ret,
        "sector": TICKER_SECTOR.get(ticker, "Ukendt"),
    }
    for label, fkey in COMPONENT_FIELDS.items():
        v = feat.get(fkey)
        rec[label] = None if _invalid(v) else v
    rows.append(rec)

print(f"ml_training_data.json: {len(ml_data)} total rows; usable: {len(rows)} (dropped {dropped})")

# ── De-duplicate: one observation per (ticker, ISO calendar week) ──────
def iso_week(dato):
    y, w, _ = datetime.strptime(dato, "%Y-%m-%d").isocalendar()
    return (y, w)

def week_monday(week_tuple):
    y, w = week_tuple
    return datetime.fromisocalendar(y, w, 1)

by_tw = defaultdict(list)
for r in rows:
    by_tw[(r["ticker"], iso_week(r["dato"]))].append(r)

deduped = []
for (ticker, wk), group in by_tw.items():
    d = {"ticker": ticker, "week": wk, "sector": group[0]["sector"], "excess": statistics.mean([g["excess"] for g in group])}
    d["score"] = statistics.mean([g["score"] for g in group])
    for label in COMPONENT_FIELDS:
        vals = [g[label] for g in group if g[label] is not None]
        d[label] = statistics.mean(vals) if vals else None
    deduped.append(d)

deduped.sort(key=lambda d: d["week"])
print(f"De-duplicated (ticker, week) observations: {len(deduped)}")
print()


def _stdev(vals):
    n = len(vals)
    mean = sum(vals) / n
    return math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))


def quintile_gap(data, key):
    """Sort by `key`, split into 5 equal-size buckets, return (gap, z, n, q_stats)
    where gap = mean_excess(Q5) - mean_excess(Q1), z = gap / SE(gap)."""
    usable = [d for d in data if d.get(key) is not None]
    n = len(usable)
    if n < 10:
        return None
    usable.sort(key=lambda d: d[key])
    q_size = n / 5
    qs = [usable[round(i * q_size):round((i + 1) * q_size) if i < 4 else n] for i in range(5)]
    if any(len(q) < 2 for q in qs):
        return None
    q_stats = []
    for q in qs:
        vals = [d["excess"] for d in q]
        hits = sum(1 for v in vals if v > 0)
        q_stats.append({
            "n": len(q), "hit_rate": hits / len(q),
            "avg_excess": statistics.mean(vals),
            "se_excess": _stdev(vals) / math.sqrt(len(q)),
            "val_range": (q[0][key], q[-1][key]),
        })
    gap = q_stats[-1]["avg_excess"] - q_stats[0]["avg_excess"]
    se_gap = math.sqrt(q_stats[-1]["se_excess"] ** 2 + q_stats[0]["se_excess"] ** 2)
    z = gap / se_gap if se_gap > 0 else float("inf")
    return {"gap": gap, "z": z, "n": n, "q_stats": q_stats}


def sector_breakdown(data):
    by_sector = defaultdict(list)
    for d in data:
        by_sector[d["sector"]].append(d["excess"])
    out = {}
    for sektor, vals in by_sector.items():
        if len(vals) < 2:
            continue
        hits = sum(1 for v in vals if v > 0)
        out[sektor] = {
            "n": len(vals), "hit_rate": hits / len(vals),
            "avg_excess": statistics.mean(vals),
            "se_excess": _stdev(vals) / math.sqrt(len(vals)),
        }
    return out


def print_component_table(data, label):
    print(f"--- {label} (n={len(data)}) ---")
    print(f"{'Component':14s} {'n':>5} {'value range':>16} {'Q1 excess':>10} {'Q5 excess':>10} {'gap(Q5-Q1)':>11} {'z':>7}  verdict")
    results = {}
    for comp in ["score"] + list(COMPONENT_FIELDS.keys()):
        r = quintile_gap(data, comp)
        if r is None:
            print(f"{comp:14s}   n/a  -- too few/no spread --")
            results[comp] = None
            continue
        q1, q5 = r["q_stats"][0], r["q_stats"][-1]
        vr = f"{q1['val_range'][0]:.1f}..{q5['val_range'][1]:.1f}"
        sig = abs(r["z"]) >= MIN_Z_FOR_DIRECTION
        direction = "INVERTED (high->worse)" if r["gap"] < 0 else "NORMAL (high->better)"
        verdict = f"{direction}, significant" if sig else f"{direction}, not significant"
        print(f"{comp:14s} {r['n']:>5} {vr:>16} {q1['avg_excess']:>+9.2f}% {q5['avg_excess']:>+9.2f}% "
              f"{r['gap']:>+10.2f}% {r['z']:>7.2f}  {verdict}")
        results[comp] = r
    print()
    print("Sector breakdown (categorical, no quintiles):")
    sb = sector_breakdown(data)
    for sektor, s in sorted(sb.items(), key=lambda kv: kv[1]["avg_excess"], reverse=True):
        print(f"  {sektor:15s} n={s['n']:>4}  hit-rate={s['hit_rate']*100:>5.1f}%  "
              f"avg excess={s['avg_excess']:>+6.2f}%  SE={s['se_excess']:.2f}pp")
    print()
    return results, sb


print("=" * 90)
print("PART A — FULL-SAMPLE DECOMPOSITION")
print("=" * 90)
full_results, full_sectors = print_component_table(deduped, "All observations")

candidate_drivers = [c for c, r in full_results.items() if r and r["gap"] < 0 and abs(r["z"]) >= MIN_Z_FOR_DIRECTION and c != "score"]
print(f"Candidate drivers of the inversion (own gap negative AND |z|>={MIN_Z_FOR_DIRECTION}): {candidate_drivers}")
print()


print("=" * 90)
print("PART B — STRICT OUT-OF-SAMPLE CHECK (chronological split at the midpoint)")
print("=" * 90)
mid = len(deduped) // 2
half1, half2 = deduped[:mid], deduped[mid:]
print(f"Half 1: {len(half1)} obs, weeks {half1[0]['week']} to {half1[-1]['week']}")
print(f"Half 2: {len(half2)} obs, weeks {half2[0]['week']} to {half2[-1]['week']}")
print()
print(f"{'Component':14s} {'H1 gap':>9} {'H1 z':>7} {'H1 dir':>10} | {'H2 gap':>9} {'H2 z':>7} {'H2 dir':>10}  REPLICATES?")
for comp in ["score"] + list(COMPONENT_FIELDS.keys()):
    r1 = quintile_gap(half1, comp)
    r2 = quintile_gap(half2, comp)
    if r1 is None or r2 is None:
        print(f"{comp:14s}  -- insufficient data in one half --")
        continue
    dir1 = "neg" if r1["gap"] < 0 else "pos"
    dir2 = "neg" if r2["gap"] < 0 else "pos"
    h1_has_direction = abs(r1["z"]) >= MIN_Z_FOR_DIRECTION
    replicates = h1_has_direction and (dir1 == dir2) and abs(r2["z"]) >= MIN_Z_FOR_DIRECTION
    verdict = "YES" if replicates else ("H1 had no clear direction" if not h1_has_direction else "NO")
    print(f"{comp:14s} {r1['gap']:>+8.2f}% {r1['z']:>7.2f} {dir1:>10} | "
          f"{r2['gap']:>+8.2f}% {r2['z']:>7.2f} {dir2:>10}  {verdict}")

# Sector: adapted direction-replication check (best/worst sector in H1, checked against the H2 median)
print()
print("Sector (adapted check — best/worst sector in H1 vs. all-sector median in H2):")
sb1, sb2 = sector_breakdown(half1), sector_breakdown(half2)
if sb1 and sb2:
    best1 = max(sb1.items(), key=lambda kv: kv[1]["avg_excess"])
    worst1 = min(sb1.items(), key=lambda kv: kv[1]["avg_excess"])
    med2 = statistics.median([s["avg_excess"] for s in sb2.values()])
    best1_name, worst1_name = best1[0], worst1[0]
    best1_in_h2 = sb2.get(best1_name, {}).get("avg_excess")
    worst1_in_h2 = sb2.get(worst1_name, {}).get("avg_excess")
    print(f"  H1 best sector: {best1_name} ({best1[1]['avg_excess']:+.2f}%) -> H2: "
          f"{best1_in_h2:+.2f}% ({'above' if best1_in_h2 and best1_in_h2 > med2 else 'at/below'} H2 median {med2:+.2f}%)"
          if best1_in_h2 is not None else f"  H1 best sector {best1_name}: no H2 data")
    print(f"  H1 worst sector: {worst1_name} ({worst1[1]['avg_excess']:+.2f}%) -> H2: "
          f"{worst1_in_h2:+.2f}% ({'below' if worst1_in_h2 and worst1_in_h2 < med2 else 'at/above'} H2 median {med2:+.2f}%)"
          if worst1_in_h2 is not None else f"  H1 worst sector {worst1_name}: no H2 data")
print()


print("=" * 90)
print(f"PART C — EXCLUDING THE NOVEMBER 2026 DRAWDOWN ({NOV_START} to {NOV_END})")
print("=" * 90)
def is_november(week_tuple):
    mon = week_monday(week_tuple)
    return NOV_START <= mon.strftime("%Y-%m-%d") <= NOV_END

n_nov = sum(1 for d in deduped if is_november(d["week"]))
ex_nov = [d for d in deduped if not is_november(d["week"])]
print(f"Excluded as November drawdown weeks: {n_nov} of {len(deduped)} observations")
print()
ex_nov_results, ex_nov_sectors = print_component_table(ex_nov, "Excluding November 2026")

print("Survives ex-November? (same direction AND still significant as in Part A)")
for comp in ["score"] + list(COMPONENT_FIELDS.keys()):
    full_r, exnov_r = full_results.get(comp), ex_nov_results.get(comp)
    if full_r is None or exnov_r is None:
        print(f"  {comp:14s}: insufficient data")
        continue
    same_dir = (full_r["gap"] < 0) == (exnov_r["gap"] < 0)
    still_sig = abs(exnov_r["z"]) >= MIN_Z_FOR_DIRECTION
    survives = same_dir and still_sig
    print(f"  {comp:14s}: full gap={full_r['gap']:+.2f}% (z={full_r['z']:.2f})  ex-Nov gap={exnov_r['gap']:+.2f}% "
          f"(z={exnov_r['z']:.2f})  -> {'SURVIVES' if survives else 'DOES NOT SURVIVE'}")
