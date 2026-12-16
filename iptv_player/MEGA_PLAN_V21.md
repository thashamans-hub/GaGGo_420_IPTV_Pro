# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V21 "APEX PRO"

**Made by GaGGo.** Denna fil är den självanalyserade planen som skrevs före
implementationen och som sedan utfördes, kontrollerades och dokumenterades.

---

## Del 1 — Självanalys (före ändring)

Tre parallella granskningar läste källkoden i `iptv_player/` utan att ändra något.
Alla fynd verifierades mot konkreta rader; inget antagande fick styra ett_byte.

### 1.1 Backend & säkerhet (B1–B12)

| ID | Fynd | Konsekvens om inget görs |
| --- | --- | --- |
| B1 | `safe_io.redact()` såg bara `key=value`, inte `X-Api-Key: …`, `api_key: …`, `pin: 1234` eller korta `Bearer`/`Basic` | Hemligheter kunde läcka till logg, toast, tooltip och export |
| B2 | `safe_extract()` skrev medlemmar direkt; en senare korrupt medlem kunde ha överskrivit en tidigare bra fil | Restore kunde lämna halvvägs skrivna filer |
| B3 | PIN-failure-ledgern nollställdes av en stale skrivning | En lyckad PIN kunde återblockeras |
| B4 | Backoff räknades fel och överlevde inte block | Gissningsfrekvensen kunde återställas genom att blocket passerade |
| B5 | DPAPI-buffern frigjordes inte i ett felfäll | Kvarvarande secret i minnet |
| B6 | `recording_scheduler.last_error` rensades av en senare lyckad poll | Ett riktigt DB-fel sågs som "inget att spela in" |
| B7 | `channel_numbers.py` / `epg_manager.py` stängde inte alltid sin connection | Lås kunde hänga kvar i DB:n |
| B8 | `local_cache._GENERATIONS` växte utan bound | Minnesläcka vid många invalideringar |
| B9 | Profilimport skrev redacterade URL:er tillbaka som om de vore spelbara | Favoriter/historik blev oanvändbara efter import |
| B10 | Backup-ZIP kunde importeras utan `testzip()` | Korrupt backup sågs som giltig |
| B11 | `undo()/redo()` returnerade sant även när stacken inte ändrades | Phantom-undo och falsk återkoppling |
| B12 | Toast-listan hade ingen hård gräns i `_items` | Burst kunde växa UI:t obegränsat |

### 1.2 GUI & hotpaths (G1–G12)

| ID | Fynd |
| --- | --- |
| G1 | `_commit_zap()` returnerade aldrig ett värde — "ingen kanal" sågs som lyckad fjärr-zap |
| G2 | `player.play()` kunde returnera ett icke-bool värde vid VLC-vägran |
| G3 | Inspelning kunde rapporteras "saved" utan att VLC startade sout eller skapade en fil |
| G4 | Favorit-toggle saknade undo (misstag i 10k-lista gick inte att ångra) |
| G5 | `_push_undo()` tog inte emot det redo-argument som V19-anropare redan skickade |
| G6 | Discover-refresh rapporterade "uppdaterad" även vid undantag/noll objekt |
| G7 | `_render_discover()` kunde köra efter fönsterstängning |
| G8 | `_all_positions()` läste hela positionstabellen på varje tangenttryck |
| G9 | `_on_position_saved()` skrev B-däckets titel under A-däckets namn och behöll avslutade objekt |
| G10 | `NothingSpecial` räknades som bevis på live-stream |
| G11 | Debounce-timers kunde överleva DB-stängningen |
| G12 | EPG-synk lämnade "Hämtar…" hängande och rapporterade aldrig riktigt utfall |

### 1.3 Uppspelning & automatisering (P1–P10)

| ID | Fynd |
| --- | --- |
| P1 | Malformed URL:kunde nå VLC och senare svartlistas som "död stream" |
| P2 | Backup-URL:er filtrerades inte på struktur |
| P3 | Varje ny zap fortplantade gamla freeze/scope-prover |
| P4 | `_play_index()` hade inget entydigt `False` vid "alla strömmar failade" |
| P5 | Fast tröskel i watchdog passade inte långsamma live-strömmar |
| P6 | VLC-statistik lästes från fel objekt (MediaPlayer i stället för Media) |
| P7 | Okända mätvärden visades som 0 i stället för "okänt" |
| P8 | `get_fps()` är depricerad och gav fake "HW"-märkning |
| P9 | Signaldata hade ingen redaction-safe exportform |
| P10 | Ingen lokal, förklarbar kanalrekommendation fanns — historik användes bara till Continue Watching |

### 1.4 Slutsats

Inget av fynden krävde nytt beroende, nätverksanrop, ny flik före Live TV eller
publicering av stream-URL:er. Alla kunde lösas lokalt i befintliga moduler.

---

## Del 2 — Plan och utförande

### 2.1 Tre nya lokala primitiver

| Modul | Syfte | Kontrakt |
| --- | --- | --- |
| `zap_compass.py` | APEX Zap Compass — förklarbara kanalförslag | Läser bara redan laddad `watch_history` + kanalista + valfri EPG. Tom historik = tom lista, aldrig gissning. Alla etiketter via `safe_io.redact()`. Deterministisk sortering. |
| `freeze_guard.py` | APEX Freeze Guard — adaptiv stall-detektering | Bounded `ClockWindow`, `MIN_THRESHOLD=2`, `MAX_THRESHOLD=20`, `FALLBACK_THRESHOLD=8`. `decide()` kräver minst 3 användbara steg och 2 upprepade stillaståenden innan failover. Saknad data = `unknown`. |
| `signal_scope.py` | APEX Signal Scope — ärlig VLC-HUD | `ScopeWindow` läser `Media.get_stats(MediaStats())`. `None` för okända mätvärden, `quality='unknown'` i stället för nollor. `sparkline()` har fast bredd och explicit tomt läge. |

### 2.2 Integration i befintligt fönster

- `player.py`: `signal_badge` i befintlig pro-bar, `_vlc_stats()` från aktiv `Media`,
  Freeze Guard i `_check_stream_health()`, `_valid_media_url()` före VLC, bool från
  `play()`/`_play_index()`, och sann filkontroll vid inspelningsstopp.
- `gui_complete.py`: `apex.compass` → `_show_zap_compass()` och `apex.telemetry` →
  `_show_apex_telemetry()` i samma command registry som palett/hjälp. Inga nya
  flikar, inga nya fönster före Live TV, inga nätverksanrop.
- Återstående backend-fixar: redaction (B1), staging (B2), ledger (B3/B4),
  DPAPI-buffer (B5), DB-fel (B6), connection-stängning (B7), generations (B8),
  SHA256-fingerprint (B9), `testzip()` (B10), sann undo (B11), toast-bound (B12).
- GUI/playback-fixar: G1–G12 och P1–P10 enligt tabellerna ovan.

### 2.3 Oförändrade kontrakt (medvetet orörda)

- V7-schema: `epg_programs` har exakt fyra kolumner; genrer ligger i `epg_genres`.
- `profile_meta.json format = 6`.
- `flow_metrics.VERSION = 1`.
- `safe_io.redact()` är enda redaction-boundary.
- Tom remote-PIN = no-auth; odekrypterbar PIN = `503`.
- Failure-ledger, restore och undo förblir fail-closed.
- Endast lokala filer, Archive.org public domain, TMDB metadata/trailers/legal
  links och egna betalda Xtream-abonnemang. Ingen crawl-expansion eller
  publicering av stream-URL:er.

---

## Del 3 — Verifiering (efter ändring)

### 3.1 Resultat

- `v21_smoke.py`: **45 kontroller, 0 fel**
- Hela V4–V21-sviten (`final_suite_v21.ps1`): **1499 kontroller, 0 fel**
- `py_compile`: **73 filer, 0 fel**
- Offscreen körning av båda nya dialogerna (`v21_dialogs_runtime.py`): **3 kontroller, 0 fel** — `v21.0 APEX PRO`, `COMPASS_OK=True`, `TELEMETRY_OK=True`
- Live: fönster `v21.0 APEX PRO`, 9/9 endpoints `200`, ren stängning
  (`shutdown_clean: true / phase: clean`), port `8420` ledig, inga kvarvarande
  GaGGo-fönster
- Isolerat PIN-test: korrupt vault → `503`, tom vault → `200`
- Synk till `E:\hmm`: alla spårade filer matchar, inga hemligheter kopierade
- Desktop-ZIP:ar: fyra identiska, rena arkiv; `ZIP_VERIFY mismatch=0 leaks=0 missing=0`

### 3.2 Reproduktion

```powershell
$py = 'C:\Users\Genc\Desktop\JarvisProjects\hmm\iptv_player\.venv\Scripts\python.exe'
Set-Location 'C:\Users\Genc\Desktop\JarvisProjects\hmm\iptv_player'
& $py 'C:\Users\Genc\AppData\Local\Temp\opencode\v21_smoke.py'
& 'C:\Users\Genc\AppData\Local\Temp\opencode\final_suite_v21.ps1'
```

### 3.3 Fast landningssida

Den fasta, statiska sidan `GAGGO_V21_LANDING.html` ligger i projektroten och
kopieras oförändrad till `iptv_player/GAGGO_V21_LANDING.html` så att även
installationspaketet innehåller samma fil (identisk SHA256). Den innehåller
funktioner, gränser, verifieringssiffror och "Made by GaGGo" — inga externa
skript, inga nätverksanrop och inga stream-URL:er.

---

## ✅KLAR

V21 är självanalyserad, planerad, utförd, fullt verifierad, synkad och paketerad.
Alla ändringar är lokala och ocommittade.
