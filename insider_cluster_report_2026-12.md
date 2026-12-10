# Insiderklynge-backtest — pre-registrering og metode

**Status: skrevet og pushet FØR scriptet er kørt mod rigtig data.** De
faktiske tal lander i `insider_cluster_report_2026-12.txt`, committet af
`.github/workflows/insider_cluster_backtest.yml` ved manuel kørsel.
Ingen ændringer i `engine.py`, `paper_trading.py` eller nogen live-fil.
`ETORO_DEMO` forbliver "true" — dette script kalder aldrig eToro
overhovedet, kun SEC EDGAR og yfinance, og lægger ingen ordrer.

## Vigtigt forbehold: SEC-datakilden er IKKE verificeret fra dette miljø

sec.gov er blokeret af netværksproxyen i det sandbox hvor scriptet er
skrevet — samme begrænsning som har gjaldt yfinance og eToros docs
tidligere i dette projekt. Et WebSearch-opslag bekræftede at siden
`sec.gov/data-research/sec-markets-data/insider-transactions-data-sets`
findes og tilbyder kvartalsvise ZIP-filer ("form345") bygget af Form
3/4/5-data tilbage til 2006 Q1 — men den eksakte HTML-linkstruktur og de
eksakte kolonnenavne i tabellerne kunne IKKE hentes og bekræftes (hverken
af mig direkte eller af en web-fetch-agent, som fik `ENOTFOUND` på
`www.sec.gov`).

Koden er derfor skrevet DEFENSIVT:
- ZIP-links findes ved at **parse indekssidens HTML** med et regex efter
  `.zip`-links, ikke en hårdkodet URL-skabelon.
- Kolonnenavne matches mod **kandidat-lister** (case-insensitive) pr.
  logisk felt (fx `ACCESSION_NUMBER`/`ACCESSIONNUMBER` for samme felt),
  ikke faste navne/indekser.
- Enhver uoverensstemmelse giver en **klar, specifik fejl** der nævner
  præcis hvilke kandidater der blev prøvet og hvilke kolonner der reelt
  fandtes — IKKE et stille forkert resultat.

Konsekvens: **DEV-kørslen kan fejle ved første forsøg**, hvis det
virkelige dataformat afviger fra disse veldokumenterede, men uverificerede
antagelser. Det er forventet og acceptabelt for denne opgave — bedre end
at gætte blindt og risikere forkerte tal. Alt andet (klynge-logik,
markedsværdi-fallback, omkostnings-/excess-beregning, statistik,
beslutningsregel) er fuldt valideret mod syntetisk data, se nedenfor.

## Signal og univers (fast før kørsel)

- **Kun transactionCode "P"** (open-market køb), fra Form 4's
  NONDERIV_TRANS-tabel (almindelige aktier, ikke derivater — en
  pre-registreret afgrænsning). "Netto køb > 0" er operationelt defineret
  som "mindst én kvalificerende P-kode-filing," fordi alle andre koder
  allerede er udelukket — der er intet at netto mod inden for dette
  datasæt.
- **Variant A**: >=3 distinkte insidere (RPTOWNERCIK) inden for et
  30-dages rullende vindue. **Variant B**: >=2 distinkte insidere inden
  for 45 dage. Signaldato = filing-datoen for den FØRSTE begivenhed hvor
  tærsklen nås. Maks ét signal pr. ticker pr. 90 dage (cooldown > begge
  vinduer, så ingen risiko for at samme klynge tælles to gange).
- **Markedsværdi på signaldatoen**: pris × udestående aktier, begge
  point-in-time. Udestående aktier: primært `yfinance.get_shares_full()`
  (tidsserie, seneste værdi <= signaldato); falder tilbage til SEC's
  XBRL companyconcept-API (`dei:EntityCommonStockSharesOutstanding`) — den
  konkrete kilde bag "seneste filing før signaldatoen," da Form 4 selv
  ikke rapporterer virksomhedens samlede aktieantal. Fejler begge: signalet
  udelades og tælles SEPARAT fra overlevelsesbias-tællingen.
- **Entry**: åbningskurs første handelsdag STRENGT efter signaldatoen.
  **Exit**: lukkekurs første handelsdag PÅ ELLER EFTER (signaldato + 30
  kalenderdage) — den konkrete regel for hvornår "30 kalenderdage" ikke
  rammer en handelsdag.
- **Omkostning**: 1,5% FLADT PR. HANDEL (0,5% round-trip + 1,0% valuta)
  — modsat den tidligere ETF-backtest er valutaomkostningen HER
  eksplicit bedt om pr. handel, ikke som en engangsudgift, så den
  implementeres sådan, ordret.
- **Benchmark**: excess = aktieafkast − benchmarkafkast over identisk
  entry-/exit-vindue. Primær IWM, sekundær SPY.

## Udvikling vs. hold-out — gennemtvunget i KODEN

Hele perioden (2010→i dag) hentes og klynge-detekteres i én omgang, men
**hold-out-periodens (2020→) resultater beregnes og udskrives KUN hvis
miljøvariablen `KOER_HOLDOUT` er nøjagtigt strengen `"true"`** —
GitHub Actions-workflowen eksponerer dette som et `workflow_dispatch`-
valg med standardværdi `"false"`. Uden det, stopper scriptet efter
udviklingsperioden med en tydelig besked. Dette er en hård spærre i
koden (verificeret ved test, se nedenfor), ikke kun en aftale om at
vente.

## Beslutningsregel (fast før kørsel, pr. variant, PÅ HOLD-OUT)

PASS kun hvis ALLE er opfyldt:
- **(a)** gns. excess return efter omkostninger >= +2,0% pr. 30-dages
  signal mod IWM
- **(b)** klynge-robust t >= 3,0
- **(c)** positiv excess i >= 60% af hold-out-kalenderårene
- **(d)** >= 100 signaler i hold-out (ellers automatisk FAIL: "for lidt
  data")

Fejler en variant ét krav, er den lukket permanent — ingen gen-tuning,
ingen ekstra varianter, ingen omfortolkning bagefter.

## Validering udført i dette sandbox-miljø (INGEN netværksadgang her)

- **Klynge-detektion** (to-pointer rullende vindue): håndtestet mod 7
  konstruerede scenarier — korrekt antal distinkte insidere udløser
  korrekt, samme insider der køber flere gange tæller IKKE som flere
  distinkte, en køber uden for vinduet tæller ikke, cooldown forhindrer
  dobbelt-signaler fra samme klynge, to ÆGTE separate klynger >90 dage
  fra hinanden udløser begge, variant B's 2-insidere/45-dage-logik
  bekræftet separat.
- **No-lookahead-selvtest**: indbygget i scriptet selv (`verify_no_lookahead_clustering`)
  — bekræftet at den passerer på korrekt kode OG at den rent faktisk
  FANGER en injiceret lookahead-fejl (en detektor hvis tidligere
  afgørelse afhænger af en specifik fremtidig begivenheds identitet).
  **En reel fejl i selve denne selvtest-funktion blev fundet og rettet
  under test** (en slice-fejl gjorde "korruptionen" til en no-op) —
  nævnes eksplicit for gennemsigtighed.
- **Markedsværdi-fallback-kæden**: yfinance-primær, SEC XBRL-fallback,
  og "begge fejler → None"-stien alle bekræftet separat, inkl. at
  værdien korrekt er den SIDSTE tilgængelige <= signaldatoen, ikke en
  senere.
- **Entry/exit-priser**: bekræftet entry STRENGT efter signaldato, exit
  PÅ/EFTER +30 kalenderdage, og korrekt `None` (ikke en krasch) når der
  ikke er nok fremadrettet kurshistorik.
- **Udelukkelses-tælling**: bekræftet at "uden for markedsværdi-bånd,"
  "ingen point-in-time markedsværdi" og "intet kursdata
  (OVERLEVELSESBIAS)" er TRE SEPARATE tællinger, ikke slået sammen —
  kun den sidste er den bias instruktionen specifikt efterspørger.
- **Klynge-robust SE**: samme validerede CR1-sandwich-implementering som
  de tidligere tre backtests.
- **Negativ kontrol**: ren støj omkring nul excess — bekræftet IKKE
  PASS.
- **Positiv kontrol**: kraftig, vedvarende excess-effekt over 10
  syntetiske år, >100 signaler — bekræftet PASS på alle fire krav, OG
  bekræftet at <100 signaler automatisk fejler krav (d) UANSET hvor gode
  de øvrige tal ser ud (testet direkte, ikke kun antaget).
- **Dev/hold-out-spærren**: bekræftet ved et fuldt `main()`-gennemløb
  (mocket SEC/yfinance) at `KOER_HOLDOUT` ikke sat → hold-out-sektionen
  slet ikke beregnes/udskrives; `KOER_HOLDOUT=true` → den gør; en
  vilkårlig anden værdi (fx "yes please") → springes STADIG over (krævet
  eksakt match, ikke en løs "truthy"-fortolkning).

Ingen af disse tests brugte rigtig SEC- eller kursdata — de bekræfter at
KODEN gør det den skal, ikke hvad svaret bliver på de rigtige 16 år.

## Næste skridt (uden for dette script)

1. Trigger workflowen med `koer_holdout=false` — kun udviklingsperioden.
2. Hvis den fejler pga. SEC-dataformatet (se forbeholdet ovenfor), rettes
   koden ud fra den konkrete fejlmeddelelse, og dev køres igen.
3. Når dev ser rimelig ud, og KUN da, trigges workflowen ÉN gang med
   `koer_holdout=true`.
