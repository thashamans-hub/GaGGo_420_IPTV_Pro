# IPTV Pro - Professional IPTV Player for Windows

<div align="center">

## 🎬 Watch Live TV, Sports, Movies & News

**Professional-grade IPTV streaming application with hardware acceleration**

![Platform](https://img.shields.io/badge/Platform-Windows%2010/11-blue)
![Python](https://img.shields.io/badge/Python-3.8%2B-green)
![License](https://img.shields.io/badge/License-MIT-yellow)
![GPU](https://img.shields.io/badge/GPU-NVIDIA%20RTX%20series-purple)

</div>

---

## ✨ Key Features

### 🛡 v33.0 TRUSTED SOURCE AUDIT (latest)

- **`iptv_player/trust_audit.py`** NY ren additiv modul; `__all__=('fingerprint','build','summarize','format_report','empty_state')`; stdlib-only; `safe_io.redact()`; bounded; never raises. Granskar read-only/`honest`, **no-stream** (inga URL-nycklar/`http`/`.m3u8`/Xtream-paths/`enc:v1:`), **no-secret**, **källtillåtet** (`tmdb_metadata`,`archive_org`,`local_folder`,`xtream_vod`,`unknown`), **inget påhittat**, `ok`/`blocked`/`unverified`. **Ingen juridisk rådgivning.** 
- **`web/test_web_v33.py`** `WEB_V33 checks=N bad=0`. 
- Se `MEGA_PLAN_V33_TRUSTED_SOURCE_AUDIT.md`. App orörd; pinnat kontrakt; exakt två körberoenden. 

### 🔒 v32.0 TRUSTED READ-ONLY WEB (föregående)

- **Honest legal sources** — `web/LEGAL_SOURCES.md` + read-only källförtroende. **Inte juridisk rådgivning.** ”Det finns redan ute” ≠ rättighet. Endast auktoriserade källor (lokala filer, **Archive.org public domain/CC**, **TMDB-metadata/trailers/legala länkar**, **egna betalda Xtream**). **Inga public stream-URL:er**, ingen harvesting/site-crawling/HTML/m3u8, inget rehosting, inget kringgå paywall/DRM/geoblock/TOS, inga secrets. `blocked`/`unverified`. 
- **`web/test_web_v32.py`** — `WEB_V32 checks=N bad=0`, sandbox, app orörd. 
- Se `MEGA_PLAN_V32_TRUSTED_READONLY_WEB.md`. App orörd; pinnat kontrakt; exakt två körberoenden. 

### 🌐 v30.0 WEB-COMPANION (föregående)

- **Separat read-only webbkompanjon** — additiv `web/`-mapp (`index.html`,`app.js`,`style.css`,`data.json`,`netlify.toml`,`requirements.txt`,`README`,`MEGA_PLAN_V30_WEB_COMPANION.md`,`test_web_companion.py`,`build_web_snapshot.py`). Statisk, **inga streams, inga spelbara/stream-URL:er, inga konton, inget backend, inga secrets**, `safe_io.redact()`, `textContent` (aldrig `innerHTML`), endast auktoriserade källor, inget påhittat. **Inte** "alla funktioner online"; pinnad PyQt5+VLC-app orörd. 
- **📊 Fyra read-only vyer** — `Alla nya`, `Höjdpunkter`, `Datakvalitet`, `Rapport`. 
- **♿ Tillgänglighet + tangentbord (V30)** — skiplänk, `role=tab*`, `aria-live`, `noscript`, `:focus-visible`, `prefers-reduced-motion`, `←/→/Enter/Space/ /Esc`, read-only native `<dialog>`. 
- **⬇ Datafrihet** — ladda ner `data.json`, kopiera fingerprint, rensa sök/filter; inget lagras; ingen hemlighet. 
- **🧪 `web/test_web_companion.py`** — `WEB_TEST checks=N bad=0`, sandbox, inget riktigt fönster, inget rör app. 
- **📦 Krav** — `web/` **noll nya paket** (`web/requirements.txt` tom); app exakt två körberoenden, ≤12 rader, pinnat kontrakt orört. `web/` additiv. 
- Se `MEGA_PLAN_V30_WEB_COMPANION.md` + `web/README.md`. **blocked/unverified** där relevant; ingen Netlify-deploy utan åtkomst + verifierbara lagliga källor; fysisk hörbarhet/live-gameplay användarbekräftad. 

### ✨ v29.0 HÖJDPUNKTER (föregående)

- **✨ Höjdpunkter — sanna urval ur den lokala katalogen** — en ny read-only **`✨ Höjdpunkter`**-vy (knapp i `🆕 Alla nya` + palettkommando `media.new_highlights`) som destillerar samma katalog till **nyast**, **högst betyg (bara när betyg finns)**, fördelning efter typ/källa/årtionde, **spelbara/trailer/legala-länk**-kapabilitet och en ärlig **datakvalitet**-rapport. Allt är **lokalt, offline, inget spelas, inga stream-URL:er**
- **📊 Sanna palettkommandon** — `media.new_highlights` och `media.new_highlights_fingerprint` skriver totalt, datakvalitet, saknat år/saknade betyg och fingerprint till statusraden. Inga shortcuts, inga nya flikar, inga fjärrkommandon. (Katalogen 120→**122 kommandon**, **34 bindningar** orörda.)
- **🛡 Ren ny kärna, oförändrat kontrakt** — `iptv_player/new_highlights.py` är stdlib-only med exakt `fingerprint`, `build`, `summarize`, `format_report`, `empty_state` som publigt API; `new_releases`-kontrakt orört. `safe_io.redact()` är enda redaction-boundary: redact före truncering och igen i slutrapporten. Fingerprint + villkor står överst. `Qt.WA_DeleteOnClose`, read-only `QTextEdit`, word-wrappad footer, `Stäng→accept`
- **✅ Sannhet framför påhitt** — saknat `år`/`betyg`/`källa` sägs öppet (`okänt år`, `Inga betyg i katalogen`, `En enda källa`); `TMDB-nyckel saknas`/`TMDB hoppades över`; **inga online-träffar simuleras, inga stream-URL:er publiceras**; spelbara/trailer/legal är kapabilitet, aldrig URL. Endast lokala filer, Archive.org public domain, TMDB-metadata/legala länkar, egna betalda Xtream-abonnemang
- Se `MEGA_PLAN_V29_HOJDPUNKTER.md` för den bindande planen med alla ordagrant bevarade utsagor och de faktiska verifieringsresultaten
- **Exakt ZIP-byte (enda platsen där siffran dokumenteras)** — fyra rena Desktop-ZIP:ar är **1043724 byte** vardera; `ZIP_VERIFY mismatch=0 leaks=0 missing=0`. Den historiska v24 Apex-ZIP:en är orörd

### 🚀 v28.0 NEXT LEVEL (föregående)

- **🔍 Äkta filter i samma vy** — `🆕 Alla nya`-dialogen har nu `Alla/Filmer/Serier`, källfilter (`Lokala filer`, `Archive.org`, `TMDB-metadata`, `Eget Xtream`), sortering (`Nyast först`, `Högst betyg`, `Titel A–Ö`) och fritextsökning i titel/beskrivning. Varje ändring målar om rapporten direkt. Filtret gäller **bara vyn**: källor och katalog lämnas orörda, och `Visar X av Y objekt` visas alltid
- **↻ Uppdatering utan att stänga** — `↻ Uppdatera rapport` läser den aktuella lokala katalogen utan nätverk. `↻ Hämta alla nya` använder **samma befintliga** Discover-arbetare men låter dialogen stå kvar och målar om när arbetaren svarar; sökningen och filtret behålls
- **📊 Sanna palettkommandon** — `media.new_summary` och `media.new_fingerprint` skriver visat/totalt, aktivt filter, TMDB-status och fingerprint till statusraden. Inga shortcuts, inga nya flikar och inga fjärrkommandon
- **🛡 Ren och oförändrad kärna** — `iptv_player/new_releases.py` är stdlib-only med exakt `fingerprint`, `build`, `summarize`, `format_report`, `empty_state` som publigt API; V28-hjälparna `filter_report` och `format_summary` är additiva. `safe_io.redact()` är enda redaction-boundary: redact före truncering och igen i slutrapporten. Fingerprint och villkor står överst så sanningen syns även i långa rapporter
- **✅ Sannhet framför påhitt** — TMDB-saknad sägs öppet som `TMDB-nyckel saknas`; inga online-träffar simuleras och inga stream-URL:er publiceras. Endast lokala filer, Archive.org public domain, TMDB-metadata/trailers/legala länkar och egna betalda Xtream-abonnemang används
- **✅ Verifierat** — 27 V28-kontroller, hela V4–V28-sviten utan fel (1715 kontroller), 88/88 `py_compile`, 5 V28-dialoger offscreen, 120 kommandon / 34 bindningar / 468 kontroller, PIN 2/0, offline 12/0, ljud/inspelning 21/0, ljudväg 8/0, tidsbunden avslutning 15/0, synk till `E:\hmm`, ZIP-innehållskontroll och live-HTTP 9/9 med ren avslutning. Fysisk hörbarhet och riktig live-gameplay bekräftas av användaren
- Se `MEGA_PLAN_V28_NEXT_LEVEL.md` för den bindande planen med alla ordagrant bevarade utsagor och de faktiska verifieringsresultaten

### 🆕 V27 "ALLA NYA FILMER OCH SERIER" (föregående)
- **🆕 Alla nya filmer och serier** — Discover-fliken har nu en direktknapp `🆕 Alla nya` och en read-only dialog som samlar **alla nya filmer och serier som faktiskt finns i den lokala katalogen**, sorterade nyast först. Inga träffar hittas på och inga stream-URL:er gissas
- **↻ Hämta alla nya (filmer + serier)** — palettkommandona `media.new_all` och `media.new_refresh` återanvänder **den befintliga** Discover-arbetaren med `kind=None` och `sort='new'`. När TMDB-nyckel saknas körs `local_only=True`; inget nytt nätverksanrop har lagts till
- **✅ Sann källstatus** — appen säger öppet `TMDB-nyckel saknas` när nyckeln inte finns, visar `TMDB hoppades över` när online källa inte användes, och rapporterar `inga objekt kunde uppdateras` i stället för en fejkad framgång. TMDB-rader är alltid metadata med trailers/legala länkar, aldrig en påhittad stream
- **🛡 Ren V27-modul** — `iptv_player/new_releases.py` är stdlib-only med exakt `fingerprint`, `build`, `summarize`, `format_report`, `empty_state`. GUI:t injicerar URL-fria rader; `safe_io.redact()` används före truncering och igen i slutrapporten. Exakt två körberoenden, inga nya bindings, ingen ny flik och inga nya fjärrkommandon
- **✅ Verifierat** — 23 V27-kontroller, hela V4–V27-sviten utan fel (1688 kontroller), 88/88 `py_compile`, 3 V27-dialoger offscreen, 118 kommandon / 34 bindningar / 466 kontroller, synk till `E:\hmm`, ZIP-innehållskontroll och live-HTTP 9/9 med ren avslutning. Fysisk hörbarhet och riktig live-gameplay bekräftas av användaren
- Se `MEGA_PLAN_V27_NEW_RELEASES.md` för den bindande planen, alla ordagrant bevarade utsagor och resultaten

### 🥇 V26 "TFT BLITZ BATTLEFIELD" (föregående)
- **⚔ APEX Blitz Field** — `blitz.field` visar en lokal Blitz.gg Set 18 / patch 18.7-snapshot med Top4, win rate, pick rate och leveling. Saknad win rate skrivs öppet som `n/a`; inget nätverksanrop görs och inga siffror påhittas
- **🎒 APEX Blitz Items** — `blitz.items` visar item-prioriteten som AI-PC-Control-Pro faktiskt konsumerar. Tray-ordningen kallas **förväntad** eftersom item-identitet per plats kräver OCR; panelen klickar aldrig, equipar aldrig och påstår aldrig verifierad utrustning
- **🧾 APEX Blitz Audit** — `blitz.audit` granskar palettkommandon, fasgränsen `PLANNING`, `moveTo` före högerklick och replaybart trace. Saknad evidens är `unknown`, misslyckad kontroll `incomplete`, och game-tillståndets undo är `not_available_for_game_state`
- **⚔ Yta A — riktigt item-plock** — högerklick → gå dit → plocka på battlefield i AI-PC-Control-Pro. Åtta statiska pickup-punkter plus vision-detekterade orber, tio tray-platser, fasguard och sanna händelser. Live automation ligger kvar i spelappen och bryter inte IPTV:s två körberoenden
- **🛡 Samma gränser** — en ren stdlib-modul med `fingerprint`, `build`, `summarize`, `format_report`, `empty_state`. `safe_io.redact()` före truncering och igen i slutrapporten. Inga nya beroenden, nätverksanrop, flikar, bindings eller fjärrkommandon
- **✅ Verifierat** — 22 V26-kontroller, **1665 kontroller / 0 fel** i hela V4–V26-sviten, **87/87 `py_compile`**, 17 dialoger offscreen; live: fönster `v26.0 TFT BLITZ BATTLEFIELD`, 9/9 endpoints 200, `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig. PIN 2/2 (korrupt → 503, tom → 200), offline-`clean` 12/12, ljud/inspelning 21/21, faktisk ljudutgång 8/8, tidsbundet avslut 15/15. Knappgranskning: **116 kommandon, 34 bindningar, 461/461 kontroller** utan testgenererade Utforskarfönster. Yta A: 97/97 pytest och alla fem sandlådeflaggor sanna med `bad=[]`. Fysiskt spel och fysisk hörbarhet bekräftas av användaren, inte av agenten
- See `iptv_player/MEGA_PLAN_V26_TFT_BLITZ.md` för hela planen, alla ordagrant bevarade utsagor och resultaten. Fyra rena Desktop-ZIP:ar är **1002206 byte** vardera; `ZIP_VERIFY entries=143 checked=139 mismatch=0 leaks=0 missing=0`.

### 🥇 V25 "APEX SENTINEL" (föregående)
- **💚 APEX Sentinel Pulse** — `apex.pulse` gör en lokal preflight av ljudutgång, exakt en hörbar deck, retry-timer, avslutsbudget, databaslås, fjärrlyssnare och inspelningssamtycke. En väntande retry visas som väntande, aldrig som "ljudet fungerar"; inget mute:as, spelas eller startas om
- **🔎 APEX Incident Forensics** — `apex.forensics` samlar redacterade lokala händelser och de sista loggraderna, rankar återkommande ljud-/avslutsfel och markerar uttryckligen att loggradering saknar tidsstämpel. Ingen logg rensas eller skrivs
- **🎯 APEX Command Drills** — `apex.drills` korsreviderar palettkommandon mot GUI-metoder och `remote_server._CMD_*` och hittar döda kommandon, dubbletter, tomma etiketter och APEX-kommandon på fel yta. Inget kommando körs och ingen bindning installeras
- **🛡 Samma gränser** — tre nya rena stdlib-moduler med samma API och redaction-boundary som V24: `safe_io.redact()` före truncering och en sista redaction av hela rapporten. Inga nya beroenden, nätverksanrop, flikar, bindings eller fjärrkommandon; exakt två körberoenden
- **✅ Verifierat** — 24 V25-kontroller, **1643 kontroller / 0 fel** i hela V4–V25-sviten, **86/86 `py_compile`**, fjorton dialoger offscreen; live: fönster `v25.0 APEX SENTINEL`, 9/9 endpoints 200, `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig. PIN 2/2 (korrupt → 503, tom → 200), offline-`clean` 12/12, ljud/inspelning 21/21, faktisk ljudutgång 8/8, tidsbundet avslut 15/15. Knappgranskning: **113 kommandon, 448/448 kontroller** och inga testgenererade Utforskarfönster
- See `iptv_player/MEGA_PLAN_V25.md` for the self-analysis, all findings and verification. Den fasta sidan `GAGGO_V25_LANDING.html` ligger i projektroten (och identisk i `iptv_player/`, samma SHA256). Fyra rena Desktop-ZIP:ar är **980215 byte** vardera; `ZIP_VERIFY entries=141 checked=137 mismatch=0 leaks=0 missing=0`.

### 🥇 V24 "APEX NEXUS" (föregående)
- **🎯 APEX Resume Radar** — `apex.resume` granskar `playback_positions` mot lokal `watch_history`: redo, nästan klar, gammal, orphan, ogiltig och dubbletter. Kanaler visas bara som envägs SHA-256-fingerprint; inget spelas och inget skrivs
- **🌈 APEX EPG Spectrum** — `apex.spectrum` visar kommande program per genre och timme med träffar från aktiva auto-regler, redan schemalagda poster och oplanerade luckor. URL-kanaler matchas via samma fingerprint. Torrkörning bara — inga inspelningar skapas
- **🧬 APEX Macro Foundry** — `apex.macros` auditerar de lokala makrona mot `remote_server._validate_command` med steg, delay, användning, ålder och döda kommandon. Känsliga steg blir fingerprint; inget makro körs
- **🛡 Samma gränser** — tre nya rena stdlib-moduler utan DB, fil-I/O, nätverk eller Qt; `safe_io.redact()` är enda redaction-boundary. Inga nya bindings, inga nya flikar, inga fjärrkommandon och exakt två körberoenden
- **✅ Verifierat** — 33 V24-kontroller, **1619 kontroller / 0 fel** i hela V4–V24-sviten, **83/83 `py_compile`**, elva dialoger offscreen; live: fönster `v24.0 APEX NEXUS`, 9/9 endpoints 200, `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar. Isolerat PIN-test: korrupt vault → 503, tom vault → 200. Offline-`clean` med synthetiskt bind-fel och negativ kontroll: **12/12**. Total knappgranskning: **110 kommandon och alla knappar/kontextmenyer, 450/450**; fyra hittade GUI-buggar fixade (`_manage_macros`, `_show_health_center`, `_open_wallpaper`, `_activity_menu`). Ljud och inspelning: **21/21** — volym/mute/spår appliceras via retry tills libvlc har en riktig utgång (`8/8` mot faktisk aout), exakt en deck är hörbar, och inget spelas in utan explicit tryck; live 78 s med 6 aktiva regler gav noll scheman och noll `.ts`-filer. Avslut: **15/15** tidsbundna steg med ärlig `incomplete`-status; riktig GUI med aktiv WAV stängde på 0,986 s med `shutdown_clean: true / phase: clean`.
- See `iptv_player/MEGA_PLAN_V24.md` for the self-analysis, all findings and verification. Den fasta sidan `GAGGO_V24_LANDING.html` ligger i projektroten (och identisk i `iptv_player/`, samma SHA256). Fyra rena Desktop-ZIP:ar är **959976 byte** vardera; `ZIP_VERIFY entries=136 checked=132 mismatch=0 leaks=0 missing=0`.

### 🥉 V23 "APEX PRIME" (arkiv)
- **📈 APEX Trend Scope** — `apex.trends` jämför nuvarande och föregående period ur lokal aktivitet, historik, hälsotäckning och flödesmätare. Tomma bucketar förblir `okänt`; kumulativa hälsoräknare presenteras aldrig som påhittade trender
- **🧪 APEX Schedule Lab** — `apex.schedulelab` torrkör kommande EPG-program med samma overlap-regel som `recording_scheduler.has_conflict()`. Dubbletter, aktiva regler, krockar och lediga luckor visas, men inget program skrivs och ingen undo behövs
- **🗂 APEX Source Inventory** — `apex.inventory` sammanställer 11 321 kanaler, blockerade URL:er och skanningar per grupp och envägs SHA-256-fingerprint. Varken URL:er, värdnamn eller credentials kan lämna modulen
- **🛡 Samma gränser** — tre nya rena stdlib-moduler utan DB, fil-I/O, nätverk eller Qt; all text går igenom den enda redaction-boundaryn `safe_io.redact()`. Inga nya bindings, inga nya flikar, inga fjärrkommandon och exakt två körberoenden
- **✅ Verifierat** — 33 V23-kontroller, **1586 kontroller / 0 fel** i hela V4–V23-sviten, **79/79 `py_compile`**, åtta dialoger offscreen; live: fönster `v23.0 APEX PRIME`, 9/9 endpoints 200, `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar. Isolerat PIN-test: korrupt vault → 503, tom vault → 200
- See `iptv_player/MEGA_PLAN_V23.md` for the self-analysis, all findings and verification. Den fasta sidan `GAGGO_V23_LANDING.html` ligger i projektroten (och identisk i `iptv_player/`, samma SHA256). Fyra rena Desktop-ZIP:ar är **928434 byte** vardera; `ZIP_VERIFY entries=130 checked=126 mismatch=0 leaks=0 missing=0`.

### 🥇 V22 "APEX PRO" (previous)
- **🩺 APEX Channel Doctor** — `apex.doctor` ger förklarbar lokal kanaldiagnos med severity, poäng, råd och SHA-256-fingerprint i stället för URL:er. Saknade mätvärden förblir `unknown`, aldrig påhittade fel
- **📻 APEX Zap Queue** — `apex.queue` håller en liten minnesbunden "up next"-lista med exakt undo/redo. Credentialed URL:er är privata `_play_url`-värden för uppspelning; bara redacterad text visas, loggas eller exporteras
- **🔗 APEX Proof Ledger** — `apex.proof` är en deriverad hashkedja av redacterade lokala händelser och undo/redo-etiketter. `verify()` upptäcker ändrade länkar; inget skrivs och inget laddas upp
- **🛡 Hårdare sanningsgränser** — `safe_io.redact()` är hård import i logg, crash-guard, fjärrserver och scene export; Health Center visar trasiga anteckningar/tidslinjer, alla odekrypterbara vault-purposes och inspelnings-DB-fel; undo av default-reset och samlingsimport rapporterar verkliga misslyckanden; historikbeskärning kan ångras exakt
- **📱 Renare fjärr** — lokala modaler som `compare` annonseras inte längre som fjärrkommandon; V16/APEX-namnen är state-only och bekräftas utan modal; `/schedule` kräver `channel_key` från `/epg`; EPG rapporterar `partial` när rensningen misslyckats
- **🔧 Felsökt och fixat** — redaction före truncering och i alla CSV-fält, privat `_play_url` utan publika rader, hashkedjeankare för Proof Ledger, sann REC/STOP-status, EPG `bounded`/`partial`, freeze-detektering vid lång health-poll, undo för retention och CWD-oberoende lokal databas
- **✅ Verifierat** — 54 V22-kontroller, **1553 kontroller / 0 fel** i hela V4–V22-sviten, **76/76 `py_compile`**; fem dialoger offscreen; live: fönster `v22.0 APEX PRO`, 9/9 endpoints 200, `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar. Isolerat PIN-test: korrupt vault → 503, tom vault → 200
- See `iptv_player/MEGA_PLAN_V22.md` for the self-analysis, all findings and verification. Den fasta sidan `GAGGO_V22_LANDING.html` ligger i projektroten (och identisk i `iptv_player/`, samma SHA256). Fyra rena Desktop-ZIP:ar är **903364 byte** vardera; `ZIP_VERIFY entries=124 checked=120 mismatch=0 leaks=0 missing=0`.

### 🥇 V21 "APEX PRO" (previous)
- **🧭 APEX Zap Compass** — `apex.compass` visar förklarbara kanalförslag i samma fönster. Motiv, poäng och källa visas öppet; tom historik ger inga förslag. Allt kommer från lokal historik/kanalista/EPG, går via `safe_io.redact()` och spelas bara genom den bevarade `_play_with_resume()`-vägen
- **❄ APEX Freeze Guard** — adaptiv watchdog med `ClockWindow`: kvalificerade stall räknas först efter tre användbara steg och två upprepade stillaståenden, med tröskel klampad 2–20 s (fallback 8). Saknad data är `unknown`, aldrig "frusen"; varje ny zap nollställer proverna
- **📡 APEX Signal Scope** — `apex.telemetry` och status-badgen visar lokala VLC-räknare från aktiv `Media`: bitrate i Mbit/s, förlorade buffertar och en liten sparkline. Okända värden visas som okända, aldrig som nollor, och all text går via `safe_io.redact()`
- **🛡 Hårdare backend** — `safe_io.redact()` maskerar även `Key: value`, `pin:` och korta auth-värden; `safe_extract()` stagear alla medlemmar före commit; PIN-ledgern använder en processvid `RLock` och förblir fail-closed; DPAPI-buffern rensas i alla fäll; `last_db_error()` överlever en senare frisk poll
- **✅ Sann återkoppling överallt** — undo/redo bara vid faktisk stackändring, toast-burstar bundna, profilimport kan spela upp importerade favoriter via SHA256-fingerprint, backup-ZIP måste passera `testzip()`, Discover/EPG och inspelning rapporterar sanna utfall
- **✅ Verifierat** — 45 V21-kontroller, **1499 kontroller / 0 fel** i hela V4–V21-sviten, **73/73 `py_compile`**; live: fönster `v21.0 APEX PRO`, 9/9 endpoints 200, `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar. Isolerat PIN-test: korrupt vault → 503, tom vault → 200
- See `iptv_player/MEGA_PLAN_V21.md` for the self-analysis, all findings and verification. Den fasta sidan `GAGGO_V21_LANDING.html` ligger i projektroten (och identisk i `iptv_player/`). Fyra rena Desktop-ZIP:ar är **872272 byte** vardera; `ZIP_VERIFY mismatch=0 leaks=0 missing=0`.

### 🥇 V20 "APEX PRO" (previous)
- **🎯 APEX Focus Mode** — `Alt+F` eller kommandot `focus` döljer sidopanelerna efter 8 s idle och visar dem igen vid rörelse, tangent eller fjärr. En liten chip visar inspelning, sleep-timer och A/B-däck utan att någonsin röja en PIN. Ingen ny flik och inget nytt fönster
- **🕰 APEX Time-Travel Viewer** — `apex.timetravel` sammanfogar lokal historik, kommande inspelningar, undo-steg och aktiviteter i en sorterad tidslinje med "spela igen" och fail-closed "ångra hit". `undo_manager.undo_to()` stoppar vid första misslyckade steg och rapporterar `(changed, failed)` i stället för att ljuga om en halv ångring
- **🧳 APEX Recovery Bundle** — `apex.recovery` skapar ett enda lokalt ZIP med diagnostik, manifest och SHA256. `verify()` kontrollerar varje fil, vägrar sökvägar och secret-liknande namn, och gör aldrig auto-restore eller uppladdning
- **🛡 Sanna primitiver** — PIN-ledgern är `RLock`-skyddad och kan inte nollställas av en stale-skrivning; vault-cachen kontrollerar filsignatur och skiljer tom PIN (`ok`) från odekrypterbar (`failed`); cacheinvalidering avbryter pågående factory och släpper alltid waiters; health-poäng påverkas inte av informationsrader
- **⏺ Varje beslut är sant** — `player.play()` returnerar bool och vägrar kapa en inspelning; `_zap_play()` är enda uppspelningsvägen, så historik, `zaps` och fjärrsvar bara skapas när VLC faktiskt accepterade objektet. Schemalagda starter, VOD, radio, favoriter, Direct URL och Multi-View går alla samma väg
- **⚡ Renare vardag** — rankad watchdog-failover, en EPG-uppslag per zap, debouncad filtrering och Discover, bevarad markering/scroll, inga modaler i fjärrtråden, sleep-timer som skyddar inspelningen och stoppar båda däcken, samt inga phantom-undo/framgångar för no-op
- **🧰 Fail-safe data** — `safe_extract()` stagear medlemmar och lämnar befintliga filer orörda vid fel; profilformat 1..6 valideras före import; restore stegar filer före DB-commit; EPG-genrer rensas med sitt program; konfliktkontroll sker inne i transaktionen och DB-fel exponeras
- **✅ Verifierat** — 61 V20-kontroller, **1454 kontroller / 0 fel** i V4–V20-sviten, **61/61 `py_compile`**; live: fönster `v20.0 APEX PRO`, 9/9 endpoints 200, `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar. Isolerat PIN-test: korrupt vault → 503, tom vault → 200
- See `iptv_player/MEGA_PLAN_V20.md` for the self-analysis, all findings and verification.

### 🥇 V19 "NEXT LEVEL PRO" (previous)
- **🛡 Sanna skrivningar, fail-closed** — PIN-vaulten, failure-ledgern, profil-restore, undo/redo, ZIP-extraktion och schemakontroller kontrollerar det riktiga resultatet. En misslyckad migrering eller odekrypterbar PIN är aldrig "tom PIN = no-auth"; DB-osäkerhet är aldrig "säkert att schemalägga"
- **⏺ Inspelningar som inte kapas** — en pågående VLC-inspelning behåller sin kanal tills sin egen sluttid; nästa program väntar och markeras öppet `missed` om fönstret passerade. `claim()` reserverar raden atomiskt, och stängning markerar den `interrupted`
- **⚡ Varmare vägar utan onödigt arbete** — EPG-kartans klick är ren läsning, de fyra 8/9/9,5 s-gissningarna är borta, favoritcache invalideras vid varje skrivning, och kanalistan sorterar/hashar en gång i stället för per tangent
- **😴 Monoton sleep-timer** — DST och manuella klockändringar flyttar inte timern. Faden går direkt till VLC med blockerad slider och basvolymen återställs; telefonfjärren använder samma armeringsväg
- **↩️ Undo överallt** — schemalagda inspelningar, raderad historik, scen/sparprofiler, makron, anteckningar och kanalnummer har riktiga undo/redo-åtgärder; toasts, chord-timer och toasts timers stoppas i `closeEvent()`
- **📅 Tider och lokala regler** — naiv XMLTV-tid tolkas som lokal tid (offsets respekteras fortfarande), sceners `accent`/`wallpaper` saneras före styling/sökväg, och Smart Collections normaliserar en gång per regel
- **✅ Verifierat** — 49 V19-kontroller, **1393 kontroller / 0 fel** i V4–V19-sviten, **67/67 `py_compile`**; live: fönster `v19.0 NEXT LEVEL PRO`, endpoints 200, `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar. Isolerat PIN-test: korrupt vault → 503, tom vault → 200
- See `iptv_player/MEGA_PLAN_V19.md` for the self-analysis, all findings and verification.

### 🥇 V18 "TRUTH-FIRST PRO" (previous)
- **🎯 Inga lögner i siffror** — `zaps` räknas bara vid faktiska Live-TV-kanalbyten, inte vid VOD, radio, Discover eller historik-uppspelning. Health Center kör kontrollen en gång, och `health`/`fixes` ökas först när anropet lyckades (backup-grenen räknas också)
- **↩️ Inga lögner i undo** — EPG-mappning och Smart Collections pushar undo bara efter en lyckad skrivning; rensad override och borttagen samling kan återställas exakt. `smart_collections.remove()` returnerar nu `False` när inget togs bort
- **📅 EPG som är färsk när den ska vara** — en gemensam `_invalidate_epg_views()` används av assign/clear/auto-map, och en bounded, close-aware pollare följer `epg._sync_lock` i stället för att gissa på 8 sekunder
- **⚡ Flow-undo med rätt tidsbas** — nollställningens snapshot bär den monotoniska startpunkten, så hastigheten per minut är densamma efter undo som före. V17-snapshots accepteras fortfarande
- **🔍 Sökning utan tangent-hicka** — Global Search använder samma 140 ms `Debouncer` som paletten; Enter flushar och spelar top-träffen precis som förut
- **✅ Verifierat** — 37 V18-kontroller, **1344 kontroller / 0 fel** i V4–V18-sviten, **67/67 `py_compile`**; live: fönster `v18.0 Truth-First`, endpoints 200 med tom PIN (no-auth), `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar. Separat isolerat PIN-test: korrupt vault-token → 503 (fail-closed), tom vault → 200
- See `iptv_player/MEGA_PLAN_V18.md` for the self-analysis, all findings and verification.

### 🥇 V17 "ZERO-JANK PRO" (previous)
- **⚡ En EPG-sanningskälla** — `epg_resolver.py` samlar alla åtta now/next-anrop i en 12 s TTL-cache via `local_cache`. Inga fler upprepade XMLTV-skanningar per kanalbyte och inga tre ad-hoc-attribut i fjärrstate-cachen; `invalidate()` körs vid EPG-synk och mappningsändring
- **📅 Guide-cache med sann invalidation** — kanal/dag/genre-vyn cachas i 30 s och rensas direkt när ny XMLTV-data landar. "▶ Nu"-markeringen räknas fortfarande om vid varje render
- **🧠 Smart Collections utan dubbelarbete** — `cached_load()` läser och normaliserar reglerna en gång per TTL-fönster i stället för fyra gånger per sparning; `save`/`remove`/`import_json` ogiltigförklarar och `url`-regler filtreras bort som förut
- **⏱ Tidslinje utan hicka** — undo-steg samlas i en 350 ms debounce och skrivs med `_flush_timeline()` som returnerar ett riktigt boolvärde även vid stängning; timern stoppas med övriga timers
- **🔍 Flerordssökning och ärliga val** — kommandosökningen kräver att varje token träffar aliastexten, och paletten varnar om `QSettings.status()` rapporterar ett misslyckat spar
- **📊 Flow-mätare ( lokalt minne )** — ⚡ Flow visar kanalbyten, sökningar, kommandon, guiderenderingar, hälsokontroller och åtgärder med minut-takt; TXT-export och ångringsbar nollställning. Ingen fil, ingen telemetri, inga namn eller URL:er. Health Center har fått en flödesrad
- **✅ Verifierat** — 44 V17-kontroller, **1307 kontroller / 0 fel** i V4–V17-sviten, **67/67 `py_compile`**; live: fönster `v17.0 Ultimate`, publika endpoints 200, PIN-skyddade 503 (fail-closed), `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar
- See `iptv_player/MEGA_PLAN_V17.md` for the self-analysis, all findings and verification.

### 🥇 V16 "LOCAL TRUTH FABRIC" (previous)
- **🩺 Health Center** — **Ctrl+Shift+H** samlar tolv lokala, read-only kontroller (DB, backup, state, vault, anteckningar, profiler, timeline, prestanda, cache, undo, workers, fjärr) med poäng 0–100, triage, TXT-export och fix-actions som alltid går via befintliga ångringsbara kommandon. Ingen socket, ingen telemetri, inga fix som utförs i diagnosmodulen
- **🔐 Fail-closed PIN, utan utlåsning** — fjärren läser PIN:en ovillkorligt från DPAPI-vaulten. Konfigurerad men odekrypterbar PIN ger 503 i stället för "tom PIN = no-auth"; tom PIN fungerar precis som förut. Legacy-PIN migreras bara in i vaulten och används aldrig som live-credential. Återställning sker lokalt i Inställningar → Fjärrkontroll
- **✅ Sann återkoppling** — `/cmd` svarar 500 när GUI:n avvisar eller misslyckas med ett kommando; `QSettings.sync()`, crash-loggen och sista `state_vault.save()` rapporterar bara framgång när skrivningen faktiskt gick igenom. Explicit `False` i `closeEvent()` markerar stängningen `incomplete`
- **↩️ Exakt kanal-undo** — Ctrl+Delete/högerklick → radera sparar hela raden. Ctrl+Z återställer samma `id`, favorit, logo, tvg-id och `backup_urls` och tar bara bort den `dead_urls`-post som raderingen skapade
- **🎛 Pro-spelarkommandon överallt** — ljudspår, undertext, bildformat, hastighet, EQ och ljudenhet finns nu i samma command registry som paletten/hjälpen, i Global Search och i fjärrens befintliga allowlist (`healthcenter`, `timeline`, `notes`, `quickprofiles`, `diag`, `quickprofile:1..8`). Inga nya socketar eller flikar
- **⚡ Lokal datafabric i liten skala** — `local_cache.py` ger defensiv, minnesbunden TTL-cache med prefix-invalidering. `/now` cachas 0,75 s, anteckningar läses per filsignatur och alla GUI-arbetare registreras med gemensam 6 s stängningsdeadline. Debounce i Global Search (140 ms)
- **✅ Verifierat** — 65/65 `py_compile`, **1263 kontroller / 0 fel** i V4–V16-sviten, 292 V16-kontroller; live: fönster `v16.0 Ultimate`, publika endpoints 200, PIN-skyddade 503 (fail-closed), `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar
- See `iptv_player/MEGA_PLAN_V16.md` for the self-analysis, all findings and verification.

### 🥇 V15 "NEXT LEVEL XV" (previous)
- **🎛 Ett register styr allt** — `command_registry.py` är nu single source of truth för palett, hjälp och **varje** modifier-genväg. Tidigare tre separata kopior ersattes av `binding`/`kind`; `shortcut_text()` genereras ur samma data som `QShortcut` installeras från, så badge och verklig genväg kan inte längre glida isär
- **⌨️ Tvåtangents-chords** — `g g` Guide · `g l` Live TV · `g s` Scene Studio · `n n` ny anteckning · `n l` alla anteckningar · `p 1–8` snabbprofil. Chord-målen är kommando-id:n i registret (aldrig lösa(callbacks)), med 900 ms timeout och close-aware timer
- **📝 Channel Notes** — lokala, redacterade minnesanteckningar kopplade till `playlist_lens.identity(name, group)` (**n n** eller högerklick → 📝). Råa URL:er skrivs aldrig, bara SHA256-fingerprints; 280 tecken, 2000 poster, 512 KiB, CSV-formelskydd, 📝-markör i kanalistan och anteckningen i OSD vid kanalbyte; allt destruktivt går att ångra
- **⚡ Quick Profiles** — 8 lokala slots (**p 1–8**, ⌘ → Snabprofiler) ovanpå befintlig `scene_studio`-payload. Bara tema/look sparas — aldrig URL:er, PIN eller lösenord. Spara/aktivera/ta bort är ångringsbart
- **⏱ Prestanda-HUD för alla** — mätningar samlas nu alltid i en begränsad ringbuffer (240 markörer), även utan `GAGGO_PROFILE`. ⌘ → Visa startup-tider visar tidslinje, snitt/max och långsammaste steg samt redacterad TXT-export. Noll telemetri
- **🎓 First-run coaching** — fyra korta, åtgärdsbara toaster efter 5 s (källor → palett → scen → fjärr) med tydlig "Hoppa över"-knapp. Tom PIN förklaras utan att någonsin sättas; ingen modal och ingen ny flik
- **🛡 Skyddslager** — `safe_io.redact()` är nu enda gränsen även för OSD, toasts och statusfältet. Full DB-restore är transaktionell med rollback-kopior och `db.reopen()`; kanalnummer och auto-record-regler har exakt undo med sanna returvärden; `stop_remote_server()` rapporterar verkliga fel i stället för att svälja dem
- **✅ Verifierat** — 54/54 `py_compile`, **971 kontroller / 0 fel** i V4–V15-sviten, 232 V15-kontroller; live: fönster `v15.0 Ultimate`, publika endpoints 200, PIN-skyddade 503 (fail-closed), `CloseMainWindow()=True`, `shutdown_clean: true / phase: clean`, port `8420` ledig och inga GaGGo-fönster kvar
- See `iptv_player/MEGA_PLAN_V15.md` for the self-analysis, all findings and verification.

### 🥇 V14 "NEXT LEVEL XIV" (previous)
- **🔎 Playlist Lens** — ta lokala snapshots av kanalistan och se **added / removed / renamed / moved / changed** (**Ctrl+Shift+D**). Bara SHA256-fingerprints lagras, aldrig råa Xtream-URL:er; redacterad TXT/CSV-export med formelskydd och undo vid överskrivning
- **🕘 Session Timeline** — varje ångringsbar åtgärd journalförs automatiskt i en lokal, redacterad tidslinje (**Ctrl+Shift+T**). Befintlig ångringsdialog har fått journal, TXT-export, "ångra ned till steg" och ångringsbar rensning; efter ett trasigt avslut visas en lokal återhämtningstips
- **🛡 Lifecycle Guardian** — alla bakgrundstrådar registreras med stop-signal och joinas före DB-stängning; URL-kontroller avbryts kooperativt. Varje steg i `closeEvent()` loggar fel i stället för att svälja dem, och `shutdown_clean` skrivs bara om stängningen faktiskt lyckades
- **↩️ Undo Complete** — auto-rensning av kanaler/filmer, makron, profilimport, dubbletter, poster-cache, blockerade URL:er och playlist-snapshots är nu exakt ångringsbara
- **✅ Verifierat** — 52/52 `py_compile`, **739 kontroller / 0 fel** i V4–V14-sviten, 167 V14-kontroller; live: fönster `v14.0 Ultimate`, publika endpoints 200, PIN-skyddade 503 (fail-closed), graciös stängning `shutdown_clean: true / phase: clean` och port `8420` ledig
- See `iptv_player/MEGA_PLAN_V14.md` for the self-analysis, all findings and verification.

### 🥇 V13 "NEXT LEVEL XIII" (previous)
- **🧰 Cleanup Console** — förhandsvisad, selektiv och exakt ångringsbar lokal städning (**Ctrl+Shift+X**). Sex kategorier (dubletter, ogiltiga URL:er, blockerade URL:er, gammal stream-health/historik/aktivitet), redacterad TXT/CSV-export och 500-radsgräns med sanna totalsiffror
- **🎬 Scene Studio** — namngivna lokala stämningar (**Ctrl+Shift+A**) ovanpå wallpaper, tema, ambient, cinema/multi-view, volym och sleep. Tre färdiga presets, strikt fält-whitelist, inga URL:er/tokens och undo för spara/applicera/radera
- **🛡 Safe State Guardian** — avbokningsbara one-shots, worker-avbokning (EPG/scan/archive), `shutdown_phase` i state_vault och DB:n som vägrar att återuppstå efter `close()`; stängningen markeras först när allt faktiskt är stoppat
- **↩️ Undo som håller vad den lovar** — aktionen körs innan stacken ändras, så en misslyckad undo stannar kvar i historiken; bulk-undo rapporterar delvis fel
- **🔒 Fjärr utan rebinding och fail-open** — Host-allowlist på alla endpoints, Origin-kontroll för LAN-POST, korrupt PIN-vault ger 503 i stället för no-auth, lokal återställning i Inställningar. Tom PIN och loopback-CSRF fungerar precis som förut
- **✅ Verifierat** — 50/50 `py_compile`, **572 kontroller / 0 fel** i V4–V13-sviten, 124 V13-kontroller, `format = 6` och 4 kolumner i `epg_programs` orörda
- See `iptv_player/MEGA_PLAN_V13.md` for the self-analysis, all findings and verification.

### 🥇 V12 "NEXT LEVEL XII"
- **⌘ Ett kommandoindex** — Palette 2.0, genvägar och Ctrl+H-hjälp läser samma `command_registry.py`; 56 sökbara kommandon i 7 kategorier och `palette_recent` som kommando-id:n
- **🧠 Smart Collections** — sparade, validerade regelvyer direkt i Live TV (**Ctrl+Shift+C**). Strikt grammar, `url` förbjudet, inget `eval`/`exec`, preview/undo samt export/import utan URL:er
- **📄 Insikter & veckodigest** — lokal read-only rapport för 7/30/90 dagar (**Ctrl+Shift+I**) med redacterad TXT/CSV-export, CSV-formelskydd och explicit caveat för den cap:ade historiken
- **🧵 Stängs rent** — en `_is_closed()`-guard, rätt player-`shutdown()`, stoppad ambient-klocka och cooperative cancellation för archive-scan; inga timers eller DB-skrivningar efter close
- **✅ EPG och inspelningar utan lögner** — trunkerad gzip räddas, cap:ade feeds förblir `bounded`, kraschade inspelningar markeras stale, konflikter blockerar och `tvg_id`-provenans förs vidare i import/undo
- **🔒 Fortfarande låst** — POST+CSRF, `X-Gaggo-PIN` utan varning, legacy `?pin=` fungerar men flaggas, tom PIN = no-auth, TLS-fallback kräver explicit opt-in
- See `iptv_player/MEGA_PLAN_V12.md` for the self-analysis, all findings and verification.

### 🥇 V11 "NEXT LEVEL XI"
- **🔐 Credentials i vila** — Windows DPAPI-vault med purpose-bound entropy, atomisk JSON-store och automatisk migrering av legacy plaintext
- **🧭 A–B Compare Deck** och ångringsbara arbetsflöden; profilpaket fail-closar på malformed JSON
- Se `iptv_player/MEGA_PLAN_V11.md` för full status.

### 🥈 V10 "NEXT LEVEL X"
- **🛡️ Orubblig data** — verifierade auto-/manuella backuper (`quick_check` + `testzip`), all-or-nothing restore via staging, transaktionell EPG-migrering och `user_version`-styrda schema-migrationer
- **🔐 Diskret fjärr** — servern lyssnar nu bara på `127.0.0.1` tills du kryssar i **Tillåt LAN** i Inställningar → Fjärrkontroll; PIN skyddar *alla* endpoints och kan skickas i headern `X-Gaggo-PIN` i stället för i URL:en
- **📵 Ingen utlåsning** — PIN-fel räknas per IP (en granne kan inte spärra din telefon), tom PIN fungerar precis som förut, gamla `?pin=`-klienter fungerar fortfarande
- **🧼 Redaction vid källa** — Xtream `/user/pass/`, `pin=`, tokens och `user:pass@` maskas innan de skrivs till aktivitetsloggen, crash-loggen, profilpaket, `/health` eller diagnostik
- **✅ EPG som inte ljuger** — små trasiga fragment kastas bort; stora flöden som kapas av minnesgränsen importeras som bundet urval men får aldrig städa bort program för kanaler de inte sett; `epg_programs` har kvar sina 4 kolumner
- **⌨️ Bekvämare vardag** — volym/fart/aspekt/EQ/ambient återställs, Enter i Global Search, skyddade Ctrl+Z / `?`, Historik Pro kan spela upp, EPG-mappningar används för uppspelning och "⏺ Schemalägg EPG-träff"
- See `iptv_player/MEGA_PLAN_V10.md` for the self-analysis and full status.

### 🥈 V9 "NEXT LEVEL IX"
- **⚡ Snabbare vardag** — startup-profilering (`GAGGO_PROFILE=1`), uppskjuten DB-kontroll och statistik, 140 ms debounce + förberäknad kanalvy, cache för kanalnummer/EPG-nycklar, batchade EPG-labels och transaktionsbaserad M3U-import
- **🕘 Aktivitetslogg** — sökbar, filtrerbar beständig tidslinje för allt appen gör (**Ctrl+Shift+L**), med export och redacting av nycklar/lösenord
- **🎯 EPG-karta** — koppla kanal → XMLTV manuellt eller auto-mappa från `tvg-id` ur din egen M3U (**Ctrl+Shift+E**)
- **📊 Spellista-hälsa** — poäng, dubbletter, saknad metadata och dåliga URL:er direkt i scan-toasten
- **🕵 Historik Pro** — sök, radera och exportera historik som CSV (inga lösenord)
- **📄 Redigerad diagnostik** — samlad lokal rapport i `backups/`, utan konton eller nycklar; knapp i Underhåll och Command Palette
- **📦 Säkrare profilpaket** — TMDB-nyckel exporteras aldrig, watchlist/positioner/scheman/EPG-mappning ingår, dedupe vid återimport; gamla profiler fungerar fortfarande
- See `iptv_player/MEGA_PLAN_V9.md` for the self-analysis and full status.

### 🥈 V8 "NEXT LEVEL VIII"
- **🔐 Secure remote** — constant-time PIN, 6-attempt lockout with backoff and `429 Retry-After` on `/cmd` **and** `/schedule`
- **📱 Remote 3.0** — macro replay (M1–M9), swap A/B, health, recents, recordings and rules panels; fixed quick filters
- **🧠 Unified Search** — one fuzzy box for channels, EPG, macros, rules **and recordings** (**Ctrl+Shift+K**)
- **🩹 Crash recovery** — atomic state vault with geometry/tabs/volume, recovery toast and daily local DB backup (7 generations)
- **🖥 Multi-View swap** — exchange channels between screens, screen-2 status/dead-URL signals now connected
- **📡 Stream health dashboard** — success rate, latency, retest and prune; mirrored on the phone
- **♿ Accessibility** — font scale, high contrast, reduced motion (Settings → Utseende or the ⌘ palette)
- **📷 Snapshot gallery 2.0** — sidecar metadata, `.trash`, undo and restore
- See `iptv_player/MEGA_PLAN_V8.md` for the self-analysis and full status.

### 🥈 V7 "NEXT LEVEL VII"
- **🩺 Self-healing streams** — watchdog detects a frozen VLC clock and auto-switches to a healthy backup
- **⏺ Macros** — 9 safe command slots (**Ctrl+Shift+M** record, **Ctrl+Shift+1..9** replay) + fuzzy Command Palette with recents
- **🎭 Genre-aware Guide** — XMLTV categories as filters, genre rules for auto-record, 4-column EPG schema preserved
- **📼 Recording library** — sidecar metadata, quota → `.trash`, resume playback, undoable deletes
- **🔢 Custom channel numbers** — persisted unique numbers shown as `🔢0003` and used by quick-zap
- **📦 Profile v5** — merges rules, macros and channel numbers; old bundles still work; no credentials exported
- **🎨 Custom accent colour** — pick any colour live and remembered across restarts
- See `iptv_player/MEGA_PLAN_V7.md` for the self-analysis and full status.

### 🥈 V6 "NEXT LEVEL VI"
- **🔍 Guide Pro** — search all 15 000 XMLTV programmes, play or schedule directly from a hit, live recording countdown
- **⏰ Pre-record reminders** — local one-shot toast + OSD before a scheduled recording (configurable in Settings)
- **🤖 Auto-record rules** — channel + keyword + weekday rules turn matching guide entries into recordings automatically
- **📱 Remote 2.2** — phone Guide tab (`/epg?q=`), one-tap scheduling (`/schedule`) and a working PIN field
- **🪟 Mini-player** — draggable always-on-top control pod with transport, mute, volume and REC (**Ctrl+M**)
- **🔆 OSD** — channel/guide/status overlay on the video surface; Ambient glow tinted from local logos
- **🧠 EPG memory hardening** — chunked gzip download, 192 MB decompress cap and `iterparse` (was ~17 GB RSS)
- See `iptv_player/MEGA_PLAN_V6.md` for the self-analysis and full status.

### 🔥 V5 "NEXT LEVEL V"
- **🧠 Local taste engine** — `✨ För dig` ranks titles from your own saved items + watch history (no cloud)
- **↩️ Undo** — Ctrl+Z / clickable toast reverses deletes, clear history, unsave and schedule changes
- **📡 Stream health** — latency/success memory, fastest-good backup tried first, `⚡ Test alla`
- **⏺ Recording conflicts** — overlap warnings + `⚠️` flag + timeline in Guide
- See `iptv_player/MEGA_PLAN_V5.md` and `iptv_player/DISCOVER_AND_THEME.md`.

### 🚀 V4 "NEXT LEVEL IV"
- **🧠 Session continuity** — tab, Discover filters, palette, Cinema/Multi-View and last channel remembered
- **⚡ Smart alerts** — favourite-channel + EPG keyword + recording toasts; **Ctrl+1..9** favourites, **Ctrl+0** favourite current
- **🌙 Ambient 2.0** — crossfading local backdrop + channel initial, 5 s live refresh
- **⏺ EPG recording scheduler** — schedule any future programme; auto start/stop + toast
- **📦 Profile packages** — export/import favourites + history in one ZIP (no credentials)
- **🩺 Health score 0–100**, VACUUM and 5-backup rotation; **📱 Remote 2.1** favourite grid
- See `iptv_player/MEGA_PLAN_V4.md` and `iptv_player/DISCOVER_AND_THEME.md`.

### 🌿 V3 "NEXT LEVEL III"
- **🌙 Ambient Now Playing** — cinematic overlay with animated equalizer, EPG and transport controls (**Ctrl+N**)
- **😴 Pro sleep timer** — countdown chip, volume fade, extends with +15 min; **🎲 Chill Roulette** (**Ctrl+Shift+R**)
- **⏱ Real resume** — saved playback positions power Continue Watching pills and Discover (%)
- **🏷 Genre chips** and **🔎 similar-title recommendations** in Discover
- **📱 Remote 2.0** — volume slider, EPG, progress bar, sleep/ambient/roulette/resume commands, optional PIN
- **🎚 Persisted player settings** — volume, speed, aspect, EQ, audio device; FX/EQ on both Multi-View players
- **Xtream VOD** via the official API (your own credentials only), config import, region-aware TMDB links
- **🛠 Health panel** — duplicate removal, crash log, WAL-safe backup/restore, working Reset Defaults
- See `iptv_player/DISCOVER_AND_THEME.md` and `iptv_player/MEGA_PLAN_V3.md` for details.

### 🚀 Performance-Optimized
- **Hardware Acceleration**: NVIDIA NVDEC for RTX graphics cards (RTX 2080 Ti, etc.)
- **Adaptive Quality**: Automatic bitrate adjustment (SD → HD → FHD → UHD)
- **Fast Channel Switching**: <50ms with cached stream URLs
- **Efficient Memory Usage**: ~800MB during playback (configurable buffer sizes)

### 📺 Professional Dashboard
- Real-time channel statistics
- Favorites count and percentage
- Playlist health monitoring
- Live CPU/RAM/GPU usage metrics
- Active playback information
- Charts and visualizations

### 🔧 Smart Features
- **Background Updates**: Non-blocking playlist refresh every 10 minutes
- **Duplicate Detection**: Automatic stream URL deduplication
- **Malicious Pattern Blocking**: Security filtering for unsafe streams
- **SSL Certificate Verification**: Secure HTTPS connections by default
- **Smart Caching**: Channel logos, playlists, and metadata caching

### 📱 User Experience
- **Categories & Groups**: Browse channels logically organized
- **Favorites System**: Quick access to favorite channels
- **Watch History**: Track what you've watched
- **EPG Integration**: Electronic Program Guide support
- **Responsive Interface**: Smooth UI even while downloading playlists

### 🌿 GaGGo 420 Pro + Discover
- **Pro theme**: 4 switchable palettes (420 Canopy, Amber Haze, Purple Haze, Night Reptile) with a reptile-scale backdrop — use the **🎨 420** header button or **Ctrl+T** (choice is remembered)
- **Discover tab**: newest movies/series from TMDB (licensed metadata), with posters, ratings, trailers and legal "where to watch" links
- **Live search**: type 3+ characters to search TMDB directly; posters are cached locally
- **Filter & sort**: All / Movies / Series and Trending / New releases / Top rated
- **Watchlist**: ★ Save titles and filter to ★ Saved
- **Sources dialog**: connect only authorised sources — your own files, public-domain archives, TMDB, or your paid IPTV provider
- Refreshes/searches run in the background; local/public-domain items load at startup
- **Online VOD**: Movies / TV Shows selector with non-blocking rescans
- **Archive.org sync**: real public-domain VOD from Archive.org's official API
- **EPG**: public XMLTV guide with a clickable now/next bar above the player (`EPG_SOURCES` override), plus a full **Guide** tab with per-day schedules, global text search, direct scheduling and a live recording countdown (V6)
- **Global search** (Ctrl+K): one box for Live TV, local movies and Discover titles
- **Numeric quick-zap**: type a channel number in Live TV and press Enter
- **Recordings manager**: play, delete and browse local recordings in one dialog
- **Help overlay** (Ctrl+H / ?): in-app keyboard reference
- **Command Palette** (Ctrl+P / header ⌘): fuzzy-launch any action from one box
- **ON AIR hero**: animated now-playing strip with equalizer and EPG above the video
- **Toast notifications**: themed, stacked, non-blocking feedback
- **Pro playback bar**: speed 0.25×–3×, EQ presets and VLC audio-device selector
- **Snapshot gallery**: browse, preview, delete and open captured frames
- **Stats dashboard**: local-only activity and library charts (opens as a tab)
- **Continue Watching**: one-click recent items in Discover
- **Remote control**: phone remote adds Rec, Snap, Tema, Guide, Mini, OSD and numeric Zap, plus live `/now` status polling, `/epg?q=` search, `/schedule` recording and `/api` docs; the PIN field now works for every command
- **Settings & Maintenance** (Ctrl+, / header ⚙️): 7 tabs for theme, EPG sources, Discover, playback, remote, alerts (incl. reminder window) and health — with DB integrity check, cache cleanup and local backup/restore
- **Multi-View**: header toggle plus double-click routing for the second player
- **Local playback**: VLC file URLs, safe shortcuts, bounded history and reliable context-menu actions

See `iptv_player/DISCOVER_AND_THEME.md` for configuration details and
`iptv_player/MEGA_PLAN.md` for the completed next-level roadmap.

### 🛡️ Security Built-In
- HTTPS certificate verification
- URL validation against known malicious patterns
- Safe file handling for playlist imports
- No hardcoded credentials
- Secure local configuration storage

---

## 🖥️ System Requirements

### Minimum Requirements
- **OS**: Windows 10/11 64-bit
- **RAM**: 8 GB minimum (32 GB recommended)
- **Storage**: 500 MB free space
- **Python**: 3.8+ with pip
- **GPU**: Integrated graphics or discrete GPU

### Recommended (Your System!)
- **OS**: Windows 10/11
- **RAM**: 32 GB
- **GPU**: NVIDIA GeForce RTX series (with NVENC/NVDEC support)
  - Your system: **NVIDIA RTX 2080 Ti** ✅
  - **VRAM**: 11 GB
  - **Architecture**: Turing
- **CPU**: Any modern multi-core processor (auto-optimized)

---

## 📦 Installation

### Quick Start (Recommended)

1. **Run the launcher** (double-click):
   ```
   IPTV_Pro_Launcher.bat
   ```

2. **Or run directly with Python**:
   ```bash
   python app_entry.py
   ```

### Manual Installation

The application includes a virtual environment. Activate it:

```bash
# Windows
.\.venv\Scripts\activate.bat

# Or use the provided launcher
```

All dependencies are automatically installed on first run.

---

## 🎮 Usage Examples

### Start the Application

```bash
python app_entry.py
```

### Import a Playlist File

```bash
python app_entry.py --import "path/to/playlist.m3u"
```

### Fetch and Update Channels

```bash
python background_update_manager.py --full-refresh
```

### Export Channels to JSON

```bash
python app_entry.py --export-countries all
```

---

## 📁 Project Structure

```
iptv_player/
├── app_entry.py              # Main entry point (run this)
├── gui_complete.py           # Professional dashboard GUI
├── core.py                   # Core engine: Channel, ChannelManager classes
├── database.py               # Database operations
├── epg_integration.py        # EPG integration support
├── playlist_parser.py        # M3U/XML parsing with security
├── enhanced_media_player.py  # Hardware-accelerated player
├── background_update_manager.py  # Async update orchestrator
├── web_server.py             # Optional web UI server
├── IPTVPro.db                # SQLite database (24KB)
├── channels.json             # Cached channel list
├── requirements.txt          # Python dependencies
├── config.json               # Configuration settings
└── README.md                 # This file

Additional files:
- REBUILD_COMPLETE.md        # Detailed rebuild report
- QUICKSTART.md              # Quick start guide
- verify_installation.py     # Verification test suite
```

---

## 🎯 Dashboard Features

The professional dashboard displays:

### Channel Statistics
- Total channels loaded
- Favorites count with percentage
- Quality distribution (HD/FHD/UHD/SD)
- Category breakdown

### Playlist Statistics
- Number of active playlist sources
- Health status indicators
- Last successful update timestamp
- Concurrent download progress

### Live Monitoring
- **CPU Usage**: Real-time usage percentage
- **RAM Usage**: Available vs total memory
- **GPU Information**: NVIDIA RTX status and VRAM usage (when available)
- **Active Playback**: Current channel name, bitrate, quality level

### Charts & Visualizations
- Channel group distribution pie chart
- Quality distribution bar chart
- Download progress indicators
- Update status monitors

---

## ⚙️ Configuration

The application creates `config.json` with optimized settings:

```json
{
  "playback": {
    "max_buffer_size_mb": 50,
    "hardware_decoding": true,
    "nvidia_nvdec_enabled": true,
    "preferred_decoder": "cuda"
  },
  "cache": {
    "channel_cache_size": 500,
    "playlist_cache_ttl_hours": 6
  },
  "network": {
    "timeout_seconds": 30,
    "concurrent_downloads": 4
  }
}
```

### Customize Settings

Edit `config.json` to adjust:
- Buffer sizes (larger = smoother playback, more RAM usage)
- Hardware decoding preferences
- Cache expiration times
- Number of concurrent downloads

---

## 🛠️ Advanced Features

### Database Schema

The SQLite database contains:

- **channels**: Main channel catalog with full metadata
- **favorites**: User's favorite channels (unique constraint)
- **watch_history**: Playback history tracking
- **playlists**: Stored playlist information with health status
- **epg_sources/epg_programs**: EPG data (pre-existing)
- **update_logs**: Playlist update operation logs
- **channel_logos_cache**: Cached logo images

### Database Operations

All database operations are thread-safe and optimized:

```python
from database import get_database

db = get_database()

# Add a channel manually
channel = db.add_channel(
    name="News Channel",
    group="News",
    url="http://news.example.com/stream.m3u8",
    category="News",
    quality="HD"
)

# Mark as favorite
db.toggle_favorite(channel.id, is_favorite=True)
```

---

## 📖 Documentation Files

- **README.md** (this file): Main documentation
- **REBUILD_COMPLETE.md**: Complete rebuild report with all changes
- **QUICKSTART.md**: 3-step quick start guide
- **FEATURES.md**: Detailed feature list
- **UPDATE_USAGE_GUIDE.md**: How to use automatic updates
- **SMART_FEATURES_GUIDE.md**: Smart features explanation
- **iptv_player/MEGA_PLAN_V10.md**: V10 self-analysis, verified fixes and deliberate V11 backlog
- **iptv_player/DISCOVER_AND_THEME.md**: Discover/theme details including V10 comfort and security notes

---

## 🔍 Troubleshooting

### Common Issues & Solutions

**Problem**: No channels loaded after import  
**Solution**: Check playlist URL is valid and accessible; verify SSL certificates

**Problem**: Playback buffering or stuttering  
**Solution**: 
- Check dashboard RAM/CPU usage
- Reduce concurrent downloads in `config.json` to 2-3
- Try disabling hardware decoding temporarily

**Problem**: GPU not detected for hardware decoding  
**Solution**: Ensure NVIDIA drivers are up-to-date (latest for RTX 2080 Ti)

**Problem**: Import errors on some streams  
**Solution**: Streams may be geo-restricted or require authentication

### Check Logs

Application logs are written to `iptv_player/app.log`. Review for detailed error messages.

---

## 🧪 Testing & Verification

Run the verification suite:

```bash
python verify_installation.py
```

This checks:
- Database connectivity and schema
- Core module imports
- CRUD database operations
- Channel cache functionality
- System environment (CPU, RAM, GPU)

---

## 🛡️ Security Notes

- HTTPS certificates are verified by default
- Malicious URL patterns are blocked
- No arbitrary file access from playlist URLs
- Input validation on all user inputs
- Credentials never stored in code; V10 redacts them before logs, exports and UI
- Phone remote binds to localhost only unless **Tillåt LAN** is enabled; when a PIN is set it protects every endpoint and failed attempts are counted per client IP

---

## 🤝 Contributing

This is a professional application. Issues, feature requests, or contributions welcome via GitHub issues/PRs (if applicable).

---

## 📄 License

MIT License - See LICENSE file for details.

---

## 🎉 Ready to Watch!

Your professional IPTV player is installed and ready:

1. Run `python app_entry.py`
2. Import your playlist
3. Start watching with hardware acceleration!

---

<div align="center">

**Built with ❤️ for Windows users who want the best IPTV experience**

</div>

---

## V11 — Locked, coherent, sovereign

- **Credentials at rest are encrypted.** Xtream logins, playback URLs, the TMDB
  key and the phone remote PIN are wrapped with Windows DPAPI in a local
  `.credentials.vault.json`. It is bound to your Windows account and machine;
  copying the file elsewhere yields unusable blobs. Legacy plaintext values are
  migrated on first use. An empty PIN still means no remote authentication —
  by design, so nobody is locked out of their own app.
- **Remote mutations are protected.** `/cmd` and `/schedule` now use POST with
  a per-page CSRF token. Local GET bookmarks keep working; LAN clients get a
  clear 405 with instructions. `play_rad:` resolves and validates DNS before
  playback, so loopback/private SSRF targets are rejected.
- **TLS fails closed.** Streams with invalid certificates are rejected unless
  you explicitly enable the legacy fallback in Settings → Playback.
- **A–B Compare Deck.** `Ctrl+B` sends the current channel to screen 2, with
  clear 🅰/🅱 labels, swap/stop controls and phone buttons (`compare`, `sendb`).
- **Playlist Health is actionable.** Jump to a channel, blacklist a URL,
  delete a duplicate (undoable) or export the issue list as CSV.
- **Activity Log is navigable.** Double-click an entry to open the surface that
  created it; filter by period and prune to 30 days.
- **EPG mappings show provenance** and export to CSV/JSON.
- **Every destructive action is undoable**, including recording trash (now
  collision-safe), history deletion and blocked-URL cleanup.
- **Clean startup and shutdown.** The window is centred and clamped to the
  current screen, High-DPI scaling is enabled, all timers and the remote server
  are stopped on exit.

Full analysis, audit table and verification numbers: `iptv_player/MEGA_PLAN_V11.md`.




