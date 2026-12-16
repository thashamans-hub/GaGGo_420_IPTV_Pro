# GaGGo 420 IPTV Pro — Pro Theme + Discover (V24)

## What's new in V24 (APEX NEXUS)

**Samma tema och Discover-katalog — nu med Resume Radar, EPG Spectrum och
Macro Foundry.** Alla tre öppnas i befintligt huvudfönster via command
registry/APEX PRO-kategorin, efter `apex.inventory`. Inga nya flikar före
Live TV, inga nya bindings, inga nya beroenden och inga nätverksanrop.

### 🎯 APEX Resume Radar
`apex.resume` läser redan laddade `playback_positions`-rader och kopplar dem till
`watch_history` via envägs SHA-256-fingerprint. Resultatet är en ärlig kö:
`ready`, `complete`, `stale`, `orphan`, `early` och `invalid`. Negativa positioner,
noll längd och omöjliga tider förblir `okänt` — aldrig 0 %. Dubbletter behåller
den nyaste posten. Ingen uppspelning startas och inget skrivs.

### 🌈 APEX EPG Spectrum
`apex.spectrum` gör en genre-/timmesvy över kommande EPG som är en annan fråga än
Schedule Labs krockkontroll. Aktiva auto-regler räknas som träffar, schemalagda
poster i status `pending`/`recording` som planerade, och återstoden som oplanerade
luckor. URL-baserade kanaler matchas med samma fingerprint som i reglerna.
Cancelled och inaktiva regler räknas inte. Inget anrop till inspelningsschemat
finns och inget skrivs.

### 🧬 APEX Macro Foundry
`apex.macros` läser `macros.load()`, `macro_recent` och lokala `macro`-händelser.
Varje steg kontrolleras mot den injicerade `remote_server._validate_command`,
så allowlisten har en enda sanning. Namn och kommandon med URL/lösenord blir
`fp:`-fingerprint. Delay clampas till 50–5000 ms, och tomma, oanvända, kalla och
ogiltiga makron redovisas öppet. Inget makro exekveras.

### 🛡 Oförändrat i V24
De tre modulerna är rena stdlib-moduler utan `sqlite3`, fil-I/O, `urlopen`, Qt
eller nya paket. `gui_complete._v24_rows()` bygger på den skyddade V23-läsaren
och lägger till positioner och makrorader med `safe_io.redact()` som enda
redaction-gräns. Fjärrdispatchen och dess tuple-literal är orörda: nya kommandon
är palett-only utan binding.

Verifierat: **33 V24-kontroller**, totalt **1619 kontroller / 0 fel** i
V4–V24, **82/82 `py_compile`**, elva dialoger körda offscreen, live-stängning
`clean`, port `8420` ledig, PIN korrupt → 503 / tom → 200. Full självanalys
och verifiering: `MEGA_PLAN_V24.md`.

## What's new in V23 (APEX PRIME)

**Samma tema och Discover-katalog — nu med Trend Scope, Schedule Lab och Source Inventory.**
Alla tre öppnas i befintligt huvudfönster via command registry/APEX PRO-kategorin,
efter `apex.proof`. Inga nya flikar före Live TV, inga nya bindings, inga nya
beroenden och inga nätverksanrop.

### 📈 APEX Trend Scope
`apex.trends` läser redan laddade lokala rader ur `activity`, `watch_history`,
`stream_health` och `flow_metrics`. Den visar nuvarande period mot föregående
med sanna deltas för varningar, fel, visningar, grupper och timmar. Saknas data
är svaret `okänt`, inte noll. Eftersom `stream_health` bara har kumulativa
räknare visas täckning, färskhet och staleness — aldrig en påhittad kurva.

### 🧪 APEX Schedule Lab
`apex.schedulelab` torrkör kommande EPG-kandidater mot befintliga scheman och
aktiva auto-regler. Overlap använder exakt samma öppna intervall som
`recording_scheduler.has_conflict()`: `start < annat_stop and annat_start < stop`.
Dubbletter inom grace-fönstret och corrupt tider markeras uttryckligen. Inget
anrop till `recording_scheduler.add()` finns och inget skrivs någonstans.

### 🗂 APEX Source Inventory
`apex.inventory` rolls up kanaler, favoriter, backup-täckning, blockerade URL:er,
hälsoresultat och skanningsålder per grupp. Identiteten är alltid en envägs
SHA-256-fingerprint; varken en rå eller en mer redacterad URL och inget
värdnamn kan nå textvyn. Tomma listor sägs vara tomma, inte friska.

### 🛡 Oförändrat i V23
De tre modulerna är rena stdlib-moduler utan `sqlite3`, fil-I/O, `urlopen`, Qt
eller nya paket. `gui_complete._v23_rows()` gör en enda skyddad, read-only
databasläsning med `timeout=30.0` och stänger i `finally`. Fjärrdispatchen och
dess tuple-literal är orörda: nya kommandon är palett-only utan binding.

Verifierat: **33 V23-kontroller**, totalt **1586 kontroller / 0 fel** i
V4–V23, **79/79 `py_compile`**, åtta dialoger körda offscreen, live-stängning
`clean`, port `8420` ledig, PIN korrupt → 503 / tom → 200. Full självanalys
och verifiering: `MEGA_PLAN_V23.md`.

## What's new in V22 (APEX PRO)

**Samma tema och Discover-katalog — nu med Channel Doctor, Zap Queue och Proof Ledger.**
Alla tre öppnas i befintligt huvudfönster via command registry/APEX PRO-kategorin.
Inga nya flikar före Live TV, inga nya bindings, inga nya beroenden och inga
nätverksanrop.

### 🩺 APEX Channel Doctor
`apex.doctor` ger en förklarbar lokal diagnos för en kanal: severity, poäng,
konkreta råd och en envägs SHA-256-fingerprint i stället för en URL. Saknade
mätvärden från stream-health, Freeze Guard eller Signal Scope förblir
`unknown` — aldrig ett påhittat fel. All text passerar `safe_io.redact()`.

### 📻 APEX Zap Queue
`apex.queue` håller en liten minnesbunden "up next"-lista med exakt undo/redo.
Varje objekt måste ha namn och lokalt giltigt URL-schema; dubbletter stoppas av
samma fingerprint. Credentialed URL:er sparas som privat `_play_url` för
uppspelning, medan den redacterade `url` är den enda text som någonsin visas,
loggas eller exporteras. Payloaden har samma form som Zap Compass och spelas
genom den bevarade `_play_with_resume()`-vägen.

### 🔗 APEX Proof Ledger
`apex.proof` är en deriverad, hashkedjad vy av redacterade
`session_timeline`-händelser och de senaste undo/redo-etiketterna. `verify()`
kontrollerar varje länk och upptäcker om lokal historik ändrats. Ledger är aldrig
en andra sanning: inget skrivs, inget laddas upp och inga stream-URL:er eller
credentials kan komma in i kedjan.

### 🛡 Sannare gränser i V22
Redaction är nu hård i `activity_log`, `error_guard`, `remote_server` och
`scene_studio` — inga svagare lokala fallbacks. Health Center visar trasiga
anteckningar/tidslinjer, odekrypterbara vaulter och inspelnings-DB-fel som de
fel de är. Undo av default-reset och av Smart Collections-import rapporterar
misslyckade skrivningar. Historikbeskärning kan ångras exakt. Fjärrens
`/schedule` kräver `channel_key` från `/epg`, och lokala modaler som `compare`
annonseras inte längre som fjärrkommandon — V16/APEX-namnen är state-only.

### 🔧 Felsöknings- och fixpasset

Tre nya read-only granskningar hittade konkreta fel i den levererade koden.
Bland annat redacteras loggar och CSV:er före truncering, den spelbara
`_play_url` är privat i en aktiv-LRU i stället för i publika rader, Proof Ledger
kan förankras mot en redan visad kedja, långa UNDO/REDO-etiketter ger inte falsk
bruten kedja, EPG skiljer `full` från `bounded`/`partial`, Freeze Guard mäter
stagnation från sista framåtrörda prov och schemalagd inspelning skriver bara
`done` efter verifierat VLC-stop och faktisk fil. Historik-undo tar bort nyare
rader innan sparade rader läggs tillbaka, och `main()` använder alltid appens
egen katalog som arbetskatalog.

Verifierat: **54 V22-kontroller**, totalt **1553 kontroller / 0 fel** i
V4–V22, **76/76 `py_compile`**, fem dialoger körda offscreen, live-stängning
`clean`, port `8420` ledig, PIN korrupt → 503 / tom → 200. Full självanalys
och fixes: `MEGA_PLAN_V22.md` (Del 4).

## What's new in V21 (APEX PRO)

**Samma tema och Discover-katalog — nu med Zap Compass, adaptiv Freeze Guard och ärlig Signal Scope.**

### 🧭 APEX Zap Compass
`apex.compass` öppnar ett litet dialogfönster i samma huvudfönster (ingen ny flik).
`zap_compass.suggest()` läser endast den lokala `watch_history`-tabellen, den redan
laddade kanalistan och valfri lokal EPG. Varje förslag har poäng, typ och ett
mänskligt motiv. Utan historik visas ett explicit tomt läge — ingen gissning,
ingen nätverkstrafik, inga stream-URL:er i texten. Spelning går igenom
`_play_with_resume()` precis som Continue Watching.

### ❄ APEX Freeze Guard
`freeze_guard.ClockWindow()` ersätter fasta watchdog-gissningar med kvalificerade
steg: minst tre användbara prover, två upprepade stillaståenden och en tröskel
som clampas mellan 2 och 20 s (fallback 8 s). Saknade tidsstämpel eller
omedelbar FPS är `unknown`, inte "frusen". Varje ny zap skapar ett nytt fönster
så gamla prover aldrig fortplantas.

### 📡 APEX Signal Scope
`signal_scope.ScopeWindow()` läser `Media.get_stats(MediaStats())` från den Media
som faktiskt spelar. Bitrate visas i Mbit/s, förlorade buffertar och en liten
sparkline med fast bredd. Okända värden förblir okända. `apex.telemetry` och
status-badgen uppdateras en gång per sekund från lokala räknare — aldrig från
nätverket.

### 🛡 Fortsatt fail-closed
PIN-ledgern har en processvid `RLock`, backoff börjar först på tredje felet och
överlever blocket; en korrupt/överstor ledger ger fullt fail-closed. `safe_extract()`
committer inga medlemmar förrän hela arkivet är validerat. `last_db_error()`
bevaras tills användaren explicit kvitterar. Restore och undo är oförändrade.

Verifierat: **45 V21-kontroller**, totalt **1499 kontroller / 0 fel** i
V4–V21, **73/73 `py_compile`**, live-stängning `clean`, port `8420` ledig,
PIN korrupt → 503 / tom → 200. Full självanalys: `MEGA_PLAN_V21.md`.

## What's new in V20 (APEX PRO)

**Samma tema och Discover-katalog — nu med sanna kontroller, atomiska beslut och tre nya lokala pro-verktyg.**

### 🎯 Focus Mode
`apex_focus.FocusState` gömmer sidopanelerna först efter en verklig idle-period
(8 s, justerbar 3–60 s). Rörelse, tangent eller ett fjärrkommando visar allt
omedelbart igen. Status-chipet visar bara `⏺ Inspelning`, återstående
sleep-tid och aktivt däck — aldrig en URL, PIN eller lösenord. `Alt+F` och
palettkommandot `apex.focus` använder samma tillståndsområde som finns i
fönstret sedan tidigare; inget nytt fönster och ingen ny flik.

### 🕰 Time-Travel Viewer
`time_travel.events()` läser enbart lokala källor: `watch_history`,
`scheduled_recordings`, undo-stacken och aktivitetsloggen. Resultatet sorteras
fallande i tid, redacteras genom `safe_io.redact()` och kan spelas igen med
`replay_payload()` eller ångras till en punkt med `undo_manager.undo_to()`.
Ångringen är fail-closed: ett steg som returnerar `False` stoppar och
rapporten säger `(changed, failed)`. Öppnas från paletten (`apex.timetravel`)
och från telefonfjärren `timeline`; inga nätverksanrop.

### 🧳 Recovery Bundle
`recovery_bundle.create()` packar diagnostics och utvalda lokala filer i ett
enda ZIP med manifest, SHA256 och redacterat innehåll. `verify()` kontrollerar
hashar, vägrar `../`-sökvägar och namn som ser ut som hemligheter, och
`list_bundles()` visar bara befintliga arkiv. Ingen uppladdning, ingen
automatisk återställning; allt sker lokalt via `apex.recovery`.

### 🛡 Sannare underskikt
`remote_security.verify()/reset()` använder en reentrant låsning så en stale
skrivning inte kan återblockera en lyckad PIN. `credential_vault` skiljer
tom PIN från dekrypteringsfel och invalidrar cachen när filen ändras.
`local_cache.invalidate()` avbryter en pågående factory och släpper waiters
även vid `BaseException`. `safe_io.safe_extract()` stagear medlemmar och
bevarar befintliga filer vid fel. `health_center.check_vault()` läser den
faktiska tokenen, och `info`-rader påverkar inte hälsopoängen.

### ⚡ Samma känsla, mindre arbete
Alla uppspelningar går via `gui_complete._zap_play()`: historik och `zaps`
skrivs först efter att VLC accepterade objektet, även för schemalagda inspel-
ningar, radio, favoriter, VOD och Multi-View. Watchdog använder den rankade
kandidatlistan, filtrering och Discover debouncas, och fjärrkommandon öppnar
inga modaler i GUI-tråden. Sleep-timern skyddar pågående inspelning och
stoppar båda däcken.

Verifierat: **61 V20-kontroller**, totalt **1454 kontroller / 0 fel** i
V4–V20, **61/61 `py_compile`**, live-stängning `clean`, port `8420` ledig,
PIN korrupt → 503 / tom → 200. Full självanalys: `MEGA_PLAN_V20.md`.

## What's new in V19 (NEXT LEVEL PRO)

**Samma tema och Discover-katalog — nu med sanna skrivningar, skyddade inspelningar och snabbare vardagsvägar.**

### 🛡 Ingen skrivning ljuger
`credential_vault.write_secret()/delete_secret()` och `read_secret_state()` litar på
`atomic_write()`-returen i stället för att anta framgång. En legacy-PIN som inte kan
migreras och en token som inte kan dekrypteras ger `failed`, aldrig tom PIN.
`remote_security.verify()` fail-closar när failure-ledgern inte kan sparas.
`maintenance.restore_profile_snapshot()` rullar tillbaka en halv restore och
`undo_manager.undo()/redo()` flyttar inte stacken när åtgärden returnerar `False`.

### ⏺ Inspelningar och tid
`recording_scheduler.claim()` flyttar pending → recording atomiskt, `exists()` och
`has_conflict()` säger "kanske" vid DB-fel, och GUI:t låter en pågående inspelning
avsluta innan nästa får VLC. Passerat fönster markeras `missed` och avslut vid
stängning markeras `interrupted`. Naiv XMLTV-tid är lokal väggtid; offset tolkas
enligt timestampen. Sleep-timern använder `time.monotonic()` och lämnar sparad
volym orörd.

### ⚡ Färre onödiga omräkningar
EPG-kartans `choose()` är en ren läsning, auto-map invaliderar bara vid verklig
skrivning och de fyra 8/9/9,5-sekundersgissningarna är ersatta av synk-vakten.
Ctrl+0 och vanliga favoritbyten invaliderar samma `_fav_cache`. Kanalistan
förbereder sortering, kanalnummer och 📝-identitet en gång; varje tangentläsning
är nu enkel filtrering. `local_cache.get()` kör en factory per nyckel och låter
TTL:n börja efter arbetet. Host-allowlisten byggs en gång vid serverstart.

### 🎬 Tema och undo utan överraskningar
`scene_studio.sanitize()` avvisar CSS-injektion i `accent` och sökvägar i
`wallpaper`; `_write()` verifierar QSettings read-back. `ToastManager.shutdown()`
stoppar kvarvarande timers och callbacks i `closeEvent()`, tillsammans med
`_chord_timer`, workers och en eventuell aktiv inspelning.

Verifierat: **49 V19-kontroller**, totalt **1393 kontroller / 0 fel** i V4–V19,
**67/67 `py_compile`**, live-stängning `clean` och port `8420` ledig. Full
självanalys: `MEGA_PLAN_V19.md`.

## What's new in V18 (TRUTH-FIRST PRO)

**Samma Theme/Discover — nu med ärligare mätning, riktig undo och färsk EPG.**

### 🎯 Mätare som mäter rätt sak
`_record_history(d, zap=False)` skriver historik för allt men räknar bara
`flow_metrics.note('zaps')` för Live-TV-kanalbyten. VOD, radio, Discover och
Resume påverkar inte kanalbyten/min. Health Center kör `health_center.run()`
enbart i `refresh()`, och `health`/`fixes` noteras efter lyckat anrop.

### ↩️ Undo som bara finns när något hände
`assign()`, `clear_map()` och samlingsdialogen kontrollerar bool-returerna från
`epg_mapping`/`smart_collections` och pushar undo först efter en lyckad skrivning.
`smart_collections.remove()` returnerar `False` vid no-op. Undo av Flow-reset
återställer även den monotoniska startpunkten, så minut-takten förblir sann.

### 📅 EPG som invalideras när den faktiskt ändras
`_invalidate_epg_views()` rensar resolver, guide-cache och manager-cache vid
varje mappningsändring. `_watch_epg_sync()` följer `epg._sync_lock` i en
bounded, close-aware poll och laddar om guiden när synken verkligen är klar.

### 🔍 Global Search
140 ms debounce via befintlig `perf_utils.Debouncer`; Enter avbryter timern,
söker en gång och spelar top-träffen. Ingen ny flik, inga nya beroenden.

## What's new in V17 (ZERO-JANK PRO)

**Snabbare i vardagen och medveten om sitt eget flow — fortfarande 100 % lokalt.**

### ⚡ EPG-resolvern
Alla åtta anrop till `get_now_next()` går nu genom `epg_resolver.py`: en
12-sekunders TTL-cache med delad träff per kanal, `batched()` för listor och
`invalidate()` vid EPG-synk eller mappningsbyte. De tre gamla
`_epg_label_*`-attributen är borttagna. Utdata går igenom `safe_io.redact()`.

### 📅 Guide-cache med invalidation
`_load_guide()` cachar kanal/dag/genre-frågan i 30 sekunder. `_start_epg_sync()`
rensar både guide-cachen och EPG-resolvern innan ny data landar, så vyn blir
aldrig gammal efter en synk. Tidsstämpeln för "▶ Nu" beräknas vid varje render.

### 🧠 Smart Collections
`cached_load()` läser och normaliserar regler en gång per 2-sekundersfönster i
stället för fyra gånger per sparning. `save()`, `remove()` och `import_json()`
ogiltigförklarar direkt; regler med icke-tillåtna fält (`url`) filtreras bort
som tidigare.

### ⏱ Tidslinje och sanna val
Undo-steg samlas i en 350 ms `QTimer` och skrivs genom `_flush_timeline()`,
som returnerar ett riktigt boolvärde även i `closeEvent()`. Paletten kontrollerar
`QSettings.status()` och varnar om skrivningen misslyckades. Kommandosökningen
accepterar flera ord (`flöde mätare`) genom token-baserat aliasfilter.

### 📊 ⚡ Flow
`flow_metrics.py` håller sex hårt boundade, trådsäkra räknare helt i minnet:
kanalbyten, sökningar, kommandon, guiderenderingar, hälsokontroller och
åtgärder. ⚡ Flow visar rapport med minut-takt, redacterad TXT-export och
ångringsbar nollställning. Health Center visar samma data som en egen rad.
Ingen fil, ingen telemetri, inga namn eller URL:er och inga nya beroenden.

Full självanalys och verifiering: `MEGA_PLAN_V17.md` (44 V17-kontroller,
totalt 1307 kontroller / 0 fel i V4–V17).

## What's new in V16 (LOCAL TRUTH FABRIC)

**Självdiagnostiserande, fail-closed och sann — fortfarande 100 % lokalt och auktoriserat.**

### 🩺 Health Center (Ctrl+Shift+H)
Tolv read-only kontroller samlas i en dialog med status, poäng 0–100, triage,
redacterad TXT-export och en "Kör föreslagen åtgärd"-knapp. Fjärrserverns status
läses från GUI:ns context — modulen öppnar aldrig en socket. Fix-id:n mappas till
befintliga kommandon; `restore` går alltid till Inställningar → Underhåll →
**Återställ backup**, aldrig till profilimporten.

### 🔐 Fail-closed PIN utan utlåsning
`remote_server._configured_pin()` läser vaulten ovillkorligt. En konfigurerad
PIN som inte kan dekrypteras ger 503 tills den sätts om lokalt; tom PIN betyder
fortsatt ingen autentisering. Legacy-PIN migreras bara in i DPAPI-vaulten och
används aldrig som live-credential. `/cmd` svarar 500 när GUI:n avvisar ett
kommando i stället för att alltid säga "Skickat".

### ✅ Sann state och exakt undo
`QSettings.sync()`, crash-loggen och sista `state_vault.save()` returnerar bara
sant när skrivningen verkligen lyckades; `closeEvent()` behandlar explicit
`False` som fel. Kanalradering sparar hela raden så Ctrl+Z återställer samma
`id`, favorit och `backup_urls` och tar bort den blacklist som raderingen skapade.
`channel_notes.last_trim()` varnar när en fil kapas.

### 🎛 Pro-kontroller och riktig global sökning
Ljudspår, undertext, bildformat, hastighet, EQ och ljudenhet finns i samma
`command_registry` som paletten och hjälpen. `unified_search.commands()` gör
träffarna körbara via `run_command`, med 140 ms debounce. Fjärren når befintliga
lokala paneler via sin gamla allowlist — inga nya socketar eller flikar.

### ⚡ Lokal datafabric
`local_cache.py` ger 256 minnesposter, TTL, defensiva deep copies och
prefix-invalidering. `/now` cachas 0,75 s, anteckningar cachas per filsignatur och
alla GUI-arbetare har en gemensam 6 s stängningsdeadline. Ingen telemetri och
inga nya beroenden. V14:s drain-semantik för pågående HTTP-requests behålls.

Full självanalys och verifiering: `MEGA_PLAN_V16.md` (292 V16-kontroller,
totalt 1263 kontroller / 0 fel, 65/65 compile, live `shutdown_clean: true`).

## What's new in V15 (NEXT LEVEL XV)

### 🎛 Ett register styr allt
`command_registry.py` är nu single source of truth för paletten, hjälpen och
alla modifier-genvägar. `binding`/`kind` ersatte tre separata kopior; hjälpen
genereras med `shortcut_text()` från samma data som `QShortcut` installeras från.
Felvända piltecken och konstig indentation i hjälpen är borta.

### ⌨️ Tvåtangents-chords
`g g` Guide · `g l` Live TV · `g s` Scene Studio · `n n` ny anteckning ·
`n l` alla anteckningar · `p 1–8` snabbprofil. Målen är kommando-id:n i registret,
aldrig lösa callbacks, med 900 ms timeout och close-aware timer.

### 📝 Channel Notes (n n)
Lokala anteckningar nycklade på `playlist_lens.identity(name, group)`. Bara
SHA256-fingerprints av URL:er sparas — aldrig råa Xtream-URL:er eller lösenord.
280 tecken, 2000 poster, 512 KiB, CSV-formelskydd, 📝-markör i kanalistan och
anteckningen i OSD vid kanalbyte. Rensa/överskriv är ångringsbart.

### ⚡ Quick Profiles (p 1–8)
8 lokala slots ovanpå befintlig `scene_studio`-payload (tema, palett, ljud,
bakgrund). `quick_profiles.clean()` återanvänder `scene_studio.sanitize`, så
inga URL:er, PIN-koder eller okända fält kan smita in. Allt är ångringsbart.

### ⏱ Prestanda-HUD för alla
`perf_utils.mark()` mäter nu alltid i en begränsad ringbuffer (240) även utan
`GAGGO_PROFILE=1`. ⌘ → Visa startup-tider visar tidslinje, snitt/max och de
långsammaste stegen samt redacterad TXT-export. Noll telemetri, inga nya beroenden.

### 🎓 First-run coaching
Fyra korta, åtgärdsbara toaster efter 5 s (källor → palett → scen → fjärr)
med tydlig "Hoppa över"-knapp. Tom PIN förklaras men sätts aldrig. Ingen modal,
ingen ny flik, hoppas över vid återhämtning efter trasig stängning.

### 🛡 Skyddslayer
`safe_io.redact()` är nu enda gräns även för OSD, toasts och statusfältet.
DB-restore är transaktionellt med rollback-kopior och `db.reopen()`. Kanalnummer
och auto-record-regler har exakt undo. `stop_remote_server()` är idempotent och
rapporterar verkliga fel, så stängningen aldrig ljuger.

Full självanalys och verifiering: `MEGA_PLAN_V15.md` (232 V15-kontroller,
totalt 971 kontroller / 0 fel, 54/54 compile, live `shutdown_clean: true`).

## What's new in V14 (NEXT LEVEL XIV)

**Självmedveten, lokal och fortfarande auktoriserad.**

### 🔎 Playlist Lens (Ctrl+Shift+D)
`playlist_lens.py` tar en lokal snapshot av kanalistan och jämför två snapshots.
Skillnaden delas upp i `added`, `removed`, `renamed`, `moved` och `changed`.
Bara SHA256-fingerprints och namn/grupper sparas — inga råa URL:er, inga
Xtream-user/pass, inga tokens. Rapporten kan exporteras som redacterad TXT/CSV
med `'`-prefix för formel-tecken. Att skriva över en sparad snapshot går att ångra.

### 🕘 Session Timeline (Ctrl+Shift+T)
`session_timeline.py` skriver en lokal journal (max 300 poster) över allt som
går att ångra. Journalen finns i den befintliga ångringsdialogen bredvid
undo-stacken, kan exporteras som redacterad TXT och kan rensas med undo.
Efter en ofullständig förra stängning visas `state_vault.recovery_hint()` som
en lokal toast vid start — aldrig vid en ren stängning.

### 🛡 Lifecycle Guardian
Alla bakgrundstrådar registreras via `_spawn()` med en egen stop-flagga.
`_parallel_daemon()` slutar hämta nya URL:er direkt vid stopp och arbetaren
kontrollerar flaggan igen före varje DB-skrivning. `closeEvent()` kör varje steg
genom en feltäckande helper och skriver `shutdown_clean` först när allt faktiskt
är stoppat. Live-verifierat: `shutdown_clean: true`, `phase: clean`, port 8420 ledig.

### ↩️ Undo Complete
Auto-rensning (kanaler + VOD), makron, profilimport, dubbletter, poster-cache,
blockerade URL:er och playlist-snapshots har nu exakta ångringar.

Full självanalys och verifiering: `MEGA_PLAN_V14.md` (167 V14-kontroller,
totalt 739 kontroller / 0 fel).

## What's new in V13 (NEXT LEVEL XIII)

**Kirurgisk, ångringsbar och sömlös — fortfarande lokal, fortfarande auktoriserad.**

### 🧰 Cleanup Console (Ctrl+Shift+X)
`cleanup_console.py` skannar den lokala databasen i ett enda svep och visar sex
grupper: dubletter, ogiltiga URL:er, blockerade URL:er samt gammal stream-health,
tittarhistorik och aktivitet. Bara det du kryssmarkerar raderas, i en enda
transaktion, och en komplett snapshott gör `Ctrl+Z` exakt. Rapporten kan
exporteras som redacterad TXT/CSV utan interna nycklar och med formelskydd.

### 🎬 Scene Studio (Ctrl+Shift+A)
Namngivna stämningar sparade lokalt i QSettings: bakgrundsbild, palett, accent,
fonstorskala, kontrast, reducerad rörelse, ambient, cinema/multi-view, volym och
sleep. `scene_studio.sanitize()` tillåter bara kända fält, clampar värden och
avvisar URL:er/tokens. Tre presets finns (Fokusläge, FilmAfton, Lugn natt) och
alla ändringar är ångringsbara.

### 🛡 Safe State Guardian
Alla uppskovade callbacks går nu via `gui_complete._once()` och cancelleras vid
stängning. EPG- och scan-arbetare har riktig avbokning, databasen kan inte
återöppnas av en sen worker, ON AIR-pulsen stoppas och `shutdown_clean` skrivs
först efter att allt är avstängt. Fjärren har Host-allowlist på alla endpoints och
fail-closed PIN-vault — men tom PIN och loopback-CSRF fungerar oförändrat.

Full självanalys och verifiering: `MEGA_PLAN_V13.md`.

## What's new in V12 (NEXT LEVEL XII)

**Snabbare, smartare, mer personlig — fortfarande lokal, fortfarande auktoriserad.**

### ⌘ Command Registry + Palette 2.0
`command_registry.py` är nu single source of truth för kommandopaletten,
kortkommandona och hjälptexten. Sök på namn, kategori, keyword eller genväg;
`palette_recent` sparar stabila kommando-id:n. `Ctrl+H` visar samma index.

### 🧠 Smart Collections (Ctrl+Shift+C)
Sparade regelvyer för din egen playlist — t.ex. *Sport + favoriter* eller
*Nyheter med backup*. Reglerna använder en liten validerad grammar (`FIELDS`,
`OPS`); `url` är inte ett fält och `eval`/`exec` finns inte. Samlingarna visas
som filter i Live TV, räknas om en gång per populate och kan exporteras/importeras
som rena regler utan stream-URL:er. Radering är ångringsbar.

### 📄 Insikter & veckodigest (Ctrl+Shift+I)
En read-only lokal rapport för 7/30/90 dagar: kanalantal, favoriter, tittartoppar,
inspelningar, health och playlist-score. TXT/CSV passerar `safe_io.redact()`,
CSV-celler skyddas mot `= + - @`, och rapporten säger uttryckligen att
`watch_history` är cap:ad till 200 rader.

### 🧵 Renare livstid och ärligare data
`_is_closed()` bevakar köade callbacks; `closeEvent` stoppar debounce, EPG-timer,
ambient-klocka, riktig VLC-`shutdown()` och background-scans. Trunkerad gzip
räddas, cap:ad EPG förblir `bounded`, kraschade inspelningar blir inte evigt
aktiva och konflikter blockerar i GUI/auto/remote. Profilpaket bär nu
`v12_state.json` men behåller `profile_meta.json` `format: 6`.

Full självanalys och verifiering: `MEGA_PLAN_V12.md`.

## What's new in V11 (NEXT LEVEL XI)

Credentials lagras i Windows DPAPI via `credential_vault.py` (purpose-bound
entropy, atomisk store, migrering av legacy plaintext). Profilimport saneras
med samma väg som export och fail-closar på malformed JSON. A–B Compare Deck
och ångringsbara arbetsflöden kompletterade V11. Se `MEGA_PLAN_V11.md`.

## What's new in V10 (NEXT LEVEL X)

**Unshakable, discreet, convenient — still local, still authorised sources only.**

### 🛡️ Integrity you can verify
- `safe_io.py` centralises atomic writes, ZIP-slip protection and credential
  redaction. Automatic and manual backups now run SQLite `quick_check` and ZIP
  `testzip()` **before** they are published and stamped; a bad copy can no longer
  rotate away the last good generation.
- Restore unpacks to a staging directory, validates the SQLite header and
  `quick_check`, closes the app's shared DB connection, then installs files with
  `os.replace`. A failure before validation changes nothing.
- EPG imports classify each parse as `full`, `bounded` or unusable (at least
  5 channels / 20 rows are required). Small broken fragments are skipped, so a
  healthy guide is never replaced by garbage. The default public guide is
  several GB and is deliberately cut at 32 MB compressed; that case is a
  **bounded** slice — it is imported as before, but it never triggers stale
  cleanup for channels the slice never covered. The 4-column `epg_programs`
  contract is preserved and the legacy 5-column repair is transactional.
- Schema changes are gated by `PRAGMA user_version`; profile re-import dedupes
  scheduled recordings; scheduled stops are tied to the owning recording id.

### 🔐 Remote: quiet by default
- The HTTP remote binds **127.0.0.1** unless you enable
  Settings → 📱 Fjärrkontroll → **Tillåt LAN** (or set `GAGGO_REMOTE_LAN=1`).
  The phone UI still works on the same Wi-Fi once LAN is explicitly allowed.
- With a PIN configured, **every** endpoint except `/`, `/api` and `/help` is
  protected. The web UI sends `X-Gaggo-PIN`; `Authorization: Bearer …` is also
  accepted and legacy `?pin=` still works. Failed attempts are tracked per IP,
  so one bad client cannot lock you out. An empty PIN remains no-auth.
- `play_rad:` refuses loopback/private targets, and `/health` masks Xtream
  credentials before serialising JSON.

### 🧼 One redaction boundary
`activity_log.log()`, `error_guard`, profile exports, `/health` and diagnostics
all use the same patterns: `user:pass@`, `api_key/token/password/pin=…`,
Bearer/Basic headers and Xtream `/live/<user>/<pass>/<id>.ts` paths. Old activity
rows are redacted on read too, so historical data stays safe after an upgrade.

### ⌨️ Comfort & workflow
- Volume, playback speed, aspect ratio, EQ preset and the Ambient panel now
  restore from the existing session snapshot (they were saved but ignored).
- `Sök överallt` resolves EPG hits through the V9 EPG map and can schedule a
  recording in one click. Ctrl+K honours Enter, while Ctrl+Z and `?` no longer
  fire while you are typing in a field.
- History Pro can replay a selected row with resume. The `video_fx` and
  `soft_effects` switches finally change what you see. Discover shows the
  genres the local taste engine has learned.

Full self-analysis, all 36 audited findings and the deliberate V11 backlog:
`MEGA_PLAN_V10.md`.

## What's new in V9 (NEXT LEVEL IX)

**Faster, sharper, more controllable — all local, all authorised sources.**

### ⚡ Startup & responsiveness
- Optional startup profiler: launch with `GAGGO_PROFILE=1` and the timing marks
  (`gui:ctor → gui:db+epg → gui:layout → gui:populated → gui:ready`) appear in the
  status bar and the "⏱ Visa startup-tider" palette command.
- `PRAGMA quick_check` and the dashboard counters no longer block first paint —
  they run at 9 s / 4 s and then every 5 minutes.
- Channel search is debounced (140 ms) over a precomputed view, so typing in a
  10 000-channel list rebuilds once per pause instead of once per keystroke.
- Cached channel numbers, EPG resolve keys (45 s) and EPG labels (10 s), one
  connection for batched guide labels, and a bounded genre sample.
- M3U imports commit once per file (`ChannelDatabase.batch()`), persist `tvg-id`,
  and the heavy crawler modules import lazily only when a scan is requested.
- The remote command dispatcher ignores commands that arrive before the window
  is fully built instead of crashing.

### 🕘 Aktivitetslogg (Ctrl+Shift+L)
`activity_log.py` records a persistent, searchable local timeline (play, record,
remote, EPG, catalog, backup, macro, errors …). Filter by kind or free text,
export a redacted `.txt`, prune to 2 000 entries or clear it entirely. Tokens,
passwords and `user:pass@` URLs are masked in exports and diagnostics.

### 🎯 EPG-karta (Ctrl+Shift+E)
`epg_mapping.py` lets you pin a channel to an XMLTV id manually (fuzzy local
candidates) or bulk-import mappings from the `tvg-id` attributes of **your own**
M3U playlists. An override always wins over the automatic guess; the guide cache
is invalidated immediately so a fix shows up on the next tick. Nothing is
downloaded by the mapping dialog.

### 📊 Spellista-hälsa & 🕵 Historik Pro
A read-only playlist report scores duplicates, missing metadata and malformed
URLs (also surfaced in the scan toast and diagnostics). The History tab gains
search, per-item delete and CSV export — without ever writing stream URLs that
contain credentials into the export unredacted.

### 📄 Redigerad diagnostik & säkrare profiler
Settings → 🧰 Underhåll (and the Command Palette) can write one local report to
`backups/` combining DB health, playlist health, stream health and recent events.
Profile bundles now **exclude** `media_catalog.json` (which holds the TMDB key),
but add watchlist, playback positions, scheduled recordings and EPG mappings in a
separate `v9_state.json` (meta `version: 5`, `format: 6` for old-importer
compatibility). Re-importing no longer duplicates history or auto-record rules.
Reset Defaults also clears font scale, contrast, reduced motion and custom accent.

## What's new in V8

- **Secure phone remote** — PIN checks use `hmac.compare_digest` with a local
  failed-attempt ledger (6 tries → escalating lockout, up to 15 min). Both
  `/cmd` and `/schedule` answer `429` with `Retry-After` while blocked. An empty
  PIN still means no auth, so existing setups are unchanged.
- **Remote 3.0** — nine macro buttons, `🔄 Byt A/B`, `📡 Health`, `🕘 Senaste`,
  `📼 Inspel.` and four new list tabs (Makron / Inspelningar / Health / Regler).
  Quick-filter chips now target the search field instead of the PIN field.
- **Unified Search** (**Ctrl+Shift+K**) — fuzzy, ranked results across local
  channels, EPG, macros, auto-record rules and recordings, with recently-used
  ordering. The action runs immediately on Enter or double-click.
- **Crash recovery** — `state_vault.json` stores a tiny atomic snapshot every
  30 s (geometry, tab, volume, mini/split/ambient state, macro MRU). A stale
  "dirty" flag produces a recovery toast on next launch. Window geometry is
  restored only when it intersects the current screen. `auto_backup.py` makes
  one compressed SQLite online-backup per day and keeps the last seven.
- **Multi-View swap** — `🔄 Byt A/B` exchanges channels (and playback positions)
  between the two players; screen 2 now reports status, dead URLs, promotions
  and saved positions.
- **Accessibility** — ♿ dialog or Settings → Utseende: text size 80–150 %, high
  contrast, reduced motion. The Ambient overlay skips its fade animation when
  reduced motion is on. Toasts coalesce identical messages for two seconds.
- **Snapshot gallery 2.0** — captures get a `.json` sidecar with channel/URL;
  deleting moves the image to `.trash` with an undo toast and a restore button.

## Pro theme

The UI is now themed from a single module: `theme.py`.

- Four palettes: **420 Canopy** (default), **Amber Haze**, **Purple Haze**, **Night Reptile**.
- Click **🎨 420** in the header (or press **Ctrl+T**) to cycle palettes live. Your choice is remembered across restarts.
- A cached reptile-scale backdrop is painted behind the panels — no image assets needed.
- The player control bar, badges, FX pills and tab bar follow the active palette.

`theme.py` is the only place you need to edit to change colours globally.

## Discover tab (movies & series)

A new **Discover** tab sits between *Movies* and *Radio 420*. It provides:

- search with live TMDB lookup when connected (debounced, background thread) plus instant local filtering; **All / Movies / Series** filter and **Trending / New releases / Top rated** sorting
- a results list plus Watch, **Details** (poster + synopsis), **★ Save**, Trailer and "Where to watch" actions
- a **★ Saved** watchlist filter; saved items are marked with a star in the list
- on-demand trailer and streaming-provider links from TMDB's official APIs, opened in your browser and cached after the first lookup
- a **Sources** dialog for configuring the sources the app is allowed to use
- local catalog tables (`media_items`, `media_sources`, `media_saved`) in `iptv.db`
- a default public-domain source so **↻ Refresh** works out of the box; local/public-domain items are refreshed automatically at startup
- refreshes and searches run in background threads so the UI never freezes
- posters are downloaded once and cached in `iptv_player/media_cache/posters`

### Other improvements
- Online VOD: Movies and TV Shows now have a proper selector instead of sharing one list; scans run off the GUI thread
- Fixed duplicate theme application, cross-thread timer delivery, and missing-table handling in the archive provider
- **Archive.org sync implemented**: the Movies tab now populates with real public-domain items from Archive.org's official API, with direct playable media links (mp4/mkv/webm/ts). Use **🌐 Archive** in the Movies tab.
- **EPG fixed**: timestamp parsing, channel IDs and "Nu/Nästa" title display were broken; a real public XMLTV source is now used. Override with `EPG_SOURCES` (comma-separated URLs).
- **Remote control fixed**: the Radio tab crashed due to malformed station data and repeated query parsing.
- **Database fixed**: missing stream tables are created at startup; SQLite connection leaks and unlocked writes removed.
- **Background scanner fixed**: malformed search-engine URLs made deep discovery fail silently.
- **Multi-View made usable**: the second player had no UI toggle and called a non-existent method. There is now a **📺 Multi-View** button in the header; double-click channels to send them to screen 2.
- **Player fixes**: local files are converted to `file://` URLs for VLC, and health-check/blacklist logic no longer treats local media as a failed network stream.
- **Shortcuts fixed**: Space/F/M no longer fire while typing in search boxes; duplicate M/F keypress handlers removed.
- **Remote hardened**: the web UI escapes channel names, the server tolerates missing tables and bad commands, and repeated starts reuse one server instance.
- **Catalog fixes**: refreshing Movies+Series no longer wipes the first batch; TMDB sources are auto-created when a key is configured; invalid saved sources are skipped; posters must look like real images before caching.
- **History** is timestamped and capped at 200 entries; context-menu actions now use the right-clicked channel.
- **EPG is now visible**: a clickable "Nu/Nästa" bar above the video shows the public XMLTV schedule for the playing channel (matched by XMLTV `display-name` too). Click it to refresh.
- **EPG locking fixed**: guide writes use short transactions, so the GUI no longer gets "database is locked" while a large guide is downloaded.
- **Archive sync is faster**: item metadata is resolved in parallel, duplicates are counted correctly, and daemon workers no longer delay app shutdown.

## New features (V7 — NEXT LEVEL VII)

### 🩺 Self-healing playback
A conservative stall detector (`watchdog.py`) samples VLC state and clock every
3 s. If a stream reports `Playing` but the clock freezes for ≥3 s, the player
records the failure and switches to the next healthy backup, with an OSD and a
toast. Paused playback, recordings, radio and local files are ignored.

### ⏺ Keyboard macros + fuzzy palette
Nine macro slots record **only allowlisted remote commands** (never Python or
URLs). Start with **Ctrl+Shift+M**, then replay with **Ctrl+Shift+1..9**. The
Command Palette now uses scored fuzzy matching with recently-used ordering and
six new V7 commands.

### 🎭 Genre-aware Guide
XMLTV `<category>` values are stored in a separate `epg_genres` table, so the
original 4-column `epg_programs` contract stays intact. The Guide has a genre
combo, search results show the category, and auto-record rules can match genre.

### 📼 Recording library 2.0
Every recording gets a local sidecar with channel/title/start. A quota (default
20 GB, configurable in Settings) moves the oldest files into `.trash` instead
of deleting them; playback resumes from saved position and deletions are
undoable.

### 🔢 Custom channel numbers + profile v5
Persisted, unique channel numbers show as `🔢0003` and take priority over the
filtered list index in quick-zap. Profile bundles (v5) now merge auto-record
rules, custom numbers and macros — old bundles still import, and no credentials
are ever exported.

### 🎨 Custom accent colour
Settings → 🔔 Notiser (or the Command Palette) lets you pick any accent colour;
it is applied live and remembered across restarts. Clear it to return to the
active palette's colours.

## New features (V6 — NEXT LEVEL VI)

### 🔍 Guide Pro
The Guide tab now has a global EPG search box. Typing searches **every** imported
XMLTV programme (debounced 220 ms, up to 120 hits), showing date, channel and
title. Double-click plays the channel; right-click offers **Spela**, **Schemalägg**
and **Skapa auto-record på titeln**. A live countdown below the list shows the
time to the next scheduled recording.

### ⏰ Reminders + 🤖 Auto-record
`reminders.py` sends one local toast + OSD before a scheduled recording starts
(window configurable in Settings → 🔔 Notiser, default 10 min). Reminder state is
persisted, so a restart never repeats an old toast.
`auto_record.py` stores channel/keyword/weekday rules, evaluates them every 60 s
over a 48 h guide horizon, deduplicates against existing schedules and maps EPG
display names back to local playlist channels. Manage rules from **🤖 Auto-record**
in Guide or from Settings → 🔔 Notiser.

### 📱 Remote 2.2
The phone UI has a **Guide** tab backed by `GET /epg?q=` and one-tap recording via
`GET /schedule`. Both are protected by the optional 4-digit PIN, and the page now
has a PIN field that is sent with **every** command (the old built-in buttons
were rejected once a PIN was set). `mini` and `osd` commands were added.

### 🪟 Mini-player, 🔆 OSD and adaptive Ambient
**Ctrl+M** opens a frameless, draggable, always-on-top control pod mirroring the
real player (no second VLC instance). A short-lived OSD shows channel changes,
scheduled recordings and reminders directly above the video. Ambient samples a
vivid colour from a **local** `tvg_logo` with Pillow (optional import) and uses
it for its primary glow — no network image fetches.

### 🧠 EPG memory hardening
`epg_manager.py` previously decompressed the entire `ALL_SOURCES1.xml.gz` guide in
one call (~17 GB RSS on startup). It now downloads in bounded chunks (32 MB),
inflates incrementally with a 192 MB cap and streams the XML with `iterparse` +
`elem.clear()`. The same 9 944 channels / 15 000 programmes import at ~440 MB.

## New features (V5 — NEXT LEVEL V)

### 🧠 Local taste engine
`✨ För dig` in Discover ranks the catalogue **on this machine only**. It learns
genre weights from saved titles, watch history and resume positions, then scores
every item with diminishing returns so one genre cannot take over. Explanations
(`pga Action, Thriller`) show why something is recommended. No account, no cloud,
no external API.

### ↩️ Undo everywhere
**Ctrl+Z** (or Command Palette / clickable toast button) reverses: deleting a
channel, clearing watch history, removing a saved title, adding/cancelling a
recording schedule. Up to 30 steps are kept in memory.

### 📡 Stream health
Every stream check records success/failure and latency in a local `stream_health`
table. Backup URLs are then tried in reliability+speed order (not just stored
order), and `⚡ Test alla` probes up to 400 channels in parallel with a summary.

### ⏺ Recording conflicts
Schedules that overlap are detected, warned about before saving and flagged with
`⚠️` both in the scheduler dialog and in a new **scheduled-recording timeline**
under the Guide list.

## New features (V4 — NEXT LEVEL IV)

### 🧠 Session continuity
The app now remembers the active tab, Discover filters/query, palette, Cinema
and Multi-View modes, and the last channel (URL/name) in an atomically written,
corrupt-tolerant `session.json`. A snapshot is taken every 30 s and on exit.
Playback is deliberately not auto-resumed — the ⏱ resume pill is still yours.

### ⚡ Smart alerts + favourite hotkeys
**Ctrl+1…9** plays favourite 1–9; **Ctrl+0** favourite-marks the playing channel.
Settings → 🔔 Notiser lets you enable favourite-channel notifications, recording
notifications, a cooldown and arbitrary EPG keywords (e.g. `sport`, `nyheter`).
Everything is local and arrives as a discreet toast.

### 🌙 Ambient 2.0
The overlay now crossfades to a local channel logo/poster (`tvg_logo`) and paints
an oversized channel initial behind the 48-bar equalizer. Info, progress and EPG
refresh every 5 s while open.

### ⏺ EPG recording scheduler
Command Palette → **⏰ Schemalägg inspelning (EPG)** picks a channel and any
future programme from the guide. A 15 s timer tunes the channel, starts the
recording at `start_ts` and stops it at `stop_ts`, then fires a toast.

### 📦 Profile packages + 🩺 health
Export/import one ZIP containing favourites, history and local UI state — no
credentials. Settings → 🧰 Underhåll now shows a **health score 0–100** with a
bar and concrete issues, plus VACUUM and 5-backup rotation.

### 📱 Remote 2.1
A 3-column favourite grid appears beneath the volume slider and refreshes every
15 s from `/list?tab=fav`; tap to play. `/now` also reports playback progress.

## New features (V3 — NEXT LEVEL III)

### 🌙 Ambient Now Playing
Press **Ctrl+N** (or click **🌙 Ambient**) for a frameless, cinematic overlay:
animated 48-bar equalizer, clock, channel + EPG with progress, transport
controls (⏯ ⏮ ⏭ ⏺ 📸 🎲 🔊) and a gentle pulsing glow that follows the palette.
**Esc** closes it; **Space** toggles play/pause.

### 😴 Pro sleep timer + 🎲 Chill Roulette
The sleep selector (bottom of the left panel) no longer kills the app. It shows
a **countdown chip** in the header, fades volume over the final 30 s and only
stops playback. Click the chip (or press **Ctrl+Shift+S** for 30 min) to add
15 minutes. **Ctrl+Shift+R** runs *Chill Roulette* — an animated random channel
pick — also available as the `roulette` remote command.

### ⏱ Real resume / Continue Watching
Seekable media (local files, Archive.org, your Xtream VOD) saves its position
every ~15 s in the new `playback_positions` table. **⏱ Fortsätt titta** pills and
Discover rows show a percentage; playback resumes exactly where you stopped.
The remote has a `resume` command too.

### 🏷 Genre chips + 🔎 Similar titles
Discover has genre chips (Action, Drama, Sci-Fi …) that filter on `MediaItem.tags`.
The Details dialog now lists **Liknande titlar** from TMDB recommendations
(metadata only — never playback URLs).

### 📱 Remote 2.0
The phone UI now has a **volume slider**, EPG text and a **progress bar** in its
live status, plus buttons for Ambient, Roulette, Sleep and Resume. Commands can
be protected by an optional 4-digit PIN (Settings → Remote PIN). All commands
are validated and rate-limited server-side; the /cmd response is plain text.

### 🎚 Player settings persist
Volume, speed, aspect, EQ preset, mute and audio-device choice are saved in
QSettings and restored at startup. Video FX/EQ now also apply to the second
player in **📺 Multi-View**.

### 🌿 Authorised sources, completed
- **Xtream VOD** is now implemented via the official `/player_api.php` API using
  only credentials you enter yourself. VOD and series are mapped to real
  playback URLs; credentials never leave the local DB and are never logged.
- `media_catalog.json` `sources` are imported on first run; `enabled` and
  `cache_ttl_hours` are honoured.
- **watch_region** from Settings now drives TMDB "Where to watch" links (SE by
  default), and a changed TMDB key takes effect immediately.
- Refresh no longer wipes the catalogue if a provider fails; online search rows
  are pruned to the newest 120; malformed legacy rows can't crash Discover.

### 🛠 Data hygiene
Settings → Health now has **🧹 Ta bort dubbletter** and **🐞 Visa crash-logg**.
Backups checkpoint SQLite WAL first; restores validate the DB header and clear
stale `-wal`/`-shm` files. Reset Defaults now really resets every field.

## New features (latest round)

### 📅 Guide tab
A full **Guide** tab sits next to Live TV. Pick a channel and day to see the
public XMLTV schedule, including a "now" marker. Double-click a program (or
press **▶ Spela kanal**) to tune in. The channel picker is populated from both
your playlists and the guide's `display-name` aliases.

### 🔍 Global search (Ctrl+K / header 🔍)
One search box across **Live TV**, **local Movies** and the **Discover**
catalog. Results are grouped by icon; playable items play immediately, while
metadata-only Discover items open the legal-options view in the Discover tab.

### ⌨️ Numeric quick-zap
Live TV channels are numbered in the list. Type digits (**0–9**) to jump to a
channel, press **Enter** to play (or wait 1.5 s). **Backspace** deletes a digit
and **Esc** cancels. Remote users can do the same with `zap:<number>`.

### ⏺ Recordings manager (📁 Recordings)
The old "open folder" button is now a dialog that lists recordings with size
and date, and lets you play, delete, refresh or open the folder directly.

### ❓ Help overlay (Ctrl+H / ? / header ❓)
An in-app shortcut reference so the keyboard controls are discoverable.

### Remote control additions
The phone remote now has **⏺ Rec**, **📸 Snap**, **🎨 Tema**, **📅 Guide** and a
numeric **⌨️ Zap** field. All existing commands are unchanged.

### Fixes in this round
- `keyPressEvent` no longer triggers record/snapshot/block while typing
- Recording no longer resets the PiP state when stopped
- Header layout keeps the new controls on one row

### Authorised source types

| Type | Status | What it gives you |
|---|---|---|
| `archive_org` | active | Public-domain items already synced into the Movies tab |
| `local_folder` | active | Videos you own, scanned from a folder you choose |
| `tmdb_metadata` | active | Licensed metadata, posters, ratings, trailers and legal watch links — needs `TMDB_API_KEY` |
| `xtream_vod` | scaffold | VOD from an IPTV service **you subscribe to** — credentials stay in local config |

The scaffolding intentionally contains **no** generic site crawler and **no**
HTML/m3u8 stream harvesting. Playback URLs are only produced by sources the
user explicitly configures and is authorised to use.

### Configuration

Copy `media_catalog/example_config.json` to `media_catalog.json` next to the
app, then edit it — or use the in-app **⚙ Sources** button. For TMDB, set the
key via environment variable instead of storing it in the file:

```powershell
$env:TMDB_API_KEY = "your_tmdb_api_key"
```

`media_catalog.json` holds any local credentials; keep it private and out of
version control.

## 🚀 "Next Level" mega-plan round

### Pro shell
- **Toast notifications** — themed, animated cards stack in the bottom-right
  instead of overwriting the status label (`toast.py`).
- **ON AIR hero** — a cinematic strip above the video shows the playing
  channel, group and XMLTV now/next, with a pulsing dot and animated equalizer
  (`widgets.py`). It replaces the old EPG chip but keeps `epg_label` as an alias.
- **Command Palette (Ctrl+P / header ⌘)** — fuzzy-launch every action: play,
  next/prev, record, snapshot, theme, guide, scan, settings, help and more.

### Pro playback
- **Speed control** 0.25×–3×, **EQ presets** (Cinema / Bass 420 / Voice) and a
  **VLC audio-device selector** live in a new "⚙ PRO" bar in the player.
- **Snapshot gallery** — browse, preview, open, delete and open the folder for
  captured frames (📷 Snapshots in the toolbar).

### Pro insight
- **Stats tab** — local-only dashboard with stat cards (channels, favorites,
  movies, views, saved, EPG programs) and three charts: top channel groups,
  viewing-by-hour and library composition. Recomputes when the tab is opened.
- **Continue Watching** — the six most recent distinct items appear as
  one-click pills in Discover.

### Pro remote
- `GET /now` returns live state (channel, group, EPG, playing, recording,
  volume, theme); the phone UI polls it every 3 s.
- `GET /api` documents every endpoint and command.
- New commands: `search`, `palette`, `settings`.
- **Fixed a real bug**: security headers were emitted before the HTTP status
  line, which produced `BadStatusLine` on Python 3.15. All responses now go
  through a single `respond()` that writes the status line first.

### Pro maintenance
- **⚙️ Settings (Ctrl+, / header ⚙️)** — six tabs: appearance, EPG sources,
  Discover (TMDB key/region/cache TTL), playback (VLC cache ms, auto-surf),
  remote info, and health.
- **Health panel** — shows DB/poster/recording/snapshot sizes, `PRAGMA
  integrity_check`, and one-click cleanup of poster cache, blocked URLs and
  history.
- **Backup / Restore** — packages `iptv.db` and `media_catalog.json` into a
  zip and restores them atomically. All paths stay local.
- EPG sources are now readable from Settings (QSettings), with `EPG_SOURCES`
  still supported as an override. VLC network caching is configurable and
  applied when the player is created.

See `MEGA_PLAN.md` for the phase-by-phase checklist and status.

## Files added

- `theme.py`
- `toast.py`, `widgets.py`, `settings_dialog.py`
- V9: `perf_utils.py`, `activity_log.py`, `epg_mapping.py`, `playlist_health.py`, `diagnostics.py`, `MEGA_PLAN_V9.md`
- `MEGA_PLAN.md`
- `media_catalog/__init__.py`, `models.py`, `settings.py`, `store.py`, `providers.py`, `service.py`
- `media_catalog/example_config.json`
- this document

Existing crawler modules were left untouched. No piracy functionality was added.

## V11 additions

- New local modules: `credential_vault.py` (DPAPI, zero dependencies),
  `net_guard.py` (SSRF validation for remote radio commands),
  `MEGA_PLAN_V11.md`.
- TMDB keys, Xtream credentials/playback URLs and the remote PIN are now
  encrypted at rest and purpose-bound; the vault lives at
  `.credentials.vault.json` beside the app and never leaves the machine.
- Remote phone UI still uses the same single page, but mutations are POST with
  a CSRF token and the A–B Compare Deck has its own buttons.
- Settings gained an explicit, opt-in TLS fallback switch for legacy boxes;
  the default is strict certificate verification.
- Window geometry is centred and clamped to the current primary screen at
  startup, and High-DPI scaling is enabled.

See `MEGA_PLAN_V11.md` for the complete self-audit and verification results.
