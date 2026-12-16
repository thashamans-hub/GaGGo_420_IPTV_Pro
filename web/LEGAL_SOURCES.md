# Lagliga källor & sanning (read-only) — V32

**Inte juridisk rådgivning.** Kontrollera alltid rättigheter + källans villkor + jurisdiktion. Vid tvekan: `blocked`, fråga en jurist. 

Den här read-only `web/`-kompanjonen + den pinnade appen visar **bara** källor som är **auktoriserade**, och **aldrig** publicerar stream-URL:er.

## ✅ Tillåtna källor

- **Dina egna lokala filer** som du äger. 
- **Archive.org public domain / Creative Commons** (kolla varje objekts exakta licens! public domain ≠ alla Archive.org-items; CC-varianter har krav, t.ex. attribution/share-alike/noncommercial). 
- **TMDB-metadata** (titel/översikt/år/betyg) + **trailers** + **legala titta-länkar** (`watch_url`) där TMDB/källan uttryckligen pekar till en **laglig** tittningsmöjlighet. TMDB kräver egen nyckel; `TMDB-nyckel saknas`/`TMDB hoppades över`; inga simulerade träffar. 
- **Egna betalda Xtream-abonnemang** för **eget bruk** enligt abonnemangets villkor. **Inte** automatiskt samma sak som **publikt publicera** dina stream-URL:er/lösenord på en hemsida. 
- **Uttryckligen licensierat innehåll** + **plattforms-/käll-godkänd embedding** där rättighetsinnehavaren + plattformen tillåter. 

## ❌ `blocked` / inte tillåtet här

- "Det finns redan ute" som argument. **Tillgänglighet ≠ rättighet.** 
- Skrapa/harvesta/plocka `http`/`m3u8`/`.ts`/playback-URL:er ur sidor/Xtream/HTML; `movie_stream_crawler`/`tv_show_stream_crawler`; site-crawling. 
- Länka/embedda/spela vidare **olagliga/oauktoriserade** streams; piratkällor; kringgå paywall/DRM/geoblock/TOS; rehosting. 
- Publicera `playback_url`/`watch_url`-fallback stream-URL:er, `enc:v1:`, `/live|movie|series|timeshift/u/p`, `player_api`, credentials, `api_key`, `password`, `pin`, `secret`, `remote_pin`. 
- Påstå att något är lagligt utan att ha kontrollerat rättigheter + TOS. 

## Länkning vs upphovsrätt vs TOS vs embedding

En ren länk är inte alltid "bara en länk". Kommersiell vs privat, embed vs djuplänk, jurisdiktion, rättighetsinnehavarens tillstånd, källans TOS och **försumlighet/kontributiv infringement** bedöms fall för fall. `unverified`. 

## Appens egna ärliga modell

`has_stream`/`has_trailer`/`has_watch` = kapabilitet, **aldrig URL**. `safe_io.redact()`. Read-only. `blocked`/`unverified`. 

## Dina kontroller innan du publicerar

1. Har jag rättighet från rättighetsinnehavaren? 2. Tillåter källan + plattformen detta? 3. Är det lagligt i min jurisdiktion + min användning (eget bruk vs kommersiell vs publik)? 4. Inga hemligheter/lösenord exponerade? 5. Är länken till en **laglig** källa, inte en piratstream? 
