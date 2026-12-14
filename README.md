# BoNO data: kobling til Brønnøysund, SSB og Norges Bank

En MCP-server som gir Claude direkte tilgang til åpne norske data i eiendomsanalysene til BoNO Bolig. Den trenger ingen API-nøkler og henter ikke inn data fra BoNO.

## Verktøy

| Verktøy | Gir |
| --- | --- |
| `brreg_selskap` | Selskap fra organisasjonsnummer: form, bransje, ansatte, adresse, konkurs og avvikling |
| `brreg_sok` | Søk på navn, kommune og næringskode, for eksempel utviklere i Stavanger (1103, 41.1) |
| `brreg_roller` | Daglig leder, styre og selskaper som har roller, for eksempel morselskap |
| `brreg_underenheter` | Avdelinger under et selskap |
| `brreg_regnskap` | Siste årsregnskap: inntekter, resultat, eiendeler, egenkapital, gjeld og egenkapitalandel |
| `ssb_sok_tabeller` | Finn SSB-tabeller med fritekst |
| `ssb_tabell_metadata` | Variabler og koder i en tabell |
| `ssb_hent_data` | Data fra en hvilken som helst SSB-tabell |
| `ssb_byggekostindeks_boligblokk` | Byggekostnadsindeks for boligblokk (tabell 08655), med endring siste 12 måneder |
| `norgesbank_styringsrente` | Styringsrenten og de siste endringene |
| `norgesbank_serie` | Rente- og valutaserier, for eksempel NOWA og EUR/NOK |

## Legg den ut (Render, rundt 30 minutter)

1. Legg mappen i et privat GitHub-repo, for eksempel `bono-bolig/bono-data-mcp`.
2. Gå til render.com, logg inn med GitHub og velg **New > Blueprint**. Velg repoet. Render leser `render.yaml` og bygger fra `Dockerfile`.
3. Under miljøvariabler setter du `MCP_PATH` til en lang, hemmelig sti, for eksempel `/mcp-L4wFMBZOv5la1oy30QvK-TmW`. Stien fungerer som et passord, fordi serveren ikke har innlogging. Ikke del den.
4. Planen `starter` koster rundt 7 USD i måneden. Gratisplanen fungerer også, men sovner etter 15 minutter, og første kall tar da opptil ett minutt.
5. Når Render viser «Live», er adressen `https://<navn>.onrender.com` + stien din, for eksempel `https://bono-data-mcp.onrender.com/mcp-L4wFMBZOv5la1oy30QvK-TmW`.

Andre steder fungerer like godt, for eksempel Fly.io, Railway, Azure Container Apps eller en egen server. Kravet er at serveren kjører `Dockerfile` og er åpen mot internett over HTTPS.

## Koble den til Claude

1. I Claude går du til **Customize > Connectors**, klikker **«+ Add»** og velger **«Add custom connector»**.
2. Gi den navnet «BoNO data» og lim inn hele adressen fra punkt 5 over.
3. Velg ingen innlogging, og klikk «Continue» og deretter «Connect».
4. På Team- og Enterprise-planer må en eier legge den inn under organisasjonsinnstillingene først.

Test ved å spørre Claude: «Hent regnskapet til Eiendomsdrift AS, org.nr. 929886488.»

## Kjør og test lokalt

```
pip install -r requirements.txt
MCP_PATH=/mcp PORT=8000 python server.py
python test_offline.py   # tester tolkningen av svarene uten nett
```

## Merk

- Dataene er offentlige: Brønnøysundregistrene (NLOD 2.0), SSB (CC BY 4.0) og Norges Bank (NLOD 2.0). Oppgi kilden i rapportene.
- Regnskapsregisteret viser bare de siste årene og ikke personnumre.
- SSB-verktøyene bruker PxWebApi v2. Endrer SSB API-et, feiler `ssb_*`-verktøyene med en tydelig melding, mens resten fungerer som før.
- Verktøyene er bygget etter API-dokumentasjonen og testet med eksempelsvar, men ikke mot de ekte API-ene fra utviklingsmiljøet. Kjør testspørsmålet over når serveren er ute.
