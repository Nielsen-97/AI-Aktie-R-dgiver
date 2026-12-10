#!/usr/bin/env python3
"""
10-ÅRS FAKTOR-BACKTEST — rapport-kun, rører IKKE engine.py eller live scoring.

Formål: tester fire klassiske, UAFHÆNGIGE prisfaktorer (ikke screenerens
score) på screener-universet + SPY, med og uden et 200-dages-SMA-trendfilter,
ved både månedlig og ugentlig rebalancering — for at se om NOGEN simpel
faktor-strategi slår SPY efter realistiske omkostninger, uafhængigt af
spørgsmålet om screenerens egen score gør det (se
technical_score_6y_backtest_2026-12.py for den separate undersøgelse).

Kører KUN med reel netværksadgang (GitHub Actions workflow_dispatch, se
.github/workflows/factor_backtest.yml) — yfinance er blokeret i det
sandbox-miljø hvor dette script er skrevet, så al logik herunder er
valideret mod SYNTETISK data med kendte, indbyggede effekter (positive og
negative kontroller), IKKE mod rigtige kurser, før dette blev pushet.

════════════════════════════════════════════════════════════════════════
PRE-REGISTRERET FØR KØRSEL MOD RIGTIG DATA (ændres ikke efter at have set
rigtige resultater):
════════════════════════════════════════════════════════════════════════

UNIVERS: samme statiske screener-univers som engine.py's koer_screener()
(87 aktier, kopieret ordret) + SPY som benchmark. Se "FLAG: SURVIVORSHIP
BIAS" nedenfor.

FAKTORER (4):
  1. mom_12_1    — 12-1-måneders momentum: afkast fra t-252 til t-21
                   handelsdage (klassisk Jegadeesh-Titman, udelader den
                   seneste måned for at undgå kortsigtet reversal-støj).
                   Rangeres FALDENDE — højeste forudgående afkast = top-decil.
  2. mom_6_1     — 6-1-måneders momentum: afkast fra t-126 til t-21. Samme
                   rangering som ovenfor.
  3. low_vol_60d — 60-dages realiseret volatilitet (std af daglige afkast).
                   Rangeres STIGENDE i volatilitet, dvs. LAVESTE volatilitet
                   = top-decil (low-vol-anomalien).
  4. reversal_1m — 1-måneds kortsigtet reversal: afkast fra t-21 til t.
                   Faktor-score = -dette afkast, så top-decil = de AKTIER
                   DER KLAREDE SIG VÆRST den seneste måned (reversal-tesen:
                   de bør vende).

Hver faktor testes OGSÅ i en variant med et 200-dages-SMA-trendfilter: kun
aktier med kurs > eget 200-dages glidende gennemsnit er med i rangeringen
den dag (resten udelades helt, decilen dannes kun blandt de resterende).
4 faktorer × {uden filter, med SMA200-filter} × {månedlig, ugentlig} = 16
varianter i alt.

PORTEFØLJE: lige-vægtet top-decil (långsiden, den der evalueres mod
beslutningsreglen) OG bund-decil (kun til reference/diagnose, evalueres
IKKE mod beslutningsreglen). Decil-størrelse = round(10% af antal
BERETTIGEDE aktier den dag, min. 1) — ved SMA200-filter i et svagt marked
kan det berettigede univers være meget mindre end 87, se "FLAG: TYNDE
DECILER" nedenfor.

HOLD-PERIODE: fra en rebalancerings-dato til den næste (ikke-overlappende
i tid pr. konstruktion — hver aktie holdes nøjagtigt én periode, så der er
intet behov for den "spring over N dage"-teknik fra
technical_score_6y_backtest_2026-12.py, som løste et andet problem
(overlappende FREMADSKUENDE afkastvinduer på et dagligt grid), ikke
relevant for en rebalancerings-baseret portefølje).

OMKOSTNINGER (brugerens egne tal, ikke estimeret her): 0,2% round-trip pr.
periode ved månedlig rebalancering, 0,3% ved ugentlig (mere omsætning, mere
spread). Trukket fra HVER akties periode-afkast (matematisk identisk med at
trække det fra portefølje-gennemsnittet, da omkostningen er en fast
konstant pr. periode — men bevarer korrekt klynge-aritmetik, se nedenfor).

EXCESS RETURN: aktiens netto periode-afkast MINUS SPY's afkast i samme
vindue (samme kurs-til-kurs-datoer).

ROBUSTE STANDARDFEJL: hvert (aktie, periode)-par i top-decilen er én
observation; klynget efter REBALANCERINGS-DATO (samme CR1-sandwich-
estimator som i technical_score_6y_backtest_2026-12.py) — dette retter for
TVÆRSNITS-korrelation (alle top-decil-aktier deler markedsbrede chok samme
dag). Se "FLAG: SERIEKORRELATION" for hvad dette IKKE retter for.

BESLUTNINGSREGEL (fast FØR kørsel, ændres ikke bagefter) — en variant er
"PROMISING" KUN hvis ALLE fire gælder for dens TOP-DECIL:
  (a) annualiseret netto-excess-return vs. SPY >= 4.0%
  (b) positiv excess-return i >= 7 af de kalenderår der er dækket,
      OG 2022 specifikt er positivt
  (c) klynge-robust t >= 3.0 (skærpet ift. normalt 1,96/2,0, fordi vi
      tester 16 varianter og nogle vil se gode ud ved ren tilfældighed —
      ingen Bonferroni-korrektion udover denne skærpede grænse, så selv
      dette er ikke en fuld multipel-test-korrektion, se flag nedenfor)
  (d) retningen (positiv/negativ excess) udledt på FØRSTE halvdel af
      perioden kronologisk går igen i ANDEN halvdel (samme metode som
      score_decomposition_2026-12.py's OOS-tjek)

ALLE 16 varianter rapporteres, ikke kun de der opfylder reglen.

════════════════════════════════════════════════════════════════════════
FLAG: SURVIVORSHIP BIAS
════════════════════════════════════════════════════════════════════════
Universet er screenerens NUVÆRENDE (2026) sammensætning anvendt bagud over
10 år. Aktier der gik konkurs, blev opkøbt, eller first blev store nok til
at være interessante i løbet af perioden, er IKKE med. Dette trækker ALLE
porteføljers (top- og bund-decil) gennemsnitlige afkast OPAD — det er en
fælles bias for hele analysen, ikke specifik for nogen faktor, så den
forvrider primært NIVEAUET, mindre den RELATIVE sammenligning mellem
decilerne (som er det beslutningsreglen reelt tester). Korrigeres ikke her
— for stort et datasæt (CRSP-lignende delisting-historik) til at skaffe i
dette projekt.

════════════════════════════════════════════════════════════════════════
FLAG: SERIEKORRELATION (ud over hvad klynge-robuste SE retter for)
════════════════════════════════════════════════════════════════════════
Klyngen efter dato retter tværsnits-korrelation, IKKE seriel korrelation
over tid. Ved UGENTLIG rebalancering er en akties mom_12_1-score denne uge
beregnet af 251/252 af de SAMME daglige afkast som sidste uge — decil-
medlemsskabet er derfor meget stabilt fra uge til uge, så selv om hver
holdperiodes AFKAST er ikke-overlappende i tid, er det i praksis ofte
NÆSTEN de samme aktier der genererer afkastet uge efter uge. Det er en
reel kilde til for-optimistiske t-værdier som klynge-efter-dato IKKE
fanger. Der er IKKE implementeret en Newey-West- eller block-bootstrap-
korrektion for dette her — det er en kendt, eksplicit flaget begrænsning,
ikke en fejl der er rettet.

════════════════════════════════════════════════════════════════════════
FLAG: TYNDE DECILER
════════════════════════════════════════════════════════════════════════
Med ~87 aktier er en "decil" i udgangspunktet kun ~9 aktier — og med
SMA200-filteret i et svagt marked kan det berettigede univers (og dermed
decilen) blive meget mindre. Gennemsnitlig og MINIMUM decil-størrelse pr.
variant rapporteres eksplicit, så et resultat baseret på f.eks. 2-3 aktier
om ugen kan genkendes som sådan.
"""
import json
import math
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import yfinance as yf

# ─────────────────────────────────────────────────────────────
# UNIVERS — kopieret ORDRET fra engine.py's koer_screener(), se
# technical_score_6y_backtest_2026-12.py for samme præcedens.
# ─────────────────────────────────────────────────────────────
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

FACTORS = ["mom_12_1", "mom_6_1", "low_vol_60d", "reversal_1m"]
REBAL_FREQS = ["monthly", "weekly"]
SMA_FILTERS = [False, True]

COST_PCT = {"monthly": 0.002, "weekly": 0.003}
PERIODS_PER_YEAR = {"monthly": 12, "weekly": 52}

# Minimum antal handelsdage tilbage nødvendigt for at beregne hver faktor
MIN_HISTORY = {"mom_12_1": 253, "mom_6_1": 127, "low_vol_60d": 60, "reversal_1m": 22}
SMA_WINDOW = 200

# Beslutningsregel (fast før kørsel mod rigtig data)
MIN_ANN_EXCESS_PCT = 4.0
MIN_YEARS_POS_FRAC = 0.7
REQUIRED_POS_YEAR = 2022
MIN_T = 3.0


# ─────────────────────────────────────────────────────────────
# DATA-HENTNING
# ─────────────────────────────────────────────────────────────
def download_history(ticker, retries=3):
    for forsoeg in range(retries):
        try:
            h = yf.Ticker(ticker).history(period="10y", auto_adjust=True)
            if not h.empty:
                return h["Close"]
        except Exception as e:
            print(f"  {ticker}: forsøg {forsoeg+1} fejlede ({e})")
        time.sleep(2)
    return None


def build_price_panel(tickers):
    """Returnerer (dates: DatetimeIndex, price_mat: ndarray[dates x tickers], tickers: list)."""
    series = {}
    fejlede = []
    for i, t in enumerate(tickers, 1):
        print(f"[{i}/{len(tickers)}] henter {t}...", flush=True)
        s = download_history(t)
        if s is None:
            fejlede.append(t)
            continue
        if getattr(s.index, "tz", None) is not None:
            s.index = s.index.tz_localize(None)
        series[t] = s
    print(f"Hentet: {len(series)} af {len(tickers)} (fejlede: {fejlede})")

    spy = series.pop("SPY")
    dates = spy.index
    cols = sorted(series.keys())
    mat = np.full((len(dates), len(cols)), np.nan)
    for j, t in enumerate(cols):
        aligned = series[t].reindex(dates).ffill(limit=5)
        mat[:, j] = aligned.values
    return dates, mat, cols, spy.reindex(dates).ffill(limit=5).values


# ─────────────────────────────────────────────────────────────
# FAKTOR-BEREGNING (ren numpy, positions-baseret — ingen lookahead
# muligt så længe kun indices <= pos bruges, se verify_no_lookahead)
# ─────────────────────────────────────────────────────────────
def factor_score_at(price_mat, pos, factor):
    """Returnerer en vektor af faktor-scorer (én pr. ticker) for position pos, NaN hvor data mangler."""
    if factor == "mom_12_1":
        if pos < 252:
            return np.full(price_mat.shape[1], np.nan)
        return price_mat[pos - 21] / price_mat[pos - 252] - 1.0
    if factor == "mom_6_1":
        if pos < 126:
            return np.full(price_mat.shape[1], np.nan)
        return price_mat[pos - 21] / price_mat[pos - 126] - 1.0
    if factor == "low_vol_60d":
        if pos < 59:
            return np.full(price_mat.shape[1], np.nan)
        window = price_mat[pos - 59: pos + 1]
        rets = window[1:] / window[:-1] - 1.0
        return -np.nanstd(rets, axis=0, ddof=1)
    if factor == "reversal_1m":
        if pos < 21:
            return np.full(price_mat.shape[1], np.nan)
        return -(price_mat[pos] / price_mat[pos - 21] - 1.0)
    raise ValueError(factor)


def sma200_eligible_at(price_mat, pos):
    if pos < SMA_WINDOW - 1:
        return np.full(price_mat.shape[1], False)
    window = price_mat[pos - SMA_WINDOW + 1: pos + 1]
    sma = np.nanmean(window, axis=0)
    return price_mat[pos] > sma


def verify_no_lookahead(price_mat, pos_to_check, factors=FACTORS):
    """
    Korrumperer ALT data STRIKT efter pos_to_check med ekstreme værdier og
    bekræfter at faktor-scorer/SMA200-berettigelse på pos_to_check er
    IDENTISKE før og efter — stærkere bevis end blot at sammenligne to
    "samme" udskæringer (se docstring-note i technical_score_6y_backtest).
    """
    before = {f: factor_score_at(price_mat, pos_to_check, f).copy() for f in factors}
    before_sma = sma200_eligible_at(price_mat, pos_to_check).copy()

    korrupt = price_mat.copy()
    korrupt[pos_to_check + 1:] = 999999.0

    for f in factors:
        efter = factor_score_at(korrupt, pos_to_check, f)
        if not np.allclose(before[f], efter, equal_nan=True):
            raise AssertionError(f"LOOKAHEAD fundet i faktor {f} ved pos={pos_to_check}!")
    efter_sma = sma200_eligible_at(korrupt, pos_to_check)
    if not np.array_equal(before_sma, efter_sma, equal_nan=False):
        raise AssertionError(f"LOOKAHEAD fundet i SMA200-filter ved pos={pos_to_check}!")


# ─────────────────────────────────────────────────────────────
# REBALANCERINGS-DATOER
# ─────────────────────────────────────────────────────────────
def rebalance_positions(dates, freq):
    df = pd.DataFrame({"pos": np.arange(len(dates))}, index=dates)
    if freq == "monthly":
        grp = df.groupby([dates.year, dates.month])
    elif freq == "weekly":
        iso = dates.isocalendar()
        grp = df.groupby([iso["year"], iso["week"]])
    else:
        raise ValueError(freq)
    return sorted(grp["pos"].max().tolist())


# ─────────────────────────────────────────────────────────────
# KLYNGE-ROBUST SE (CR1-sandwich for et gennemsnit) — samme
# implementering/validering som technical_score_6y_backtest_2026-12.py
# ─────────────────────────────────────────────────────────────
def cluster_robust_mean_se(values, cluster_ids):
    values = np.asarray(values, dtype=float)
    cluster_ids = np.asarray(cluster_ids)
    n = len(values)
    mean = values.mean()
    uniq = np.unique(cluster_ids)
    g = len(uniq)
    if g <= 1 or n <= 2:
        return mean, float("nan"), g, n
    resid = values - mean
    somme = 0.0
    for c in uniq:
        s = resid[cluster_ids == c].sum()
        somme += s * s
    korrektion = (g / (g - 1)) * ((n - 1) / (n - 2))
    var = korrektion * somme / (n * n)
    se = math.sqrt(var)
    return mean, se, g, n


# ─────────────────────────────────────────────────────────────
# ÉN VARIANT KØRES HER
# ─────────────────────────────────────────────────────────────
def run_variant(dates, price_mat, spy_close, tickers, factor, freq, sma_filter):
    rebal = rebalance_positions(dates, freq)
    min_hist = MIN_HISTORY[factor]
    cost = COST_PCT[freq]

    top_obs = []   # (dato, ticker, net_excess_return)
    bot_obs = []
    decil_stoerrelser = []

    for idx in range(len(rebal) - 1):
        pos, pos_next = rebal[idx], rebal[idx + 1]
        if pos < max(min_hist, SMA_WINDOW if sma_filter else 0):
            continue

        scores = factor_score_at(price_mat, pos, factor)
        valid = ~np.isnan(scores) & ~np.isnan(price_mat[pos]) & ~np.isnan(price_mat[pos_next])
        if sma_filter:
            valid &= sma200_eligible_at(price_mat, pos)

        valid_idx = np.where(valid)[0]
        if len(valid_idx) < 10:
            continue  # for lille berettiget univers til at danne meningsfulde deciler

        ordered = valid_idx[np.argsort(-scores[valid_idx])]  # faldende
        n_decil = max(1, round(len(ordered) * 0.1))
        top_idx = ordered[:n_decil]
        bot_idx = ordered[-n_decil:]
        decil_stoerrelser.append(n_decil)

        spy_ret = spy_close[pos_next] / spy_close[pos] - 1.0
        dato = dates[pos]

        for j in top_idx:
            raw = price_mat[pos_next, j] / price_mat[pos, j] - 1.0
            net_excess = (raw - cost) - spy_ret
            top_obs.append((dato, tickers[j], net_excess))
        for j in bot_idx:
            raw = price_mat[pos_next, j] / price_mat[pos, j] - 1.0
            net_excess = (raw - cost) - spy_ret
            bot_obs.append((dato, tickers[j], net_excess))

    return top_obs, bot_obs, decil_stoerrelser


def analyze_top_decile(top_obs, freq):
    if not top_obs:
        return None

    dates_arr = np.array([o[0] for o in top_obs])
    vals = np.array([o[2] for o in top_obs])

    mean, se, g, n = cluster_robust_mean_se(vals, dates_arr)
    t_stat = mean / se if se and not math.isnan(se) and se > 0 else float("nan")
    ann_excess_pct = ((1 + mean) ** PERIODS_PER_YEAR[freq] - 1) * 100

    years = pd.DatetimeIndex(dates_arr).year
    per_year = {}
    for y in sorted(set(years)):
        yvals = vals[years == y]
        per_year[int(y)] = round(float(yvals.mean()) * 100, 3)
    years_positive = sum(1 for v in per_year.values() if v > 0)
    frac_positive = years_positive / len(per_year) if per_year else 0.0
    required_year_ok = per_year.get(REQUIRED_POS_YEAR, -1) > 0 if REQUIRED_POS_YEAR in per_year else None

    uniq_dates_sorted = sorted(set(dates_arr.tolist()))
    midpoint = uniq_dates_sorted[len(uniq_dates_sorted) // 2]
    h1_mask = dates_arr < midpoint
    h2_mask = ~h1_mask
    h1_mean = float(vals[h1_mask].mean()) if h1_mask.any() else float("nan")
    h2_mean = float(vals[h2_mask].mean()) if h2_mask.any() else float("nan")
    direction_h1 = math.copysign(1, h1_mean) if h1_mean == h1_mean and h1_mean != 0 else 0
    direction_h2 = math.copysign(1, h2_mean) if h2_mean == h2_mean and h2_mean != 0 else 0
    oos_holder = bool(direction_h1 != 0 and direction_h1 == direction_h2)

    rule_a = ann_excess_pct >= MIN_ANN_EXCESS_PCT
    rule_b = (frac_positive >= MIN_YEARS_POS_FRAC) and (required_year_ok is not False)
    rule_c = (not math.isnan(t_stat)) and t_stat >= MIN_T
    rule_d = oos_holder
    promising = rule_a and rule_b and rule_c and rule_d

    return {
        "n_obs": n, "n_clusters": g,
        "mean_period_excess_pct": round(mean * 100, 4),
        "cluster_robust_se_pct": round(se * 100, 4) if not math.isnan(se) else None,
        "t_stat": round(t_stat, 2) if not math.isnan(t_stat) else None,
        "ann_excess_pct": round(ann_excess_pct, 2),
        "per_year_pct": per_year,
        "years_positive": years_positive, "years_total": len(per_year),
        "frac_positive": round(frac_positive, 2),
        "year_2022_positive": required_year_ok,
        "h1_mean_pct": round(h1_mean * 100, 3) if h1_mean == h1_mean else None,
        "h2_mean_pct": round(h2_mean * 100, 3) if h2_mean == h2_mean else None,
        "oos_direction_holds": oos_holder,
        "rule_a_ann_excess": rule_a, "rule_b_years": rule_b,
        "rule_c_tstat": rule_c, "rule_d_oos": rule_d,
        "PROMISING": promising,
    }


def main():
    print(f"Henter 10 års historik for {len(ALL_TICKERS)} aktier + SPY...")
    dates, price_mat, tickers, spy_close = build_price_panel(ALL_TICKERS + ["SPY"])
    print(f"Prispanel: {len(dates)} handelsdage × {len(tickers)} aktier ({dates[0].date()} → {dates[-1].date()})")

    print("\nNo-lookahead selvtest...")
    for pos in [300, len(dates) // 2, len(dates) - 300]:
        verify_no_lookahead(price_mat, pos)
    print("No-lookahead selvtest bestået.")

    alle_resultater = []

    for factor in FACTORS:
        for sma_filter in SMA_FILTERS:
            for freq in REBAL_FREQS:
                navn = f"{factor}{'+SMA200' if sma_filter else ''} ({freq})"
                top_obs, bot_obs, decil_stoerrelser = run_variant(
                    dates, price_mat, spy_close, tickers, factor, freq, sma_filter
                )
                top_stats = analyze_top_decile(top_obs, freq)
                bot_stats = analyze_top_decile(bot_obs, freq)  # samme funktion, kun til reference/diagnose

                print(f"\n{'='*90}\n{navn}\n{'='*90}")
                if top_stats is None:
                    print("Ingen observationer (for lidt historik/for tyndt univers) — springer over.")
                    alle_resultater.append({"variant": navn, "top": None, "bund": None,
                                             "min_decil": None, "gns_decil": None})
                    continue

                print(f"Decil-størrelse: gns {np.mean(decil_stoerrelser):.1f}, min {min(decil_stoerrelser)} "
                      f"(n={len(decil_stoerrelser)} perioder)")
                print(f"TOP-DECIL  n={top_stats['n_obs']} ({top_stats['n_clusters']} datoer) · "
                      f"snit/periode {top_stats['mean_period_excess_pct']:+.3f}% · "
                      f"annualiseret excess {top_stats['ann_excess_pct']:+.2f}% · "
                      f"t={top_stats['t_stat']}")
                print(f"           år positive: {top_stats['years_positive']}/{top_stats['years_total']} "
                      f"(2022 positiv: {top_stats['year_2022_positive']}) · "
                      f"OOS-retning holder: {top_stats['oos_direction_holds']} "
                      f"(H1 {top_stats['h1_mean_pct']}% → H2 {top_stats['h2_mean_pct']}%)")
                print(f"           pr. år: {top_stats['per_year_pct']}")
                print(f"           (a) excess>=4%: {top_stats['rule_a_ann_excess']} · "
                      f"(b) år-krav: {top_stats['rule_b_years']} · "
                      f"(c) t>=3.0: {top_stats['rule_c_tstat']} · (d) OOS: {top_stats['rule_d_oos']}")
                print(f"           >>> {'PROMISING' if top_stats['PROMISING'] else 'IKKE PROMISING'} <<<")

                if bot_stats:
                    print(f"BUND-DECIL (reference) snit/periode {bot_stats['mean_period_excess_pct']:+.3f}% · "
                          f"annualiseret {bot_stats['ann_excess_pct']:+.2f}% · t={bot_stats['t_stat']}")

                alle_resultater.append({
                    "variant": navn, "top": top_stats, "bund": bot_stats,
                    "min_decil": int(min(decil_stoerrelser)) if decil_stoerrelser else None,
                    "gns_decil": round(float(np.mean(decil_stoerrelser)), 1) if decil_stoerrelser else None,
                })

    print(f"\n\n{'='*90}\nSAMLET OVERSIGT — ALLE {len(alle_resultater)} VARIANTER (ikke kun vinderne)\n{'='*90}")
    header = f"{'Variant':32s} {'AnnExcess':>10s} {'t-stat':>8s} {'År+/tot':>9s} {'2022+':>7s} {'OOS':>5s} {'MinDecil':>9s} {'Resultat':>14s}"
    print(header)
    for r in alle_resultater:
        if r["top"] is None:
            print(f"{r['variant']:32s} {'—':>10s} {'—':>8s} {'—':>9s} {'—':>7s} {'—':>5s} {'—':>9s} {'INGEN DATA':>14s}")
            continue
        t = r["top"]
        resultat = "PROMISING" if t["PROMISING"] else "nej"
        print(f"{r['variant']:32s} {t['ann_excess_pct']:>9.2f}% {str(t['t_stat']):>8s} "
              f"{t['years_positive']:>4d}/{t['years_total']:<4d} {str(t['year_2022_positive']):>7s} "
              f"{str(t['oos_direction_holds']):>5s} {r['min_decil']:>9} {resultat:>14s}")

    antal_promising = sum(1 for r in alle_resultater if r["top"] and r["top"]["PROMISING"])
    print(f"\nKONKLUSION: {antal_promising} af {len(alle_resultater)} varianter opfylder ALLE fire "
          f"pre-registrerede krav.")
    if antal_promising == 0:
        print("Ingen variant er 'promising' efter den skærpede t>=3.0-grænse og de øvrige krav.")


if __name__ == "__main__":
    main()
