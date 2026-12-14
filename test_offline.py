"""Offline-test: kjører verktøyene mot eksempelsvar i samme format som API-ene."""
import asyncio
import json

import server

FIX = {
    "enheter/929886488/roller": {"rollegrupper": [{"type": {"beskrivelse": "Styre"}, "roller": [
        {"type": {"beskrivelse": "Styrets leder"}, "person": {"navn": {"fornavn": "Ola", "etternavn": "Nordmann"}}, "avregistrert": False},
        {"type": {"beskrivelse": "Styremedlem"}, "enhet": {"organisasjonsnummer": "123456789", "navn": ["MOR AS"]}, "avregistrert": False}]}]},
    "enheter/929886488": {"organisasjonsnummer": "929886488", "navn": "EIENDOMSDRIFT AS",
                          "organisasjonsform": {"beskrivelse": "Aksjeselskap"}, "naeringskode1": {"beskrivelse": "Utleie av egen fast eiendom"},
                          "forretningsadresse": {"adresse": ["Hillevågsveien 58"], "postnummer": "4016", "poststed": "STAVANGER", "kommune": "STAVANGER"},
                          "konkurs": False},
    "regnskap/929886488": [{"regnskapsperiode": {"fraDato": "2025-01-01", "tilDato": "2025-12-31"}, "regnskapstype": "SELSKAP",
                            "resultatregnskapResultat": {"aarsresultat": 1500000, "driftsresultat": {"driftsresultat": 2100000, "driftsinntekter": {"sumDriftsinntekter": 6000000}}},
                            "eiendeler": {"sumEiendeler": 40000000, "sumBankinnskuddOgKontanter": 3000000},
                            "egenkapitalGjeld": {"egenkapital": {"sumEgenkapital": 12000000}, "gjeldOversikt": {"sumGjeld": 28000000}}}],
    "tables/08655/metadata": {"label": "08655: Byggekostnadsindeks for bustadblokk", "id": ["Arbeidstype", "ContentsCode", "Tid"],
                              "dimension": {"Arbeidstype": {"label": "arbeidstype", "extension": {"elimination": False},
                                                            "category": {"index": {"01": 0, "02": 1}, "label": {"01": "Byggjekostnad i alt", "02": "Arbeid"}}},
                                            "ContentsCode": {"label": "statistikkvariabel", "category": {"index": {"Bkindeks": 0}, "label": {"Bkindeks": "Byggjekostnadsindeks"}}},
                                            "Tid": {"label": "måned", "category": {"index": {f"2025M{m:02d}": m - 1 for m in range(1, 13)} | {"2026M01": 12}}}}},
}
DATA = {"label": "08655", "updated": "2026-12-10", "id": ["Arbeidstype", "ContentsCode", "Tid"], "size": [1, 1, 13],
        "dimension": FIX["tables/08655/metadata"]["dimension"] | {"Arbeidstype": {"label": "arbeidstype", "category": {"index": {"01": 0}, "label": {"01": "Byggjekostnad i alt"}}}},
        "value": [140 + i for i in range(13)]}
NB_CSV = "FREQ;Frequency;INSTRUMENT_TYPE;TIME_PERIOD;OBS_VALUE\nB;Business;KPRA;2025-06-19;4,25\nB;Business;KPRA;2025-06-20;4,25\nB;Business;KPRA;2025-09-19;4,00\n"


def fake_get(url, accept="application/json"):
    if "norges-bank" in url:
        return 200, NB_CSV
    if "/data?" in url:
        return 200, json.dumps(DATA)
    for k, v in FIX.items():
        if url.split("?")[0].endswith(k):
            return 200, json.dumps(v)
    return 404, ""


server._get = fake_get


async def main():
    print(await server.brreg_selskap("929 886 488"))
    print(await server.brreg_roller("929886488"))
    print(await server.brreg_regnskap("929886488"))
    r = await server.ssb_byggekostindeks_boligblokk(13)
    print(r["utvalg"], r["rader"][-1], round(r["endring_12_mnd"], 4))
    print(await server.norgesbank_styringsrente())


asyncio.run(main())
