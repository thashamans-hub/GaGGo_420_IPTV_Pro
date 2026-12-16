# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V12 "NEXT LEVEL XII"

## Självanalyserad och självutförd — 2026-11-24 — ✅ KLAR

V11 låste appen: credentials i vila, POST/CSRF, A–B Compare Deck och
ångringsbara arbetsflöden. **V12 gör den snabbare, smartare och mer personlig —
utan att släppa kontrollen.**

Inga nya beroenden. Inga nätverksanrop i de nya funktionerna. Allt destruktivt
kan ångras. Ingen ny flik före Live TV.

---

## Del 1 — Självanalys

Tre parallella auditorer lämnade prioriterade fynd med exakta insättningspunkter.

### Auditor A — startup, trådar och livstid

- `_closed` sattes men lästes aldrig; callbacker kunde köra efter `closeEvent`.
  En single source of truth behövdes (`gui_complete.py:278`, `:5600`).
- Ambient-overlayets `_clock_timer` och equalizern läckte efter stängning
  (`ambient.py:354`).
- Timers satt på spelarobjektet, inte på fönstret; fönstret stängde fel timer.
  `player.py:543` (`shutdown`) behövde anropas, inte bara `stop()` (`:569`).
- Archive-scan kunde fortsätta efter att DB:n stängts; ingen cooperative cancel,
  ingen single-flight (`background_update_manager.py:114`, `:125`, `:129`,
  `:394`).
- Nedräkningen frågade DB:n en gång per sekund trots att schemat nästan aldrig
  ändras (`gui_complete.py:3708`).

### Auditor B — EPG och inspelningar

- En cap:ad men komplett EPG klassades som `full`, vilket lät global stale
  cleanup radera program för kanaler som aldrig syntes i urvalet
  (`epg_manager.py:94`–`:160`).
- Trunkerad gzip kastades bort i sin helhet av `gzip.GzipFile` trots att XML:en
  gick att rädda (`epg_manager.py:46`).
- `exists()` blockerade omplanering även efter avslutad/felad inspelning;
  kraschade `recording`-rader blev evigt aktiva (`recording_scheduler.py:102`,
  `:172`).
- `tvg_id` försvann i M3U/URL-import och undo; EPG-mapping hade ingen
  normaliserad kolumn, så `"TV 4"` hittade inte `"TV4"` (`epg_mapping.py:29`,
  `:96`).
- XMLTV-källan sparades inte när användaren tryckte "Hämta nu" i Inställningar
  (`settings_dialog.py:490`).

### Auditor C — nya lokala funktioner och UX

- Palettens kommandon levde som inline-tupler medan genvägar och hjälp text
  duplicerades; en registry behövdes som single source of truth.
- 11 347 kanaler, 1 268 `dead_urls` och 161 `watch_history`-rader (cap 200)
  gav underlag till regelbaserade vyer och en lokal digest.
- `url` fick aldrig vara ett valbart fält i en sparad regel; `eval`/`exec`
  förbjöds. Export/import måste gå genom samma saneringsväg som profilen.
- Insights måste vara read-only, redacterad och skyddad mot CSV-formel-injektion.
- Cleanup Console och History 2.0 fick medvetet vänta (V12.1 / fast follow).

---

## Del 2 — Åtgärder

### A. Stabilitet och trådar

- `IPTVMainWindow._is_closed()` (`gui_complete.py:278`) är nu den enda
  kontrollen för köade callbacks. `closeEvent` (`:5600`) stoppar
  `_filter_debounce`, alla timers inklusive `_epg_search_timer`, OSD:n,
  `AmbientOverlay.stop()` (`ambient.py:354`), riktig
  `EmbeddedVideoPlayer.shutdown()` (`player.py:543`) och
  `updater.request_stop()`.
- `BackgroundUpdateManager` har `_stop_event`, `request_stop()`, `stopped()`
  (`:125`/`:129`), `threading.Lock` för archive single-flight (`:114`, `:394`)
  och rapporterar `"delvis"` när en scan avbröts.
- `recording_scheduler.init_table()` (`:31`) har `_INITIALIZED`-guard; inte
  längre DDL en gång per sekund. Countdown-cachen är 10 s (`:3708`).

### B. Dataintegritet

- `_inflate_limited()` (`epg_manager.py:46`) använder `zlib.decompressobj`
  med gzip-wrapper, så en trunkerad stream behåller sin dekodade XML.
- `_parse_limited()` (`:94`) skiljer **`full` / `bounded` / `''`**. En komplett
  feed som når row- eller channel-cappen är `bounded` och får aldrig trigga
  stale cleanup. genre-rensning följer programmens nycklar och `genres()` är
  deterministiskt newest-first.
- `exists()` (`:102`) är status-aware med 300 s grace och `stop_ts`;
  `mark_stale(active_id=...)` (`:102`) räddar kraschade `recording`-rader;
  `has_conflict()` (`:172`) blockerar overlap i GUI, auto och remote.
  Endast en due-start per tick. `days` valideras 0–6.
- Provenans förs vidare: `tvg_id` i M3U/URL-import och undo; EPG-mapping fick
  `normalized_name` + backfill + index (`epg_mapping.py:29`–`:115`), endast
  manuella overrides skyddas och `_resolve_epg_channel()` är deterministisk.
- `settings_dialog._persist_epg_sources()` (`:490`) sparar redigerad källa
  före "Hämta nu".

### C. Top 3 nya funktioner

1. **Command Registry + Palette 2.0** — `command_registry.py` med
   `Command`/`Registry`, alias-, kategori- och genvägssökning samt
   `help_text()`. `gui_complete.py:1538` bygger 56 kommandon i 7 kategorier med
   keywords och genvägar. Paletten, `Ctrl+H`-hjälpen och genvägarna läser samma
   registry. `palette_recent` lagrar nu kommando-id:n, inte visningssträngar.
2. **Smart Collections** — `smart_collections.py`: strict grammar med
   `FIELDS`/`OPS`, `url` förbjudet, inget `eval`/`exec`, max 8 villkor och 50
   samlingar. GUI:n (`gui_complete.py:1681`) har preview, spara/ta bort med
   undo, export/import och ett filter direkt i Live TV (`:2293`). Kanalvyn
   räknas om en gång per populate, inte per tangenttryck (`_collection_context`).
3. **Insights / Weekly Digest** — `insights.py` aggregerar lokalt (read-only)
   och `gui_complete.py:1862` visar 7/30/90 dagar. TXT/CSV går via
   `safe_io.redact()`; CSV-celler skyddas mot `= + - @`. Rapporten visar
   explicit caveat att `watch_history` är cap:ad till 200 rader.

Genvägar: **Ctrl+Shift+C** (Smart Collections), **Ctrl+Shift+I** (Insights),
**F1/Ctrl+H** (hjälp med kommandoindex). Ingen ny flik lades till före Live TV.

### D. Säkerhet och profil

- Remote mutations kräver POST + CSRF; lokal GET-kompatibilitet är kvar endast
  för loopback. `X-Gaggo-PIN` fungerar utan varning; legacy `?pin=` fungerar
  fortfarande men flaggas med `X-Gaggo-PIN-Deprecated` (`remote_server.py:391`).
  Tom PIN är fortfarande no-auth.
- TLS-fallback är av som standard; self-signed/legacy kräver explicit lokal
  opt-in `allow_insecure_tls` (`gui_complete.py:3357`).
- Endast inkommande `play_rad:` blockeras vid icke-publik/SSRF-misstänkt URL;
  användarens egna Xtream-/LAN-källor tillåts.
- `safe_io.redact()` är fortfarande enda redaction-boundary. Profilimport
  saneras med samma `_clean_json`/`_sanitize_json_text` som export och
  fail-closar på malformed JSON.
- `maintenance.py` skriver/läser `v12_state.json` med validerade
  samlingsdefinitioner och inga URL:er. `profile_meta.json` behåller
  `format: 6`.

### Medvetet uppskjutet

- Cleanup Console → V12.1.
- History 2.0 → fast follow.

---

## Del 3 — Verifiering

- `py_compile`: **47/47** aktiva `.py`-filer, 0 fel.
- Regression: V4 29, V4 Settings OK, V5 26, V6 35, V7 35, V8 57, V9 76,
  V10 56, V11 63, V12 **71** = **448 kontroller, 0 fel**.
- V12-smoken täcker registry, samlingsgrammar (url/eval/numeric), evaluate,
  export/import, insights redaction + CSV-injektion + 200-radscaveat,
  scheduler status/konflikt/stale, trunkerad gzip, capped-EPG-status,
  GUI-wiring, trådstopp och profilens `v12_state.json`.
- Profil-roundtrip ingår i smoken: `format=6`, `v12_state.json` skrivs,
  importeras och samlingen läses tillbaka oförändrad.
- Live-app: fönster **1616×979** vid **(152,15)** på 1920×1080 (centrerat mot
  arbetsytan). Endpoints `/`, `/now`, `/epg`, `/macros`, `/recordings`,
  `/health`, `/rules`, `/api` gav **HTTP 200**. Port `8420` är ledig efter test.
- Synk: 94 spårbara kod/dok-filer till `E:\hmm`, hash-kontroll
  **0 mismatch / 0 dst-only**. Lokal state/credentials
  (`.credentials.vault.json`, `media_catalog.json`, `remote_security.json`, DB,
  session/crash/state-vault) synkas inte.
- Alla ändringar lämnas **ocommittade**.
