# 🦎 GaGGo 420 IPTV Pro V20 — APEX PRO

**Självanalyserad megaplan. Allt är lokalt, ocommittat och byggt på befintlig player, befintligt fönster och befintliga beroenden.**

---

## Del 0 — Varför APEX

V19 gjorde skrivningar sanna. V20 tar nästa steg: **sanna kontroller, atomiska beslut och tidresor**.

Tre oberoende granskningar (backend/säkerhet, GUI/hotpaths, playback/automation) kördes mot källan. Alla fynd nedan är verifierade i aktuell kod — inga gissningar, inga platshållare i implementationen.

Målet:

1. Ingen tävling ska kunna nollställa PIN-låsningen, inspelningskonflikten eller en cacheinvalidering.
2. Ingen räknare, undo-post eller framgångstext ska skapas för en åtgärd som inte hände.
3. Ingen användartdata ska förstöras av en misslyckad extraktion, import eller factory.
4. Tre nya pro-funktioner som känns APEX men bara använder lokala data: **Focus Mode**, **Time-Travel Viewer** och **Recovery Bundle**.

---

## Del 1 — Självanalys: fynd verifierade mot källan

### A. Backend, säkerhet och data

| # | Fynd | Evidens | Konsekvens |
| --- | --- | --- | --- |
| A1 | PIN-ledgern läses, ändras och sparas utan lås | `remote_security.py:94-137`, `ThreadingHTTPServer` i `remote_server.py:889` | Två samtidiga gissningar kan skriva över varandra och försvaga brute-force-skyddet; en lyckad PIN kan återblockeras av en stale-skrivning |
| A2 | Tommen hemlighet tolkas som dekrypteringsfel; cache valideras aldrig mot filen | `credential_vault.py:115-190` | En giltig men tom PIN ger 503 i stället för no-auth; extern ändring av vaulten syns inte |
| A3 | `health_center.check_vault()` kontrollerar bara DPAPI, inte token; `score()` drar poäng för `info` | `health_center.py:141-151`, `:320-326` | Korrupt PIN visas grön; 13 informationsrader ger 74/100 utan fel |
| A4 | `invalidate()` kan inte avbryta en pågående factory; `BaseException` lämnar lås | `local_cache.py:48-108` | Stale värde skrivs tillbaka efter invalidation; `_INFLIGHT` kan fastna för alltid |
| A5 | `safe_extract()` truncar befintliga filer och raderar dem vid fel sent i arkivet | `safe_io.py:138-159` | En skadad ZIP kan förstöra en befintlig config/state-fil |
| A6 | XMLTV-genrer raderas inte när ett program tappar `<category>` | `epg_manager.py:308-318` | `epg_genres` behåller gamla genrer; filter och auto-record ljuger |
| A7 | Schemaläggning kontrollerar konflikt utanför transaktionen; tabellen växer utan gräns | `recording_scheduler.py:46-79`, `:163-193` | Tvåklienter kan få "lyckad" överlappande inspelning; `next_upcoming()` missar rader bortom 500 |
| A8 | Toasts visar rå text utan `safe_io.redact()` | `toast.py:23-75` | PIN/URL från undantag eller fjärr kan visas i UI |
| A9 | Profilimport validerar inte `profile_meta.json`; restore skriver DB före filer | `maintenance.py:353-428`, `:431-441` | Format 99 accepteras; halvfärdig restore/import rapporteras inkonsekvent |
| A10 | Diagnostikfilen får ledande blanksteg och skrivs icke-atomiskt | `diagnostics.py:68-81` | Export kan misslyckas halvvägs och filnamnet blir konstigt |

### B. GUI, hotpaths och sann återkoppling

| # | Fynd | Evidens | Konsekvens |
| --- | --- | --- | --- |
| B1 | `zaps`/historik skrivs före `play()`; `player.play()` returnerar alltid `None` och stoppar pågående inspelning | `gui_complete.py:6704-6706`, `player.py:303-318` | Död kanal räknas som zap; quick-zap kapar en schemalagd inspelning |
| B2 | `_record_history()` gör disk-, DB- och panelarbete + dubbelt EPG-uppslag per zap | `gui_complete.py:5862-5899`, `:4566` | 10k-kanalslistor hackar vid varje kanalbyte |
| B3 | `_render_filtered_list()` rensar listan utan att spara rad/scroll | `gui_complete.py:6113-6140` | Enter/Next/Prev tappar markeringen efter filtrering |
| B4 | Discover rendreras synkront per tangent | `gui_complete.py:4158`, `:6206-6213` | Hela katalogen och taste-engine körs för varje bokstav |
| B5 | Fjärrkommandon öppnar modaler i GUI-tråden och timeoutar; no-op returnerar `True` | `gui_complete.py:4658-4684`, `:4741-4787` | Telefonen får fel trots att dialogen öppnas; `commands` räknas för ingenting |
| B6 | Sleep-timer stoppar VLC rakt av, även under inspelning, och ignorerar B-däck | `gui_complete.py:5441-5458` | `.ts`-filen kapas och schedulern lämnas i `recording` |
| B7 | Gamla dialoger lämnas som barnwidgetar | `gui_complete.py` (många `QDialog(self)` utan `WA_DeleteOnClose`) | Widget-/signal-läcka i långa sessioner |
| B8 | Undo/succétext för no-op: blacklist, profilimport, flow-reset, anteckningsrensning | `gui_complete.py:7114-7117`, `:2275-2288`, `:574-585`, `:647-653` | Phantom-undo och falska framgångar |
| B9 | Dead-URL-skrivning och scan uppdaterar inte cache/Stats | `gui_complete.py:6803-6806`, `:6812-6824` | Listan visar fortfarande den just blockerade URL:en |

### C. Playback och automation

| # | Fynd | Evidens | Konsekvens |
| --- | --- | --- | --- |
| C1 | Watchdog använder rå `backup_urls`, inte den rankade kandidatlistan | `gui_complete.py:1287-1302`, `player.py:328-335` | En historiskt dålig backup väljs efter stall |
| C2 |återuppta sparad position sker bara via vissa vägar | `player.py:464-467`, `gui_complete.py:6704-6706`, `:4748-4756` | Resume fungerar olika beroende på var objektet öppnas |
| C3 | Inspelning kan ge dubbla " klar"-notiser | `player.py:496-500`, `gui_complete.py:4906-4917`, `:1190-1193`, `alerts.py:110-122` | Samma händelse räknas två gånger |
| C4 | `app_entry.py` tvingar autocommit; flera multi-statement-skrivningar är inte atomiska | `app_entry.py:6-15`, `channel_numbers.py:90-98`, `gui_complete.py:3849-3857` | Misslyckad INSERT kan lämna en kanal utan nummer |
| C5 | Past-due scheman blir `stale` och tysta i stället för `missed` | `recording_scheduler.py:172-193`, `gui_complete.py:1113-1115` | Appen kan inte skilja "avbrutet" från "inte blivit av" |
| C6 | `due_starts()/due_stops()` sväljer DB-fel som "inget att göra" | `recording_scheduler.py:289-319` | Tillfälligt lås gör att en inspelning aldrig startar |

---

## Del 2 — Åtgärder och nya APEX-funktioner

### 2.1 Sanna primitiver (backend)

- [x] `remote_security`: `RLock` runt `verify()`/`reset()`; oförändrad 503-semantik.
- [x] `credential_vault`: separat dekrypteringsstatus, tom plaintext = `('', 'ok')`, SIGNATURE-checked cache, rensar alla cacheposter för sökvägen vid delete.
- [x] `health_center`: `check_vault()` läser faktisk PIN-token, `score()` neutraliserar `info`, `row()['fix']` redacteras.
- [x] `local_cache`: generationsräknare per nyckel + `try/finally` som alltid släpper waiters (även `BaseException`).
- [x] `safe_io.safe_extract`: temp-fil per medlem, `os.replace` först efter godkänd budget, befintliga filer lämnas orörda vid fel.
- [x] `epg_manager`: `DELETE FROM epg_genres` för varje nyckel i samma transaktion före ny genre.
- [x] `recording_scheduler`: `add(enforce_conflict=True)` i samma `BEGIN IMMEDIATE`, `prune()`, SQL-baserad `next_upcoming()`, `mark_stale()` → `missed` för passerade `pending`.
- [x] `toast`: `safe_io.redact()` i `ToastManager.show()` (enda redaction-boundary).
- [x] `maintenance`: formatgranskning av `profile_meta.json` (1..6) och stegvis skrivning före DB-commit i restore.
- [x] `diagnostics`: `safe_io.atomic_write`, redaction via `safe_io.redact`, rent filnamn, sann retur.

### 2.2 Sanna vägar (GUI/playback)

- [x] `player.play()` returnerar bool och kan neka när en inspelning äger VLC; gemensam `_interrupt_recording()` används av zap, sleep och close.
- [x] `_record_history()` räknar zap bara efter lyckad `play()`, delar EPG-uppslag och debouncar paneluppdateringar.
- [x] Filter behåller markering/scroll och visar explicit tomt läge; Discover debouncas 140 ms.
- [x] Fjärrkommandon returnerar false för no-op och öppnar inga modaler; `commands` räknas bara efter faktiskt kommando.
- [x] Sleep-timer skyddar inspelning, stoppar båda däcken, synkar combo/chip och kan skjutas upp till en kommande inspelning.
- [x] Dead-URL/scan invaliderar kanalvyn och uppdaterar Stats.
- [x] Inga undo-poster eller framgångstexter för no-op; `channel_numbers`/extra-tabeller använder explicita transaktioner.
- [x] Utvalda dialoger får `WA_DeleteOnClose`.
- [x] Watchdog använder playerens rankade kandidatlista; alla VOD-vägar använder `_play_with_resume()`; en enda "inspelning klar"-notis.

### 2.3 Nya pro-funktioner

1. **🎯 APEX Focus Mode** — automatisk, uppspelningsmedveten dold sidopanel efter 8 s idle; rörelse eller `Alt+F` visar allt igen; liten status-chip med inspelning/sleep/deck. Ingen ny flik, inget nytt fönster.
2. **🕰 APEX Time-Travel Viewer** — en sammanslagen, lokal tidslinje av historik, undo-steg, aktiviteter och inspelningar med "spela igen" och "ångra hit". `undo_manager.undo_to()` är fail-closed och returnerar `(changed, failed)`.
3. **🧳 APEX Recovery Bundle** — ett enda lokalt, redacterat ZIP med diagnostik, manifest och SHA256; `verify()` kontrollerar integritet och vägrar sökvägar/secret-liknande namn. Ingen uppladdning, ingen auto-restore.

### 2.4 Oförändrade kontrakt

- `epg_programs` har exakt fyra kolumner, genrer i `epg_genres`.
- `profile_meta.json` förblir `format = 6`; `flow_metrics.VERSION = 1`.
- `safe_io.redact()` är enda redaction-boundary.
- Inga nya körberoenden (`PyQt5`, `python-vlc`), inga nätverksanrop i nya funktioner, ingen ny port, ingen ny flik före Live TV.
- Tom remote-PIN = no-auth; odekrypterbar = 503; DB-osäkerhet = fail closed.

---

## Del 3 — Verifiering

Alla körningar gjordes lokalt med `C:\Users\Genc\Desktop\JarvisProjects\hmm\iptv_player\.venv\Scripts\python.exe`, från `iptv_player`. Inga externa tjänster anropades.

- [x] **V20-harness:** `v20_smoke.py` → `V20 SMOKE: 61 checks, 0 failures`. Täcker PIN-ledger/vault/cache, extraction, EPG-genrer, scheduling, import/restore/diagnostics, undo, sann GUI, de tre nya funktionerna och oförändrade kontrakt.
- [x] **Hela sviten V4–V20:** `final_suite_v20.ps1` → `FINAL_SUITE checks=1454 bad=0`. Fördelning: v4 29, v4_settings 0, v5 26, v6 35, v7 35, v8 57, v9 76, v10 56, v11 63, v12 71, v13 124, v14 167, v15 232, v16 292, v17 44, v18 37, v19 49, v20 61. En transient `WinError 10053` sågs i v14 under en mellankörning; isolerat gav `V14 SMOKE: 167 checks, 0 failures` och den slutliga sviten var helt ren.
- [x] **Kompilering:** `py_compile` på alla 61 `.py`-filer i projektroten → `PY_COMPILE total=61 bad=0`.
- [x] **Live-test:** `live_v20.ps1` → titel `🦎 GaGGo 420 IPTV Pro v20.0 APEX PRO • Made by GaGGo`, `/`, `/api`, `/help`, `/now`, `/epg`, `/macros`, `/recordings`, `/health`, `/rules` alla `200` (9/9), `CLOSE_MAIN_WINDOW=True`, `PROCESS_ALIVE=False`, `SHUTDOWN_CLEAN=True PHASE=clean`, `PORT_AFTER=0`, inga GaGGo-fönster kvar.
- [x] **Isolerat PIN-test:** `pin_v20.py` mot en temporär vault → `PIN_CORRUPT=503 PIN_EMPTY=200 SERVER_STOPPED=True`, `PIN_V20: 2 checks, 0 failures`. Odekrypterbar token fail-closar; tom PIN förblir no-auth.
- [x] **Synk:** `sync_v20.ps1` → `SYNC copied=117 tracked=117 mismatch=0 dst_only=0` till `E:\hmm`. Databaser, sessioner, vaults och andra personliga state-filer exkluderas.
- [x] **Paketering:** `build_v20_installer.ps1` → `BUILD_V20 items=115`; `zip_v20_installer.ps1` → fyra ZIP:ar om **850 463 byte** vardera: `GaGGo_420_IPTV_Pro_v20_Apex_Installer.zip`, `...v18_TruthFirst...`, `...v17_Ultimate...`, `...v16_Ultimate...`.
- [x] **Arkivverifiering:** `verify_v20_zip.ps1` på alla fyra → `ZIP_VERIFY entries=114 checked=110 mismatch=0 leaks=0 missing=0` för varje arkiv. `MEGA_PLAN_V20.md`, `DISCOVER_AND_THEME.md`, `requirements.txt` och installer-filerna finns i paketet; inga hemligheter, databaser eller state-filer läcker med.
- [x] **Dokumentation:** `IPTV_PRO_README.md` har V20 som latest med V19 som previous, `DISCOVER_AND_THEME.md` är uppdaterad till V20, `requirements.txt` har oförändrade körberoenden med V20-kommentar, och `INSTALL_README.md` i arkiven beskriver APEX PRO och verifieringssiffrorna.
- [x] **Oförändrade kontrakt:** `epg_programs` har exakt fyra kolumner och genrer i `epg_genres`; `profile_meta.json format = 6`; `flow_metrics.VERSION = 1`; `safe_io.redact()` är enda redaction-boundary; inga nya beroenden, portar, nätverksanrop eller flikar före Live TV.

Inga platshållare kvar i Del 1–3. Alla åtgärder i Del 2 är markerade `[x]` och har verkligt stöd i källan och i harnessen ovan.

---

## Status

✅KLAR — V20 APEX PRO är självanalyserad, implementerad, verifierad, synkad och paketerad. Alla ändringar lämnas ocommittade; katalogen är inte ett git-repo.
