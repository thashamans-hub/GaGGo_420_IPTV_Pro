# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V23 "APEX PRIME"

**Made by GaGGo.** Den här planen skrevs efter tre parallella, read-only
granskningar av den levererade V22-koden och innan någon V23-kod ändrades.
V23 bygger vidare på samma kontrakt som V19/V20/V21/V22: samma fönster, samma
spelväg, samma redactionsgräns (`safe_io.redact()`) och samma lokala datakällor.

---

## Del 1 — Självanalys (före ändring)

### 1.1 Vad som redan finns

Källträdet innehåller 67 topnivåmoduler och 76 kompilerbara Python-filer.
Kommandopaletten byggs i `gui_complete.py::_commands()` som en cache:ad
`command_registry.Registry()`. APEX PRO-kategorin har exakt åtta 6-tuplar
(`apex.focus` … `apex.proof`), alla utan nya tangentbindningar utom `Alt+F`.
`help_text(max_per_category=8)` visar de åtta första posterna i varje kategori.
Fönstret har åtta flikar i fast ordning (`Live TV` … `History`); inget
`insertTab(0` får läggas till. Alla APEX-dialoger är modala `QDialog(self)` med
`Qt.WA_DeleteOnClose`, word-wrad footer och `Stäng → dlg.accept`. Fjärrtråden
får aldrig öppna en modal; den får state-only-svar via
`_handle_remote_cmd_safe()`.

Verifieringsmaskineriet är lika fast: `final_suite_v22.ps1` kör V4–V22 i
ordning med 1200 ms mellan varje harness, ett enda retry vid
`ConnectionAbortedError` och räknar bara rader som börjar med `OK ` eller
`PASS `. `py_compile_v22.py`, `v22_dialogs_runtime.py`, `live_v22.ps1`,
`pin_v22.py`, `sync_v22.ps1`, `build_v22_installer.ps1`,
`zip_v22_installer.ps1`, `verify_v22_zip.ps1` och `final_check_v22.ps1` är
separata steg. ZIP-storleken dokumenteras endast i roten `IPTV_PRO_README.md`
för att inte skapa en cirkulär storleksändring.

### 1.2 Outnyttjad lokal data (läst med `mode=ro` 2026-11-26)

| Data | Radereviderat | Nuvarande användning | Lucka |
| --- | ---: | --- | --- |
| `channels` | 11 321 | `playlist_health`, `channel_doctor` | Ingen enhetlig inventering per grupp/fingerprint med backup-täckning och blockering |
| `dead_urls` | 1 294 | `maintenance.health_score`, `insights` | Kopplas inte till listade kanaler eller historisk hälsa |
| `stream_health` | 10 | `stream_health.rank`, `stream_diag` | Endast kumulativa räknare; ingen täckning/staleness-vy. Inga påhittade trender |
| `activity` | 679 | `activity_log.recent`, `time_travel` | `warn` 384, `backup` 203, `system` 57; ingen jämförelse mellan perioder |
| `watch_history` | 162 | `zap_compass`, `insights`, `time_travel` | Endast en 30-dagersdigest; inga deltas eller korrelationer |
| `playback_positions` | 34 | Resume/taste | Används inte som signal för påbörjat vs avslutat |
| `epg_programs` / `epg_genres` | 25 713 / 25 570 | `EPGManager`, `auto_record` | Många kandidater men ingen icke-muterande “what-if” före schemaläggning |
| `scheduled_recordings` / `auto_record_rules` | 0 / 0 | `recording_scheduler`, `auto_record` | Perfekt för torrkörning utan skrivning |
| `scanned_sources` / `media_sources` | 526 / 1 | `background_update_manager`, `media_catalog` | Ingen mänsklig källinventering; rå URL:er får aldrig visas |

`insights.build()` gör redan en enperiodsdigest — V23 duplicerar den inte.
`safe_io.redact()` bevarar avsiktligt värdnamn i en redacterad URL, så en
inventering måste visa **envägs SHA-256-fingerprints och grupper**, aldrig ens
en redacterad URL.

### 1.3 Kontrakt som inte får brytas

- Exakt två körberoenden i `requirements.txt`: `PyQt5>=5.15.10,<6` och
  `python-vlc>=3.0.20,<4`. Inga nya paket, inga nätverksanrop.
- `epg_programs` har exakt fyra kolumner; `profile_meta.json format = 6`;
  `flow_metrics.VERSION = 1`; V7-schemat orört.
- `player.play()` behåller explicita `return False`/`return True`;
  `_play_with_resume()` behåller VOD-linjen
  `self._zap_play(d, resume_ms=pos)`; live optar in med `_count_zap`.
- Remote-tuple-literalet i `_handle_remote_cmd_safe()` och allowlisten i
  `remote_server.py` rörs inte. Nya kommandon är rena palettkommandon.
- Inga nya bindings, inga nya flikar, inga `insertTab(0`-anrop.
- Nya rena moduler får inte innehålla `sqlite3`, `open(`, `urlopen`,
  `requests` eller `QDialog`; de tar emot redan laddade rader och skickar all
  text genom `safe_io.redact()`.
- `final_suite_v23.ps1` behåller räknelogiken, sleeptiden och retry-villkoret.
- Känd teknisk skuld (`B16`, `G13`, `G15`, `G23`, `P15`, `P19`) lämnas orörd.

### 1.4 Riskbedömning av kandidatfunktioner

| Rank | Funktion | Värde | Risk | Beslut |
| --- | --- | --- | --- | --- |
| 1 | **APEX Trend Scope** — period-over-period-deltas från aktivitet, historik, hälsotäckning och flödesmätare | Högst: 679 + 162 + 34 + 10 rader får mening utan nya mätningar | Låg: ren funktion, inga skrivningar | Implementeras |
| 2 | **APEX Schedule Lab** — torrkörd EPG-kandidatlista med overlap-, duplicate- och kapacitetsvarningar | Högst direkt nytta: 25 713 program mot tomma scheman | Medel: måste spegla `has_conflict()` exakt och skriva ingenting | Implementeras |
| 3 | **APEX Source Inventory** — grupp/fingerprint-inventering med backup-, blockerings- och skanningsstatus | Hög: 11 321 + 1 294 + 526 rader saknar vy | Låg: read-only, fingerprint-only | Implementeras |
| 4 | Evidence Brief — sammanfogad rapport från doctor/proof/health | Medel | Överlappar `recovery_bundle` och `diagnostics` | Skjuts upp |

---

## Del 2 — Plan och genomförande

### 2.1 Nya APEX PRIME-moduler

| Modul | Kommando | Dialog | Sysselsättning |
| --- | --- | --- | --- |
| `trend_scope.py` | `apex.trends` | `_show_trend_scope()` | Nuvarande vs föregående period: `warn`/`error`-tryck, visningar, grupper/timmar, hälsotäckning och flow-rates. Tomma bucketar är `okänt`, aldrig noll som påhittad hälsa |
| `schedule_lab.py` | `apex.schedulelab` | `_show_schedule_lab()` | Icke-muterande preview av EPG-kandidater, overlap-par, dubbletter inom grace-fönster och trygga tidsluckor. Ingen `recording_scheduler.add()` anropas |
| `source_inventory.py` | `apex.inventory` | `_show_source_inventory()` | Rollup per grupp och envägs fingerprint: kanaler, favoriter, backup-täckning, blockerade, testade/failande och skanningsålder. Inga värdnamn eller URL:er i utdatan |

Alla tre är stdlib-only, undantagslöst redacterade, bumpade och deterministiska.
De lägger till tre 6-tuplar **efter** `apex.proof` i registry:n, med tom
bindning. Fönstret byter titel till
`🦎 GaGGo 420 IPTV Pro v23.0 APEX PRIME  •  Made by GaGGo`.
Äldre versionsassertioner utökas med den nya titeln; gamla assertioner tas inte
bort.

### 2.2 Gemensam lokal läsare

`gui_complete.py::_v23_rows()` öppnar `iptv.db` en gång med `timeout=30.0`,
kapslar varje `SELECT` i `sqlite3.Error`-skydd och stänger i `finally`. Den
läser bara kolumner som behövs: `activity` (redacterad här), `watch_history`,
`stream_health`, `channels`, `dead_urls`, `scanned_sources`, `media_sources`
(utan `config`), `scheduled_recordings`, `auto_record_rules` och en horizon-
begränsad `epg_programs`/`epg_genres`-join. Inga skrivningar, inga nya tabeller.

### 2.3 Oförändrat

Samma två körberoenden, samma V7-schema, samma `format = 6`, samma
`flow_metrics.VERSION = 1`, samma fail-closed PIN (tom = no-auth, korrupt =
503), samma remote-allowlist, samma spelväg och samma undo/redo-primitiver.

---

## Del 3 — Verifiering

Verifieringen följer exakt samma ordning som V19–V22 och körs från
`iptv_player` med `.venv\Scripts\python.exe`:

1. `v23_smoke.py` — riktade tester för de tre modulerna, GUI-integrationen och
   de oförändrade kontrakten.
2. `final_suite_v23.ps1` — V4–V23 med oförändrad räknelogik.
3. `py_compile_v23.py` — alla Python-filer utanför undantagskatalogerna.
4. `v23_dialogs_runtime.py` — de tre nya dialogerna offscreen.
5. `live_v23.ps1` — fönstertitel, nio endpoints, ren nedstängning, port 8420.
6. `pin_v23.py` — korrupt vault → 503, tom vault → 200.
7. `sync_v23.ps1` → `build_v23_installer.ps1` → `zip_v23_installer.ps1` →
   `verify_v23_zip.ps1` → `final_check_v23.ps1`.

## Del 4 — Resultat och slutkontroll

### 4.1 Körda verifieringar

| Steg | Resultat |
| --- | --- |
| `v23_smoke.py` | `V23 SMOKE: 33 checks, 0 failures` |
| `final_suite_v23.ps1` | `FINAL_SUITE checks=1586 bad=0` (V4–V23, oförändrad räknelogik) |
| `py_compile_v23.py` | `PY_COMPILE total=79 bad=0` |
| `v23_dialogs_runtime.py` | `V23_DIALOGS_RUNTIME: 8 checks, 0 failures`, titel `v23.0 APEX PRIME` |
| `live_v23.ps1` | `9×200`, `CLOSE_MAIN_WINDOW=True`, `PROCESS_ALIVE=False`, `SHUTDOWN_CLEAN=True PHASE=clean`, `PORT_BEFORE=0`, `PORT_AFTER=0`, inga GaGGo-fönster kvar |
| `pin_v23.py` | `PIN_CORRUPT=503 PIN_EMPTY=200 SERVER_STOPPED=True` — `(503, 200, True)` |
| `build_v23_installer.ps1` | `BUILD_v23 items=131` |
| `zip_v23_installer.ps1` | Fyra ZIP:ar på skrivbordet: V23, V18, V17 och V16 |
| `verify_v23_zip.ps1` | För alla fyra: `ZIP_VERIFY entries=130 checked=126 mismatch=0 leaks=0 missing=0` |
| `sync_v23.ps1` | Endast lokala kod-/dokfiler till `E:\hmm`; inga databaser, sessioner eller hemligheter |
| `final_check_v23.ps1` | `FINAL_CHECK ... klar=True`, synkhash och ZIP-plan identiska |

### 4.2 Slutlig checklista

- [x] Självanalys före kod, tre read-only granskningar, ingen källändring i granskningen
- [x] `trend_scope.py`, `schedule_lab.py`, `source_inventory.py` — rena, deterministiska, stdlib-only och redacterade
- [x] Tre palettkommandon efter `apex.proof`, tom binding, ingen remote-dispatch, inga nya flikar eller bindings
- [x] En skyddad read-only `_v23_rows()` med `timeout=30.0`, `try/finally` och inga credential-kolumner
- [x] Fönstertitel `v23.0 APEX PRIME`; äldre versionsassertioner utökade additivt
- [x] `requirements.txt`: exakt två icke-kommenterade beroenden, V23-kommentarhuvud
- [x] `README`, `DISCOVER_AND_THEME.md`, V23-landing i två identiska kopior och installerns `INSTALL_README.md`
- [x] Synk till `E:\hmm`, fyra rena ZIP:ar och verifiering utan läckor
- [x] Alla körningar gröna; teknisk skuld från V22 orörd

**✅KLAR**
