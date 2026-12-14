"""BoNO data: MCP-server for åpne norske data til eiendomsanalyse.

Kilder (alle åpne, ingen nøkkel):
- Brønnøysundregistrene: Enhetsregisteret og Regnskapsregisteret (data.brreg.no), NLOD 2.0
- SSB: PxWebApi v2 (data.ssb.no), CC BY 4.0
- Norges Bank: SDMX-API (data.norges-bank.no), NLOD 2.0

Kjør:  python server.py   (lytter på 0.0.0.0:$PORT, sti $MCP_PATH, standard /mcp)
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

UA = "bono-data-mcp/1.0 (BoNO Bolig; eiendomsanalyse)"
BRREG = "https://data.brreg.no/enhetsregisteret/api"
REGNSKAP = "https://data.brreg.no/regnskapsregisteret/regnskap"
SSB = "https://data.ssb.no/api/pxwebapi/v2"
NB = "https://data.norges-bank.no/api/data"

mcp = MCPServer(
    name="BoNO data",
    instructions=(
        "Åpne norske data for eiendomsanalyse: selskaper, roller og regnskap fra Brønnøysund, "
        "statistikk fra SSB (byggekostindeks, boligpriser) og renter fra Norges Bank. "
        "Beløp fra Regnskapsregisteret er i hele kroner. Oppgi alltid kilde og periode."
    ),
)


# ---------- HTTP ----------

def _get(url: str, accept: str = "application/json") -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


async def get_json(url: str) -> Any:
    status, body = await asyncio.to_thread(_get, url)
    if status == 404:
        raise ValueError(f"Fant ikke noe på {url}")
    if status >= 400:
        raise ValueError(f"Feil {status} fra {url}: {body[:300]}")
    return json.loads(body) if body else None


async def get_text(url: str, accept: str = "text/csv") -> str:
    status, body = await asyncio.to_thread(_get, url, accept)
    if status >= 400:
        raise ValueError(f"Feil {status} fra {url}: {body[:300]}")
    return body


def _orgnr(o: str) -> str:
    n = "".join(ch for ch in str(o) if ch.isdigit())
    if len(n) != 9:
        raise ValueError("Organisasjonsnummer må ha 9 siffer")
    return n


def _enhet_kort(e: dict) -> dict:
    adr = e.get("forretningsadresse") or e.get("postadresse") or {}
    return {
        "orgnr": e.get("organisasjonsnummer"),
        "navn": e.get("navn"),
        "organisasjonsform": (e.get("organisasjonsform") or {}).get("beskrivelse"),
        "naering": (e.get("naeringskode1") or {}).get("beskrivelse"),
        "ansatte": e.get("antallAnsatte"),
        "stiftet": e.get("stiftelsesdato"),
        "adresse": ", ".join(filter(None, [" ".join(adr.get("adresse") or []), adr.get("postnummer"), adr.get("poststed")])),
        "kommune": adr.get("kommune"),
        "konkurs": e.get("konkurs"),
        "under_avvikling": e.get("underAvvikling"),
        "under_tvangsavvikling": e.get("underTvangsavviklingEllerTvangsopplosning"),
        "overordnet_enhet": e.get("overordnetEnhet"),
    }


# ---------- Brønnøysund ----------

@mcp.tool(description="Hent et selskap fra Enhetsregisteret med organisasjonsnummer: navn, form, bransje, ansatte, adresse og status (konkurs, avvikling).")
async def brreg_selskap(orgnr: str) -> dict:
    e = await get_json(f"{BRREG}/enheter/{_orgnr(orgnr)}")
    return {"kilde": "Enhetsregisteret, Brønnøysundregistrene", **_enhet_kort(e)}


@mcp.tool(description="Søk etter selskaper i Enhetsregisteret på navn, eventuelt filtrert på kommunenummer (f.eks. 1103 Stavanger, 4601 Bergen) og næringskode (f.eks. 41.1 utvikling av byggeprosjekter, 68 eiendom).")
async def brreg_sok(navn: str = "", kommunenummer: str = "", naeringskode: str = "", antall: int = 20) -> dict:
    q = {"size": max(1, min(antall, 100))}
    if navn:
        q["navn"] = navn
    if kommunenummer:
        q["kommunenummer"] = kommunenummer
    if naeringskode:
        q["naeringskode"] = naeringskode
    data = await get_json(f"{BRREG}/enheter?{urllib.parse.urlencode(q)}")
    treff = (data.get("_embedded") or {}).get("enheter", [])
    return {"kilde": "Enhetsregisteret", "totalt": (data.get("page") or {}).get("totalElements"),
            "selskaper": [_enhet_kort(e) for e in treff]}


@mcp.tool(description="Hent roller i et selskap: daglig leder, styre, eiere med personlig ansvar og selskaper som har roller (for eksempel morselskap som styremedlem).")
async def brreg_roller(orgnr: str) -> dict:
    data = await get_json(f"{BRREG}/enheter/{_orgnr(orgnr)}/roller")
    ut = []
    for g in data.get("rollegrupper", []):
        for r in g.get("roller", []):
            if r.get("avregistrert"):
                continue
            rad = {"gruppe": (g.get("type") or {}).get("beskrivelse"), "rolle": (r.get("type") or {}).get("beskrivelse")}
            if r.get("person"):
                n = r["person"].get("navn") or {}
                rad["person"] = " ".join(filter(None, [n.get("fornavn"), n.get("mellomnavn"), n.get("etternavn")]))
            if r.get("enhet"):
                en = r["enhet"]
                navn = en.get("navn")
                rad["selskap"] = " ".join(navn) if isinstance(navn, list) else navn
                rad["selskap_orgnr"] = en.get("organisasjonsnummer")
            ut.append(rad)
    return {"kilde": "Enhetsregisteret", "orgnr": _orgnr(orgnr), "roller": ut}


@mcp.tool(description="Hent underenheter (avdelinger) for et selskap.")
async def brreg_underenheter(orgnr: str) -> dict:
    data = await get_json(f"{BRREG}/underenheter?overordnetEnhet={_orgnr(orgnr)}&size=100")
    return {"kilde": "Enhetsregisteret", "underenheter": [_enhet_kort(e) for e in (data.get("_embedded") or {}).get("underenheter", [])]}


def _g(d: dict, *path):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


@mcp.tool(description="Hent nøkkeltall fra de siste årsregnskapene i Regnskapsregisteret: driftsinntekter, driftsresultat, årsresultat, eiendeler, egenkapital, gjeld, kontanter og egenkapitalandel. Beløp i hele kroner.")
async def brreg_regnskap(orgnr: str) -> dict:
    data = await get_json(f"{REGNSKAP}/{_orgnr(orgnr)}")
    if isinstance(data, dict):
        data = [data]
    aar = []
    for r in data or []:
        ek = _g(r, "egenkapitalGjeld", "egenkapital", "sumEgenkapital")
        ei = _g(r, "eiendeler", "sumEiendeler")
        aar.append({
            "periode_fra": _g(r, "regnskapsperiode", "fraDato"),
            "periode_til": _g(r, "regnskapsperiode", "tilDato"),
            "regnskapstype": r.get("regnskapstype"),
            "driftsinntekter": _g(r, "resultatregnskapResultat", "driftsresultat", "driftsinntekter", "sumDriftsinntekter"),
            "driftsresultat": _g(r, "resultatregnskapResultat", "driftsresultat", "driftsresultat"),
            "resultat_foer_skatt": _g(r, "resultatregnskapResultat", "ordinaertResultatFoerSkattekostnad"),
            "aarsresultat": _g(r, "resultatregnskapResultat", "aarsresultat"),
            "sum_eiendeler": ei,
            "anleggsmidler": _g(r, "eiendeler", "anleggsmidler", "sumAnleggsmidler"),
            "bank_og_kontanter": _g(r, "eiendeler", "sumBankinnskuddOgKontanter"),
            "sum_egenkapital": ek,
            "sum_gjeld": _g(r, "egenkapitalGjeld", "gjeldOversikt", "sumGjeld"),
            "langsiktig_gjeld": _g(r, "egenkapitalGjeld", "gjeldOversikt", "langsiktigGjeld", "sumLangsiktigGjeld"),
            "kortsiktig_gjeld": _g(r, "egenkapitalGjeld", "gjeldOversikt", "kortsiktigGjeld", "sumKortsiktigGjeld"),
            "egenkapitalandel": (ek / ei) if (ek is not None and ei) else None,
            "revisjon_ikke_revidert": _g(r, "revisjon", "ikkeRevidertAarsregnskap"),
        })
    aar.sort(key=lambda x: x.get("periode_til") or "", reverse=True)
    return {"kilde": "Regnskapsregisteret, Brønnøysundregistrene", "orgnr": _orgnr(orgnr), "valuta": "NOK", "aar": aar}


# ---------- SSB ----------

def _flatten_jsonstat2(js: dict, maks_rader: int = 2000) -> list[dict]:
    ids = js["id"]
    sizes = js["size"]
    dims = js["dimension"]
    labels = []
    for d in ids:
        cat = dims[d]["category"]
        idx = cat["index"]
        order = sorted(idx, key=idx.get) if isinstance(idx, dict) else list(idx)
        lab = cat.get("label", {})
        labels.append([lab.get(k, k) for k in order])
    values = js["value"]
    if isinstance(values, dict):
        n = 1
        for s in sizes:
            n *= s
        values = [values.get(str(i)) for i in range(n)]
    rows = []
    for i, v in enumerate(values):
        rest, pos = i, [0] * len(ids)
        for j in range(len(ids) - 1, -1, -1):
            pos[j] = rest % sizes[j]
            rest //= sizes[j]
        rad = {dims[d].get("label", d): labels[j][pos[j]] for j, d in enumerate(ids)}
        rad["verdi"] = v
        rows.append(rad)
        if len(rows) >= maks_rader:
            break
    return rows


@mcp.tool(description="Søk etter SSB-tabeller med fritekst, for eksempel 'byggekostnadsindeks', 'boligprisindeks', 'nye boliger', 'befolkning'. Returnerer tabell-id, navn og periode.")
async def ssb_sok_tabeller(sok: str, antall: int = 15) -> dict:
    q = urllib.parse.urlencode({"query": sok, "lang": "no", "pageSize": max(1, min(antall, 50))})
    data = await get_json(f"{SSB}/tables?{q}")
    return {"kilde": "SSB", "tabeller": [{"id": t.get("id"), "navn": t.get("label"), "fra": t.get("firstPeriod"),
                                          "til": t.get("lastPeriod"), "oppdatert": t.get("updated")} for t in data.get("tables", [])]}


@mcp.tool(description="Hent variablene og verdikodene i en SSB-tabell, slik at du vet hva du kan velge i ssb_hent_data.")
async def ssb_tabell_metadata(tabell_id: str) -> dict:
    js = await get_json(f"{SSB}/tables/{tabell_id}/metadata?lang=no&outputFormat=json-stat2")
    ut = []
    for d in js.get("id", []):
        dim = js["dimension"][d]
        cat = dim["category"]
        idx = cat["index"]
        order = sorted(idx, key=idx.get) if isinstance(idx, dict) else list(idx)
        lab = cat.get("label", {})
        ext = (dim.get("extension") or {})
        ut.append({"kode": d, "navn": dim.get("label"), "kan_utelates": ext.get("elimination"),
                   "antall_verdier": len(order),
                   "verdier": [{"kode": k, "navn": lab.get(k, k)} for k in order[:60]],
                   "flere_verdier": len(order) > 60})
    return {"kilde": "SSB", "tabell": tabell_id, "navn": js.get("label"), "variabler": ut}


@mcp.tool(description="Hent data fra en SSB-tabell. 'utvalg' er et objekt med variabelkode -> verdi(er), for eksempel {\"Tid\": \"top(12)\", \"Region\": \"1103\"}. Bruk '*' for alle verdier og top(n) for de n siste periodene. Variabler som ikke kan utelates må være med; se ssb_tabell_metadata.")
async def ssb_hent_data(tabell_id: str, utvalg: dict[str, str] | None = None, maks_rader: int = 500) -> dict:
    params = [("lang", "no"), ("outputFormat", "json-stat2")]
    for k, v in (utvalg or {}).items():
        params.append((f"valueCodes[{k}]", v))
    url = f"{SSB}/tables/{tabell_id}/data?{urllib.parse.urlencode(params)}"
    js = await get_json(url)
    rows = _flatten_jsonstat2(js, maks_rader)
    return {"kilde": f"SSB, tabell {tabell_id}", "navn": js.get("label"), "oppdatert": js.get("updated"), "rader": rows}


async def _default_utvalg(tabell_id: str, tid: str, prefer: tuple[str, ...]) -> dict:
    meta = await ssb_tabell_metadata(tabell_id)
    sel = {}
    for v in meta["variabler"]:
        kode = v["kode"]
        if kode.lower() in ("tid", "time") or "tid" == (v["navn"] or "").lower():
            sel[kode] = tid
            continue
        if kode == "ContentsCode":
            sel[kode] = "*"
            continue
        if v.get("kan_utelates"):
            continue
        valgt = None
        for p in prefer:
            for verdi in v["verdier"]:
                if p in (verdi["navn"] or "").lower():
                    valgt = verdi["kode"]
                    break
            if valgt:
                break
        sel[kode] = valgt or v["verdier"][0]["kode"]
    return sel


@mcp.tool(description="Byggekostnadsindeks for boligblokk fra SSB (tabell 08655, månedlig, 2015=100), totalindeksen for de siste månedene, med endring siste 12 måneder.")
async def ssb_byggekostindeks_boligblokk(maaneder: int = 24) -> dict:
    tab = "08655"
    sel = await _default_utvalg(tab, f"top({max(1, min(maaneder, 240))})", ("i alt", "totalt", "byggjekostnad", "byggekostnad"))
    res = await ssb_hent_data(tab, sel, 2000)
    res["utvalg"] = sel
    vals = [r for r in res["rader"] if isinstance(r.get("verdi"), (int, float))]
    if len(vals) >= 13:
        res["endring_12_mnd"] = vals[-1]["verdi"] / vals[-13]["verdi"] - 1
    return res


# ---------- Norges Bank ----------

def _parse_csv(text: str) -> list[dict]:
    try:
        dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=";,")
    except Exception:
        dialect = csv.excel
    return list(csv.DictReader(io.StringIO(text), dialect=dialect))


async def _nb_series(flow: str, key: str, n: int) -> list[dict]:
    url = f"{NB}/{flow}/{key}?format=csv&lastNObservations={max(1, min(n, 1000))}&locale=en"
    rows = _parse_csv(await get_text(url))
    ut = []
    for r in rows:
        dato = r.get("TIME_PERIOD") or r.get("Time period")
        verdi = r.get("OBS_VALUE") or r.get("Observation value")
        if dato is None or verdi in (None, ""):
            continue
        try:
            verdi = float(str(verdi).replace(",", "."))
        except ValueError:
            pass
        ut.append({"dato": dato, "verdi": verdi})
    return ut


@mcp.tool(description="Norges Banks styringsrente (foliorenten) med de siste endringene.")
async def norgesbank_styringsrente(antall: int = 10) -> dict:
    obs = await _nb_series("IR", "B.KPRA.SD.R", 400)
    endringer = []
    forrige = None
    for o in obs:
        if o["verdi"] != forrige:
            endringer.append(o)
            forrige = o["verdi"]
    return {"kilde": "Norges Bank, SDMX (IR, B.KPRA.SD.R)", "gjeldende": obs[-1] if obs else None,
            "siste_endringer": endringer[-max(1, antall):]}


@mcp.tool(description="Hent en vilkårlig rente- eller valutaserie fra Norges Bank SDMX. Eksempler: flow 'IR' key 'B.KPRA.SD.R' (styringsrente), flow 'EXR' key 'B.EUR.NOK.SP' (EUR/NOK), flow 'SHORT_RATES' key 'B.NOWA.ON.R' (NOWA, dag-til-dag).")
async def norgesbank_serie(flow: str, key: str, antall: int = 30) -> dict:
    return {"kilde": f"Norges Bank, SDMX ({flow}, {key})", "observasjoner": await _nb_series(flow, key, antall)}


# ---------- Oppstart ----------

if __name__ == "__main__":
    import uvicorn

    path = os.environ.get("MCP_PATH", "/mcp")
    app = mcp.streamable_http_app(
        streamable_http_path=path,
        stateless_http=True,
        json_response=True,
        host="0.0.0.0",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
