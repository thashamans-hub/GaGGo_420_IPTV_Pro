# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V18 "TRUTH-FIRST PRO"

## Självanalyserad och självutförd — 2026-11-24 — ✅KLAR

V17 gjorde appen snabb och medveten om sitt eget flow.
**V18 gör mätarna, cacharna och ångerns äkta — appen slutar rapportera arbete den inte utförde och slutar visa data den redan hade ersatt.**

> Planen är skriven efter ny källgranskning av V17-koden, inte från gissningar.
> Inga frågor ställdes; varje beslut är motiverat nedan. Inga commits, inga
> pushes, inga nya beroenden, inga nätverksanrop i de nya funktionerna och
> ingen ny flik före Live TV. V7-schemat (`epg_programs` = 4 kolumner),
> `profile_meta.json` `format = 6` och `safe_io.redact()` som enda
> redaction-boundary är orörda. Alla uppgifter förblir lokala.

---

## Del 1 — Självanalys

### A. EPG-vyer kunde hänga kvar efter mappningsändring och synk

| Fynd (källa) | Effekt |
| --- | --- |
| `gui_complete.py:7095` nollställde bara `epg_resolver` när en kandidat valdes | Guide-cachen (`v17:guide:`) och `epg_manager._resolve_cache` hängde kvar |
| `assign()` (`:7104`) och `clear_map()` (`:7120`) nollställde inte resolvern alls | Etiketter och guidelister kunde visa fel kanal i upp till 12 s / 30 s |
| `auto_map()` (`:7111`) nollställde varken resolver eller guide | Auto-mappning såg ut att lyckas men gamla rader rendererades om |
| `_start_epg_sync()` (`:3672–3674`) rensar cacherna **före** synken, medan `epg_manager` (`:371`) rensar sin egen cache **efter** | En 8 s-omladdning kunde hinna fylla guiden med för-synk-data som sedan satt kvar |

**Beslut:** En enda `_invalidate_epg_views()` rensar resolvern **och** guide-cachen.
Den anropas vid assign/clear/auto-map och när den asynkrona synken *faktiskt*
är klar — en bounded, close-aware pollare följer `epg._sync_lock` i stället för
att gissa på 8 sekunder. Inga nya trådar: pollaren använder befintlig `_once()`.

### B. Skrivningar rapporterade framgång utan att ha skett

| Fynd | Effekt |
| --- | --- |
| `epg_mapping.set_mapping()` / `remove_mapping()` returnerar bool, men `assign()`/`clear_map()` ignorerade värdet | Ett DB-fel visades som "🎯 mappning sparad" |
| `clear_map()` tog bort en override utan undo | Oåterkalleligt lokalt dataförlust-tillfälle i en vanlig åtgärd |
| `smart_collections.remove()` returnerar bool, men dialogenPushade undo och sa "togs bort" även vid fel | Phantom-undo: ett steg som aldrig ändrade något låg i historiken |
| Samlingsdialogen pushade undo **före** `save()` | Även ett misslyckat sparförsök skapade ett undo-steg |

**Beslut:** Alla boolvärden kontrolleras. Undo pushas **först efter** en lyckad
skrivning. `clear_map()` läser gamla värdet med `epg_mapping.lookup()` och kan
återställas exakt; `delete()` i samlingsdialogen gör samma sak med
`cached_load()`. Varje fel ger en ärlig `_notify(..., 'error')`.

### C. `zaps` räknade allt som spelades upp

| Fynd | Effekt |
| --- | --- |
| `flow_metrics.note('zaps')` låg i `_record_history()` (`:5657`) | VOD, radio, Discover, inspelningar och historik-uppspelning räknades som kanalbyten |
| Flow-rapporten och Health Center visade därför uppblåsta "kanalbyten/min" | Mätaren sa inte längre sanningen om det den påstod sig mäta |

**Beslut:** `_record_history(d, zap=False)` — mätaren noteras bara när anropet
faktiskt är ett Live-TV-kanalbyte (zap-pillar, kanalista, guide, EPG-treffer,
schemalagd inspelning, play_live/play_fav, global sökning → kanal). Alla
VOD/radio/Resume/Discover-vägar låter bli. Kontraktet är kvar: strängen
`flow_metrics.note('zaps')` finns kvar i gui:n, men bakom en sann betingelse.

### D. Health Center räknade kontroller och åtgärder innan de hände

| Fynd | Effekt |
| --- | --- |
| `_show_health_center()` körde `health_center.run()` en gång i `:427` och igen i `refresh()` | Varje öppning registrerade en health-kontroll för mycket |
| `refresh()` note:ade `health` **före** `run()` | Ett misslyckat/avbrutet anrop räknades ändå |
| `apply_fix()` note:ade `fixes` före `cmd.action()` och loggade bara undantag | En kraschad åtgärd sågs som genomförd |
| Backup-grenen (`:485–489`) räknades aldrig alls | Samma användaråtgärd gav olika siffra beroende på gren |

**Beslut:** `refresh()` är enda körvägen och noterar `health` bara efter ett
lyckat anrop. `apply_fix()` noterar `fixes` bara när anropet returnerar utan
undantag och utan explicit `False`, och backup-grenen räknas på samma sätt.
Fel visas öppet i stället för att smygloggas.

### E. Flow-resetens undo återställde inte tidsbasen

| Fynd | Effekt |
| --- | --- |
| `flow_metrics.reset()` sparade `uptime_s` i snapshoten | `restore()` ignorerade värdet och satte `_started = time.monotonic()` |
| Counts kom tillbaka men rate/min räknades från noll | 100 zaps på 2 h kunde visa tusentals/min efter undo — en kurz siffra |

**Beslut:** Snapshoten bär även den råda monotoniska startpunkten. `restore()`
återställer den (med `uptime_s` som fallback för äldre snapshots). Valideringen
av `v`, `counts`, intervall och `MAX_COUNT` är oförändrad; ogiltiga snapshots
avvisas fortfarande. `VERSION` förblir 1 så gamla undo-stackar fungerar.

### F. Global sökning skannade 11 000 kanaler per tangent

| Fynd | Effekt |
| --- | --- |
| `ed.textChanged.connect(run)` (`:3627`) körde full skanning av `all_channels`, `all_movies` och `catalog.search()` för varje tecken | Synbart hack i dialogen; onödigt arbete i en varm väg |
| Unified Search och EPG-mappningsdialogen använder redan `Debouncer`/`QTimer` | Samma hjälpmedel användes inte här |

**Beslut:** `perf_utils.Debouncer(dlg, 140, run)` kopplas till `textChanged`.
Enter flushar timern innan top-träffen spelas, så tangentbordsflödet blir
identiskt med tidigare — bara onödiga mellanskanningar försvinner.

---

## Del 2 — Åtgärder

### Modifierade filer

| Fil | V18-ändring |
| --- | --- |
| `gui_complete.py` | `_invalidate_epg_views()` + synk-pollare; sanna bool-kontroller och riktig undo i EPG-mappning och Smart Collections; `zap=`-parametern på `_record_history` och korrekt märkta anropsställen; ärlig health/fix-räkning; debounced global sökning; titel/dialoger → V18 |
| `flow_metrics.py` | Snapshot bär monotonisk start; `restore()` återställer tidsbasen; rapporter → V18 |
| `health_center.py` | Rapporttitel → V18 (oförändrad rad och redaction) |
| `IPTV_PRO_README.md`, `DISCOVER_AND_THEME.md` | V18-releaseanteckningar |
| `requirements.txt` | V18-kommentar; fortfarande endast `PyQt5` och `python-vlc` |
| `v17_smoke.py`, `v16_smoke.py` (extern harness) | Accepterar V18-rapporttitlar; V18-källkontrakt tillagt |

### Nya filer

| Fil | Innehåll |
| --- | --- |
| `MEGA_PLAN_V18.md` | Denna självanalys, åtgärder och verifiering |
| `v18_smoke.py` (extern harness) | Funktionella tester för alla sex fynden plus källkontrakt |

### Nyckelbeslut

- **Inga lögner i siffror:** ingen räknare ökas före ett lyckat anrop.
- **Inga lögner i undo:** undo pushas först när skrivningen faktiskt lyckades,
  och undo av en nollställning återställer även tidsbasen.
- **En invalidation-väg för EPG:** samma helper används av mappning och synk.
- **Debounce där det redan finns ett mönster:** ingen ny timer-implementation.
- **Ingen ny flik, inga nya beroenden, ingen ny port, ingen telemetri.**

---

## Del 3 — Verifiering

```text
V18 SMOKE:       37 checks, 0 failures
HELA SVITEN:     1344 checks, bad=0  (V4–V18)
PY_COMPILE:      67 files, 0 failures
PIN SEMANTICS    corrupt vault token -> 503 (fail-closed)
                 empty vault -> 200 (no-auth)
LIVE             PORT_BEFORE=0
                 PID=20524 TITLE=🦎 GaGGo 420 IPTV Pro v18.0 Truth-First  •  Made by GaGGo
                 HTTP /=200 /api=200 /help=200 /now=200 /epg=200 /macros=200
                      /recordings=200 /health=200 /rules=200  (tom PIN = no-auth)
                 CLOSE_MAIN_WINDOW=True
                 PROCESS_ALIVE=False
                 SHUTDOWN_CLEAN=True PHASE=clean
                 PORT_AFTER=0
                 WINDOWS_LEFT=
```

Live-testet hade ingen konfigurerad PIN just nu, därför svarade även de
skyddade endpointsen 200 — det är den dokumenterade no-auth-beteendet.
Fail-closed verifierades separat med en korrupt token i en tillfällig vault:
`/now`, `/epg` och `/health` gav då 503. Ingen riktig credential lästes,
skrevs eller ändrades.

Källkontrakten kontrollerar att `_invalidate_epg_views()` används av alla fyra
mappningsvägar, att synk-pollaren är close-aware, att `zap=True` bara förekommer
på Live-TV-vägarna, att `flow_metrics.note('health')`/`('fixes')` ligger efter
anropen, och att den globala sökningen går via `perf_utils.Debouncer`.

---

## Del 4 — Synk, snapshot och leverans

Kod/dokument synkas mot `E:\hmm` med samma rena filter som V17 (ingen lokal
state, inga hemligheter):

```text
SYNC       copied=113 tracked=113 mismatch=0 dst_only=0
BUILD_V18  items=110 path=...\gaggo_v18_installer
ZIP        GaGGo_420_IPTV_Pro_v18_TruthFirst_Installer.zip  ca 0,81 MB
           GaGGo_420_IPTV_Pro_v17_Ultimate_Installer.zip     ca 0,81 MB
           GaGGo_420_IPTV_Pro_v16_Ultimate_Installer.zip     ca 0,81 MB
ZIP_VERIFY entries=109 checked=105 mismatch=0 leaks=0 missing=0  (×3)
SHA256     identisk i alla tre (samma rena V18-innehåll)
```

Alla tre namn innehåller alltså exakt samma V18-kod. Paketet innehåller
`INSTALL.bat`, `make_shortcut.ps1`, `START.bat`, `INSTALL_README.md` och hela
rena källträdet — ingen `.venv`, ingen databas, ingen sparad state, ingen
credential-vault och inga hemligheter.

**Status: ✅KLAR — verifierad och synkad.** Alla ändringar är ocommittade;
katalogen är inte ett git-repo.
