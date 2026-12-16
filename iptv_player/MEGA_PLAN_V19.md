# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V19 "NEXT-LEVEL PRO"

## Självanalyserad och självutförd — 2026-11-25

V18 gjorde mätarna, cacharna och ångerns äkta. **V19 gör de underliggande
skrivningarna, schemana och gränsytorna äkta — och tar bort det arbete som
utförs i onödan i de varmaste vägarna.**

> Planen bygger på tre oberoende, källnära granskningar av hela källträdet
> (GUI, backend/säkerhet, playback/automation). Varje påstående nedan har
> verifierats mot faktisk kod innan ändring. Inga frågor ställdes. Inga nya
> beroenden, inga nätverksanrop i nya funktioner, ingen ny flik före Live TV.
> V7-schemat (`epg_programs` = 4 kolumner), `profile_meta.json` `format = 6`
> och `safe_io.redact()` som enda redaction-boundary är orörda. All data
> förblir lokal och alla credential-flaggor förblir lokala.

---

## Del 1 — Självanalys

### A. Skrivningar som ljög (fail-open)

| Fynd (källa) | Effekt |
| --- | --- |
| `credential_vault.write_secret()`/`delete_secret()` ignorerar `atomic_write()`-returen, som är `''` vid fel (`safe_io.py:71-72`) | En satt PIN kunde "sparas" utan att skrivas; QSettings rensades ändå → omstart gav tom PIN → **alla endpoints öppna**. Samma fel i `read_secret_state()` gjorde en misslyckad legacy-migrering till `'ok'` |
| `remote_security.verify()` ignorerar `_save()` (`remote_security.py:115,129`) | Om failure-ledgern inte kunde skrivas försvann varje felräknare vid nästa request → obegränsade PIN-försök |
| `recording_scheduler.exists()`/`has_conflict()` returnerar `False` på `sqlite3.Error` och stänger connectionen inne i `try` (`recording_scheduler.py:86-90,177-186`) | Vid DB-lås sa kontrollen "säkert" och en överlappande inspelning skapades; läckta connections förvärrade låset |
| `maintenance.restore_profile_snapshot()` sväljer DB-fel och `atomic_write`-fel (`maintenance.py:370-387,412`) medan `undo_manager.undo()/redo()` ignorerar action-returen (`undo_manager.py:72,90`) | Halvfungerande restore commit:ades, undo-stapeln poppades och "Ångrad" visades fast data saknades |
| `safe_io.safe_extract()` skrev medlemmar innan alla medlemmar validerats (`safe_io.py:107-129`) | Vid `../evil.txt` eller överskriden storlek returnerades `[]` medan `good.txt`/en halv fil redan låg på disk |
| `scene_studio._write()` returnerar alltid `True` efter `sync()` (`scene_studio.py:151-166`) | "🎬 Scen sparad" även när QSettings hade skrivfel; `import_json()` räknade anrop i stället för faktiskt sparade scener |

**Beslut:** Varje skrivning kontrollerar sitt riktiga resultat före cache-, undo-
eller toast-uppdatering. Vid osäkerhet på säkerhetsrelaterade kontroller
fail-closed (503/429/409 i stället för "allt är ok").

### B. Räknare och åtgärder som fortfarande ljög

| Fynd | Effekt |
| --- | --- |
| `refresh()` i Health Center satte `result = []` i `except` och räknade ändå `health` (`gui_complete.py:451-456`) | En kraschad diagnos synades som genomförd trots V18:s kommentar |
| Backup-grenen noterade `fixes` och sa "startad" direkt efter `_spawn()` (`gui_complete.py:493-500`) | `maybe_backup()` returnerar `None` när intervallet inte passerat → samma knapp gav "Lyckades" utan backup |
| `flow_metrics.note('commands')` före anrop i palett, fjärrdispatch och Unified Search (`gui_complete.py:3563,4565,1586`) | Misslyckade kommandon räknades som körda |
| `play_fav` och global sökning → live saknade `zap=True`, medan snabbzap-pills byggs från historik med även film/radio (`gui_complete.py:6578,3637,4460`) | Mätaren var samtidigt för låg och för hög |
| `set_status()`-returen ignorerades i tre inspelningsvägar (`gui_complete.py:1072,1084,1108`) | "Inspelning startar/klar" visades även när statusuppdateringen misslyckades |

**Beslut:** Ingen räknare, undo-post eller framgångstoast förrän anropet
verifierats. V19-fullbordar regeln som V18 började.

### C. Phantom-undo i fem vanliga dialoger

`macros.remove_macro()`, `scene_studio.save()`, `_apply_scene_payload()`,
snabbprofiler och `DELETE FROM watch_history` kunde misslyckas medan undo-steg
och "borttagen/to lagd"-meddelanden ändå skapades (`gui_complete.py:1338-1345,
3186-3206,797-800,7296-7306`). Samma mönster som V18 åtgärdade för
Smart Collections och EPG-mappning — nu även här.

### D. Cacher som invalideras av läsningar, eller aldrig

| Fynd | Effekt |
| --- | --- |
| EPG-kartans `choose()` anropades även av `itemClicked`/`currentItemChanged` och rensade alla globala EPG-cacher (`gui_complete.py:7156,7232-7233`) | Ett vanligt klick tvingade fram XMLTV/SQLite-skanningar fast ingenting skrevs |
| `_start_epg_sync()` behöll fyra 8/9/9,5-sekundersgissningar vid sidan av V18:s pollare (`gui_complete.py:3735-3738`) | Fyra extra fulla guideladdningar per synk |
| Ctrl+0 invaliderade inte `_fav_cache` (`gui_complete.py:6593`) medan listans `_toggle_favorite()` gjorde det (`:6559-6561`) | Under 10 s kunde Ctrl+1..9 spela den gamla favoritlistan |
| `channel_notes._stamp` definierades om till en tidformaterare (`channel_notes.py:261`) och skuggade filsignaturen (`:51`) | `float(sökväg)` gav alltid `'—'` → externa ändringar/import/restore syntes aldrig före omstart |
| `local_cache.get()` satte tidsstämpeln före `factory()` och höll inte lock över den (`local_cache.py:42-54`) | Två trådar körde samma XMLTV-skanna; lång factory gav kortare verklig TTL än angivet |
| `evaluate()` normaliserade regeln om för **varje** kanal (`smart_collections.py:268-272`) | Upp till ~550 000 onödiga normaliseringar per utvärdering av 11k kanaler |
| `_render_filtered_list()` sorterade ~10k rader och hashade varje synlig rad per tangent (`gui_complete.py:5950-5969`) | Synbart hack i den varmaste vägen trots 140 ms debounce |
| `remote_server.origin_ok()` skapade socket och läste QSettings **per request** (`remote_server.py:515-536`) | Telefonens `/now`-poll (var 3:e s) gjorde onödig system-/nätverks-I/O |

**Beslut:** Invalidera bara vid skrivning. Normalisera/sortera/hash:a en gång
och återanvänd. Lös host-allowlisten en gång vid serverstart.

### E. Tid, scheman och livstid

| Fynd | Effekt |
| --- | --- |
| Schemalagd inspelning B anropade `video_player.play()` medan A fortfarande spelades in (`gui_complete.py:1075-1084`, `player.py:317`) | A:s `.ts` avslutades i förtid, B fick aldrig sin inspelning och kunde bli `stale` osynligt |
| XMLTV-tider utan offset tolkades som UTC (`epg_manager.py:230-231`) | I UTC+2 hamnade program 2 h fel → inspelningar och påminnelser startade fel |
| Sleep-timern använde väggklocka och fadeade via `slider.setValue()` (`gui_complete.py:5276,5294`, `player.py:619-620`) | DST/manuella klockändringar flyttade timern; varje fade skrev ner användarens sparade volym till 0 |
| `toast.py:83` använder `QTimer.singleShot` utan referens och `ToastManager` har ingen `shutdown()` | Undo-toasts kunde fyra efter stängning och anropa `__del__`-ade objekt; `_chord_timer` stoppades aldrig (`gui_complete.py:7657-7661`) |

**Beslut:** Monotonisk klocka för timers. Fada direkt på VLC med blockerad
slider och återställ basvolymen. Slå aldrig sönder en pågående inspelning;
vänta eller markera `missed` och säg det öppet. Tolka naiv XMLTV-tid som lokal
tid (XMLTV-specen). Stäng alla toast-timers och chord-timern i `closeEvent()`.

---

## Del 2 — Åtgärder

| Fil | V19-ändring |
| --- | --- |
| `credential_vault.py` | Sanna `write_secret`/`delete_secret`; misslyckad migrering → `'failed'`, aldrig tom PIN |
| `remote_security.py` | `verify()` fail-closed när ledger-sparningen misslyckas |
| `remote_server.py` | Host-allowlist byggs en gång vid start; ingen socket/QSettings-I/O per request |
| `recording_scheduler.py` | `exists()`/`has_conflict()` fail-closed, connectioner i `finally` |
| `safe_io.py` | `safe_extract()` validerar hela arkivet först och städar vid fel |
| `local_cache.py` | En factory per nyckel och fönster; tidsstämpel efter arbetet |
| `smart_collections.py` | `evaluate()` normaliserar en gång per samling |
| `maintenance.py`, `undo_manager.py` | Sann restore och sanna undo/redo-resultat |
| `gui_complete.py` | Ärlig health/backup/kommandon/zaps/status; sann undo i fem dialoger; cache-regler; förbered sortering och 📝-identitet; inspelningsskydd; monoton sleep-timer; 'missed'-hantering; timer-städning |
| `database.py` | `set_favorite()` returnerar `bool(_commit())` |
| `channel_notes.py` | Filsignaturen återställd, tidformateraren döpt om, cache bounds |
| `epg_manager.py` | Naiv XMLTV-tid tolkas som lokal tid |
| `scene_studio.py` | Read-back-verifierad `sync()`, sant importantal, säker `accent`/`wallpaper` |
| `toast.py` | Spårbar dismiss-timer och `ToastManager.shutdown()` |
| `IPTV_PRO_README.md`, `DISCOVER_AND_THEME.md`, `requirements.txt` | V19-releaseanteckningar, samma två körberoenden |

### Nyckelbeslut

- **En regel för allt:** resultat, undo och toast först efter verifierat anrop.
- **Fail-closed där säkerhet/inspelning står på spel:** 503/429/409 i stället för antagen framgång.
- **Inga onödiga omräkningar:** normalisera, sortera, hash:a och lössystemparametrar en gång.
- **Monoton tid för all användar-synlig nedräkning.**
- **Inga nya paket, ingen telemetri, ingen ny port, ingen ny flik.**

---

## Del 3 — Verifiering

Alla körningar gjordes lokalt med appens egen virtuella Python och utan
nätverksberoende i de nya funktionerna.

| Kontroll | Resultat |
| --- | --- |
| `v19_smoke.py` | **49 kontroller, 0 fel** — funktionella tester för vault, ledger, scheduler, restore, undo, ZIP-säkerhet, DB, anteckningar, XMLTV-tid, cache, samlingar, scener, toasts och GUI-kontrakt |
| `final_suite_v19.ps1` (V4–V19) | **1393 kontroller / 0 fel** — V18-harnessen gjordes oberoende av maskinens `time.monotonic()`-ursprung via en kontrollerad klocka |
| `py_compile` (hela rena trädet) | **67 filer, 0 fel** |
| `live_v19.ps1` | `PORT_BEFORE=0`, titel `v19.0 NEXT LEVEL PRO`, `/ /api /help /now /epg /macros /recordings /health /rules` = **200**, `CLOSE_MAIN_WINDOW=True`, `PROCESS_ALIVE=False`, `SHUTDOWN_CLEAN=True PHASE=clean`, `PORT_AFTER=0`, inga kvarvarande GaGGo-fönster |
| Isolerat PIN-test | korrupt vault-token → **503** på alla tre skyddade endpoints; tom vault → **200** |
| `sync_v12.ps1` → `E:\hmm` | `copied=114 tracked=114 mismatch=0 dst_only=0` (ökningen från 113 är `MEGA_PLAN_V19.md`) |
| `build_v19_installer.ps1` | `BUILD_V19 items=111`, rensad källkopia utan DB/session/vault/state-filer |
| `zip_v19_installer.ps1` | fyra ZIP:ar (`v19`, `v18`, `v17`, `v16`-namn), vardera cirka **824 kB**, identiskt V19-innehåll |
| `verify_v19_zip.ps1` per ZIP | `entries=110 checked=106 mismatch=0 leaks=0 missing=0` |

### Oförändrade kontrakt som verifierats

- `epg_programs` har exakt fyra kolumner; genrer ligger kvar i `epg_genres`.
- `profile_meta.json` använder fortfarande `format = 6`.
- `flow_metrics.VERSION == 1` för bakåtkompatibilitet med V17/V18-snapshots.
- `safe_io.redact()` är enda redaction-boundary; inga URL:er, PIN:ar eller lösenord i toasts, rapporter eller ZIP:ar.
- Endast `PyQt5` och `python-vlc` är körberoenden; inga nya paket, ingen telemetri, ingen ny port, ingen ny flik före Live TV.

### Checklista

- [x] Självanalys från tre oberoende granskningar, verifierad mot källan
- [x] Alla fynd i Del 1–2 implementerade med sanna returvärden
- [x] Fail-closed vid osäkerhet för PIN, ledger, DB och restore
- [x] Undo/redo för alla destruktiva V19-åtgärder
- [x] V19-harness och uppdaterade äldre harnessar
- [x] Hela V4–V19-sviten grön
- [x] `py_compile` grön
- [x] Live-test med ren avstängning och ledig port
- [x] Isolerat PIN-test
- [x] README, DISCOVER, requirements och installer uppdaterade
- [x] Synk till `E:\hmm`
- [x] Rena desktop-ZIP:ar byggda och verifierade

---

## Status

✅KLAR — analys, implementation och verifiering är klara. Alla ändringar lämnas
ocommittade; katalogen är inte ett git-repo.
