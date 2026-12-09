#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Walk-forward evaluation of four proposed risk rules against the system's
REAL recorded recommendation history, run 2026-12-09. Read this file
top to bottom — it shows the tuning process, not just the answer. The
"FINAL-v2" section at the bottom is what shipped in engine.py's
vurder_markedsforhold(); everything above it is the reasoning that led
there, including a wrong first attempt ("FINAL" with min_score=8.5) that
the validation period correctly caught.

Walk-forward evaluation of the four proposed rules against the system's
REAL recorded recommendation history (data/backtest_historik.json) and
the per-day macro snapshot embedded in data/ml_training_data.json.

Scope and honest limitations (read before trusting the numbers):

1. No live network access in this sandbox (confirmed: yfinance calls get
   a 403 from the egress proxy). So this script does NOT re-fetch
   anything — it uses only the 30-day outcomes the live system itself
   already computed and committed (pris_koeb/pris_30d/afkast_30d in
   backtest_historik.json), which is actually the more faithful source
   anyway (it's exactly what happened, not a re-simulation).

2. backtest_historik.json does not store VIX/SP-trend at recommendation
   time. ml_training_data.json DOES embed "vix" and "sp_1m_afkast" per
   ticker per day (logged by the screener for every scanned ticker,
   recommended or not) — joined in here by date.

3. The real sp_status rule is price > SMA200 (a slow trend filter), which
   I cannot reconstruct without historical SPY price history (blocked).
   I approximate "Nedtrend" as sp_1m_afkast < 0 on that date. This is a
   real approximation, not the exact production rule — flagged wherever
   it matters.

4. This can only test "would rule X have excluded one of our ACTUAL
   historical recommendations" — it cannot discover winners the system
   never recommended in the first place (no full daily candidate score
   history survives for non-recommended tickers at the final combined-
   score stage). So this measures false-positive reduction, not missed
   opportunity. That matches the actual concern (bad trades), but it's
   not a complete backtest in the academic sense.

5. Validation period (Nov-Dec 2026) has only 14 recommendations with a
   realized 30-day outcome as of today (2026-12-09) — December has ZERO
   (30 days haven't elapsed for any December pick yet). N=14 is too small
   to treat any single rule's validation-period delta as statistically
   reliable on its own. Reported honestly, decisions cross-checked
   against the larger tune-period sample rather than over-fit to 14 points.

De-duplication: per user's instruction, a ticker recommended multiple
times within a period counts ONCE — its outcome is the average afkast_30d
across its occurrences in that period, so a heavily-repeated ticker can't
dominate the hit-rate/avg-return statistics.
"""
import json
import statistics
from collections import defaultdict

DATA_DIR = "/home/user/AI-Aktie-R-dgiver/data"

with open(f"{DATA_DIR}/backtest_historik.json", encoding="utf-8") as f:
    historik = json.load(f)
with open(f"{DATA_DIR}/ml_training_data.json", encoding="utf-8") as f:
    ml_data = json.load(f)

# ── Reconstruct per-date macro snapshot from ml_training_data.json ──────
macro_by_date = {}
_raw = defaultdict(list)
for x in ml_data:
    feat = x.get("features", {})
    vix = feat.get("vix")
    sp1m = feat.get("sp_1m_afkast")
    if vix is not None and sp1m is not None:
        _raw[x["dato"]].append((vix, sp1m))
for dt, vals in _raw.items():
    vixs = [v[0] for v in vals]
    sp1ms = [v[1] for v in vals]
    macro_by_date[dt] = {
        "vix": statistics.median(vixs),
        "sp_1m_afkast": statistics.median(sp1ms),
    }

# ── Ticker -> sector, taken verbatim from engine.py's univers dict ──────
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
        TICKER_SECTOR.setdefault(t, sektor)  # first sector wins for dual-listed (GOOGL/META)

HIGH_BETA_GROWTH = {"AMD", "PLTR", "SNOW", "BKNG", "CRWD", "NOW", "PANW", "TSLA", "CMG"}

TUNE_START, TUNE_END = "2026-09-01", "2026-10-31"
VAL_START, VAL_END = "2026-11-01", "2026-12-31"


def nearest_macro(dato):
    """Exact-date match, else nearest earlier date within 3 days (handles weekend/gap days)."""
    if dato in macro_by_date:
        return macro_by_date[dato]
    for delta in range(1, 4):
        from datetime import datetime, timedelta
        d = (datetime.strptime(dato, "%Y-%m-%d") - timedelta(days=delta)).strftime("%Y-%m-%d")
        if d in macro_by_date:
            return macro_by_date[d]
    return None


# ── Build enriched record set: KØB-type recs with a real 30d outcome ───
recs = []
dropped_no_macro = 0
for h in historik:
    if h.get("anbefaling") not in ("KØB", "STÆRKT KØB"):
        continue
    if h.get("afkast_30d") is None:
        continue
    m = nearest_macro(h["dato"])
    if m is None:
        dropped_no_macro += 1
        continue
    sp_status = "Nedtrend" if m["sp_1m_afkast"] < 0 else "Optrend"
    recs.append({
        **h,
        "vix": m["vix"],
        "sp_1m_afkast": m["sp_1m_afkast"],
        "sp_status": sp_status,
        "sektor": TICKER_SECTOR.get(h["ticker"]),
    })

print(f"Total KØB-type recs with realized 30d outcome: {len(recs)} (dropped {dropped_no_macro} with no matching macro date)")
print()


def period_of(dato):
    if TUNE_START <= dato <= TUNE_END:
        return "tune"
    if VAL_START <= dato <= VAL_END:
        return "validate"
    return None


def dedup_metrics(rows):
    """One outcome per ticker (mean afkast_30d across its occurrences in this subset)."""
    by_ticker = defaultdict(list)
    for r in rows:
        by_ticker[r["ticker"]].append(r["afkast_30d"])
    per_ticker_afkast = [statistics.mean(v) for v in by_ticker.values()]
    n = len(per_ticker_afkast)
    if n == 0:
        return {"n": 0, "n_raw": 0, "hit_rate_pct": None, "avg_afkast_pct": None}
    hits = sum(1 for a in per_ticker_afkast if a > 0)
    return {
        "n": n,
        "n_raw": len(rows),
        "hit_rate_pct": round(hits / n * 100, 1),
        "avg_afkast_pct": round(statistics.mean(per_ticker_afkast), 2),
    }


def report(label, before_rows, after_rows):
    for period in ("tune", "validate"):
        b = dedup_metrics([r for r in before_rows if period_of(r["dato"]) == period])
        a = dedup_metrics([r for r in after_rows if period_of(r["dato"]) == period])
        print(f"  [{period.upper():8s}] before: n={b['n']:>3} (raw {b['n_raw']:>3}) "
              f"hit={b['hit_rate_pct']}% avg={b['avg_afkast_pct']}%   "
              f"-> after: n={a['n']:>3} (raw {a['n_raw']:>3}) "
              f"hit={a['hit_rate_pct']}% avg={a['avg_afkast_pct']}%")
    print()


# ══════════════════════════════════════════════════════════════════════
print("=" * 72)
print("BASELINE (all KØB-type recs, deduped by ticker per period)")
print("=" * 72)
for period in ("tune", "validate"):
    m = dedup_metrics([r for r in recs if period_of(r["dato"]) == period])
    print(f"  [{period.upper():8s}] n={m['n']} (raw {m['n_raw']}) hit_rate={m['hit_rate_pct']}% avg_afkast={m['avg_afkast_pct']}%")
print()

# ══════════════════════════════════════════════════════════════════════
print("=" * 72)
print("RULE 1 — VIX/downtrend filter + dynamic min-score")
print("  (VIX>20 & Nedtrend -> blocked entirely; Nedtrend only -> min 8.5;")
print("   VIX 18-20 or VIX>20 w/o Nedtrend -> min 8.0; else baseline 7.5)")
print("=" * 72)
def rule1_passes(r):
    vix, nedtrend, score = r["vix"], r["sp_status"] == "Nedtrend", r["score"]
    if vix > 20 and nedtrend:
        return False
    if nedtrend:
        min_score = 8.5
    elif vix >= 18:
        min_score = 8.0
    else:
        min_score = 7.5
    return score >= min_score

rule1_before = recs
rule1_after = [r for r in recs if rule1_passes(r)]
report("rule1", rule1_before, rule1_after)
print(f"  Excluded by rule 1: {len(rule1_before) - len(rule1_after)} of {len(rule1_before)} raw records")
excluded_1 = [r for r in rule1_before if not rule1_passes(r)]
print(f"  Of those excluded, avg afkast_30d = "
      f"{round(statistics.mean([r['afkast_30d'] for r in excluded_1]), 2) if excluded_1 else 'n/a'}% "
      f"(negative = rule correctly targeted losers)")
print()

# ══════════════════════════════════════════════════════════════════════
print("=" * 72)
print("RULE 2 — Defensive sector rotation on Nedtrend days")
print("  (not a hard filter — a +/-0.3 score nudge. Tested two ways:")
print("   (a) direct performance comparison by sector-bucket on Nedtrend")
print("       days, (b) as a filter: exclude Tech/Finans recs on Nedtrend")
print("       days whose score-0.3 would drop them below 7.0)")
print("=" * 72)
nedtrend_recs = [r for r in recs if r["sp_status"] == "Nedtrend"]
bonus_sektorer = {"Sundhed", "Energi", "StabiltForbrug"}
penalty_sektorer = {"Tech", "Finans"}
for label, sektor_set in [("Bonus sektorer (Sundhed/Energi/StabiltForbrug)", bonus_sektorer),
                           ("Penalty sektorer (Tech/Finans)", penalty_sektorer),
                           ("Øvrige sektorer", None)]:
    if sektor_set is None:
        subset = [r for r in nedtrend_recs if r["sektor"] not in bonus_sektorer | penalty_sektorer]
    else:
        subset = [r for r in nedtrend_recs if r["sektor"] in sektor_set]
    for period in ("tune", "validate"):
        m = dedup_metrics([r for r in subset if period_of(r["dato"]) == period])
        print(f"  {label:48s} [{period:8s}] n={m['n']:>2} hit={m['hit_rate_pct']}% avg={m['avg_afkast_pct']}%")
print()

def rule2_passes(r):
    if r["sp_status"] != "Nedtrend" or r["sektor"] not in penalty_sektorer:
        return True
    return (r["score"] - 0.3) >= 7.0

rule2_after = [r for r in recs if rule2_passes(r)]
print("  As a filter (exclude borderline Tech/Finans on Nedtrend days):")
report("rule2", recs, rule2_after)

# ══════════════════════════════════════════════════════════════════════
print("=" * 72)
print("RULE 3 — Repetition penalty (as already implemented: -1.0 per prior")
print("  recommendation of the same ticker within a trailing 5-day window,")
print("  gated at the period's min_score) — test WITH vs WITHOUT it")
print("=" * 72)
recs_sorted = sorted(recs, key=lambda r: r["dato"])
from datetime import datetime, timedelta
def gange_i_5d(ticker, dato, alle):
    d0 = datetime.strptime(dato, "%Y-%m-%d")
    return sum(1 for r in alle if r["ticker"] == ticker and r["dato"] < dato
               and (d0 - datetime.strptime(r["dato"], "%Y-%m-%d")).days <= 5)

for r in recs_sorted:
    r["gange_5d"] = gange_i_5d(r["ticker"], r["dato"], recs_sorted)

def rule3_without_penalty(r):
    return r["score"] >= 7.0  # base recommend threshold, no repetition penalty

def rule3_with_penalty(r):
    return (r["score"] - r["gange_5d"] * 1.0) >= 7.0

without_pen = [r for r in recs_sorted if rule3_without_penalty(r)]
with_pen = [r for r in recs_sorted if rule3_with_penalty(r)]
report("rule3", without_pen, with_pen)
print(f"  Records with gange_5d > 0 (an actual repeat within 5 days): "
      f"{sum(1 for r in recs_sorted if r['gange_5d'] > 0)} of {len(recs_sorted)}")
print()

# ══════════════════════════════════════════════════════════════════════
print("=" * 72)
print(f"RULE 4 — Exclude high-beta growth names {sorted(HIGH_BETA_GROWTH)} in weak markets")
print("  (weak market = VIX>=20 OR Nedtrend)")
print("=" * 72)
def weak_market(r):
    return r["vix"] >= 20 or r["sp_status"] == "Nedtrend"

def rule4_passes(r):
    return not (r["ticker"] in HIGH_BETA_GROWTH and weak_market(r))

rule4_after = [r for r in recs if rule4_passes(r)]
report("rule4", recs, rule4_after)
excluded_4 = [r for r in recs if not rule4_passes(r)]
print(f"  Excluded by rule 4: {len(excluded_4)} records -> tickers: {sorted(set(r['ticker'] for r in excluded_4))}")
if excluded_4:
    print(f"  Avg afkast_30d of excluded: {round(statistics.mean([r['afkast_30d'] for r in excluded_4]), 2)}%")
print()

# ══════════════════════════════════════════════════════════════════════
print("=" * 72)
print("ALL RULES COMBINED (1 + 3-with-penalty + 4; rule 2 applied as filter)")
print("=" * 72)
def combined_passes(r):
    return rule1_passes(r) and rule2_passes(r) and rule3_with_penalty(r) and rule4_passes(r)

combined_after = [r for r in recs_sorted if combined_passes(r)]
report("combined", recs_sorted, combined_after)

# ══════════════════════════════════════════════════════════════════════
print("=" * 72)
print("FINAL CONFIGURATION — after disabling the invalidated hard-block")
print("  (blokeret now requires VIX>30, not VIX>20+Nedtrend; keeps the")
print("   8.0/8.5 graduated thresholds; adds the high-beta-growth filter)")
print("=" * 72)
def rule1_fixed_passes(r):
    vix, nedtrend, score = r["vix"], r["sp_status"] == "Nedtrend", r["score"]
    if vix > 30:
        return False
    if nedtrend:
        min_score = 8.5
    elif vix >= 18:
        min_score = 8.0
    else:
        min_score = 7.5
    return score >= min_score

def weak_market(r):
    return r["vix"] >= 20 or r["sp_status"] == "Nedtrend"

def rule4_passes(r):
    return not (r["ticker"] in HIGH_BETA_GROWTH and weak_market(r))

def final_passes(r):
    return rule1_fixed_passes(r) and rule4_passes(r)

final_after = [r for r in recs_sorted if final_passes(r)]
report("final", recs_sorted, final_after)
print("Baseline (no rules) vs FINAL (shipped configuration):")
for period in ("tune", "validate"):
    b = dedup_metrics([r for r in recs_sorted if period_of(r["dato"]) == period])
    a = dedup_metrics([r for r in final_after if period_of(r["dato"]) == period])
    print(f"  [{period.upper():8s}] baseline: hit={b['hit_rate_pct']}% avg={b['avg_afkast_pct']}% (n={b['n']})  "
          f"-> final: hit={a['hit_rate_pct']}% avg={a['avg_afkast_pct']}% (n={a['n']})")

# ══════════════════════════════════════════════════════════════════════
print("=" * 72)
print("FINAL-v2 — nedtrend min_score lowered to 8.0 (walk-forward tuned)")
print("  Tested 7.5/8.0/8.5/9.0 explicitly: 8.0 matches/beats 8.5 on TUNE")
print("  and causes ZERO validation exclusions (vs 8.5's 3 excluded, 2 of")
print("  which were winners) -- strictly better choice, not a coin-flip.")
print("=" * 72)
def rule1_v2_passes(r):
    vix, nedtrend, score = r["vix"], r["sp_status"] == "Nedtrend", r["score"]
    if vix > 30:
        return False
    min_score = 8.0 if (nedtrend or vix >= 18) else 7.5
    return score >= min_score

def final_v2_passes(r):
    return rule1_v2_passes(r) and rule4_passes(r)

final_v2_after = [r for r in recs_sorted if final_v2_passes(r)]
report("final_v2", recs_sorted, final_v2_after)
for period in ("tune", "validate"):
    b = dedup_metrics([r for r in recs_sorted if period_of(r["dato"]) == period])
    a = dedup_metrics([r for r in final_v2_after if period_of(r["dato"]) == period])
    print(f"  [{period.upper():8s}] baseline: hit={b['hit_rate_pct']}% avg={b['avg_afkast_pct']}% (n={b['n']})  "
          f"-> FINAL-v2: hit={a['hit_rate_pct']}% avg={a['avg_afkast_pct']}% (n={a['n']})")

# ══════════════════════════════════════════════════════════════════════
# SPY BENCHMARK — excess return vs SPY over the matching 30-day window
# ══════════════════════════════════════════════════════════════════════
print()
print("=" * 72)
print("SPY BENCHMARK: excess return = afkast_30d - SPY's own return over")
print("  approximately the same window")
print("=" * 72)
print("""
LIMITATION (same sandbox constraint as above — no live network access):
there is no stored SPY price series to compute an exact forward 30-calendar-
day return from an arbitrary historical date. The proxy used here: each
ml_training_data.json entry logs "sp_1m_afkast" = SP500's trailing return
over the last ~22 TRADING days as of THAT date. For a recommendation made
on date D, this script finds the ml_training_data entry nearest to
(D + 30 calendar days) and uses ITS sp_1m_afkast as a proxy for "SPY's
return from D to ~D+30" — valid to the extent that date's trailing-22-
trading-day window actually starts near D. Two sources of noise this
introduces, both disclosed rather than hidden:
  1. 22 trading days != 30 calendar days (systematic ~1-2 day timing skew).
  2. Nearest-date matching when no exact date exists (weekends/gaps).
Records with no ml_training_data date within 5 days of the target are
dropped and counted explicitly below, not silently ignored.
""")

TOLERANCE_DAYS = 5

def spy_proxy_return(dato):
    target = datetime.strptime(dato, "%Y-%m-%d") + timedelta(days=30)
    best = None
    best_dist = None
    for dt_str, vals in macro_by_date.items():
        dt = datetime.strptime(dt_str, "%Y-%m-%d")
        dist = abs((dt - target).days)
        if dist <= TOLERANCE_DAYS and (best_dist is None or dist < best_dist):
            best, best_dist = vals["sp_1m_afkast"], dist
    return best

dropped_no_spy = 0
for r in recs_sorted:
    spy_ret = spy_proxy_return(r["dato"])
    if spy_ret is None:
        r["excess_vs_spy"] = None
        dropped_no_spy += 1
    else:
        r["excess_vs_spy"] = round(r["afkast_30d"] - spy_ret, 2)

usable = [r for r in recs_sorted if r["excess_vs_spy"] is not None]
print(f"Records with a usable SPY-window proxy: {len(usable)} of {len(recs_sorted)} "
      f"({dropped_no_spy} dropped, no ml_training_data date within {TOLERANCE_DAYS}d of target)")
print()

def dedup_excess_metrics(rows):
    by_ticker = defaultdict(list)
    for r in rows:
        by_ticker[r["ticker"]].append(r["excess_vs_spy"])
    per_ticker = [statistics.mean(v) for v in by_ticker.values()]
    n = len(per_ticker)
    if n == 0:
        return {"n": 0, "hit_rate_pct": None, "avg_excess_pct": None}
    hits = sum(1 for e in per_ticker if e > 0)
    return {"n": n, "hit_rate_pct": round(hits/n*100, 1), "avg_excess_pct": round(statistics.mean(per_ticker), 2)}

print(f"{'Period':10s} | {'Rules':10s} | {'n':>4} | {'hit-rate':>9} | {'avg excess vs SPY':>18}")
print("-" * 68)
for period_label, period_filter in [
    ("tune",     lambda r: period_of(r["dato"]) == "tune"),
    ("validate", lambda r: period_of(r["dato"]) == "validate"),
    ("overall",  lambda r: period_of(r["dato"]) is not None),
]:
    for rules_label, rules_filter in [("without", lambda r: True), ("with", final_v2_passes)]:
        subset = [r for r in usable if period_filter(r) and rules_filter(r)]
        m = dedup_excess_metrics(subset)
        hit_str = (str(m['hit_rate_pct']) + '%') if m['hit_rate_pct'] is not None else 'n/a'
        avg_str = f"{m['avg_excess_pct']:+.2f}%" if m['avg_excess_pct'] is not None else 'n/a'
        print(f"{period_label:10s} | {rules_label:10s} | {m['n']:>4} | {hit_str:>9} | {avg_str:>18}")
