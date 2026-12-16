# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V22 "APEX PRO"

**Made by GaGGo.** Denna fil är den självanalyserade planen som skrevs före
implementationen och som sedan utfördes, kontrollerades och dokumenterades.
V22 bygger vidare på det bevarade V19/V20/V21-kontraktet: samma fönster, samma
spelväg, samma redactionsgräns och samma lokala datakällor.

---

## Del 1 — Självanalys (före ändring)

Tre parallella, read-only granskningar läste källkoden i `iptv_player/` utan att
ändra något. Alla fynd bedömdes mot konkreta rader och mot de skrivna
kontrakten från V7, V10, V16, V19, V20 och V21. Inget antagande fick styra en
ändring.

### 1.1 Backend & säkerhet (B13–B25)

| ID | Fynd | Åtgärd i V22 |
| --- | --- | --- |
| B13 | `safe_extract()` kunde ta bort en rollback-kopia även när återställningen misslyckats | Den enda återställbara kopian behålls vid fel; ingen backup raderas utan lyckad restore |
| B14 | Health Center kunde betrakta ett godtyckligt läsbart ZIP som en giltig backup | Kontrollen kräver `iptv.db` och verifierar arkivet med samma `testzip`-väg som GUI:t |
| B15 | Tolerant `load()` fick frisk status även för trasig `channel_notes.json` / `session_timeline.json` | Health Center tolkar själv JSON, version och form; ogiltigt data blir `warn` med tydlig svensk text |
| B16 | Lägre prioriterad granskningsanteckning utan säkerhets- eller sanningskonsekvens | Dokumenterad som teknisk skuld; ingen beteendeförändring i V22 |
| B17 | En explicit `local_cache.invalidate()` kunde låta en äldre pågående factory skriva tillbaka ett stale värde | Invalideringen avbryter den aktiva factoryn och släpper alla waiters |
| B18 | Flera moduler hade en egen, svagare redactions-fallback när `safe_io` saknades | Importen är hård i `activity_log`, `error_guard`, `remote_server` och `scene_studio`; `safe_io.redact()` är enda gränsen |
| B19 | Lagrad stream-error kunde visas som rå text i en badge | `stream_diag` redacterar även lagrade fel innan de når UI:t |
| B20 | Undo av default-reset returnerade alltid `True`, även när QSettings eller vault-skrivningen misslyckades | `settings_dialog._restore_settings_snapshot()` kontrollerar `QSettings.status()` och vault-returen och rapporterar falskt vid fel |
| B21 | `database.delete_channel()` kunde säga "lyckad" vid no-op eller misslyckad commit | Raden och commiten verifieras; `False` är ett ärligt svar |
| B22 | Fjärrens `/schedule` parade titel/tid med valfri kanal | `channel_key` är obligatorisk och måste finnas i just den EPG-raden |
| B23 | En utgången PIN-block kunde nollställas av en stale-skrivning | `remote_security` behåller ett icke-utgånget block som ett säkerhetsbeslut |
| B24 | Health Center kontrollerade bara remote-PIN:en i vaulten | Alla lagrade purposes läses i `failed`-läge utan att värdena renderas |
| B25 | Ett sväljt SQLite-fel i inspelningsschemat syntes aldrig i Health Center | `last_db_error()` visas som egen `fail`-rad med redacterad detalj |

### 1.2 GUI & hotpaths (G13–G23)

| ID | Fynd | Åtgärd i V22 |
| --- | --- | --- |
| G13 | Lägre prioriterad granskningsanteckning om kosmetisk panelåterställning | Dokumenterad som teknisk skuld; ingen påverkan på funktion eller säkerhet |
| G14 | Den automatiska historikbeskärningen tog bort rader utan undo | Exakta rader fångas före delete; undo/redo återställer eller tar bort just dessa id:n, utan URL:i etiketten |
| G15 | Lägre prioriterad granskningsanteckning om tangentfokus i en sekundär dialog | Dokumenterad som teknisk skuld; befintligt fokuskontrakt är oförändrat |
| G16 | Import av Smart Collections skrev över befintliga regler utan väg tillbaka | Snapshot före import och undo/redo av den faktiska diffen per namn |
| G17 | Endast rå `UserRole` var spelbar; redigerad text kunde se ut som en URL men var inte det | Spelning sker bara från rå roll; all synlig text går igenom redaction |
| G18 | Misslyckad sökning lämnade användarens fråga kvar utan tydligt fel | Frågan behålls och ett explicit felmarkör visas i resultatet |
| G19 | En misslyckad sökning kunde lämna föregående träffar synliga | Resultatet rensas innan felet visas |
| G20 | Palettens "vanliga kommandon" ökade även när kommandot avbröts | Användning räknas först efter verklig, lyckad exekvering |
| G21 | En hårdkodad soft background bröt aktiv palett | Bakgrunden tas från den aktiva paletten |
| G22 | Äldre harnessar förväntade sig den gamla PIN-caveat-texten och en annan remote-beteckning | Assertionerna uppdaterades till det fail-closed beteende som faktiskt finns |
| G23 | Lägre prioriterad granskningsanteckning om sekundär toast-placering | Dokumenterad som teknisk skuld; inga nya modaler eller flikar införs |

### 1.3 Uppspelning & automation (P11–P26)

| ID | Fynd | Åtgärd i V22 |
| --- | --- | --- |
| P11 | Freeze Guard räknade det nyproverade steget innan det gamla mönstret var qualifierat | Beslut tas på befintligt mönster innan det nya provet läggs till |
| P12 | Två watchdog-vägar kunde båda föreslå failover | Freeze Guard i playern är ensam ägare; GUI:t tiers bara signalering |
| P13 | RAW `STOP()` kunde avsluta VLC innan en pågående inspelning finaliserades | Varje STOP går genom den verifierade finaliseringsvägen |
| P14 | En misslyckad `sout`-start lämnade kvar REC-badge och felaktig status | Starten verifieras efter första sekunden; vid fel rensas REC-tillståndet |
| P15 | Lägre prioriterad granskningsanteckning om sekundärt däck vid snabb A/B-växling | Dokumenterad som teknisk skuld; befintligt swap-kontrakt är oförändrat |
| P16 | Signal metrics kunde skriva över LIVE-statusen | Health check äger LIVE; metriker får bara lägga till REC-suffix |
| P17 | En ny zap ärvdede föregående ströms badge-värden | Badges nollställs per zap och vid stop |
| P18 | Credentialed URL:er i Compass/Queue visades redacterat men kunde inte spelas | Privat `_play_url` används endast för uppspelning; nyckeln visas, loggas eller exporteras aldrig |
| P19 | Lägre prioriterad granskningsanteckning om kantfall i sleep-timerns UI-countdown | Dokumenterad som teknisk skuld; monotoniciteten är oförändrad |
| P20 | `compare` och `settings` annonserades som fjärrkommandon trots att de är lokala modaler | De togs bort från allowlist, hjälp och GUI-dispatch; `search` är kvar som enda fokuserande kommando |
| P21 | `/epg` returnerade inte den `channel_key` som `/schedule` behövde | Nyckeln returneras, krävs i POST och kontrolleras mot samma EPG-rad |
| P22 | Toggle-record kunde rapportera framgång även när VLC inte började skriva | `player.play()` och `_toggle_record_truthful()` styr sanna svar |
| P23 | Inspelningsstatus kunde tappa sambandet med GUI:s schemarad | Status och schemabokföring uppdateras i samma verifierade väg |
| P24 | En redan påbörjad inspelning var osynlig för en nyare schemarad | Konflikten visas och blockerar i stället för att tyst kapas |
| P25 | EPG kunde rapportera `ok` när rensningen av gamla rader misslyckats | Resultatet blir `partial` med egen statusrad och toast |
| P26 | Flera inspelnings-ingångar kunde bokföra olika | `_toggle_record_truthful()` är enda GUI-ingången |

De sex anteckningarna B16, G13, G15, G23, P15 och P19 är kvar som dokumenterad,
icke-blockerande teknisk skuld. De berör varken `safe_io.redact()` som enda
redaction-boundary, fail-closed PIN, undo-sannheten eller de skyddade
spelvägarna, och därför ändras inget beteende i V22 för deras skull.

---

## Del 2 — Plan och genomförande

### 2.1 Nya APEX PRO-verktyg

| Kommando | Modul | Funktion |
| --- | --- | --- |
| `apex.doctor` | `channel_doctor.py` | Förklarbar, lokal kanaldiagnos med severity, poäng, råd och SHA-256-fingerprint i stället för URL:er. Saknade mätvärden förblir `unknown` |
| `apex.queue` | `zap_queue.py` | Bounded "up next"-lista i minnet med exakt undo/redo, privata credentialed playloads och samma payload-form som Zap Compass |
| `apex.proof` | `proof_ledger.py` | Deriverad, hashkedjad läsning av redacterade timeline-händelser och undo/redo-etiketter. `verify()` upptäcker ändrade länkar; inget skrivs eller laddas upp |

Alla tre registreras i befintlig command registry under APEX PRO-kategorin och
öppnas som dialoger i samma huvudfönster. Inga nya flikar före Live TV, inga nya
bindings, inga nya beroenden och inga nätverksanrop. Dialogerna stängs med
`Qt.WA_DeleteOnClose`, och all uppspelning går genom det bevarade
`_play_with_resume()`-skyddet. Efter felsökningspasset accepterar fjärren
`doctor`, `queue`, `proof` och de äldre V16-namnen som state-only: de pekar på
en befintlig icke-modal vy och bekräftar i stället för att öppna en dialog i
fjärrtråden. Remote-tuple-literalet och allowlisten är orörda.

### 2.2 Oförändrade kontrakt

- `epg_programs` har exakt fyra kolumner; genrer ligger kvar i `epg_genres`.
- `profile_meta.json` har `format = 6`; äldre profiler läses fortfarande.
- `flow_metrics.VERSION = 1`.
- `safe_io.redact()` är enda redaction-boundary för logg, toast, export, OSD,
  dialoger, fjärrsvar och diagnostics.
- `player.play()` behåller explicita `return False` / `return True`.
- `_handle_remote_cmd_safe()` behåller remote-tuple-literalet.
- Tom remote-PIN betyder no-auth; en konfigurerad PIN som inte kan dekrypteras
  ger `503`, aldrig ett påhittat "tomt" läge.
- Endast lokala filer, Archive.org public domain, TMDB metadata/trailers/legal
  links och egna betalda Xtream-abonnemang. Ingen crawl-expansion,
  site-crawling, HTML/m3u8-harvesting eller publicering av stream-URL:er.
- Alla credentials/config förblir lokala; inga lösenord hårdkodas.

---

## Del 3 — Verifiering (efter ändring)

### 3.1 Resultat

- `v22_smoke.py`: **54 kontroller, 0 fel** (24 riktade regressionstester för felsökningspasset ingår)
- Hela V4–V22-sviten (`final_suite_v22.ps1`): **1553 kontroller, 0 fel**
- `py_compile` (`py_compile_v22.py`): **76 filer, 0 fel** — `_archive_old` med
  avsiktligt trasiga legacy-filer är exkluderat
- Offscreen körning av dialogerna (`v22_dialogs_runtime.py`): **5 kontroller,
  0 fel** — titel `🦎 GaGGo 420 IPTV Pro v22.0 APEX PRO  •  Made by GaGGo`,
  alla fem dialoger byggda och stängda utan läckor
- Live: fönstertiteln innehåller `v22.0 APEX PRO`; **9/9 endpoints `200`**
  (`/`, `/api`, `/help`, `/now`, `/epg`, `/macros`, `/recordings`, `/health`,
  `/rules`); `PROCESS_ALIVE=False`, `SHUTDOWN_CLEAN=True PHASE=clean`,
  `PORT_AFTER=0`, inga kvarvarande GaGGo-fönster
- Isolerat PIN-test: korrupt vault → `503`, tom vault → `200`,
  servern stoppad efteråt (`PIN_V20: 2 checks, 0 failures`)
- Synk till `E:\hmm`: alla spårade filer matchar, inga hemligheter kopierade
- Fyra Desktop-ZIP:ar: identiska och rena;
  `ZIP_VERIFY entries=124 checked=120 mismatch=0 leaks=0 missing=0`
- `final_check_v22.ps1`: `sync_hash_match=True`, `zip_plan_match=True`,
  `klar=True`, `apex_zip=True`, `plan_present=True`

### 3.2 Reproduktion

```powershell
$py = 'C:\Users\Genc\Desktop\JarvisProjects\hmm\iptv_player\.venv\Scripts\python.exe'
Set-Location 'C:\Users\Genc\Desktop\JarvisProjects\hmm\iptv_player'
& $py 'C:\Users\Genc\AppData\Local\Temp\opencode\v22_smoke.py'
& 'C:\Users\Genc\AppData\Local\Temp\opencode\final_suite_v22.ps1'
& $py 'C:\Users\Genc\AppData\Local\Temp\opencode\v22_dialogs_runtime.py'
& 'C:\Users\Genc\AppData\Local\Temp\opencode\live_v22.ps1'
& $py 'C:\Users\Genc\AppData\Local\Temp\opencode\pin_v22.py'
```

### 3.3 Fast landningssida

Den fasta, statiska sidan `GAGGO_V22_LANDING.html` ligger i projektroten och
kopieras oförändrad till `iptv_player/GAGGO_V22_LANDING.html` så att även
installationspaketet innehåller samma fil (identisk SHA256). Den innehåller
funktioner, gränser, verifieringssiffror och "Made by GaGGo" — inga externa
skript, inga nätverksanrop och inga stream-URL:er.

## Del 4 — Felsöknings- och fixpass (efter releasen)

Tre nya read-only granskningar (backend/säkerhet, GUI/hotpaths,
uppspelning/automation) läste den levererade V22-koden. Inga filer ändrades av
granskarna. Varje fynd nedan verifierades mot konkreta rader och fixades i detta
pass; de sex redan dokumenterade anteckningarna B16, G13, G15, G23, P15 och P19
lämnas oförändrade.

### 4.1 Backend & säkerhet

| Fynd | Fix |
| --- | --- |
| Små kompletta EPG-feedar klassificerades som `full`, medan plausibla trunceringar kunde ge fel status | `_parse_limited()` skiljer `full`, `bounded` och oanvändbart på syntaktisk fullständighet plus plausible gränser; `worker()` initierar `cleanup_ok`/`bounded_seen`, skriver `partial` vid truncation eller misslyckad städning och släpper `_sync_lock` i det inre `finally` |
| En kanalregel med 4 fält kunde aldrig träffa den gemensamma 5-fältsschematiken | `auto_record.evaluate()` normaliserar channel-only-rader till fem fält innan `_matches()` |
| Freeze Guard mätte stillastående från sista timertick i stället för sista framåtrörda prov | `freeze_guard.decide()` använder `streak` och ankarpositionen, så en lång health-poll inte längre ser ut som hälsa |
| Channel Doctor kunde kalla ett objekt `good` utan evidens, och `summarize()` kunde krascha på skadiga värden | `good` kräver faktisk lokal evidens, `triage()` bryter vid `size`, `summarize()` använder säker `_number` och `rows[0].get('name')` |
| Aktivitet loggade truncate före redaction; `pass`/`pwd` och korta PIN:ar kunde överleva | `activity_log._redact()` körs före `[:500]`/`[:1000]`; `safe_io` maskerar nu `pass|pwd` bredvid `password|passwd|secret|pin` |
| `remote_pin` kunde hamna i en generell QSettings-snapshot | Fältet exkluderas från snapshot/restore och är kvar i vaulten |
| Icke-ASCII PIN och CSRF-token kunde ge `TypeError` i stället för ett vanligt nekat försök | Båda jämförelserna använder UTF-8-bytes i `hmac.compare_digest` och fångar `TypeError`/`UnicodeError` |
| `credential_vault.migrate_plaintext()` kunde läsa ett redan omskrivet värde | Alla legacy-värden snapshot:as före första skrivning; källfilen lämnas orörd |
| Fjärrstatus visade rå undantagstext | `status_label_update()`/`safe_io.redact()` används i `_handle_remote_cmd()` |

### 4.2 GUI & hotpaths

| Fynd | Fix |
| --- | --- |
| Zap Queue behöll den spelbara `_play_url` i publika rader | URL:en flyttas till en privat, bunden LRU; `snapshot()`/`entries()` är redacterade och eviction hoppar över fortfarande aktiva fingerprints |
| Proof Ledger kunde skapa en ny självkonsistent kedja efter redigering; långa UNDO/REDO-etiketter gav falsk bruten kedja | `verify(entries, expected_head, expected_length)` fungerar som in-process-ankare; sammansatta etiketter redacteras och kläms före hashning; GUI:t förankrar varje ombyggnad |
| Smart Collections exporterade oreducerade regelvärden | `normalize_condition()` skickar både skalärvärden och `terms` genom `safe_io.redact()` |
| Fjärrsidan annonserade döda modaler (`Kommandon`, `Inställningar`, `compare`, V16-paneler) | Knapparna visar nu state-only-motsvarigheter; dispatchen bekräftar och pekar på en befintlig icke-modal vy utan att röra remote-tuple-literalet |
| `recents` öppnade en modal och blockerade fjärrväntan | State-only tab-switch till History |
| Nya kö-/doctor-åtgärder hade undo men ingen undo-toast | `_notify_undo()` anropas efter `_push_undo()` |
| Doctor-footern visade bara urvalet som om det vore hela urvalet | Footern säger `visar N värsta av M undersökta kanaler`; `triage()` får hela undersökt urval |
| Historik-CSV redacterade bara URL-kolumnen | Alla fält går igenom `safe_io.redact()` före `writerow` |
| En genväg med annan startkatalog skapade en tom andra databas | `main()` byter till modulens katalog innan `QApplication` skapas |
| Retention-undo kunde lämna nyare rader kvar bredvid de återställda | `_restore_history_rows()` tar först bort rader med `id > max(sparade ID:n)` |

### 4.3 Uppspelning & automation

| Fynd | Fix |
| --- | --- |
| Snapshot-sidecaren skrev den aktuella, eventuellt credentialed URL:en i klartext | Kanalnamn och URL redacteras före `json.dump` |
| `toggle_record()` rensade REC-tillståndet innan VLC accepterat stoppet och filen verifierats | `_clear_recording_state()` är enda ägaren; stoppet returnerar bara sant efter `rc` och faktisk filstorlek |
| En inspelning som dog efter lyckad start sågs aldrig | `_rec_watch_timer` + `_verify_recording_active()` emittrar `recording_failed` och rensar tillståndet; timern stoppas vid stopp/avslut |
| `_update_metrics()` lämnade kvar `REC · ...` när VLC inte spelade | Stale prefix rensas även på den tidiga returen |
| Schemalagd stop skrev alltid `done` | `done` bara när `toggle_record() is not False`, annars `failed` |
| `recording_scheduler.set_status()`/`due_starts()`/`due_stops()` kunde kasta rakt in i GUI:t | `connect()` och `init_table()` ligger i skyddat block och `close()` i `finally` |
| En korrupt historiktimestamp kunde krascha Zap Compass | `parse_ts()` klämpar/avvisar extrema värden; `_shown_ts()` visar `okänt` i stället för 1970 eller undantag |
| Zaps från live-vägar genom `_play_with_resume()` räknades inte | Privat `_count_zap`-markör sätts av live-anrop; VOD/lokala filer förblir oräknade |

### 4.4 Nya regressionstester

`v22_smoke.py` utökades från 30 till 54 kontroller. De nya testerna kör riktiga
funktioner för redaction före truncering, `pass=`/`pwd=`, icke-ASCII PIN/CSRF,
vault-migrering utan källändring, EPG `full`/`bounded`/tomt, lock-release,
freeze vid lång health-poll, privat `_play_url`, aktiv-LRU-eviction, långa
UNDO/REDO-etiketter, Proof Ledger-ankare, smart-collections-redaction,
extrema timestamps, kanalregler och källkontrakt för player/scheduler/GUI.
Hela V4–V22-sviten, `py_compile`, dialogkörningen, live-testet och PIN-testet
kördes om efter sista kodändringen.

### 4.5 Slutlig checklista

- [x] Självanalys och plan skapad före implementationen
- [x] Tre APEX PRO-verktyg implementerade i befintligt fönster/register
- [x] Reviewfixar B13–B25, G14/G16/G17–G22 och P11–P14/P16–P18/P20–P26
- [x] Felsöknings- och fixpass med 24 nya riktade regressionstester (Del 4)
- [x] Icke-blockerande granskningsanteckningar dokumenterade
- [x] V7-schema, profilformat 6, `flow_metrics.VERSION = 1` orörda
- [x] `safe_io.redact()` enda redaction-boundary
- [x] Undo för all destruktivitet som infördes eller berördes
- [x] Full svit, `py_compile`, dialoger, live och PIN verifierade
- [x] Synk till `E:\hmm` utan hemligheter
- [x] Fyra rena Desktop-ZIP:ar byggda och verifierade
- [x] README, `DISCOVER_AND_THEME.md`, `requirements.txt` och landningssida uppdaterade
- [x] Allt lokalt och ocommittat

---

## ✅KLAR

V22 är självanalyserad, planerad, utförd, felsökt, fixad, fullt verifierad,
synkad och paketerad. Alla ändringar är lokala och ocommittade.
