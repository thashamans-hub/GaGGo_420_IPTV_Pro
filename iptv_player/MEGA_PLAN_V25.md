# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V25 "APEX SENTINEL"

**Made by GaGGo.** Planen skrevs efter en read-only självanalys av den
levererade V24-koden och innan någon V25-kod ändrades. V25 behåller V24:s
verifierade beteende, samma huvudfönster, samma spelväg, samma
redactionsgräns (`safe_io.redact()`) och samma lokala datakällor. Inga nya
paket, inga nätverksanrop, inga nya binds, inga nya flikar.

---

## Del 1 — Självanalys (före ändring)

### 1.1 Vad V24 redan gör

V24 har tre rena APEX NEXUS-moduler: `resume_radar` (ärliga resume-punkter),
`epg_spectrum` (genre/täckning) och `macro_foundry` (allowlist-audit).
Tillsammans med V22–V23:s `channel_doctor`, `zap_queue`, `proof_ledger`,
`zap_compass`, `apex_telemetry`, `trend_scope`, `schedule_lab` och
`source_inventory` finns fjorton palettkommandon. Alla är modala dialoger i
samma fönster med `Qt.WA_DeleteOnClose`, word-wrapad footer och
`Stäng → dlg.accept`. Fjärrtråden öppnar aldrig modaler; APEX-kommandona är
palett-only och finns inte i remote-allowlisten.

V24 fixade också de två senaste symptomen: tyst ljud (för tidig one-shot,
asynkron libvlc och dubbla decks) och frysning vid avslut (synchron
`libvlc_media_player_stop()` utan timeout). Båda fixarna är verifierade men
deras *tillstånd* är bara synligt i loggar och `state_vault.json` — inte i
appen.

Baslinjen före V25: `FINAL_SUITE checks=1619 bad=0`,
`PY_COMPILE total=83 bad=0`, `V24_DIALOGS_RUNTIME 11/0`,
`ALL_BUTTONS_V24 450/0`, `BOUNDED_SHUTDOWN_V24 15/0`,
`AUDIO_PATH_V24 8/0`, live-GUI med aktiv WAV `clean` på 0,986 s.

### 1.2 Data som fortfarande är underutnyttjad

| Data | Nuvarande användning | Lucka V25 |
| --- | --- | --- |
| Aktiv deck, `_mute_intent`, retry-timer, ljudspår | `player.py` applicerar och loggar, men ingen samlad vy | Ingen preflight som säger *varför* ljudet är tyst just nu och om retry-loopen fortfarande är armed |
| `state_vault.json` (`shutdown_phase`, `shutdown_clean`, senaste fel) | Health Center visar råa fält | Ingen ärlig tolkning av `closing`/`incomplete` som kvarlevande incident |
| `crash_log.txt` (`audio.apply`, `audio.device`, timeout-rader) | Felsöks manuellt | Ingen rankning av återkommande ljud-/avslutsfel med tidsstämplar och redaction |
| `command_registry` + `gui_complete` + `remote_server._CMD_*` | Palett, knappar och fjärr var för sig | Ingen korsrevision som hittar döda kommandon, saknade metoder eller kommandon som är synliga i fel yta |
| `recording_consent` + scheman/makron | Default-deny vid körning | Ingen samlad förklaring av vad som fick samtycke och vad som blockerades |

V25 ska inte duplicera trender, krockar, källinventering, resume, EPG-täckning
eller makroanvändning. De tre nya vyerna svarar på andra frågor:
**är appen redo just nu?**, **vad har hänt tidigare?**, ** är kommandoytan
sann?**.

### 1.3 Kontrakt som inte får brytas

- Exakt två körberoenden: `PyQt5>=5.15.10,<6` och `python-vlc>=3.0.20,<4`.
- V7-schema, `profile_meta.json format = 6`, `flow_metrics.VERSION = 1`.
- `player.play()` behåller explicita `return False`/`return True` och VOD-linjen
  `self._zap_play(d, resume_ms=pos)`.
- Remote-tuplarna och allowlisten i `remote_server.py` rörs inte.
- Inga nya bindings, inga nya flikar, inga `insertTab(0`-anrop.
- Nya rena moduler: stdlib-only, inga `sqlite3`, `open(`, `urlopen`,
  `requests` eller `QDialog`. De får redan laddade rader/snapshots och skickar
  all text genom `safe_io.redact()`.
- Fönstertiteln byts till `v25.0 APEX SENTINEL`; äldre versionsassertioner
  utökas additivt, aldrig ersätts.
- `final_suite_v25.ps1` behåller 1200 ms sleep, ett retry vid
  `ConnectionAbortedError` och räknaren `(?m)^(?:OK|PASS)\s`.
- Exakt ZIP-storlek dokumenteras bara i roten `IPTV_PRO_README.md`.

### 1.4 Kandidatbedömning

| Rank | Funktion | Värde | Risk | Beslut |
| --- | --- | --- | --- | --- |
| 1 | **APEX Sentinel Pulse** — preflight av ljud, deck, timers, stängning och samtycke | Högst: gör V24-fixarna förståeliga i appen i stället för bara i loggen | Låg: ren snapshot-funktion | Implementeras |
| 2 | **APEX Incident Forensics** — redacterad händelsetidlinje och återkommande fel | Hög: kortar avståndet från symptom till orsak | Låg: rader injiceras, inget läses i modulen | Implementeras |
| 3 | **APEX Command Drills** — korsrevision av palett, GUI-metoder och fjärr-allowlist | Hög: hittar döda kommandon innan användaren gör det | Låg: statiska snapshots, inget körs | Implementeras |
| 4 | Backup Sentinel — integritet på backup-ZIP:ar | Medel | Överlappar Health Center och kräver fil-I/O i GUI:t | Skjuts upp |

---

## Del 2 — Plan och genomförande

### 2.1 Nya APEX SENTINEL-moduler

| Modul | Kommando | Dialog | Sysselsättning |
| --- | --- | --- | --- |
| `apex_pulse.py` | `apex.pulse` | `_show_apex_pulse()` | Hälsokontroll med allvarlighetsgrad: ljudutgång, exakt en hörbar deck, retry-timer, stängningsbudget, DB-lås, fjärrlyssnare, samtycke. Inga ändringar |
| `apex_forensics.py` | `apex.forensics` | `_show_apex_forensics()` | Tidslinje över redacterade lokala händelser, grupperade återkommande fel och förslag på nästa steg. Ingen logg skrivs |
| `apex_drills.py` | `apex.drills` | `_show_apex_drills()` | Korsrevision: palettkommandon mot GUI-metoder, remote-allowlist, dubbletter och tomma etiketter. Inget kommando körs |

Alla tre är stdlib-only, deterministiska, boundary-redacterade och buntade.
De läggs till som tre 6-tuplar **efter** `apex.macros` med tom bindning.
Titeln blir `🦎 GaGGo 420 IPTV Pro v25.0 APEX SENTINEL  •  Made by GaGGo`.

### 2.2 Gemensam lokal läsare

`gui_complete.py::_v25_rows()` bygger vidare på den skyddade V24-läsaren och
samlar en ofarlig snapshot: aktiv deck, `_mute_intent`, retry-timer och
ljudspår från `player.py`; `state_vault.load()`; de sista redacterade
`crash_log`-raderna via `safe_io.redact()`; `command_registry.commands()`;
`remote_server._CMD_PREFIXES`/`_CMD_EXACT`; samt `recording_consent`-status.
Inga nya tabeller, inga skrivningar, inga credentials, inga stream-URL:er.

### 2.3 Oförändrat

Samma två körberoenden, samma V7-schema, samma `format = 6`, samma
`flow_metrics.VERSION = 1`, samma fail-closed PIN (tom = no-auth, korrupt =
503), samma remote-allowlist, samma spelväg och samma undo/redo-primitiver.
Alla tre paneler är read-only: inget destruktivt steg finns, så undo behövs
inte; varje panel säger uttryckligen att inget ändrades.

---

## Del 3 — Verifiering

1. `v25_smoke.py` — riktade tester för de tre modulerna, GUI-integrationen och
   de oförändrade kontrakten.
2. `final_suite_v25.ps1` — V4–V25 med oförändrad räknelogik.
3. `py_compile_v25.py` — alla Python-filer utanför undantagskatalogerna.
4. `v25_dialogs_runtime.py` — fjorton dialoger offscreen.
5. `live_v25.ps1` — titel, nio endpoints, ren nedstängning, port 8420.
6. `pin_v24.py`, `clean_offline_v24.py`, `all_buttons_v24.py`,
   `audio_path_v24.py`, `bounded_shutdown_v24.py` — oförändrade kontrakt.
7. `sync_v25.ps1` → `build_v25_installer.ps1` → `zip_v25_installer.ps1` →
   `verify_v24_zip.ps1` → `final_check_v25.ps1`.

Exakta resultat förs in i Del 4 när alla körningar är gröna. Det exakta
ZIP-byte-talet dokumenteras endast i roten `IPTV_PRO_README.md`, aldrig i en
packad fil — annars skulle dokumentationen ändra sin egen ZIP-storlek.

---

## Del 4 — Resultat

| Kontroll | Resultat |
| --- | --- |
| `final_suite_v25.ps1` (V4–V25) | `FINAL_SUITE checks=1643 bad=0` |
| `py_compile_v25.py` | `PY_COMPILE total=86 bad=0` |
| `v25_smoke.py` | `V25_SMOKE: 24 checks, 0 failures` |
| `v25_dialogs_runtime.py` | `V25_DIALOGS_RUNTIME: 14 checks, 0 failures` |
| `all_buttons_v24.py` | `ALL_BUTTONS_V24: 448 checks, 0 failures`, `113` unika kommandon, `34` bindingar, inga nya Utforskarfönster (`before=2 after=2`) |
| `pin_v24.py` | `PIN_V24: 2 checks, 0 failures` (korrupt vault → 503, tom → 200) |
| `clean_offline_v24.py` | `CLEAN_OFFLINE_V24: 12 checks, 0 failures` |
| `audio_record_v24.py` | `AUDIO_RECORD_V24: 21 checks, 0 failures` |
| `audio_path_v24.py` | `AUDIO_PATH_V24: 8 checks, 0 failures` |
| `bounded_shutdown_v24.py` | `BOUNDED_SHUTDOWN_V24: 15 checks, 0 failures` |
| `v11_smoke.py` (omkörning efter transient HTTP-avbrott) | `V11 SMOKE: 63 checks, 0 failures` |
| `live_v25.ps1` | Titel `v25.0 APEX SENTINEL`, HTTP `/ /api /help /now /epg /macros /recordings /health /rules` = `200`, `CLOSE_MAIN_WINDOW=True`, `PROCESS_ALIVE=False`, `SHUTDOWN_CLEAN=True PHASE=clean`, `PORT_BEFORE=0 PORT_AFTER=0`, `WINDOWS_LEFT=` |

---

## Del 5 — Genomförande och gränser

### 5.1 Faktiska fynd från självanalysen

- `gui_complete.py` har ingen `QMenuBar` och inga `QToolBar`; upptäckbarheten
  ligger i kommandopaletten, generated help och befintliga header-knappar.
  V24-panelerna är palett-only. V25 följer samma mönster: tre 6-tuplar med
  tom bindning efter `apex.macros`, alltså inga nya shortcuts och inga nya
  flikar (`insertTab(0` finns fortfarande inte).
- `_v23_rows()`/`_v24_rows()` är redan skyddade läsare med egna
  `try/except sqlite3.Error` och `conn.close()` i `finally`. V25:s
  `_v25_rows()` bygger vidare på dem och lägger till runtime-värden **by
  value**. Den öppnar en kort SQLite-anslutning bara för att avgöra om
  `playback_positions` är låst, och läser de sista 120 loggraderna via
  `safe_io.redact()`.
- `player.py` exponerar allt Pulse behöver: `_active_player()`,
  `_last_played_player`, `_mute_intent`, `_audio_timer`, `_audio_attempts`,
  `_manual_audio_track` och verifierade `audio_get_*`-värden. Pulse läser dem
  men anropar aldrig `set_mute_intent()`, `shutdown()` eller något annat som
  ändrar tillstånd.
- `remote_server._CMD_EXACT`, `_CMD_PREFIXES` och `_validate_command()` är
  oförändrade. Drills får allowlisten injicerad som data. Inget APEX-id lades
  till i fjärrdispatch eller i remote-modulen.
- `activity_log.recent()` gör ett `CREATE TABLE IF NOT EXISTS` innan SELECT,
  så modulerna får raderna injicerade i stället för att läsaDB:n själva. Det
  håller gränsen "stdlib + safe_io" intakt i alla tre nya moduler.

### 5.2 Åtgärder och gränser

- De tre modulerna har samma API som V24 (`fingerprint`, `build`, `summarize`,
  `format_report`, `empty_state`), redacterar **före** truncering och gör en
  sista `safe_io.redact()` på hela rapporten. URL-liknande etiketter blir
  `fp:` + 16 hex tecken; råa stream-URL:er och credentials kan inte lämna
  modulerna.
- Alla tre dialoger använder befintligt `QDialog`-skelett med
  `Qt.WA_DeleteOnClose`, read-only `QTextEdit`, word-wrapad footer och
  `Stäng → dlg.accept`. Ingen dialog skriver, spelar, mute:ar eller startar
  om något; därför behövs ingen undo.
- Testarnas klick på *varje* kontextmenyaction öppnade tidigare riktiga
  Utforskarfönster via `os.startfile` (`📁 Open folder`). `all_buttons_v24.py`
  stubbar nu både `os.startfile` och `QDesktopServices.openUrl`; kontrollen
  `before=2 after=2` visar att inga nya fönster skapas. Detta var orsaken till
  de upprepade Utforskarfönstren på skrivbordet, inte en appbugg.
- Äldre harnessar fick additiva OR-villkor för den nya titeln och det nya
  `requirements.txt`-headret. Ingen gammal assertion togs bort.
- `v11_smoke.py` drabbades en gång av en transient
  `ConnectionAbortedError` i lokal HTTP-testservern; omkörning gav
  `63 checks, 0 failures`. Ingen kodändring gjordes för det symptomet.

---

## Del 6 — Slutkontroll

- [x] Självanalys skrevs före kodändring
- [x] Tre rena lokala moduler implementerade och redacterade
- [x] Palett och dialoger integrerade i samma fönster
- [x] README, requirements, landing och installerns README uppdaterade
- [x] Hela V4–V25-sviten, kompilering, dialoger, live, PIN och `clean` gröna
- [x] Synk, bygge, ZIP och verifiering klara

✅KLAR
