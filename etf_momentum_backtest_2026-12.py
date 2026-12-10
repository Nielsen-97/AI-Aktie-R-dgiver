#!/usr/bin/env python3
"""
15-ÅRS ETF-MOMENTUM-BACKTEST — rapport-kun, rører IKKE engine.py eller live
scoring. Formål: fjerne survivorship bias fra den tidligere aktie-faktor-
backtest (technical_score_6y_backtest_2026-12.py / factor_backtest_2026-12.py)
ved at teste momentum-rotation på et ETF-univers i stedet for individuelle
aktier — ETF'er forsvinder ikke på samme måde som enkeltaktier gør.

Kører KUN med reel netværksadgang (GitHub Actions workflow_dispatch, se
.github/workflows/etf_momentum_backtest.yml). Al logik herunder er
valideret mod SYNTETISK data (positive/negative kontroller) i det
sandbox-miljø hvor scriptet er skrevet, IKKE mod rigtige kurser, før dette
blev pushet — se etf_momentum_backtest_report_2026-12.md.

════════════════════════════════════════════════════════════════════════
PRE-REGISTRERET FØR KØRSEL MOD RIGTIG DATA
════════════════════════════════════════════════════════════════════════

UNIVERS (to varianter, testes begge):
  FULD (26): 11 US-sektor-SPDR'er (XLK,XLF,XLV,XLE,XLY,XLP,XLI,XLU,XLB,
             XLRE,XLC) + 8 land/region-ETF'er (EFA,EEM,VGK,EWJ,EWG,FXI,
             EWZ,INDA) + 6 aktivklasser (GLD,TLT,IEF,HYG,DBC,VNQ) + SPY.
  BEGRÆNSET (18): SPY, EFA, EEM, VGK, GLD, TLT, IEF + de 11 sektor-SPDR'er
             — kun brede, likvide ETF'er, så den kan tjekkes mod hvad der
             reelt kan købes som ægte aktier (ikke CFD) på eToro bagefter.

SENE START-DATOER (håndteret eksplicit, ikke en fejl): XLRE (okt. 2015) og
XLC (jun. 2018) er yngre end det 15-årige vindue — de er simpelthen
UBERETTIGEDE (NaN) før deres egen historik + lookback-krav er opfyldt,
samme mekanisme som manglende historik for enhver anden ticker. INDA
(feb. 2012) starter kun få måneder efter vinduets begyndelse. Ingen af
disse giver en krise — de kommer bare ind i rotationen når de får nok
historik — men det er værd at vide når man læser år-for-år-tallene for
2012/2016/2018.

FAKTORER (2): 12-1- og 6-1-måneders momentum — SAMME formler og rangerings-
retning som factor_backtest_2026-12.py (højeste forudgående afkast =
bedst). Lavvol/reversal testes IKKE her — kun momentum, som specifikt bedt
om.

PORTEFØLJE: lige-vægtet TOP 3 (fast antal, ikke en procentdel af
universet) blandt de BERETTIGEDE ETF'er den dag. Bund-3 rapporteres som
reference (samme logik, IKKE evalueret mod beslutningsreglen).

TREND-OVERLAY (testes som en separat variant, binært ja/nej): hvis SPY's
kurs er UNDER sit eget 200-dages glidende gennemsnit på rebalancerings-
datoen, erstattes top-3-porteføljen den periode 100% med IEF (den
konkrete operationalisering af "cash/IEF" — IEF har en reel kurs-historik
og undgår at skulle opfinde en "cash-rente"; valgt FØR kørsel, ikke
tilpasset bagefter).

REBALANCERING: månedlig og kvartalsvis (IKKE ugentlig denne gang).

OMKOSTNINGER (eToro-stil, erstatter tidligere Nordnet-antagelse):
  - 0,1% round-trip spread PR. HANDEL/periode — trukket fra hver ETF-
    bens periode-afkast, samme flade "fuld omsætning hver periode"-
    antagelse som i factor_backtest_2026-12.py (konservativ, ikke
    tilpasset faktisk turnover).
  - 1,0% ENGANGS valutaomkostning ved indbetaling (DKK→USD) — IKKE
    trukket fra hver periode. Den rammer lige hårdt uanset om man køber
    strategiens ETF'er eller SPY direkte, og falder derfor næsten helt
    ud af EXCESS-afkastet (strategi minus SPY) — den ville kun forvride
    en sammenligning af ABSOLUTTE afkast, ikke den relative. Rapporteres
    separat, ÉN gang, til orientering — IKKE indregnet i nogen
    annualiseret/excess-figur nedenfor. Se rapport-sektionen "FX-
    OMKOSTNING" i outputtet.

BESLUTNINGSREGEL (fast FØR kørsel) — en variant er "PROMISING" KUN hvis
ALLE fire gælder for TOP-3-porteføljen:
  (a) annualiseret netto-excess-return vs. SPY >= 2,0%
  (b) positiv excess-return i >= 9 af de dækkede kalenderår, OG 2022
      specifikt positivt
  (c) klynge-robust t >= 2,5
  (d) retningen udledt på FØRSTE halvdel af perioden går igen i ANDEN
      halvdel (samme OOS-metode som i de tidligere backtests)

Rapporteres for ALLE 16 varianter (2 universer × 2 faktorer × 2
rebalancerings-frekvenser × 2 trend-overlay-tilstande), ikke kun
vinderne — inkl. maksimalt drawdown og annualiseret volatilitet for
STRATEGIEN og for SPY over samme periode, til sammenligning (ikke kun
afkast).

════════════════════════════════════════════════════════════════════════
FLAG: SAMME SERIEKORRELATIONS-BEGRÆNSNING SOM FØR
════════════════════════════════════════════════════════════════════════
Klynge-efter-dato retter tværsnits-korrelation (de 3 valgte ETF'er deler
markedschok samme dag), IKKE at porteføljens sammensætning er meget
stabil fra én kvartalsvis/månedlig rebalancering til den næste. Ingen
Newey-West-korrektion implementeret — kendt, eksplicit begrænsning.
"""
import math
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import yfinance as yf

SEKTOR_SPDR = ["XLK","XLF","XLV","XLE","XLY","XLP","XLI","XLU","XLB","XLRE","XLC"]
REGION_ETF  = ["EFA","EEM","VGK","EWJ","EWG","FXI","EWZ","INDA"]
AKTIVKLASSE_ETF = ["GLD","TLT","IEF","HYG","DBC","VNQ"]

FULD_UNIVERS = sorted(set(SEKTOR_SPDR + REGION_ETF + AKTIVKLASSE_ETF + ["SPY"]))
BEGRAENSET_UNIVERS = sorted(set(SEKTOR_SPDR + ["SPY","EFA","EEM","VGK","GLD","TLT","IEF"]))

SENE_START_NOTE = {
    "XLRE": "okt. 2015", "XLC": "jun. 2018", "INDA": "feb. 2012",
}

FACTORS = ["mom_12_1", "mom_6_1"]
REBAL_FREQS = ["monthly", "quarterly"]
UNIVERSER = {"fuld": FULD_UNIVERS, "begraenset": BEGRAENSET_UNIVERS}
TREND_OVERLAYS = [False, True]

TOP_N = 3
SMA_WINDOW = 200
MIN_HISTORY = {"mom_12_1": 253, "mom_6_1": 127}

COST_ROUNDTRIP_PCT = 0.001    # 0,1% eToro-spread, pr. handel/periode
FX_ONE_TIME_PCT = 0.01        # 1,0% engangs valutaomkostning — IKKE anvendt i returserien, se docstring
PERIODS_PER_YEAR = {"monthly": 12, "quarterly": 4}

# Beslutningsregel (fast før kørsel mod rigtig data)
MIN_ANN_EXCESS_PCT = 2.0
MIN_YEARS_POS_FRAC = 9 / 15
REQUIRED_POS_YEAR = 2022
MIN_T = 2.5


# ─────────────────────────────────────────────────────────────
# DATA-HENTNING (samme mønster som factor_backtest_2026-12.py)
# ─────────────────────────────────────────────────────────────
def download_history(ticker, retries=3):
    for forsoeg in range(retries):
        try:
            h = yf.Ticker(ticker).history(period="15y", auto_adjust=True)
            if not h.empty:
                return h["Close"]
        except Exception as e:
            print(f"  {ticker}: forsøg {forsoeg+1} fejlede ({e})")
        time.sleep(2)
    return None


def build_price_panel(tickers):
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
    spy_aligned = spy.reindex(dates).ffill(limit=5).values
    return dates, mat, cols, spy_aligned, fejlede


# ─────────────────────────────────────────────────────────────
# FAKTOR-BEREGNING — samme formler/retning som factor_backtest_2026-12.py
# ─────────────────────────────────────────────────────────────
def factor_score_at(price_mat, pos, factor):
    if factor == "mom_12_1":
        if pos < 252:
            return np.full(price_mat.shape[1], np.nan)
        return price_mat[pos - 21] / price_mat[pos - 252] - 1.0
    if factor == "mom_6_1":
        if pos < 126:
            return np.full(price_mat.shape[1], np.nan)
        return price_mat[pos - 21] / price_mat[pos - 126] - 1.0
    raise ValueError(factor)


def spy_above_sma200_at(spy_close, pos):
    if pos < SMA_WINDOW - 1:
        return None  # ikke nok historik til at afgøre endnu
    sma = np.nanmean(spy_close[pos - SMA_WINDOW + 1: pos + 1])
    return bool(spy_close[pos] > sma)


def verify_no_lookahead(price_mat, spy_close, pos_to_check):
    before = {f: factor_score_at(price_mat, pos_to_check, f).copy() for f in FACTORS}
    before_overlay = spy_above_sma200_at(spy_close, pos_to_check)

    korrupt_mat = price_mat.copy()
    korrupt_mat[pos_to_check + 1:] = 999999.0
    korrupt_spy = spy_close.copy()
    korrupt_spy[pos_to_check + 1:] = 1.0

    for f in FACTORS:
        efter = factor_score_at(korrupt_mat, pos_to_check, f)
        if not np.allclose(before[f], efter, equal_nan=True):
            raise AssertionError(f"LOOKAHEAD fundet i faktor {f} ved pos={pos_to_check}!")

    efter_overlay = spy_above_sma200_at(korrupt_spy, pos_to_check)
    if before_overlay != efter_overlay:
        raise AssertionError(f"LOOKAHEAD fundet i trend-overlay ved pos={pos_to_check}!")


# ─────────────────────────────────────────────────────────────
# REBALANCERINGS-DATOER
# ─────────────────────────────────────────────────────────────
def rebalance_positions(dates, freq):
    df = pd.DataFrame({"pos": np.arange(len(dates))}, index=dates)
    if freq == "monthly":
        grp = df.groupby([dates.year, dates.month])
    elif freq == "quarterly":
        grp = df.groupby([dates.year, dates.quarter])
    else:
        raise ValueError(freq)
    return sorted(grp["pos"].max().tolist())


# ─────────────────────────────────────────────────────────────
# KLYNGE-ROBUST SE (CR1-sandwich) — identisk med factor_backtest_2026-12.py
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
    return mean, math.sqrt(var), g, n


def max_drawdown_and_vol(period_returns, periods_per_year):
    if not period_returns:
        return None, None
    rets = np.array([r for _, r in period_returns])
    nav = np.cumprod(1 + rets)
    running_max = np.maximum.accumulate(nav)
    max_dd = float((nav / running_max - 1.0).min()) * 100
    vol_ann = float(rets.std(ddof=1) * math.sqrt(periods_per_year)) * 100 if len(rets) > 1 else None
    return round(max_dd, 2), round(vol_ann, 2) if vol_ann is not None else None


# ─────────────────────────────────────────────────────────────
# ÉN VARIANT KØRES HER
# ─────────────────────────────────────────────────────────────
def run_variant(dates, price_mat, spy_close, tickers, factor, freq, universe_mask, trend_overlay, top_end=True):
    """top_end=True -> top-3 (den evaluerede strategi); False -> bund-3 (kun reference, uden overlay)."""
    rebal = rebalance_positions(dates, freq)
    min_hist = MIN_HISTORY[factor]
    min_pos = max(min_hist, SMA_WINDOW) if (trend_overlay and top_end) else min_hist
    ief_col = tickers.index("IEF") if "IEF" in tickers else None

    leg_obs, port_returns, spy_returns, eligible_counts = [], [], [], []

    for idx in range(len(rebal) - 1):
        pos, pos_next = rebal[idx], rebal[idx + 1]
        if pos < min_pos:
            continue
        dato = dates[pos]
        spy_ret = spy_close[pos_next] / spy_close[pos] - 1.0

        use_ief = False
        if trend_overlay and top_end:
            above = spy_above_sma200_at(spy_close, pos)
            use_ief = (above is False)

        if use_ief and ief_col is not None:
            raw = price_mat[pos_next, ief_col] / price_mat[pos, ief_col] - 1.0
            net = raw - COST_ROUNDTRIP_PCT
            leg_obs.append((dato, "IEF(overlay)", net - spy_ret))
            port_returns.append((dato, net))
            spy_returns.append((dato, spy_ret))
            eligible_counts.append(1)
            continue

        scores = factor_score_at(price_mat, pos, factor)
        valid = universe_mask & ~np.isnan(scores) & ~np.isnan(price_mat[pos]) & ~np.isnan(price_mat[pos_next])
        valid_idx = np.where(valid)[0]
        if len(valid_idx) == 0:
            continue
        ordered = valid_idx[np.argsort(-scores[valid_idx])]
        picks = ordered[:TOP_N] if top_end else ordered[-TOP_N:]
        eligible_counts.append(len(picks))

        leg_rets = []
        for j in picks:
            raw = price_mat[pos_next, j] / price_mat[pos, j] - 1.0
            net = raw - COST_ROUNDTRIP_PCT
            leg_obs.append((dato, tickers[j], net - spy_ret))
            leg_rets.append(net)
        port_ret = float(np.mean(leg_rets))
        port_returns.append((dato, port_ret))
        spy_returns.append((dato, spy_ret))

    return leg_obs, port_returns, spy_returns, eligible_counts


def analyze_variant(leg_obs, port_returns, spy_returns, freq):
    if not leg_obs:
        return None

    dates_arr = np.array([o[0] for o in leg_obs])
    excess_vals = np.array([o[2] for o in leg_obs])

    mean, se, g, n = cluster_robust_mean_se(excess_vals, dates_arr)
    t_stat = mean / se if se and not math.isnan(se) and se > 0 else float("nan")
    ann_excess_pct = ((1 + mean) ** PERIODS_PER_YEAR[freq] - 1) * 100

    years = pd.DatetimeIndex(dates_arr).year
    per_year = {}
    for y in sorted(set(years)):
        yvals = excess_vals[years == y]
        per_year[int(y)] = round(float(yvals.mean()) * 100, 3)
    years_positive = sum(1 for v in per_year.values() if v > 0)
    frac_positive = years_positive / len(per_year) if per_year else 0.0
    y2022 = per_year.get(REQUIRED_POS_YEAR)
    required_year_ok = (y2022 > 0) if y2022 is not None else None

    uniq_dates_sorted = sorted(set(dates_arr.tolist()))
    midpoint = uniq_dates_sorted[len(uniq_dates_sorted) // 2]
    h1_mask = dates_arr < midpoint
    h2_mask = ~h1_mask
    h1_mean = float(excess_vals[h1_mask].mean()) if h1_mask.any() else float("nan")
    h2_mean = float(excess_vals[h2_mask].mean()) if h2_mask.any() else float("nan")
    d1 = math.copysign(1, h1_mean) if h1_mean == h1_mean and h1_mean != 0 else 0
    d2 = math.copysign(1, h2_mean) if h2_mean == h2_mean and h2_mean != 0 else 0
    oos_holder = bool(d1 != 0 and d1 == d2)

    rule_a = ann_excess_pct >= MIN_ANN_EXCESS_PCT
    rule_b = (frac_positive >= MIN_YEARS_POS_FRAC) and (required_year_ok is not False)
    rule_c = (not math.isnan(t_stat)) and t_stat >= MIN_T
    rule_d = oos_holder
    promising = rule_a and rule_b and rule_c and rule_d

    strat_dd, strat_vol = max_drawdown_and_vol(port_returns, PERIODS_PER_YEAR[freq])
    spy_dd, spy_vol = max_drawdown_and_vol(spy_returns, PERIODS_PER_YEAR[freq])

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
        "strategy_max_dd_pct": strat_dd, "strategy_ann_vol_pct": strat_vol,
        "spy_max_dd_pct": spy_dd, "spy_ann_vol_pct": spy_vol,
    }


def main():
    print(f"Henter 15 års historik for {len(FULD_UNIVERS)} ETF'er + SPY (fuldt univers)...")
    dates, price_mat, tickers, spy_close, fejlede = build_price_panel(FULD_UNIVERS + ["SPY"])
    print(f"Prispanel: {len(dates)} handelsdage × {len(tickers)} ETF'er ({dates[0].date()} → {dates[-1].date()})")
    for t, note in SENE_START_NOTE.items():
        if t in tickers:
            print(f"  Sen start-note: {t} ({note}) — udelukket af NaN-berettigelse før egen historik.")

    print("\nNo-lookahead selvtest...")
    for pos in [300, len(dates) // 2, len(dates) - 300]:
        verify_no_lookahead(price_mat, spy_close, pos)
    print("No-lookahead selvtest bestået.")

    amortiseret_fx = ((1 - FX_ONE_TIME_PCT) ** (1 / 15) - 1) * 100
    print(f"\nFX-OMKOSTNING: {FX_ONE_TIME_PCT*100:.1f}% engangs ved indbetaling — IKKE i nogen tal nedenfor "
          f"(rammer strategi og SPY ens). Til skala: amortiseret over 15 år ≈ {amortiseret_fx:+.3f}%/år.")

    fuld_mask = {t: (t in FULD_UNIVERS) for t in tickers}
    begraenset_mask = {t: (t in BEGRAENSET_UNIVERS) for t in tickers}

    alle_resultater = []

    for univers_navn, univers_liste in UNIVERSER.items():
        mask = np.array([t in univers_liste for t in tickers])
        for factor in FACTORS:
            for freq in REBAL_FREQS:
                for overlay in TREND_OVERLAYS:
                    navn = f"{univers_navn}/{factor}/{freq}{'+overlay' if overlay else ''}"
                    top_obs, top_port, top_spy, top_elig = run_variant(
                        dates, price_mat, spy_close, tickers, factor, freq, mask, overlay, top_end=True
                    )
                    bot_obs, bot_port, bot_spy, bot_elig = run_variant(
                        dates, price_mat, spy_close, tickers, factor, freq, mask, False, top_end=False
                    )
                    stats = analyze_variant(top_obs, top_port, top_spy, freq)
                    bot_stats = analyze_variant(bot_obs, bot_port, bot_spy, freq)

                    print(f"\n{'='*94}\n{navn}\n{'='*94}")
                    if stats is None:
                        print("Ingen observationer — springer over.")
                        alle_resultater.append({"variant": navn, "top": None, "min_elig": None})
                        continue

                    print(f"Gns. berettigede/valgte pr. periode: {np.mean(top_elig):.1f}, min {min(top_elig)} "
                          f"(n={len(top_elig)} perioder)")
                    print(f"TOP-3  n={stats['n_obs']} ({stats['n_clusters']} datoer) · "
                          f"snit/periode {stats['mean_period_excess_pct']:+.3f}% · "
                          f"annualiseret excess {stats['ann_excess_pct']:+.2f}% · t={stats['t_stat']}")
                    print(f"       år positive: {stats['years_positive']}/{stats['years_total']} "
                          f"(2022 positiv: {stats['year_2022_positive']}) · "
                          f"OOS-retning holder: {stats['oos_direction_holds']} "
                          f"(H1 {stats['h1_mean_pct']}% → H2 {stats['h2_mean_pct']}%)")
                    print(f"       Max drawdown: strategi {stats['strategy_max_dd_pct']}% vs. SPY {stats['spy_max_dd_pct']}% · "
                          f"Ann. volatilitet: strategi {stats['strategy_ann_vol_pct']}% vs. SPY {stats['spy_ann_vol_pct']}%")
                    print(f"       pr. år: {stats['per_year_pct']}")
                    print(f"       (a) excess>=2%: {stats['rule_a_ann_excess']} · (b) år-krav: {stats['rule_b_years']} · "
                          f"(c) t>=2.5: {stats['rule_c_tstat']} · (d) OOS: {stats['rule_d_oos']}")
                    print(f"       >>> {'PROMISING' if stats['PROMISING'] else 'IKKE PROMISING'} <<<")
                    if bot_stats:
                        print(f"BUND-3 (reference) snit/periode {bot_stats['mean_period_excess_pct']:+.3f}% · "
                              f"annualiseret {bot_stats['ann_excess_pct']:+.2f}% · t={bot_stats['t_stat']}")

                    alle_resultater.append({
                        "variant": navn, "top": stats,
                        "min_elig": int(min(top_elig)) if top_elig else None,
                    })

    print(f"\n\n{'='*94}\nSAMLET OVERSIGT — ALLE {len(alle_resultater)} VARIANTER (ikke kun vinderne)\n{'='*94}")
    header = (f"{'Variant':38s} {'AnnExcess':>10s} {'t':>6s} {'År+/tot':>8s} {'2022+':>6s} {'OOS':>5s} "
              f"{'StratDD':>8s} {'SPY-DD':>7s} {'StratVol':>9s} {'SPY-Vol':>8s} {'Resultat':>12s}")
    print(header)
    for r in alle_resultater:
        if r["top"] is None:
            print(f"{r['variant']:38s} {'INGEN DATA':>86s}")
            continue
        t = r["top"]
        resultat = "PROMISING" if t["PROMISING"] else "nej"
        print(f"{r['variant']:38s} {t['ann_excess_pct']:>9.2f}% {str(t['t_stat']):>6s} "
              f"{t['years_positive']:>3d}/{t['years_total']:<4d} {str(t['year_2022_positive']):>6s} "
              f"{str(t['oos_direction_holds']):>5s} {str(t['strategy_max_dd_pct'])+'%':>8s} "
              f"{str(t['spy_max_dd_pct'])+'%':>7s} {str(t['strategy_ann_vol_pct'])+'%':>9s} "
              f"{str(t['spy_ann_vol_pct'])+'%':>8s} {resultat:>12s}")

    antal_promising = sum(1 for r in alle_resultater if r["top"] and r["top"]["PROMISING"])
    print(f"\nKONKLUSION: {antal_promising} af {len(alle_resultater)} varianter opfylder ALLE fire "
          f"pre-registrerede krav.")


if __name__ == "__main__":
    main()
