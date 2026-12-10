#!/usr/bin/env python3
"""
INSIDERKLYNGE-BACKTEST — rapport-kun. Rører IKKE engine.py, paper_trading.py
eller nogen live-fil. ETORO_DEMO forbliver "true" (bruges ikke af dette
script overhovedet — ingen ordrer, ingen eToro-kald). Kun netværk til SEC
EDGAR og yfinance, ingen handel.

Kører KUN med reel netværksadgang (GitHub Actions workflow_dispatch) — SEC
EDGAR og yfinance er begge blokeret i det sandbox-miljø hvor scriptet er
skrevet. Al logik herunder er valideret mod SYNTETISK data i dette miljø,
IKKE mod rigtig SEC-data, før dette blev pushet.

════════════════════════════════════════════════════════════════════════
FLAG: SEC-DATAKILDEN KUNNE IKKE VERIFICERES FRA DETTE MILJØ
════════════════════════════════════════════════════════════════════════
sec.gov er blokeret af netværksproxyen her, nøjagtig samme begrænsning som
har gjaldt for yfinance/builders.etoro.com tidligere i dette projekt. Et
WebSearch-opslag BEKRÆFTEDE at siden
https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets
findes og tilbyder kvartalsvise ZIP-filer ("form345") bygget af Form 3/4/5-
XML-data tilbage til 2006 Q1 — men den eksakte HTML-linkstruktur og de
eksakte kolonnenavne i tabellerne (SUBMISSION/REPORTINGOWNER/NONDERIV_TRANS
— standardnavne for dette SEC-datasæt, men ikke selv verificeret her) kunne
IKKE hentes (DNS/netværk blokeret for både WebFetch-agenten og dette
sandbox). Koden herunder er derfor skrevet DEFENSIVT i stedet for at gætte
blindt:
  - ZIP-links på indekssiden findes ved at PARSE siden regex-baseret (ikke
    en hårdkodet URL-skabelon), så den virker uanset den eksakte sti.
  - Kolonnenavne matches mod en liste af KANDIDAT-navne (case-insensitive)
    pr. logisk felt, ikke faste indekser/navne — rejser en klar, specifik
    fejl der nævner hvilke kandidater der blev prøvet og hvilke kolonner
    der reelt fandtes, hvis intet matcher.
Hvis det virkelige dataformat afviger fra disse antagelser, vil DEV-kørslen
(se nedenfor) fejle tydeligt i stedet for at producere forkerte tal — det
er en bevidst fail-loud-design, ikke en mangel.

════════════════════════════════════════════════════════════════════════
PRE-REGISTRERET FØR KØRSEL MOD RIGTIG DATA
════════════════════════════════════════════════════════════════════════

SIGNAL: kun transactionCode "P" (open-market køb) fra NONDERIV_TRANS-
tabellen (Form 4 Table I — almindelige aktier, IKKE derivater/optioner —
en pre-registreret afgrænsning, ikke tilpasset bagefter). "Netto køb > 0"
er OPERATIONELT DEFINERET som "mindst én kvalificerende P-kode-filing" —
fordi kun P-koder indgår i datasættet i første omgang (alle andre koder,
inkl. salg, er allerede udelukket), er der intet at netto mod, så dette
er den direkte konsekvens af instruktionen "brug kun ... Ekskluder alle
andre koder," ikke en selvstændig tolkning.

Variant A: >=3 DISTINKTE insidere (RPTOWNERCIK) med en kvalificerende
købsfiling inden for et 30-dages rullende vindue, der ender på en given
filing-dato. Variant B: samme, men >=2 insidere inden for 45 dage.
Signaldato = filing-datoen for den FØRSTE begivenhed hvor tærsklen nås
(ikke hver efterfølgende begivenhed). Maks ét signal pr. ticker pr. 90
dage — da cooldown (90) > begge vinduer (30/45), kan en tidligere klynges
købsfilinger aldrig stadig være "friske" (inden for vinduet) når cooldown
udløber, så der er ingen risiko for dobbelt-tælling af samme klynge.

MARKEDSVÆRDI PÅ SIGNALDATOEN: pris × udestående aktier, begge point-in-
time (ingen fremadskuende data). Udestående aktier: PRIMÆRT
`yfinance.Ticker(ticker).get_shares_full()` (en historisk tidsserie,
seneste værdi <= signaldato); FALDER TILBAGE til SEC's XBRL
companyconcept-API (`dei:EntityCommonStockSharesOutstanding`, nøjagtig
den "seneste filing før signaldatoen"-kilde instruktionen nævner — et
10-K/10-Q's forside rapporterer altid dette tal, og Form 4 selv gør det
IKKE, så Form 4 kan ikke være kilden her). Hvis BEGGE fejler: signalet
udelades og tælles separat (IKKE sammenblandet med "intet kursdata"-
tællingen, da manglende aktieantal ikke er den samme bias-mekanisme som
delisting).

ENTRY: åbningskurs FØRSTE handelsdag STRENGT EFTER signaldatoen. EXIT:
lukkekurs på den FØRSTE handelsdag PÅ ELLER EFTER (signaldato + 30
kalenderdage) — "30 kalenderdage (fast)" rammer ikke altid en
handelsdag, så dette er den konkrete, pre-registrerede regel for hvilken
dag der reelt bruges.

OMKOSTNINGER: 0,5% round-trip + 1,0% valuta = 1,5% FLADT PR. HANDEL (per
instruktionens eksplicitte ordlyd "Total 1,5% pr. handel" — modsat den
tidligere ETF-backtest, hvor valutaomkostningen var en ENGANGSudgift,
IKKE pr. handel; her er det modsatte eksplicit bedt om, så det
implementeres ordret, ikke efter samme skøn som sidst).

BENCHMARK: excess = aktieafkast − benchmarkafkast over IDENTISK entry-
/exit-vindue. Primær IWM, sekundær SPY, begge rapporteret.

UDVIKLING vs. HOLD-OUT (gennemtvunget i KODEN, ikke kun i kommentarer):
hele 2010-01-01→i dag hentes og klynge-detekteres i ÉN omgang (mere
effektivt end at køre SEC-download to gange), men HOLD-OUT-PERIODENS
(2020-01-01→) resultater beregnes og udskrives KUN hvis miljøvariablen
KOER_HOLDOUT er nøjagtigt "true" — ellers stopper scriptet efter
udviklingsperioden med en tydelig besked. Dette er en hård spærre i
koden, ikke en aftale om at vente.

BESLUTNINGSREGEL (fast FØR kørsel, pr. variant, PÅ HOLD-OUT): PASS kun
hvis ALLE er opfyldt:
  a) gns. excess return efter omkostninger >= +2,0% pr. 30-dages signal
     mod IWM
  b) klynge-robust t >= 3,0
  c) positiv excess i >= 60% af hold-out-kalenderårene
  d) >= 100 signaler i hold-out (ellers automatisk FAIL: "for lidt data")
Fejler en variant ÉT krav, er den lukket permanent — ingen gen-tuning.

════════════════════════════════════════════════════════════════════════
ANDRE EKSPLICITTE FLAG
════════════════════════════════════════════════════════════════════════
- Overlevelsesbias: tickere uden kursdata hos yfinance (delisted,
  opkøbt, fjernet) udelades og TÆLLES eksplicit — resultatet er derfor
  for optimistisk i det omfang disse ville have klaret sig dårligere.
- Separat talt (ikke "overlevelsesbias"): signaler hvor markedsværdi
  ikke kunne fastlægges point-in-time (begge kilder fejlede).
- Klynge-robuste SE retter tværsnits-korrelation (flere signaler samme
  dato), IKKE at én udvalgt aktie kan optræde i flere ikke-overlappende
  klynger over årene — det er tilsigtet (hver klynge er en selvstændig,
  tidsmæssigt separeret begivenhed, >=90 dage mellem signaler pr.
  ticker).
"""
import concurrent.futures
import json
import math
import os
import re
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone
from io import BytesIO

import numpy as np
import pandas as pd
import requests
import yfinance as yf

SEC_BASE = "https://www.sec.gov"
INSIDER_DATASETS_PAGE = f"{SEC_BASE}/data-research/sec-markets-data/insider-transactions-data-sets"
SEC_XBRL_BASE = "https://data.sec.gov/api/xbrl/companyconcept"

SEC_CONTACT_EMAIL = os.getenv("SEC_CONTACT_EMAIL") or "ai-aktie-raadgiver-research placeholder@example.com"
# NB: en manglende GitHub Secret giver en TOM STRENG i miljøvariablen (ikke "ikke sat"),
# så os.getenv(..., default) alene ville stille returnere "" — bekræftet som den reelle
# årsag til en 403 Forbidden fra SEC i den første rigtige dev-kørsel (tomt User-Agent-felt).
SEC_USER_AGENT = f"AI-Aktie-Raadgiver insider-cluster-research ({SEC_CONTACT_EMAIL})"
SEC_MIN_INTERVAL = 0.15  # ~6.7 req/sek — under SEC's 10/sek-grænse med margin

DEV_START, DEV_END = pd.Timestamp("2010-01-01"), pd.Timestamp("2019-12-31")
HOLDOUT_START = pd.Timestamp("2020-01-01")

MIN_MCAP_USD, MAX_MCAP_USD = 100e6, 2e9
HOLD_CALENDAR_DAYS = 30
COOLDOWN_DAYS = 90
COST_PCT_PER_TRADE = 0.015  # 0,5% round-trip + 1,0% valuta, FLADT PR. HANDEL — se docstring

VARIANTS = {
    "A_3insidere_30dage": {"min_insiders": 3, "window_days": 30},
    "B_2insidere_45dage": {"min_insiders": 2, "window_days": 45},
}

# Beslutningsregel (fast før kørsel mod rigtig data)
MIN_EXCESS_PCT = 2.0
MIN_T = 3.0
MIN_YEARS_POS_FRAC = 0.60
MIN_SIGNALS_HOLDOUT = 100


# ─────────────────────────────────────────────────────────────
# SEC EDGAR — rate-begrænset hentning + defensiv kolonne-matching
# ─────────────────────────────────────────────────────────────
_last_sec_request = [0.0]
_sec_rate_lock = threading.Lock()
# NB: lås om hele hent+opdater-sekvensen, nødvendig fordi forhentningen (prefetch_tickers)
# kalder _sec_get PARALLELT fra flere tråde (SEC XBRL-fallback) — uden lås kunne to tråde
# begge bestå "elapsed < SEC_MIN_INTERVAL"-tjekket og skyde samtidigt, hvilket ville
# overtræde SEC's 10 req/sek-grænse i bursts.


def _sec_get(url, **kwargs):
    with _sec_rate_lock:
        elapsed = time.time() - _last_sec_request[0]
        if elapsed < SEC_MIN_INTERVAL:
            time.sleep(SEC_MIN_INTERVAL - elapsed)
        headers = {"User-Agent": SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"}
        headers.update(kwargs.pop("headers", {}))
        r = requests.get(url, headers=headers, timeout=30, **kwargs)
        _last_sec_request[0] = time.time()
    r.raise_for_status()
    return r


def discover_quarterly_zip_links(start_year=2010):
    """Parser indekssiden for ZIP-links i stedet for at gætte en URL-skabelon — se FLAG i modul-docstring."""
    html = _sec_get(INSIDER_DATASETS_PAGE).text
    hrefs = re.findall(r'href="([^"]+\.zip)"', html, re.IGNORECASE)
    if not hrefs:
        raise RuntimeError(
            "Fandt INGEN .zip-links på SEC's indeksside — sidens HTML-struktur "
            "matcher ikke det forventede mønster. Se FLAG-sektionen i modul-"
            "docstringen. Åbn siden manuelt og ret discover_quarterly_zip_links()."
        )
    links = []
    for href in sorted(set(hrefs)):
        m = re.search(r"(20\d{2})", href)
        if not m:
            continue
        year = int(m.group(1))
        if year >= start_year:
            abs_url = href if href.startswith("http") else f"{SEC_BASE}{href}"
            links.append((year, abs_url))
    if not links:
        raise RuntimeError(
            f"Fandt {len(hrefs)} .zip-link(s) men ingen med et genkendeligt "
            f"årstal >= {start_year} i URL'en. Eksempel-hrefs: {hrefs[:5]}"
        )
    return links


def _match_col(columns, candidates, context):
    lower_map = {c.lower(): c for c in columns}
    for cand in candidates:
        if cand.lower() in lower_map:
            return lower_map[cand.lower()]
    raise KeyError(
        f"Ingen af kandidat-kolonnerne {candidates} fundet i {context}-tabellen. "
        f"Faktiske kolonner: {list(columns)}"
    )

SUBMISSION_CANDS = {
    "accession": ["ACCESSION_NUMBER", "ACCESSIONNUMBER"],
    "filing_date": ["FILING_DATE", "FILINGDATE"],
    "issuer_cik": ["ISSUERCIK", "ISSUER_CIK"],
    "issuer_name": ["ISSUERNAME", "ISSUER_NAME"],
    "issuer_ticker": ["ISSUERTRADINGSYMBOL", "ISSUER_TRADING_SYMBOL", "TICKER"],
    "document_type": ["DOCUMENT_TYPE", "DOCUMENTTYPE"],
}
REPORTINGOWNER_CANDS = {
    "accession": ["ACCESSION_NUMBER", "ACCESSIONNUMBER"],
    "owner_cik": ["RPTOWNERCIK", "RPTOWNER_CIK"],
    "owner_name": ["RPTOWNERNAME", "RPTOWNER_NAME"],
}
NONDERIV_CANDS = {
    "accession": ["ACCESSION_NUMBER", "ACCESSIONNUMBER"],
    "trans_code": ["TRANS_CODE", "TRANSCODE"],
    "trans_acquired_disp": ["TRANS_ACQUIRED_DISP_CD", "TRANSACQUIREDDISPCD"],
}


def _load_table(zf_obj, name_fragment, col_cands, context):
    name = next((n for n in zf_obj.namelist() if name_fragment.lower() in n.lower()), None)
    if name is None:
        raise KeyError(f"Ingen fil matchende '{name_fragment}' i ZIP'en. Filer i ZIP: {zf_obj.namelist()}")
    with zf_obj.open(name) as f:
        df = pd.read_csv(f, sep="\t", dtype=str, low_memory=False, on_bad_lines="skip")
    rename = {}
    for canonical, cands in col_cands.items():
        rename[_match_col(df.columns, cands, context)] = canonical
    return df.rename(columns=rename)[list(col_cands.keys())]


def download_and_parse_quarter(url):
    r = _sec_get(url)
    zf_obj = zipfile.ZipFile(BytesIO(r.content))
    sub = _load_table(zf_obj, "SUBMISSION", SUBMISSION_CANDS, "SUBMISSION")
    own = _load_table(zf_obj, "REPORTINGOWNER", REPORTINGOWNER_CANDS, "REPORTINGOWNER")
    trans = _load_table(zf_obj, "NONDERIV_TRANS", NONDERIV_CANDS, "NONDERIV_TRANS")

    sub = sub[sub["document_type"].astype(str).str.strip() == "4"]
    trans = trans[trans["trans_code"].astype(str).str.strip() == "P"]

    merged = trans.merge(sub, on="accession", how="inner").merge(own, on="accession", how="inner")
    merged["filing_date"] = pd.to_datetime(merged["filing_date"], errors="coerce")
    merged = merged.dropna(subset=["filing_date", "issuer_ticker", "owner_cik"])
    merged = merged[merged["issuer_ticker"].astype(str).str.strip() != ""]
    return merged[["filing_date", "issuer_cik", "issuer_ticker", "issuer_name", "owner_cik"]]


def build_raw_purchase_dataset(start_year=2010):
    links = discover_quarterly_zip_links(start_year)
    frames = []
    for i, (year, url) in enumerate(links, 1):
        print(f"[{i}/{len(links)}] henter {url}...", flush=True)
        try:
            frames.append(download_and_parse_quarter(url))
        except Exception as e:
            print(f"  FEJL ved {url}: {e}")
    if not frames:
        raise RuntimeError("Ingen kvartaler blev hentet/parset — se fejl ovenfor.")
    return pd.concat(frames, ignore_index=True).drop_duplicates()


# ─────────────────────────────────────────────────────────────
# KLYNGE-DETEKTION — ren, testbar, ingen netværkskald
# ─────────────────────────────────────────────────────────────
def detect_signals_for_ticker(events, min_insiders, window_days, cooldown_days=COOLDOWN_DAYS):
    """events: liste af (filing_date: pd.Timestamp, owner_cik), SORTERET efter filing_date."""
    signals = []
    last_signal_date = None
    window_start = 0
    for i in range(len(events)):
        current_date = events[i][0]
        while events[window_start][0] < current_date - pd.Timedelta(days=window_days):
            window_start += 1
        if last_signal_date is not None and (current_date - last_signal_date).days < cooldown_days:
            continue
        distinct_owners = {events[j][1] for j in range(window_start, i + 1)}
        if len(distinct_owners) >= min_insiders:
            signals.append(current_date)
            last_signal_date = current_date
    return signals


def detect_all_signals(purchases_df, min_insiders, window_days):
    out = []
    for ticker, grp in purchases_df.groupby("issuer_ticker"):
        grp = grp.sort_values("filing_date")
        events = list(zip(grp["filing_date"], grp["owner_cik"]))
        issuer_cik = grp["issuer_cik"].iloc[0]
        for sig_date in detect_signals_for_ticker(events, min_insiders, window_days):
            out.append({"ticker": ticker, "issuer_cik": issuer_cik, "signal_date": sig_date})
    return pd.DataFrame(out)


# ─────────────────────────────────────────────────────────────
# MARKEDSVÆRDI PÅ SIGNALDATOEN — primær yfinance, fallback SEC XBRL
# ─────────────────────────────────────────────────────────────
_shares_cache = {}


def _yf_shares_outstanding_at(ticker, date):
    if ticker not in _shares_cache:
        try:
            s = yf.Ticker(ticker).get_shares_full(start="2008-01-01", end=None)
            if s is not None and getattr(s.index, "tz", None) is not None:
                s.index = s.index.tz_localize(None)
            _shares_cache[ticker] = s
        except Exception:
            _shares_cache[ticker] = None
    s = _shares_cache[ticker]
    if s is None or len(s) == 0:
        return None
    eligible = s[s.index <= date]
    if eligible.empty:
        return None
    return float(eligible.iloc[-1])


_xbrl_cache = {}  # cik -> flad liste af facts (hentes ÉN gang pr. CIK, filtreres pr. dato lokalt)


def _sec_xbrl_shares_outstanding_at(cik, date):
    cik_key = int(cik)
    if cik_key not in _xbrl_cache:
        try:
            cik_padded = str(cik_key).zfill(10)
            url = f"{SEC_XBRL_BASE}/CIK{cik_padded}/dei/EntityCommonStockSharesOutstanding.json"
            data = _sec_get(url).json()
            facts = []
            for unit_facts in data.get("units", {}).values():
                facts.extend(unit_facts)
            _xbrl_cache[cik_key] = facts
        except Exception:
            _xbrl_cache[cik_key] = []
    best_val, best_end = None, None
    for fact in _xbrl_cache[cik_key]:
        end = fact.get("end")
        if not end:
            continue
        end_date = pd.Timestamp(end)
        if end_date <= date and (best_end is None or end_date > best_end):
            best_end, best_val = end_date, fact.get("val")
    return float(best_val) if best_val is not None else None


def shares_outstanding_at(ticker, cik, date):
    val = _yf_shares_outstanding_at(ticker, date)
    if val is not None and val > 0:
        return val, "yfinance"
    val = _sec_xbrl_shares_outstanding_at(cik, date)
    if val is not None and val > 0:
        return val, "sec_xbrl"
    return None, None


_price_cache = {}


def _price_history(ticker, log_errors=False):
    if ticker not in _price_cache:
        try:
            h = yf.Ticker(ticker).history(period="max", auto_adjust=False)
            if not h.empty and getattr(h.index, "tz", None) is not None:
                h.index = h.index.tz_localize(None)
            _price_cache[ticker] = h if not h.empty else None
        except Exception as e:
            if log_errors:
                print(f"  FEJL ved kurshentning for {ticker}: {type(e).__name__}: {e}")
            _price_cache[ticker] = None
    return _price_cache[ticker]


def fetch_benchmark_with_retries(ticker, attempts=3, delay_sec=5):
    """Benchmark-tickere (IWM/SPY) er KRITISKE — ALLE records' excess-return afhænger af
    dem, i modsætning til almindelige kandidat-tickere hvor nogle fejl er FORVENTEDE og
    allerede talt via udelukkelses-tællerne. Den femte rigtige kørsel viste at IWM og SPY
    begge fejlede HELT STILLE (ingen "possibly delisted", ingen fejlmeddelelse overhovedet
    — _price_history's brede except Exception slugte den rigtige fejl) — og de var de
    SIDSTE 2 af 9110 tickere i forhentningslisten, efter ~40 minutters sammenhængende
    parallel belastning af Yahoo's endpoint. Hentes derfor FØRST, sekventielt, uden for
    den store parallelle byrde, med retries og synlig fejl-logging."""
    for attempt in range(1, attempts + 1):
        _price_cache.pop(ticker, None)  # tvungent gen-forsøg, ikke bare læs en tom cache
        h = _price_history(ticker, log_errors=True)
        if h is not None:
            return h
        if attempt < attempts:
            print(f"  Forsøg {attempt}/{attempts} for {ticker} fejlede, forsøger igen om {delay_sec}s...")
            time.sleep(delay_sec)
    return None


def price_at_or_before(ticker, date):
    h = _price_history(ticker)
    if h is None:
        return None
    eligible = h[h.index <= date]
    if eligible.empty:
        return None
    return float(eligible["Close"].iloc[-1])


def entry_exit_prices(ticker, signal_date):
    h = _price_history(ticker)
    if h is None:
        return None
    after = h[h.index > signal_date]
    if after.empty:
        return None
    entry_date = after.index[0]
    entry_price = float(after["Open"].iloc[0])

    exit_cutoff = signal_date + pd.Timedelta(days=HOLD_CALENDAR_DAYS)
    exit_eligible = h[h.index >= exit_cutoff]
    if exit_eligible.empty:
        return None
    exit_date = exit_eligible.index[0]
    exit_price = float(exit_eligible["Close"].iloc[0])
    return entry_date, entry_price, exit_date, exit_price


# ─────────────────────────────────────────────────────────────
# PARALLEL FORHENTNING — RETTET efter første rigtige kørsel (se commit-besked)
# ─────────────────────────────────────────────────────────────
# Den første rigtige kørsel mod ægte SEC-data viste at SEC-delen (403-fix) virkede
# fint (alle 67 kvartaler hentet på <2 minutter), men blev AFBRUDT af 120-min-
# jobtimeout under den SEKVENTIELLE per-ticker yfinance-hentning: 2 timer nåede
# kun alfabetisk til "SC*", bl.a. fordi yfinance's "possibly delisted"-fejl hver
# tager flere sekunder (intern retry/backoff), og hele SEC Form-4-universet
# (ufiltreret på markedsværdi FØR denne hentning) indeholder tusinder af
# distinkte tickere. Rettelsen er at hente kurshistorik + udestående aktier
# PARALLELT (I/O-bundet arbejde — GIL frigives under netværkskald) i stedet for
# sekventielt, med fremdrifts-logging så en evt. fortsat langsom kørsel er
# diagnosticerbar i stedet for stille i 2 timer. _price_cache/_shares_cache
# har DISTINKTE nøgler pr. ticker — ingen race condition ved samtidig skrivning.
def _warm_ticker_cache(ticker, cik):
    _price_history(ticker)
    if cik is not None:
        now = pd.Timestamp.now()
        val = _yf_shares_outstanding_at(ticker, now)
        if val is None or val <= 0:
            _sec_xbrl_shares_outstanding_at(cik, now)
    return ticker


def prefetch_tickers(ticker_cik_pairs, max_workers=12):
    to_fetch = [(t, c) for t, c in ticker_cik_pairs if t not in _price_cache]
    total = len(to_fetch)
    if total == 0:
        print("  (alle tickere allerede i cache, ingen forhentning nødvendig)")
        return
    start = time.time()
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_warm_ticker_cache, t, c) for t, c in to_fetch]
        for fut in concurrent.futures.as_completed(futures):
            fut.result()  # lad en uventet fejl boble op i stedet for at forsvinde stille
            done += 1
            if done % 50 == 0 or done == total:
                elapsed = time.time() - start
                rate = done / elapsed if elapsed > 0 else 0.0
                print(f"  ...forhentet {done}/{total} tickere ({elapsed:.0f}s, {rate:.1f}/s)")


# ─────────────────────────────────────────────────────────────
# KLYNGE-ROBUST SE (CR1-sandwich) — samme implementering som tidligere scripts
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
    somme = sum((resid[cluster_ids == c].sum()) ** 2 for c in uniq)
    korrektion = (g / (g - 1)) * ((n - 1) / (n - 2))
    return mean, math.sqrt(korrektion * somme / (n * n)), g, n


# ─────────────────────────────────────────────────────────────
# OPBYGNING AF ENKELTE SIGNALER (markedsværdi-filter + entry/exit + omkostning)
# ─────────────────────────────────────────────────────────────
def _periode_for(sig_date):
    """DIAGNOSTIK — tagger kun hvilken periode en kandidat-dato falder i, for at vise
    HVOR frafaldet sker (f.eks. om det koncentreres i udviklingsperioden). Rører intet
    ved selve beslutningsreglen eller hvilke rækker der inkluderes/udelukkes."""
    if DEV_START <= sig_date <= DEV_END:
        return "dev"
    if sig_date >= HOLDOUT_START:
        return "holdout"
    return "andet"


def build_signal_records(candidate_signals, debug_sample_periode=None, debug_sample_n=3):
    """debug_sample_periode: midlertidig diagnostik — hvis sat til "dev" (eller "holdout"),
    gemmes op til debug_sample_n eksempel-rækker fra den periode med RÅ benchmark-felter
    (entry/exit-dato, IWM/SPY-priser, afledt return), så et uventet None-resultat i
    analyze_period kan undersøges konkret i stedet for at gætte. Ændrer intet ved hvilke
    rækker der indgår i records eller hvordan de beregnes."""
    rows = []
    debug_samples = []
    excluded_no_mcap = 0
    excluded_outside_band = 0
    excluded_no_price = 0
    per_periode = {"dev": {"kandidater": 0, "no_mcap": 0, "outside_band": 0, "no_price": 0, "ok": 0},
                   "holdout": {"kandidater": 0, "no_mcap": 0, "outside_band": 0, "no_price": 0, "ok": 0},
                   "andet": {"kandidater": 0, "no_mcap": 0, "outside_band": 0, "no_price": 0, "ok": 0}}
    total = len(candidate_signals)
    start = time.time()

    for i, (_, row) in enumerate(candidate_signals.iterrows(), start=1):
        if i % 2000 == 0 or i == total:
            print(f"  ...behandlet {i}/{total} kandidat-signaler ({time.time() - start:.0f}s)")
        ticker, cik, sig_date = row["ticker"], row["issuer_cik"], row["signal_date"]
        periode = _periode_for(sig_date)
        per_periode[periode]["kandidater"] += 1

        price_for_mcap = price_at_or_before(ticker, sig_date)
        shares, shares_source = shares_outstanding_at(ticker, cik, sig_date)
        if price_for_mcap is None or shares is None:
            excluded_no_mcap += 1
            per_periode[periode]["no_mcap"] += 1
            continue
        mcap = price_for_mcap * shares
        if not (MIN_MCAP_USD <= mcap <= MAX_MCAP_USD):
            excluded_outside_band += 1
            per_periode[periode]["outside_band"] += 1
            continue

        ee = entry_exit_prices(ticker, sig_date)
        if ee is None:
            excluded_no_price += 1
            per_periode[periode]["no_price"] += 1
            continue
        entry_date, entry_price, exit_date, exit_price = ee
        if entry_price <= 0:
            excluded_no_price += 1
            per_periode[periode]["no_price"] += 1
            continue
        per_periode[periode]["ok"] += 1

        raw_return = exit_price / entry_price - 1.0
        net_return = raw_return - COST_PCT_PER_TRADE

        iwm_px_entry, iwm_px_exit = price_at_or_before("IWM", entry_date), price_at_or_before("IWM", exit_date)
        spy_px_entry, spy_px_exit = price_at_or_before("SPY", entry_date), price_at_or_before("SPY", exit_date)
        iwm_ret = (iwm_px_exit / iwm_px_entry - 1.0) if iwm_px_entry and iwm_px_exit else None
        spy_ret = (spy_px_exit / spy_px_entry - 1.0) if spy_px_entry and spy_px_exit else None

        if periode == debug_sample_periode and len(debug_samples) < debug_sample_n:
            debug_samples.append({
                "ticker": ticker, "signal_date": sig_date, "entry_date": entry_date, "exit_date": exit_date,
                "entry_price": entry_price, "exit_price": exit_price,
                "iwm_px_entry": iwm_px_entry, "iwm_px_exit": iwm_px_exit, "iwm_ret": iwm_ret,
                "spy_px_entry": spy_px_entry, "spy_px_exit": spy_px_exit, "spy_ret": spy_ret,
            })

        rows.append({
            "ticker": ticker, "signal_date": sig_date, "market_cap_usd": mcap,
            "shares_source": shares_source, "entry_date": entry_date, "exit_date": exit_date,
            "raw_return": raw_return, "net_return": net_return,
            "net_excess_iwm": (net_return - iwm_ret) if iwm_ret is not None else None,
            "net_excess_spy": (net_return - spy_ret) if spy_ret is not None else None,
        })

    return pd.DataFrame(rows), {
        "excluded_no_market_cap": excluded_no_mcap,
        "excluded_outside_mcap_band": excluded_outside_band,
        "excluded_no_price_data_survivorship": excluded_no_price,
        "per_periode_diagnostik": per_periode,
        "debug_samples": debug_samples,
    }


# ─────────────────────────────────────────────────────────────
# ANALYSE + BESLUTNINGSREGEL
# ─────────────────────────────────────────────────────────────
def analyze_period(signals_df, benchmark_col):
    df = signals_df.dropna(subset=[benchmark_col])
    if len(df) == 0:
        return None

    vals = df[benchmark_col].values
    dates = df["signal_date"].values
    mean, se, g, n = cluster_robust_mean_se(vals, dates)
    t_stat = mean / se if se and not math.isnan(se) and se > 0 else float("nan")

    years = pd.DatetimeIndex(df["signal_date"]).year
    per_year = {int(y): round(float(vals[years == y].mean()) * 100, 3) for y in sorted(set(years))}
    years_positive = sum(1 for v in per_year.values() if v > 0)
    frac_positive = years_positive / len(per_year) if per_year else 0.0

    hit_rate = float((vals > 0).mean()) * 100

    rule_a = (mean * 100) >= MIN_EXCESS_PCT
    rule_b = (not math.isnan(t_stat)) and t_stat >= MIN_T
    rule_c = frac_positive >= MIN_YEARS_POS_FRAC
    rule_d = n >= MIN_SIGNALS_HOLDOUT
    passed = rule_a and rule_b and rule_c and rule_d

    return {
        "n": n, "n_clusters": g, "mean_excess_pct": round(mean * 100, 3),
        "se_pct": round(se * 100, 3) if not math.isnan(se) else None,
        "t_stat": round(t_stat, 2) if not math.isnan(t_stat) else None,
        "hit_rate_pct": round(hit_rate, 1), "per_year_pct": per_year,
        "years_positive": years_positive, "years_total": len(per_year),
        "frac_positive": round(frac_positive, 2),
        "rule_a": rule_a, "rule_b": rule_b, "rule_c": rule_c, "rule_d": rule_d,
        "PASS": passed,
    }


# ─────────────────────────────────────────────────────────────
# NO-LOOKAHEAD SELVTEST (på syntetiske data, se modul-docstring)
# ─────────────────────────────────────────────────────────────
def verify_no_lookahead_clustering():
    events = [
        (pd.Timestamp("2015-01-01"), "A"), (pd.Timestamp("2015-01-10"), "B"),
        (pd.Timestamp("2015-01-20"), "C"), (pd.Timestamp("2015-06-01"), "D"),
    ]
    before = detect_signals_for_ticker(events, min_insiders=3, window_days=30)
    # Erstat KUN den fremtidige begivenhed D (efter den klynge-fuldførende C) med en
    # tydeligt anderledes fremtidig begivenhed — bevarer sorteret orden (stadig sidst).
    corrupted = events[:3] + [(pd.Timestamp("2099-01-01"), "ZZZ_CORRUPTED_FUTURE")]
    after = detect_signals_for_ticker(corrupted, min_insiders=3, window_days=30)
    if before != after:
        raise AssertionError("LOOKAHEAD fundet i klynge-detektion: ændring af en fremtidig begivenhed ændrede et tidligere signal!")


def main():
    print("Insiderklynge-backtest — SEC EDGAR Form 4 + yfinance.")
    print(f"SEC User-Agent: {SEC_USER_AGENT}")

    print("\nNo-lookahead selvtest (klynge-detektion)...")
    verify_no_lookahead_clustering()
    print("No-lookahead selvtest bestået.")

    print("\nHenter rå P-kode-købsfilinger fra SEC EDGAR (2010→i dag)...")
    raw = build_raw_purchase_dataset(start_year=2010)
    print(f"Rå P-kode-filinger: {len(raw)} rækker, {raw['issuer_ticker'].nunique()} unikke tickere")

    print("\nDetekterer kandidat-klynger (begge varianter, ren pandas, intet netværk)...")
    candidates_by_variant = {}
    ticker_cik_map = {}
    for variant_navn, params in VARIANTS.items():
        candidates = detect_all_signals(raw, params["min_insiders"], params["window_days"])
        candidates_by_variant[variant_navn] = candidates
        if len(candidates):
            for _, r in candidates[["ticker", "issuer_cik"]].drop_duplicates().iterrows():
                ticker_cik_map[r["ticker"]] = r["issuer_cik"]
        print(f"  {variant_navn}: {len(candidates)} kandidat-klynger, "
              f"{candidates['ticker'].nunique() if len(candidates) else 0} unikke tickere")

    print("\nHenter benchmark-kurshistorik (IWM, SPY) FØRST, sekventielt med retries — "
          "se fetch_benchmark_with_retries' docstring for hvorfor.")
    for bm in ("IWM", "SPY"):
        fetch_benchmark_with_retries(bm)

    pairs = [(t, c) for t, c in ticker_cik_map.items()]
    print(f"\nForhenter kurs + udestående aktier PARALLELT for {len(pairs)} unikke kandidat-tickere...")
    prefetch_tickers(pairs)

    for bm in ("IWM", "SPY"):
        h = _price_cache.get(bm)
        if h is None:
            print(f"BENCHMARK-DIAGNOSTIK: {bm} kurshistorik er None (hentning fejlede helt)")
        else:
            print(f"BENCHMARK-DIAGNOSTIK: {bm} kurshistorik dækker {h.index.min()} -> {h.index.max()} "
                  f"({len(h)} rækker)")

    alle_resultater = {}
    for variant_navn, params in VARIANTS.items():
        print(f"\n{'='*90}\nVARIANT {variant_navn}: >= {params['min_insiders']} insidere / {params['window_days']} dage\n{'='*90}")
        candidates = candidates_by_variant[variant_navn]
        print(f"Kandidat-klynger (før markedsværdi-filter): {len(candidates)}")

        records, exclusions = build_signal_records(candidates, debug_sample_periode="dev")
        for s in exclusions["debug_samples"]:
            print(f"  DEBUG-EKSEMPEL (dev): {s}")
        print(f"Udeladt — ingen point-in-time markedsværdi kunne fastlægges: {exclusions['excluded_no_market_cap']}")
        print(f"Udeladt — markedsværdi uden for $100M-$2B-bånd: {exclusions['excluded_outside_mcap_band']}")
        print(f"Udeladt — INTET kursdata (OVERLEVELSESBIAS, resultatet er for optimistisk i dette omfang): "
              f"{exclusions['excluded_no_price_data_survivorship']}")
        print(f"Signaler med fuld markedsværdi+kursdata: {len(records)}")
        print("  DIAGNOSTIK pr. periode (viser HVOR frafaldet sker, ændrer intet ved reglerne):")
        for p_navn, p_stats in exclusions["per_periode_diagnostik"].items():
            if p_stats["kandidater"] > 0:
                print(f"    {p_navn}: {p_stats['kandidater']} kandidater -> "
                      f"ingen markedsværdi={p_stats['no_mcap']}, uden for bånd={p_stats['outside_band']}, "
                      f"intet kursdata={p_stats['no_price']}, OK={p_stats['ok']}")

        dev = records[(records["signal_date"] >= DEV_START) & (records["signal_date"] <= DEV_END)] if len(records) else records
        holdout = records[records["signal_date"] >= HOLDOUT_START] if len(records) else records

        print(f"\n--- UDVIKLINGSPERIODE (2010-2019), sanity only, IKKE besluttende ---")
        for bench, col in [("IWM", "net_excess_iwm"), ("SPY", "net_excess_spy")]:
            stats = analyze_period(dev, col)
            print(f"  vs {bench}: {stats}")

        if os.getenv("KOER_HOLDOUT", "").strip().lower() != "true":
            print(f"\n*** HOLD-OUT SPRINGES OVER (KOER_HOLDOUT != 'true') — sæt workflow-input "
                  f"koer_holdout=true for at køre den, KUN ÉN GANG, efter dev er godkendt. ***")
            alle_resultater[variant_navn] = {"dev_only": True}
            continue

        print(f"\n--- HOLD-OUT (2020→i dag) — BESLUTTENDE, kørt ÉN gang ---")
        holdout_resultater = {}
        for bench, col in [("IWM", "net_excess_iwm"), ("SPY", "net_excess_spy")]:
            stats = analyze_period(holdout, col)
            print(f"  vs {bench}: {stats}")
            holdout_resultater[bench] = stats
        primary = holdout_resultater["IWM"]
        verdict = "PASS" if primary and primary["PASS"] else "FAIL"
        print(f"\n  >>> {variant_navn}: {verdict} (primær benchmark IWM, beslutningsregel) <<<")
        alle_resultater[variant_navn] = {"dev_only": False, "holdout": holdout_resultater, "verdict": verdict}

    print(f"\n\n{'='*90}\nSAMLET KONKLUSION\n{'='*90}")
    for navn, res in alle_resultater.items():
        if res.get("dev_only"):
            print(f"{navn}: hold-out ikke kørt endnu")
        else:
            print(f"{navn}: {res['verdict']}")


if __name__ == "__main__":
    main()
