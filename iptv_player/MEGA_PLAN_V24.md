# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V24 "APEX NEXUS"

**Made by GaGGo.** Planen skrevs efter självanalys av den levererade V23-koden
och innan någon V24-kod ändrades. V24 behåller V23:s verifierade beteende,
samma fönster, samma spelväg, samma redactionsgräns (`safe_io.redact()`) och
samma lokala datakällor. Inga nya paket, inga nätverksanrop, inga nya flikar.

---

## Del 1 — Självanalys (före ändring)

### 1.1 Vad V23 redan gör

V23 har tre rena APEX PRIME-moduler: `trend_scope` (perioddeltas),
`schedule_lab` (torrkörd EPG-krockkontroll) och `source_inventory`
(fingerprint-inventering). Tillsammans med V22:s `channel_doctor`, `zap_queue`
och `proof_ledger` finns elva APEX-palettkommandon före V24. Alla är modala
dialoger i samma huvudfönster, med `Qt.WA_DeleteOnClose`, word-wrapad footer
och `Stäng → dlg.accept`. Fjärrtråden öppnar aldrig modaler; nya kommandon är
palett-only och får aldrig läggas i remote-tuple-literalet.

Baslinjen är: `FINAL_SUITE checks=1586 bad=0`, `PY_COMPILE total=79 bad=0`,
`V23_DIALOGS_RUNTIME: 8 checks, 0 failures`, live `9×200` med ren nedstängning,
PIN `(503, 200, True)` och fyra ZIP:ar om `928434 byte` med
`ZIP_VERIFY entries=130 checked=126 mismatch=0 leaks=0 missing=0`.

### 1.2 Data som fortfarande är underutnyttjad

| Data | Uppskattad storlek | Nuvarande användning | Lucka V24 |
| --- | ---: | | |
| `playback_positions` | 34 rader | Resume/Continue Watching läser position/duration direkt | Ingen ärlig granskning av för gamla, orphana, invalida eller nästan färdiga positioner |
| `watch_history` | 162 rader | Zap Compass, Insights, Time Travel | Kopplas inte till sparade positioner för att avgöra om en resume-punkt är giltig |
| `epg_programs` / `epg_genres` | 25 713 / 25 570 rader | EPGManager, Schedule Lab | Ingen genre-/täckningsvy: vilka genrer finns, vilka är schemalagda och vilka träffas av regler? |
| `auto_record_rules` / `scheduled_recordings` | 0 / 0 i referensdatan | recording_scheduler, auto_record | Perfekt för torrkörd täckningsanalys utan skrivning |
| `macros.json` + `macro_recent` | lokala, små | V7-makron spelas via säker allowlist | Ingen översikt över använda/oanvända makron, stegräknare, delay eller föråldrade kommandon |
| `activity` (`macro`-händelser) | 679 rader | Logg/Time Travel | Ingen koppling till makroanvändning eller misslyckade steg |

V23:s `trend_scope` gör redan deltas och `schedule_lab` gör redan krockar. V24
ska därför inte duplicera varken trender, krockar eller källinventering. De tre
nya vyerna svarar på andra frågor: **var är det värt att fortsätta?**, **vad
finns i EPG:t och täcks det av mina regler?**, **vilka makron är faktiskt
användbara?**.

### 1.3 Kontrakt som inte får brytas

- Exakt två körberoenden: `PyQt5>=5.15.10,<6` och `python-vlc>=3.0.20,<4`.
- V7-schema, `profile_meta.json format = 6`, `flow_metrics.VERSION = 1`.
- `player.play()` behåller explicita `return False`/`return True` och VOD-linjen
  `self._zap_play(d, resume_ms=pos)` i `gui_complete.py`.
- Remote-tuple-literalet och allowlisten i `remote_server.py` rörs inte.
- Inga nya bindings, inga nya flikar, inga `insertTab(0`-anrop.
- Nya rena moduler: stdlib-only, inga `sqlite3`, `open(`, `urlopen`, `requests`
  eller `QDialog`. De får redan laddade rader och skickar all text genom
  `safe_io.redact()`.
- Fönstertiteln byts till `v24.0 APEX NEXUS`; äldre versionsassertioner
  utökas additivt, aldrig ersätts.
- `final_suite_v24.ps1` behåller 1200 ms sleep, ett retry vid
  `ConnectionAbortedError` och räknaren `(?m)^(?:OK|PASS)\s`.
- Känd teknisk skuld från V22 (`B16`, `G13`, `G15`, `G23`, `P15`, `P19`) lämnas
  orörd.

### 1.4 Kandidatbedömning

| Rank | Funktion | Värde | Risk | Beslut |
| --- | --- | --- | --- | --- |
| 1 | **APEX Resume Radar** — ärlig resume-kö med progress, ålder, orphans och invalida poster | Högst: gör 34 sparade positioner begripliga utan att röra uppspelningen | Låg: ren funktion, ingen DB-skrivning | Implementeras |
| 2 | **APEX EPG Spectrum** — genre/tids-täckning, regelträffar och oplanerade luckor | Högst: 25 713 program får en annan vy än Schedule Lab | Medel: måste vara non-mutating och inte lova inspelning | Implementeras |
| 3 | **APEX Macro Foundry** — allowlist-audit, användning, latens och döda makron | Hög: gör V7-makron synliga och säkra utan att köra dem | Låg: validator injected från `remote_server`, ingen körning | Implementeras |
| 4 | Backup Sentinel — ålder/integritet på backup-ZIP:ar | Medel | Överlappar Health Center och kräver fil-I/O i GUI:t | Skjuts upp |

---

## Del 2 — Plan och genomförande

### 2.1 Nya APEX NEXUS-moduler

| Modul | Kommando | Dialog | Sysselsättning |
| --- | --- | --- | --- |
| `resume_radar.py` | `apex.resume` | `_show_resume_radar()` | Progress i procent, färskhet, orphana positioner, ogiltiga durationer och "nästan klar" — alltid fingerprint, aldrig URL |
| `epg_spectrum.py` | `apex.spectrum` | `_show_epg_spectrum()` | Genre/timme-vy över kommande EPG, träffar av aktiva regler, redan schemalagt och oplanerade luckor. Inget skrivs |
| `macro_foundry.py` | `apex.macros` | `_show_macro_foundry()` | Steg, delay, allowlist-status, senast använt, användningsantal och döda/ointressanta makron. Inget makro körs |

Alla tre är stdlib-only, deterministiska, boundary-redacterade och buntade.
De läggs till som tre 6-tuplar **efter** `apex.inventory` med tom bindning.
Titeln blir `🦎 GaGGo 420 IPTV Pro v24.0 APEX NEXUS  •  Made by GaGGo`.

### 2.2 Gemensam lokal läsare

`gui_complete.py::_v24_rows()` bygger vidare på den skyddade V23-läsaren och
lägger till `playback_positions` `(url_key, title, position_ms, duration_ms,
updated_at)` samt lokala makrorader via befintlig `macros.load()` och
`state_vault.load()`. EPG/rules/scheduled/activity återanvänds från
`_v23_rows()`. Inga nya tabeller, inga skrivningar, inga credential-kolumner.
`remote_server._validate_command` injiceras i Macro Foundry så att allowlisten
har en enda sanning.

### 2.3 Oförändrat

Samma två körberoenden, samma V7-schema, samma `format = 6`, samma
`flow_metrics.VERSION = 1`, samma fail-closed PIN (tom = no-auth, korrupt =
503), samma remote-allowlist, samma spelväg och samma undo/redo-primitiver.

---

## Del 3 — Verifiering

Verifieringen följer samma ordning som V19–V23 och körs från `iptv_player` med
`.venv\\Scripts\\python.exe`:

1. `v24_smoke.py` — riktade tester för de tre modulerna, GUI-integrationen och
   de oförändrade kontrakten.
2. `final_suite_v24.ps1` — V4–V24 med oförändrad räknelogik.
3. `py_compile_v24.py` — alla Python-filer utanför undantagskatalogerna.
4. `v24_dialogs_runtime.py` — elva dialoger offscreen.
5. `live_v24.ps1` — titel, nio endpoints, ren nedstängning, port 8420.
6. `pin_v24.py` — korrupt vault → 503, tom vault → 200.
7. `sync_v24.ps1` → `build_v24_installer.ps1` → `zip_v24_installer.ps1` →
   `verify_v24_zip.ps1` → `final_check_v24.ps1`.

Exakta resultat förs in i Del 4 när alla körningar är gröna. Det exakta
ZIP-byte-talet dokumenteras endast i roten `IPTV_PRO_README.md`, aldrig i en
packad fil — annars skulle dokumentationen ändra sin egen ZIP-storlek.

---

## Del 4 — Resultat

| Kontroll | Resultat |
| --- | --- |
| `v24_smoke.py` | `V24 SMOKE: 33 checks, 0 failures` |
| `final_suite_v24.ps1` | `FINAL_SUITE checks=1619 bad=0` (exakt 1586 + 33) |
| `py_compile_v24.py` | `PY_COMPILE total=82 bad=0` (exakt 79 + 3) |
| `v24_dialogs_runtime.py` | `V24_DIALOGS_RUNTIME: 11 checks, 0 failures`, titel `v24.0 APEX NEXUS` |
| `clean_everywhere_v24.py` | `CLEAN_EVERYWHERE_V24: 14 checks, 0 failures` |
| `live_v24.ps1` | 9×200, `CLOSE_MAIN_WINDOW=True`, `PROCESS_ALIVE=False`, `SHUTDOWN_CLEAN=True PHASE=clean`, `PORT_BEFORE=0`, `PORT_AFTER=0`, inga GaGGo-fönster kvar |
| `pin_v24.py` | `PIN_CORRUPT=503 PIN_EMPTY=200 SERVER_STOPPED=True` |
| `audio_record_v24.py` | `AUDIO_RECORD_V24: 21 checks, 0 failures` |
| `audio_path_v24.py` | `AUDIO_PATH_V24: 8 checks, 0 failures` (riktig ljudutgång) |
| `bounded_shutdown_v24.py` | `BOUNDED_SHUTDOWN_V24: 15 checks, 0 failures` |
| `clean_offline_v24.py` | `CLEAN_OFFLINE_V24: 12 checks, 0 failures` |
| `all_buttons_v24.py` | `ALL_BUTTONS_V24: 450 checks, 0 failures` |
| `live_audio_exit_v24.py` | `LIVE_AUDIO_EXIT_V24=PASS`, `PLAYING=True TRACK=0 CLOSE_ELAPSED=0.986`, `SHUTDOWN_CLEAN=True PHASE=clean` |

Alla äldre versionskontroller (V4–V23) är oförändrade utom de additiva
titelorienteringarna i `v18`–`v23_smoke.py` och requirementstesten i
`v23_smoke.py`. Remote-dispatch, allowlist, tabordning, spelväg, V7-schema,
`format = 6` och `flow_metrics.VERSION = 1` är orörda. Ingen ny destruktiv
åtgärd, ingen ny binding, inget nytt nätverksanrop och inget nytt paket.

`sync_v24.ps1` speglar källan till `E:\hmm` utan personlig state och med
SHA256-kontroll. `build_v24_installer.ps1` bygger den rena V24-stagen,
`zip_v24_installer.ps1` skapar fyra identiska Desktop-ZIP:ar och
`verify_v24_zip.ps1` kontrollerar varje post mot källan utan läckor.
`final_check_v24.ps1` kräver att planen är identisk i källa, synk och ZIP samt
att den innehåller `✅KLAR`. Exakt ZIP-storlek läses bara från roten
`IPTV_PRO_README.md`.

---

## Del 5 — Offline-`clean` och total knappgranskning

Efterlevnaden av den sista frågan verifierades med två nya, isolerade
offscreen-harnessar. Båda använder temporär DB, vault, session, crash-logg och
QSettings; ingen nätverksåtkomst, ingen riktig VLC-uppspelning, inga riktiga
credentials och inga skrivningar till användarens state-filer.

### 5.1 `clean_offline_v24.py`

Bindningen av `127.0.0.1:8420` misslyckas synthetiskt inne i den riktiga
`start_remote_server`-kroppen (`ThreadingHTTPServer` ersätts), medan
`gui_complete` får feltecknet `Remote unavailable`. Fönstret stängs därefter
genom den riktiga `closeEvent`. Resultat: `CLEAN_OFFLINE_V24: 12 checks,
0 failures`.

Det som bevisas är inte bara flaggan: starten markeras `running`, fasen
`closing` passeras, stängningen blir `shutdown_clean: true` / `phase: clean`,
`was_clean_shutdown()` och `recovery_hint()` är sanningsenliga, Health Center
rapporterar `ok`, remote-stoppet anropas exakt en gång trots att servern aldrig
startade, session/timeline flushas och inga `Stängning:`- eller
`OFULLSTÄNDIG`-rader skrivs. En negativ kontroll med ett avsiktligt failande
`_save_session` ger `phase: incomplete` och namnger steget — harnessen kan
alltså misslyckas.

### 5.2 `all_buttons_v24.py`

Alla **110** registry-kommandon, alla synliga `QPushButton`/`QToolButton` i
huvudfönstret och de on-demand-byggda kontextmenyerna körs med spioner på
handler och leaf-beroenden. Modala loopar, statiska dialoger, nätverk,
uppspelning och destruktiva lokala operationer är neutraliserade. Resultat:
`ALL_BUTTONS_V24: 439 checks, 0 failures`. Två knappar är legitimit avstängda
utan användartillstånd; deras `clicked`-signaler har verifierats ha kopplade
slots i stället för att falskt räknas som klick.

### 5.3 Fyra riktiga buggar hittade och fixade

| Plats | Fel | Fix |
| --- | --- | --- |
| `_manage_macros()` | `macro["name"]` lästes före `if macro` → `TypeError` med tomma makron | Hela etiketten grenas på `if macro`; tomma slotar visar `(tom)` |
| `_show_health_center()` | `QTreeWidget.horizontalHeader()` finns inte | Använder `tree.header().setStretchLastSection(True)` |
| `_open_wallpaper()` | `QListWidget.findData()` finns inte | Söker `Qt.UserRole` rad för rad och markerar med `setCurrentRow()` |
| `_activity_menu()` | `QListWidgetItem.rect()` finns inte | Använder `lw.visualItemRect(item).center()` |

Alla fyra låg på vägar som nås av ordinarie kommandon/knappar och hade fått
dialogerna att krascha i normal användning. Ingen ny binding, ingen ny
beroendepost och ingen ny nätverksväg tillkom. Hela V4–V24-sviten,
kompileringen, dialogerna, live-stängningen och PIN-testet kördes om efter
fixarna med oförändrade resultat.

---

## Del 6 — Ljudkedja och explicit inspelningssamtycke

Två nya krav granskades och åtgärdades: ljudet hördes inte, och inget fick
spelas in utan ett eget tryck. Båda analyserna gjordes read-only först; alla
fixar ligger i befintliga moduler plus en ny ren stdlib-modul.

### 6.1 Ljud — orsak och fix

`player.py` satte volym, mute och ljudenhet i `__init__`, alltså innan
`libvlc` hade skapat någon ljudutgång. VLC 3 returnerar då `-1`/`NULL` och
anropen är no-ops: UI:t kunde visa 100 % medan VLC var tyst. Dessutom tolkades
`-1` som `True` i mute-logiken, en sparad headset-enhet pinades automatiskt,
och `Off`-equalizern installerade ett nollfilter i stället för att stänga av
filtret. En sleep-fade kunde skriva volym `0` till session/vault.

Åtgärder i `player.py` och `gui_complete.py`:

- `_apply_audio_state()` anropas direkt efter `play()` och verifierar volymen
  mot `audio_get_volume()` i stället mot slidern; saknas ljudspår väljs det
  första tillgängliga.
- `toggle_mute()`/`set_volume()` använder explicit `audio_set_mute(0/1)` och
  `bool(-1)` undviks. Session-återställning blockerar slider-signaler.
- Ingen persisted enhet pinas vid start — appen börjar på systemstandard; ett
  enhetsval i den aktuella sessionen behålls i minnet.
- `set_eq_preset('Off')` anropar `set_equalizer(None)` och släpper objektet.
- `_audio_volume_for_save()` använder `_sleep_volume_base` så en pågående fade
  aldrig sparas som användarens volym.

### 6.2 Inspelning — en enda default-deny-gate

Den enda automatiska VLC-startpunkten var `gui_complete.py` i
`_tick_recording_scheduler()`, matad av sparade regler/scheman. Ny modul
`recording_consent.py` håller allt samtycke i processminnet: inget läses från
disk, en ny process börjar med noll armerade scheman och avstängda regler.

- `reset_session()` körs under GUI-konstruktionen före alla timers och skriver
  `skipped_manual_required` på scheman från tidigare körningar.
- Tick-hourschema kontrollerar `may_start_schedule(rid)` **före** zapp och
  `toggle_record()`; om armering saknas markeras raden och inget startar.
- Auto-record-regler returnerar 0 tills användaren explicit slår på dem i
  sessionen. Sparade regler kan alltså inte schemalägga vid start.
- `recording_scheduler.add()` i GUI, dialog, undo/redo och `/schedule` går via
  `add_armed()` — ett tryck på Schemalägg är fortfarande ett giltigt tryck.
- Makron får inte innehålla steget `record` i en ny session.
- Manuell `REC`-knapp, `R`, fjärr-`record`, ambient-overlay och palett är
  oförändrade och passerar aldrig gate-modulen.

### 6.3 Verifiering

`audio_record_v24.py` (offscreen, spioner på `vlc.MediaPlayer`, temporär DB):
`AUDIO_RECORD_V24: 21 checks, 0 failures`. Den bevisar att volym/mute/spår
når libvlc, att en gammal enhet inte pinas, att fade-volym inte sparas, att
regler är avstängda, att armerade scheman kan starta medan oarmerade vägras,
att en omstart glömmer samtycket och att manuell REC är oförändrad.

Regression: `V24 SMOKE 33/0`, `FINAL_SUITE 1619/0`, `PY_COMPILE 83/0`,
`ALL_BUTTONS_V24 450/0`, `CLEAN_OFFLINE_V24 12/0`. De äldre V6- och
V19-harnessarna uppdaterades till det nya kontraktet (V6 slår på regler
explicit i testet; V19 kontrollerar armerad undo/redo och samtyckesgate).
Live i 78 s med **6 aktiva regler** i riktig DB: 9/9 endpoints 200, noll nya
scheman, noll aktiva inspelningar, noll `.ts`-filer, `CLOSE_MAIN_WINDOW=True`,
`shutdown_clean: true / phase: clean`, port `8420` ledig.

## Del 7 — Riktig ljudutgång och tidsbunden stängning

Efter Del 6 rapporterades fortfarande två symptom: ljudet hördes inte och
appen frös när användaren försökte avsluta. Båda analyserades read-only först.
Inga nya beroenden, binds, nätverksanrop eller flikar tillkom.

### 7.1 Ljud — den andra orsaken

En egen test-harness hade skrivit `muted=true` och volym `55` till appens
riktiga `HKCU\Software\GaGGo\IPTVPro`. Värdena återställdes till `false`/`100`
och alla nya harnessar isoleras nu med en temporär `QSettings`-butik. Det var
en direkt orsak till tyst start men inte den enda.

Den tidigare fixen anropade `_apply_audio_state()` en gång direkt efter
`play()`. `libvlc_media_player_play()` returnerar bara efter att input-tråden
startat; ljudutgången och ljudspåret finns först senare. Prover mot VLC 3.0.24
visade att `audio_get_volume()` kan vara `100` utan något ljudspår, att
`audio_set_volume()` kan returnera `0` medan en dummy-aout ignorerar värdet,
och att mute sprids asynkront. `--quiet` och `except: pass` dolde felen.

Åtgärder:

- `--quiet` togs bort; `audio.apply`, `audio.volume`, `audio.track` och
  `audio.device` loggas lokaltmed redaction via `safe_io.redact()`.
- VLC-händelserna `Playing`, `ESSelected`, `AudioVolume`, `AudioDevice`,
  `Muted` och `Unmuted` bridges till Qt-tråden och startar en retry-loop på
  upp till 20 försök à 250 ms. Alla libvlc-anrop sker på Qt-tråden.
- `set_mute_intent()` är enda sanningskällan. `toggle_mute()` och fjärr-`mute`
  läser intent i stället för det asynkrona `audio_get_mute()`.
- Ett ljudspår väljs bara när VLC inte valt något och det finns exakt ett
  giltigt spår; ett manuellt val markeras och overrides aldrig.
- `set_volume()` synkar slidern även när anropet kommer från fjärrkontrollen,
  så retry-loopen kan inte återställa ett gammalt värde.
- Två `EmbeddedVideoPlayer`-instanser har varsin libvlc-instans. `_mark_play()`
  gör exakt en deck hörbar och tystar den andra; volym/mute/spår, cycle-,
  sleep- och fjärrkommandon riktas mot `_active_player()`. Endast den hörbara
  decken sparar mute-intent, så en vilande B-skärm lämnar inte nästa start
  avstängd.

Verifiering: `AUDIO_PATH_V24: 8 checks, 0 failures` med riktig ljudutgång och
lokal WAV (`ready: True`, volym/mute konvergerade, spår valt), samt
`audio_record_v24.py` med isolerad `QSettings`.

### 7.2 Avslut — frysningen

`state_vault.json` innehöll `shutdown_clean: false` och `shutdown_phase:
closing`, och `crash_log.txt` visade att worker-dräneringen nåtts. Finalskrivningen
hade aldrig skett. Orsaken var `player.shutdown()` → `EmbeddedVideoPlayer.stop()`
→ `libvlc_media_player_stop()`, som-joinar input/demux/decoder-trådarna
synchronöst. Utan media är anropet en no-op — därför hade alla tidigare
"clean shutdown"-tester gått igenom. Med en aktiv eller hängande
`--http-reconnect`-ström finns ingen timeout. En pågående inspelning kunde dessutom
få `stop()` att emittera `recording_stop_requested`, som i sin tur anropade
`toggle_record()` och startade ännu ett synchronöst libvlc-anrop.

Åtgärder:

- `shutdown(timeout=0.6)` stoppar alla timers och kör `libvlc_media_player_stop()`
  i en daemon-tråd med hård boundsämning. Returneras `False` vid timeout och
  aldrig som en lyckad stängning. `_shutting_down` hindrar återinträdande i
  `toggle_record()`.
- `closeEvent()` markerar en inspelning som `interrupted` utan att anropa
  `toggle_record()`; en `.ts`-fil kan bli avkortad men avslutet förblir bundet.
- En gemensam 2,5 s-wall-clock-budget ersätter den gamla 6 s-gränsen. Varje steg
  får bara en del av budgeten.
- `remote_server.stop_remote_server(timeout=0.8)` kör `srv.shutdown()` i en
  daemon-tråd. 0,8 s är medvetet valt eftersom `BaseServer.shutdown()` själv
  pollar med 0,5 s; en kortare gräns gav falska `False`-resultat.
- `database.close(timeout=0.3)` använder `RLock.acquire(timeout=...)` och
  returnerar `False` i stället för att blockera GUI-tråden i upp till 60 s.
- Även det initiala `state_vault.save({'shutdown_phase': 'closing'})` går nu
  genom `step()`, och en kvarlevande worker eller ett timeout räknas som
  ofullständig stängning. `shutdown_clean` skrivs bara när alla steg lyckades.

Verifiering: `BOUNDED_SHUTDOWN_V24: 15 checks, 0 failures` (blockerad
libvlc-stop < 3 s och `incomplete`, aktiv lokal media < 3 s och `clean`,
DB-lås, truthfulness-injection, aktiv inspelning) och det riktiga GUI-livetestet
`LIVE_AUDIO_EXIT_V24=PASS` med `PLAYING=True`, `TRACK=0`, `CLOSE_ELAPSED=0.986`
och processen avslutad nativt.

### Checklista

- [x] Självanalys skrevs före kodändring
- [x] Tre rena lokala moduler implementerade och redacterade
- [x] Palett, dialoger och skyddad lokal läsare integrerade i samma fönster
- [x] README, requirements, tema-doc, landing och installerns README uppdaterade
- [x] Hela V4–V24-sviten, kompilering, dialoger, live, PIN och `clean` gröna
- [x] Offline-`clean` verifierad med negativ kontroll (`12/12`)
- [x] Alla 110 kommandon och alla knappar/kontextmenyer körda (`450/450`)
- [x] Fyra hittade GUI-buggar fixade och hela sviten körd om (`1619/0`)
- [x] Ljudstate appliceras och verifieras efter `play()` och via retry (`21/21`)
- [x] Riktig ljudutgång och exakt en hörbar deck verifierade (`8/8`)
- [x] Ingen inspelning utan explicit tryck — gate, regler, makron och live bevisade
- [x] Tidsbunden stängning med ärlig `incomplete`-status verifierad (`15/15`)
- [x] Live-GUI med aktiv WAV: `PLAYING=True`, avslut < 1 s, `clean`
- [x] Synk, bygge, ZIP och verifiering klara

✅KLAR
