#!/usr/bin/env python3
"""
Automatisk paper-trading på eToro-DEMO-kontoen — INGEN menneskelig
bekræftelse, i modsætning til discord_bot_check.py's 'købt X' → 'ja'-flow.

Formål (brugerens eget forslag): lad systemet selv handle i demo, hvor det
ikke koster noget, og mål nettoafkast efter omkostninger mod SPY over en
periode — FØR der snakkes om rigtige penge.

HÅRD SPÆRRE — strengere end etoro_client.py's egen "fail-closed-til-demo"
(som accepterer alt andet end den præcise streng "false"). Her kræves et
EKSPLICIT "true", fordi der ingen menneskelig bekræftelse er i dette
automatiske spor: guard_paper_mode_tilladt() afviser alt der ikke er
nøjagtigt strengen "true" (case-insensitive), inkl. en tom/ikke-sat
variabel. Det er med vilje omvendt af etoro_client's standard.

RØRER IKKE 'live'-handelsstierne:
  - engine.udfoer_etoro_koeb() / engine.registrer_koeb() / aktive_handler.json
    / portfolio.json — ingen af dem kaldes eller ændres herfra.
  - discord_bot_check.py's bekræftelsesflow — uændret, kører stadig uafhængigt
    af dette script for 'købt X'/'ja'.
  - etoro_client.py — ingen ændringer; kun placer_markedsordre() genbruges
    (allerede demo-gated internt via ETORO_DEMO_MODE/_ORDER_STI).

Paper-handler føres i et HELT separat bogholderi: data/paper_trades.json.
Position-størrelsen er FAST (PAPER_POSITION_SIZE_USD), IKKE den Kelly-/
score-baserede beregn_position() som den rigtige handelssti bruger — det
er bevidst, for at isolere "virker signalerne overhovedet" fra
positionsstørrelses-logik.

KENDT BEGRÆNSNING ved exit-håndtering: eToro's egen udførelse af stop-loss/
take-profit på den rigtige demo-position kan IKKE bekræftes herfra (se
etoro_client.hent_positioner() — intet verificeret positions-endpoint
fundet). Dette scripts ledger "lukker" derfor en paper-handel UAFHÆNGIGT,
baseret på egen kurstjek mod stop_loss/target (samme idé som en
backtest-simulering) — ikke en bekræftet luk-ordre sendt til eToro. Den
rigtige demo-position kan derfor i praksis blive stående "åben" hos eToro
efter at vores ledger har markeret den lukket. Det er uden konsekvens for
rigtige penge (det er en demo-konto), men betyder at nettoafkastet herfra
måler "ville signal+SL/TP have virket", ikke eToro-demokontoens eget P&L-tal.
"""
import os
import json
from datetime import datetime, timezone

import requests

import engine
import etoro_client

PAPER_TRADES_FILE = os.path.join(engine.DATA_DIR, "paper_trades.json")

PAPER_START_BALANCE_USD = 1000.0   # fast virtuel startkapital for paper-ledgeren, uafhængig af den rigtige demo-kontos saldo
PAPER_POSITION_SIZE_USD = 100.0    # fast positionsstørrelse pr. handel (ikke Kelly/score-baseret)
PAPER_MAKS_NYE_PR_DAG   = 3
PAPER_KILL_SWITCH_PCT   = 0.10     # stop NYE ordrer hvis egenkapital <= 90% af startværdien
PAPER_SLIPPAGE_PCT      = 0.0015   # 0,15% ekstra omkostning pr. handel (brugerens note: demo-fills er for flatterende ift. rigtig udførelse)
PAPER_GEBYR_USD         = 0.0      # eToro opkræver ingen kommission på aktier — reel friktion er spread, modelleret separat som slippage ovenfor


def _tom_ledger():
    nu = datetime.now(timezone.utc)
    return {
        "meta": {
            "start_balance_usd": PAPER_START_BALANCE_USD,
            "start_dato": nu.strftime("%Y-%m-%d"),
            "cash_usd": PAPER_START_BALANCE_USD,
            "kill_switch_tripped": False,
            "kill_switch_dato": None,
        },
        "trades": [],
    }


def hent_ledger():
    try:
        with open(PAPER_TRADES_FILE, encoding="utf-8") as f:
            indhold = f.read().strip()
        data = json.loads(indhold) if indhold else None
    except Exception:
        data = None
    if not data or "meta" not in data:
        return _tom_ledger()
    return data


def gem_ledger(ledger):
    with open(PAPER_TRADES_FILE, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2)


def guard_paper_mode_tilladt():
    """
    Returnerer (True, None) kun hvis ALT peger på demo:
      1. ETORO_DEMO er nøjagtigt strengen "true" (ikke blot "ikke false").
      2. eToro-klienten er indlæst og har nøgler sat.
      3. etoro_client selv rapporterer demo-tilstand (dobbelt-tjek —
         burde være uopnåeligt at fejle givet (1), men billigt ekstra
         sikkerhedsnet før noget som helst rører en ordre).
    """
    vaerdi = os.getenv("ETORO_DEMO", "")
    if vaerdi.strip().lower() != "true":
        return False, f"ETORO_DEMO er ikke eksplicit sat til 'true' (set: {vaerdi!r}) — paper-trading afvises"
    if not (engine.ETORO_KLIENT_TILGAENGELIG and etoro_client.ETORO_API_KEY and etoro_client.ETORO_USER_KEY):
        return False, "eToro-klient eller API-nøgler er ikke tilgængelige — paper-trading afvises"
    if not etoro_client.ETORO_DEMO_MODE:
        return False, "etoro_client rapporterer IKKE demo-tilstand — paper-trading afvises som ekstra sikkerhedsnet"
    return True, None


def _dagens_trades(ledger):
    dato_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return [t for t in ledger["trades"] if t["dato_koebt"].startswith(dato_str)]


def _aabne_trades(ledger):
    return [t for t in ledger["trades"] if t["status"] == "open"]


def _instrument_spaerret_for_nyt_koeb(ledger, ticker):
    """
    To ekstra sikkerhedsregler (ikke eksplicit bedt om, men nødvendige):
      1. Et signal der optræder i toppen flere dage i træk må ikke give
         pyramiderede paper-positioner i samme ticker — spring over hvis
         der allerede er en ÅBEN position.
      2. Uden et "lukket i dag"-tjek ville en ticker der rammer sit
         stop-loss midt på dagen kunne blive KØBT IGEN i samme scan (fundet
         under test: samme signal er stadig i dagens top-3 efter
         behandl_aabne_trades() har lukket positionen) — en meningsløs
         køb→stop→genkøb-løkke der ikke måler noget og bare brænder af
         dagens 3-handler-budget. Spring derfor også over hvis tickeren
         allerede blev KØBT (åben eller lukket) samme kalenderdag.
    """
    dato_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for t in ledger["trades"]:
        if t["ticker"] != ticker:
            continue
        if t["status"] == "open":
            return True
        if t["dato_koebt"].startswith(dato_str):
            return True
    return False


def _mark_to_market_egenkapital(ledger):
    """
    Egenkapital = kontant-saldo i paper-ledgeren + aktuel markedsværdi af
    stadig åbne paper-positioner. Falder tilbage til købsprisen pr. position
    hvis en frisk kurs ikke kan hentes, så et enkelt Yahoo Finance-hul ikke
    kunstigt kan udløse kill-switchen.
    """
    cash = ledger["meta"]["cash_usd"]
    markedsvaerdi = 0.0
    for t in _aabne_trades(ledger):
        k = engine.hent_kurs(t["ticker"])
        pris = k["pris"] if k else t["koebspris"]
        markedsvaerdi += t["antal"] * pris
    return cash + markedsvaerdi


def tjek_og_opdater_kill_switch(ledger):
    """Returnerer True hvis kill-switchen er (eller allerede var) udløst."""
    if ledger["meta"]["kill_switch_tripped"]:
        return True
    egenkapital = _mark_to_market_egenkapital(ledger)
    graense = ledger["meta"]["start_balance_usd"] * (1 - PAPER_KILL_SWITCH_PCT)
    if egenkapital <= graense:
        ledger["meta"]["kill_switch_tripped"] = True
        ledger["meta"]["kill_switch_dato"] = datetime.now(timezone.utc).isoformat()
        engine.log(
            f"PAPER TRADING KILL SWITCH UDLØST: egenkapital ${egenkapital:.2f} <= "
            f"grænse ${graense:.2f} (start ${ledger['meta']['start_balance_usd']:.2f})"
        )
        return True
    return False


def _luk_trade(ledger, trade, salgspris, aarsag):
    raa_afkast_pct   = (salgspris / trade["koebspris"] - 1) * 100
    netto_afkast_pct = raa_afkast_pct - PAPER_SLIPPAGE_PCT * 100
    proceeds = trade["antal"] * salgspris * (1 - PAPER_SLIPPAGE_PCT)

    trade["status"]          = "closed"
    trade["salgspris"]       = round(salgspris, 4)
    trade["dato_solgt"]      = datetime.now(timezone.utc).isoformat()
    trade["lukke_aarsag"]    = aarsag
    trade["raa_afkast_pct"]  = round(raa_afkast_pct, 2)
    trade["netto_afkast_pct"] = round(netto_afkast_pct, 2)
    trade["proceeds_usd"]    = round(proceeds, 2)

    ledger["meta"]["cash_usd"] += proceeds
    engine.log(f"PAPER TRADING: {trade['ticker']} lukket ({aarsag}) à {salgspris:.2f} — netto {netto_afkast_pct:+.2f}%")


def behandl_aabne_trades(ledger):
    """Tjekker alle åbne paper-positioner mod stop-loss/target. Kører UANSET kill-switch-status."""
    for trade in _aabne_trades(ledger):
        k = engine.hent_kurs(trade["ticker"])
        if not k:
            continue
        pris_nu = k["pris"]
        if trade.get("stop_loss") and pris_nu <= trade["stop_loss"]:
            _luk_trade(ledger, trade, trade["stop_loss"], "stop-loss")
        elif trade.get("target") and pris_nu >= trade["target"]:
            _luk_trade(ledger, trade, trade["target"], "take-profit")


def plac_nye_ordrer(ledger):
    """
    Lægger demo-markedsordrer for signaler der allerede er passeret ALLE
    eksisterende filtre (markeds-blokering, dynamisk min-score, høj-beta-
    udelukkelse i svagt marked) — genbruger engine.hent_discord_signaler()
    som single source of truth, så paper-trading aldrig kan handle noget
    Discord-visningen selv ville have blokeret.
    """
    plads = PAPER_MAKS_NYE_PR_DAG - len(_dagens_trades(ledger))
    if plads <= 0:
        engine.log(f"PAPER TRADING: maks {PAPER_MAKS_NYE_PR_DAG} nye positioner/dag allerede nået")
        return []

    signaler = engine.hent_discord_signaler()
    nye = []
    for s in signaler:
        if plads <= 0:
            break
        ticker = s["ticker"]

        if _instrument_spaerret_for_nyt_koeb(ledger, ticker):
            continue
        if not s.get("stop_loss") or not s.get("target"):
            engine.log(f"PAPER TRADING: springer {ticker} over — signal mangler stop-loss/target")
            continue
        if ledger["meta"]["cash_usd"] < PAPER_POSITION_SIZE_USD:
            engine.log(f"PAPER TRADING: ikke nok paper-cash (${ledger['meta']['cash_usd']:.2f}) til ny ${PAPER_POSITION_SIZE_USD:.0f}-position")
            break

        try:
            resultat = etoro_client.placer_markedsordre(
                ticker, PAPER_POSITION_SIZE_USD,
                stop_loss_pris=s["stop_loss"], take_profit_pris=s["target"],
            )
        except etoro_client.EtoroFejl as e:
            engine.log(f"PAPER TRADING: ordre fejlede for {ticker} — {e}")
            continue

        fill_pris = resultat.get("fill_pris") or s.get("entry")
        if not fill_pris:
            engine.log(f"PAPER TRADING: ingen fill-pris for {ticker} — springer ledger-registrering over")
            continue
        antal = round(PAPER_POSITION_SIZE_USD / fill_pris, 4)

        nyt_id = max((t["id"] for t in ledger["trades"]), default=0) + 1
        trade = {
            "id": nyt_id, "ticker": ticker,
            "dato_koebt": datetime.now(timezone.utc).isoformat(),
            "antal": antal, "koebspris": fill_pris,
            "beloeb_usd": round(antal * fill_pris, 2),
            "stop_loss": s["stop_loss"], "target": s["target"], "score": s["score"],
            "position_id": resultat.get("position_id"),
            "sl_tp_bekraeftet": resultat.get("sl_tp_bekraeftet", False),
            "gebyr_usd": PAPER_GEBYR_USD,
            "slippage_pct_antagelse": round(PAPER_SLIPPAGE_PCT * 100, 3),
            "status": "open",
            "salgspris": None, "dato_solgt": None, "lukke_aarsag": None,
            "raa_afkast_pct": None, "netto_afkast_pct": None, "proceeds_usd": None,
        }
        ledger["meta"]["cash_usd"] -= trade["beloeb_usd"]
        ledger["trades"].append(trade)
        nye.append(trade)
        plads -= 1
        engine.log(
            f"PAPER TRADING: købt {ticker} {antal} stk à ${fill_pris:.2f} (demo) — "
            f"SL ${s['stop_loss']} / TP ${s['target']}"
        )

    return nye


def send_discord_note(linjer):
    url = os.getenv("DISCORD_WEBHOOK", "")
    if not url or not linjer:
        return
    try:
        requests.post(url, json={
            "username": "AI Aktie Rådgiver (Paper Trading)",
            "embeds": [{"description": "\n".join(linjer), "color": 0x60a5fa}],
        }, timeout=15)
    except Exception as e:
        engine.log(f"PAPER TRADING: kunne ikke sende Discord-note — {e}")


def hent_paper_trading_opsummering():
    """
    Nettoafkast siden paper-trading startede (realiseret + urealiseret,
    netto af slippage-antagelsen) vs. SPY's afkast i NØJAGTIG samme periode
    ("over de samme datoer", som bedt om) — ikke SPY's ugentlige afkast.
    """
    ledger = hent_ledger()
    if not ledger["trades"]:
        return {"antal_trades": 0}

    behandl_aabne_trades(ledger)
    tjek_og_opdater_kill_switch(ledger)
    gem_ledger(ledger)

    start_dato    = ledger["meta"]["start_dato"]
    start_balance = ledger["meta"]["start_balance_usd"]
    egenkapital_nu = _mark_to_market_egenkapital(ledger)
    netto_afkast_pct = round((egenkapital_nu / start_balance - 1) * 100, 2)

    spy_afkast_pct = None
    try:
        h = engine.yf.Ticker("SPY").history(start=start_dato)
        if not h.empty:
            spy_start = float(h["Close"].iloc[0])
            spy_nu    = float(h["Close"].iloc[-1])
            if spy_start > 0:
                spy_afkast_pct = round((spy_nu / spy_start - 1) * 100, 2)
    except Exception as e:
        engine.log(f"Paper-trading opsummering: kunne ikke hente SPY-historik — {e}")

    excess = round(netto_afkast_pct - spy_afkast_pct, 2) if spy_afkast_pct is not None else None

    aabne    = _aabne_trades(ledger)
    lukkede  = [t for t in ledger["trades"] if t["status"] == "closed"]
    hits     = sum(1 for t in lukkede if (t["netto_afkast_pct"] or 0) > 0)

    return {
        "antal_trades":  len(ledger["trades"]),
        "antal_aabne":   len(aabne),
        "antal_lukkede": len(lukkede),
        "hit_rate_pct":  round(hits / len(lukkede) * 100, 1) if lukkede else None,
        "start_dato":    start_dato,
        "start_balance_usd":  start_balance,
        "egenkapital_nu_usd": round(egenkapital_nu, 2),
        "netto_afkast_pct":   netto_afkast_pct,
        "spy_afkast_pct":     spy_afkast_pct,
        "excess_vs_spy":      excess,
        "kill_switch_tripped": ledger["meta"]["kill_switch_tripped"],
    }


def main():
    tilladt, fejl = guard_paper_mode_tilladt()
    if not tilladt:
        print(f"Paper-trading afvist: {fejl}")
        return

    ledger = hent_ledger()

    aabne_id_foer = {t["id"] for t in _aabne_trades(ledger)}
    behandl_aabne_trades(ledger)  # monitorér/luk ÅBNE positioner uanset kill-switch-status

    luk_linjer = []
    for t in ledger["trades"]:
        if t["id"] in aabne_id_foer and t["status"] == "closed":
            emoji = "✅" if (t["netto_afkast_pct"] or 0) >= 0 else "🔴"
            luk_linjer.append(f"{emoji} PAPER {t['ticker']} lukket ({t['lukke_aarsag']}): {t['netto_afkast_pct']:+.2f}% netto")

    if tjek_og_opdater_kill_switch(ledger):
        gem_ledger(ledger)
        send_discord_note(luk_linjer + [
            "🛑 Paper-trading kill-switch udløst (egenkapital ≤ 90% af startværdi) — ingen nye ordrer før manuelt gennemset."
        ])
        print(f"Paper-trading: kill-switch udløst, {len(luk_linjer)} position(er) lukket, ingen nye ordrer.")
        return

    nye = plac_nye_ordrer(ledger)
    gem_ledger(ledger)

    nye_linjer = []
    for t in nye:
        advarsel = "" if t["sl_tp_bekraeftet"] else " ⚠️ kunne ikke bekræfte SL/TP på eToro"
        nye_linjer.append(f"🧪 PAPER KØBT {t['ticker']} {t['antal']} stk à ${t['koebspris']:.2f} (demo){advarsel}")

    send_discord_note(luk_linjer + nye_linjer)
    print(f"Paper-trading: {len(nye)} nye, {len(luk_linjer)} lukket, kill_switch={ledger['meta']['kill_switch_tripped']}")


if __name__ == "__main__":
    main()
