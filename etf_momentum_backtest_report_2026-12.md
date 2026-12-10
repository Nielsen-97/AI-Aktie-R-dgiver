# 15-års ETF-momentum-backtest — pre-registrering og metode

**Status: skrevet og pushet FØR scriptet er kørt mod rigtig data.** De
faktiske tal lander i `etf_momentum_backtest_report_2026-12.txt`,
committet af `.github/workflows/etf_momentum_backtest.yml` ved manuel
kørsel (`workflow_dispatch` — Actions-runneren har netværksadgang, dette
sandbox-miljø har ikke).

Ingen ændringer i `engine.py` eller screenerens live-score. Formål:
fjerne survivorship bias fra de to tidligere backtests
(`technical_score_6y_backtest_2026-12.py`, `factor_backtest_2026-12.py`,
begge på individuelle aktier) ved at teste momentum-ROTATION på et
ETF-univers i stedet — ETF'er forsvinder ikke på samme måde enkeltaktier
gør, så en statisk universliste bagud i tid er langt mindre forvridende.

## Hvad testes

**To universer:**
- **Fuld (26)**: 11 US-sektor-SPDR'er + 8 land/region-ETF'er + 6
  aktivklasser + SPY.
- **Begrænset (18)**: SPY, EFA, EEM, VGK, GLD, TLT, IEF + de 11
  sektor-SPDR'er — kun brede, likvide instrumenter, så den kan
  sammenholdes med hvad der reelt kan købes som ægte aktier (ikke CFD) på
  eToro.

Fulde ticker-lister og sene start-datoer (XLRE okt. 2015, XLC jun. 2018,
INDA feb. 2012 — håndteret via NaN-berettigelse, ikke specialkode) står i
scriptets docstring.

**To faktorer**: 12-1- og 6-1-måneders momentum (samme formler/retning
som `factor_backtest_2026-12.py`). **To rebalancerings-frekvenser**:
månedlig og kvartalsvis. **Trend-overlay**: binær ja/nej-variant hvor
porteføljen går 100% i IEF når SPY er under sit eget 200-dages snit på
rebalancerings-datoen (den konkrete, pre-registrerede tolkning af
"cash/IEF"). **2 × 2 × 2 × 2 = 16 varianter i alt.**

Portefølje: lige-vægtet **TOP 3** (fast antal, ikke en decil) blandt de
berettigede ETF'er. Bund-3 rapporteres som reference, ikke evalueret mod
beslutningsreglen.

## Omkostninger (eToro-stil — erstatter den tidligere Nordnet-antagelse)

- **0,1% round-trip spread pr. handel/periode**, trukket fra hver
  ETF-bens periode-afkast (samme flade "fuld omsætning hver periode"-
  antagelse som i `factor_backtest_2026-12.py` — konservativ, ikke
  turnover-tilpasset).
- **1,0% ENGANGS valutaomkostning** ved indbetaling (DKK→USD).
  Rapporteres separat, ÉN gang — IKKE indregnet i nogen periode- eller
  annualiseret figur. Begrundelse: den rammer lige hårdt uanset om man
  køber strategiens ETF'er eller SPY direkte via samme USD-konto, og
  falder derfor stort set ud af EXCESS-sammenligningen (strategi minus
  SPY). At trække den fra hver periode ville være en metodefejl — det er
  en engangsomkostning, ikke en tilbagevendende. Amortiseret over 15 år
  svarer den til under 0,07%/år til orientering, vist i scriptets output.

## Pre-registreret beslutningsregel (fast før kørsel)

En variants TOP-3-portefølje er **"PROMISING"** kun hvis ALLE fire
gælder:

- **(a)** annualiseret netto-excess-return vs. SPY ≥ 2,0%
- **(b)** positiv excess-return i ≥ 9 af de 15 dækkede kalenderår, OG
  2022 specifikt positivt
- **(c)** klynge-robust t-stat ≥ 2,5
- **(d)** retningen udledt på FØRSTE halvdel af perioden går igen i
  ANDEN halvdel (samme OOS-metode som de to tidligere backtests)

Alle 16 varianter rapporteres i en samlet tabel, inkl. **maksimalt
drawdown og annualiseret volatilitet for strategien OG for SPY over
samme periode** — afkast alene fortæller ikke hele historien.

## Eksplicit flagede begrænsninger

1. **Samme serielkorrelations-begrænsning som før**: klynge-efter-dato
   retter tværsnits-korrelation, ikke at porteføljens sammensætning er
   meget stabil fra én rebalancering til den næste. Ingen Newey-West-
   korrektion implementeret.
2. **0,1%-omkostningen er en flad "fuld omsætning"-antagelse** — hvis en
   ETF forbliver i top-3 fra én periode til den næste, betaler modellen
   stadig omkostningen som var den solgt og genkøbt. Konservativt (gør
   strategien dyrere end den nok reelt er), ikke optimistisk.
3. **Ingen implementerings-lag** (samme dags lukkekurs bruges til både
   rangering og handel) — en idealisering, ikke en lookahead-fejl (ingen
   fremtidig information indgår i selve rangeringen, bekræftet af
   no-lookahead-selvtesten).

## Validering udført i dette sandbox-miljø (INGEN netværksadgang her,
derfor udelukkende syntetisk data)

- **Universets sammensætning**: bekræftet 26 fuldt/18 begrænset, at det
  begrænsede univers er en delmængde af det fulde, at IEF og SPY findes i
  begge.
- **Rebalancerings-datoer**: bekræftet korrekt antal og placering for
  både månedlig og kvartalsvis gruppering.
- **Trend-overlay**: bekræftet korrekt ja/nej-afgørelse mod 200-dages-
  snittet, OG at den rent faktisk ruter 100% ind i IEF under en
  konstrueret, vedvarende SPY-nedtur (30 ud af 30 perioder i den
  konstruerede nedtursstrækning).
- **No-lookahead-selvtest**: korrumperer AL fremtidig kurs-data (inkl.
  SPY, som overlay-beslutningen afhænger af) og bekræfter uændrede
  faktor-scorer/overlay-afgørelse — OG bekræftet at selvtesten faktisk
  FANGER en bevidst injiceret lookahead-fejl i overlay-logikken, ikke kun
  at den passerer på korrekt kode.
- **Max drawdown/volatilitet**: håndregnet forventet værdi på en
  3-perioders NAV-kurve — eksakt match.
- **Klynge-robust SE**: samme validerede implementering/tjek som i de
  tidligere backtests.
- **Negativ kontrol**: ren random-walk (ingen indbygget effekt) kørt
  gennem HELE pipelinen for alle kombinationer af faktor/frekvens/
  overlay — INGEN blev fejlagtigt markeret "PROMISING".
- **Positiv kontrol**: kunstigt indbygget, vedvarende momentum-effekt
  kørt gennem hele pipelinen — korrekt opfyldte ALLE fire kriterier over
  en fuld 15-års syntetisk periode (14/14 positive år inkl. 2022,
  OOS-retning holder, t=16,7), med sagligt sande drawdown-/volatilitets-
  tal (strategien langt mindre drawdown end SPY i denne konstruerede
  sag, fordi SPY her IKKE havde den indbyggede drift).
- **Fuld `main()`-gennemløb** med mocket yfinance-backend på det RIGTIGE
  26-ticker fulde univers (kort syntetisk historik) — ingen fejl i
  download/tilpasning/udskrift for nogen af de 16 varianter.

Ingen af disse tests brugte rigtige kurser — de bekræfter at KODEN gør
det den skal, ikke hvad svaret bliver på de rigtige 15 år.
