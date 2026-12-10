# 10-års faktor-backtest — pre-registrering og metode

**Status: dette dokument er skrevet og pushet FØR scriptet er kørt mod
rigtig data.** Det er en metode- og pre-registreringsnote, ikke resultater.
De faktiske tal lander i `factor_backtest_report_2026-12.txt`, committet af
`.github/workflows/factor_backtest.yml` når den køres (manuelt, via
`workflow_dispatch` — Actions-runneren har netværksadgang, dette
sandbox-miljø har ikke).

Ingen ændringer i `engine.py` eller i screenerens live-score. Dette er en
helt separat undersøgelse af fire klassiske, UAFHÆNGIGE prisfaktorer —
ikke en test af screenerens egen kombinerede score (se i stedet
`technical_score_6y_backtest_2026-12.py` for den undersøgelse).

## Hvad testes

87 aktier (screenerens univers, kopieret ordret fra `engine.py`) + SPY som
benchmark, 10 års daglig historik.

| # | Faktor | Rangering (top-decil =) |
|---|---|---|
| 1 | `mom_12_1` | højeste afkast fra t-12 mdr til t-1 mdr (klassisk momentum) |
| 2 | `mom_6_1` | højeste afkast fra t-6 mdr til t-1 mdr |
| 3 | `low_vol_60d` | LAVESTE realiserede volatilitet, 60 handelsdage |
| 4 | `reversal_1m` | VÆRSTE afkast den seneste måned (reversal-tesen: bør vende) |

Hver faktor testes også kombineret med et 200-dages-SMA-trendfilter (kun
aktier over eget 200-dages snit er med i rangeringen), og ved både
månedlig og ugentlig rebalancering. **4 × 2 × 2 = 16 varianter i alt.**

Portefølje: lige-vægtet top-decil (evalueres mod beslutningsreglen) og
bund-decil (kun reference). Hold-periode = til næste rebalancering.
Omkostning: 0,2% round-trip pr. periode (månedlig) / 0,3% (ugentlig),
trukket fra hver akties periode-afkast. Excess return = netto afkast minus
SPY i samme vindue.

## Pre-registreret beslutningsregel (fast før kørsel)

En variants TOP-DECIL er **"PROMISING"** kun hvis ALLE fire gælder:

- **(a)** annualiseret netto-excess-return vs. SPY ≥ 4,0%
- **(b)** positiv excess-return i ≥ 7 af de dækkede kalenderår, OG 2022
  specifikt positivt
- **(c)** klynge-robust t-stat ≥ 3,0 (skærpet fra normalt ~2,0, fordi 16
  varianter testes og nogle vil se gode ud af ren tilfældighed — se flag
  nedenfor om hvorfor dette IKKE er en fuld multipel-test-korrektion)
- **(d)** retningen (positiv/negativ) udledt på FØRSTE halvdel af perioden
  går igen i ANDEN halvdel (samme OOS-metode som
  `score_decomposition_2026-12.py`)

Alle 16 varianter rapporteres i en samlet tabel, ikke kun de der opfylder
reglen.

## Klynge-robuste standardfejl

Hvert (aktie, periode)-par i top-decilen er én observation, klynget efter
rebalancerings-DATO (CR1-sandwich-estimator, samme implementering som
`technical_score_6y_backtest_2026-12.py`, valideret på syntetisk data:
inflaterer korrekt under indbygget tværsnits-korrelation, kollapser
korrekt til en almindelig SE for singleton-klynger).

## Eksplicit flagede begrænsninger

1. **Survivorship bias**: universet er screenerens 2026-sammensætning
   anvendt bagud 10 år — selskaber der gik konkurs/blev opkøbt undervejs
   er ikke med. Trækker ALLE porteføljers niveau opad; påvirker primært
   ikke den relative top-vs-bund-sammenligning som beslutningsreglen
   bygger på, men er ikke korrigeret.
2. **Serielkorrelation ud over klynge-robustheden**: klynge-efter-dato
   retter tværsnits-korrelation, IKKE at decil-medlemskabet er meget
   stabilt fra periode til periode (særligt ved ugentlig rebalancering af
   lange lookback-faktorer som 12-1-momentum, hvor 251/252 dages
   lookback-data er identisk fra én uge til den næste). Ingen Newey-West-
   eller block-bootstrap-korrektion er implementeret for dette — kendt,
   eksplicit begrænsning.
3. **Tynde deciler**: ~87 aktier giver en decil på ~9 aktier i
   udgangspunktet; SMA200-filteret i et svagt marked kan gøre det
   berettigede univers (og dermed decilen) meget mindre. Gennemsnitlig og
   minimum decil-størrelse rapporteres pr. variant.
4. **Ingen implementerings-lag**: rangering og handel bruger samme dags
   lukkekurs (standard i faktor-litteraturen, men ikke reelt handlebart
   uden mindst én dags forsinkelse i praksis) — en idealisering, ikke en
   lookahead-fejl (ingen fremtidig information bruges i selve
   rangeringen, se no-lookahead-selvtesten nedenfor).
5. **(c) er ikke en fuld multipel-test-korrektion**: t≥3,0 er skærpet
   subjektivt, ikke en Bonferroni/FDR-korrektion for 16 samtidige test. Et
   enkelt resultat der lige klarer t=3,0-3,5 bør stadig læses med dette in
   mente.

## Validering udført i dette sandbox-miljø (INGEN netværksadgang her,
derfor udelukkende syntetisk data — ikke de rigtige kurser)

- **Faktor-matematik** (alle 4 formler): håndregnet forventede værdier på
  konstruerede prisserier — eksakt match, inkl. korrekt
  rangeringsretning (momentum op, low-vol op for FLAD kontra volatil,
  reversal op for en konstrueret "styrtdykket" kontra "rallyet" aktie).
- **SMA200-filter**: korrekt ekskluderer/inkluderer baseret på kurs vs.
  eget 200-dages snit, korrekt "intet berettiget" før 200 dages historik.
- **No-lookahead-selvtest**: korrumperer AL fremtidig kurs-data med
  ekstreme værdier og bekræfter uændrede faktor-scorer/SMA200-
  berettigelse — OG bekræftet at selvtesten faktisk FANGER en bevidst
  injiceret lookahead-fejl (ikke kun at den passerer på korrekt kode).
- **Klynge-robust SE**: samme inflations-/kollaps-tjek som i den tidligere
  6-års backtest.
- **Negativ kontrol**: ren random-walk (ingen indbygget effekt nogen
  steder) kørt gennem HELE pipelinen for alle 16 varianter — INGEN blev
  fejlagtigt markeret "PROMISING". Dette er den vigtigste sikkerhedstjek
  givet at 16 varianter testes.
- **Positiv kontrol**: kunstigt indbygget, vedvarende momentum-effekt
  (fast per-aktie drift) kørt gennem hele pipelinen — korrekt opfyldte
  ALLE fire kriterier (inkl. 9/9 positive år med 2022 positivt, og
  OOS-retning der holder), og blev korrekt markeret "PROMISING" ved både
  månedlig OG ugentlig rebalancering samt med SMA200-filter påsat.
  Bund-decillen (konstrueret som vedvarende tabere) viste korrekt det
  modsatte fortegn.
- **Fuld `main()`-gennemløb** med mocket yfinance-backend (lille univers,
  kort historik) — ingen fejl i download/tilpasning/udskrift for nogen af
  de 16 varianter, inkl. "for lidt historik"-grenen og sammenfatnings-
  tabellen.

Ingen af disse tests brugte rigtige kurser — de bekræfter at KODEN gør
det den skal, ikke hvad svaret bliver på de rigtige 10 år.
