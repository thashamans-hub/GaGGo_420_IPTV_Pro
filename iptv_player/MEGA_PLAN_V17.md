# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V17 "ZERO-JANK PRO"

## Självanalyserad och självutförd — 2026-11-24 — ✅KLAR

V16 gjorde appen självdiagnostiserande och ärlig om varje skrivning.
**V17 gör den snabb i det som faktiskt händer hela tiden — och medveten om sitt eget flow — utan att någonsin lämna datorn.**

> Planen är skriven efter källgranskning av V16-koden, inte från gissningar.
> Inga frågor ställdes; varje beslut är motiverat nedan. Inga commits, inga
> pushes, inga nya beroenden, inga nätverksanrop i de nya funktionerna och
> ingen ny flik före Live TV. V7-schemat (`epg_programs` = 4 kolumner),
> `profile_meta.json` `format = 6` och `safe_io.redact()` som enda
> redaction-boundary är orörda. Alla uppgifter förblir lokala.

---

## Del 1 — Självanalys

### A. EPG-labelen beräknades fem gånger om

| Fynd (källa) | Effekt |
| --- | --- |
| `gui_complete.py` anropade `self.epg.get_now_next()` på åtta ställen (OSD, statusrad, remote state cache, programkort, sökresultat …) | Varje kanalbyte skannade XMLTV-indexet upprepade gånger |
| `_update_remote_state_cache()` hade en egen wall-clock-throttling med `_epg_label_name`, `_epg_label_stamp`, `_epg_label_value` | Tre attribut, en egen tidskälla och en cache som inte delades med resten av appen |
| EPG-mappningsdialogen nollställde bara `_epg_label_name` | Ingen riktig invalidation; etiketter kunde hänga kvar |

**Beslut:** Ny `epg_resolver.py` samlar allt i **en** 12-sekunders TTL-cache via
`local_cache`. `now_next()` och `batched()` är GUI-fria, redacterade och
trådsäkra. `invalidate()` körs vid EPG-synk och vid mappningsändring. Alla åtta
anropspunkter går nu genom resolvern.

### B. Guiden frågade databasen på varje tangent

| Fynd | Effekt |
| --- | --- |
| `_load_guide()` anropade `epg.list_programs[_with_genre]()` direkt vid varje ändring av kanal, dag eller genre | Snabb navigering i guiden orsakade upprepade SQLite-frågor och listombyggen |
| Resultatet hade ingen invalidation alls | Efter en EPG-synk kunde gammal data ligga kvar i minnet tills appen startades om |

**Beslut:** Guidefrågan cachas i 30 s under `v17:guide:<kanal>:<dag>:<genre>`.
`_start_epg_sync()` rensar både guide- och EPG-resolver-cacherna innan ny data
landar. Tidsstämpeln för "▶ Nu" beräknas fortfarande vid varje render, så
markeringen är alltid aktuell trots cachade programrader.

### C. Smart Collections läste och normaliserade samma regler fyra gånger

| Fynd | Effekt |
| --- | --- |
| Dialogen anropade `smart_collections.load()` vid `set_form`, `reload_list`, `save` och `delete` | Varje anrop öppnade DB:n och körde `normalize_definition()` på alla regler |
| `load()` returnerar rå definitioner som normaliseras om av anroparen | Onödigt arbete i en varm UX-väg |

**Beslut:** `cached_load()` läser och normaliserar **en gång** per 2-sekunders
fönster. `save()`, `remove()` och `import_json()` invaliderar cacheposten direkt.
Regler med icke-tillåtna fält (t.ex. `url`) filtreras bort i samma steg —
säkerhetsvillkoret från V12/V13 är oförändrat.

### D. Tidslinjen skrevs synkront för varje undo-steg

| Fynd | Effekt |
| --- | --- |
| `_push_undo()`, `_undo_last()` och rensa-tidslinjen anropade `_timeline.save()` direkt | En snabb rad series av kanalbyten kunde skriva en 300-poster stor JSON-fil upprepade gånger på GUI-tråden |
| `closeEvent()` anropade samma funktion direkt | Ingen enhetlig, sann flush-väg |

**Beslut:** `_schedule_timeline_save()` samlar writes i en 350 ms `QTimer`.
`_flush_timeline()` stoppar timern, skriver och returnerar ett **riktigt**
boolvärde; `closeEvent()` använder samma funktion som `step('timeline', …)`, så
ett misslyckat skriv fortfarande markerar stängningen `incomplete`. Timern
stoppas också bland de övriga timersarna vid stängning.

### E. Sökning och sparade val hade små men märkbara fel

| Fynd | Effekt |
| --- | --- |
| `unified_search.commands()` krävde hela frasen som substring i `search_text` | En giltig flerordsfråga som "flöde mätare" gav inget träff fast registret rankade kommandot |
| Paletten skrev `palette_recent`/`palette_usage` och körde `settings.sync()` utan att kontrollera resultatet | Ett misslyckat QSettings-skriv kunde se ut som sparat |

**Beslut:** Filtret kräver nu att **varje** token finns någonstans i
alias-rik `search_text`. Paletten kontrollerar `settings.status()` och varnar
öppet om Qt rapporterar fel.

### F. Appen mätte inte sitt eget flow

| Fynd | Effekt |
| --- | --- |
| `perf_utils` mätte bara långsamma steg, och Health Center visade räknare för cache/undo/workers | Ingen syntes av användningsmönster: hur många kanalbyten, sökningar och kommandon som faktiskt körs |

**Beslut:** Ny `flow_metrics.py` med sex hårt bounding counters
(`zaps`, `searches`, `commands`, `guide`, `health`, `fixes`), trådsäker och
helt i minnet. `reset()` returnerar en defensiv kopia och `restore()` gör
nollställningen ångringsbar. `Health Center` visar en ny rad, och ett nytt
kommando **⚡ Flow** öppnar en dialog med rapport, TXT-export och ångringsbar
nollställning. Ingen fil, ingen telemetri, inga namn eller URL:er.

---

## Del 2 — Åtgärder

### Nya filer

| Fil | Innehåll |
| --- | --- |
| `epg_resolver.py` | Samlad now/next-cache (TTL 12 s), `batched()`, `invalidate()`, redaction |
| `flow_metrics.py` | Bounded counters, defensiva snapshots, undo-bar reset, redacterad rapport |
| `MEGA_PLAN_V17.md` | Denna självanalys, åtgärder och verifiering |

### Modifierade filer

| Fil | V17-ändring |
| --- | --- |
| `gui_complete.py` | Import av tre nya/moduler; alla EPG-etiketter via resolvern; guide-cache + invalidation; `cached_load()` i Smart Collections; debounced timeline med sann flush; QSettings-status; flödesmätning i zaps/sök/kommando/guide/health/fix; ⚡ Flow-dialog och kommando |
| `smart_collections.py` | `cached_load()`, `invalidate_cache()`, invalidation i `save`/`remove`/`import_json` |
| `health_center.py` | `check_flow()` som 13:e kontroll, uppdaterad rapporttitel och `__all__` |
| `unified_search.py` | Token-baserat aliasfilter för kommandosökning |
| `requirements.txt` | Versionsgolv/kommentarer för `PyQt5` och `python-vlc`; **inga nya paket** |
| `IPTV_PRO_README.md`, `DISCOVER_AND_THEME.md` | V17-releaseanteckningar |
| `v15_smoke.py`, `v16_smoke.py`, `v9_smoke.py` (extern harness) | Uppdaterade kontrakt för den utökade requirements-filen, rapporttiteln och den nya EPG-throttlingen |

### Nyckelbeslut

- **En enda EPG-sanningskälla:** samma resolver används av OSD, statusrad, fjärrstate, guide och sökning.
- **Cachar med invalidation, inte med hopp om färsk data:** EPG-synk och regeländringar rensar direkt.
- **Sann återkoppling gäller också debounce:** `_flush_timeline()` returnerar bool och closeEvent behandlar `False` som fel.
- **Flödesmätare är lokalt minne:** inga filer, inga nätverksanrop, inga personuppgifter; nollställning är ångringsbar.
- **Ingen ny flik, inga nya beroenden, ingen ny port.**

---

## Del 3 — Verifiering

```text
V17 SMOKE:       44 checks, 0 failures
HELA SVITEN:     1307 checks, bad=0  (V4–V17)
PY_COMPILE:      67 files, 0 failures
LIVE             PORT_BEFORE=0
                 PID=3236 TITLE=🦎 GaGGo 420 IPTV Pro v17.0 Ultimate  •  Made by GaGGo
                 HTTP /=200 /api=200 /help=200 /now=503 /epg=503 /macros=503
                      /recordings=503 /health=503 /rules=503
                 CLOSE_MAIN_WINDOW=True
                 PROCESS_ALIVE=False
                 SHUTDOWN_CLEAN=True PHASE=clean
                 PORT_AFTER=0
                 WINDOWS_LEFT=
```

De fem 503-svaren är PIN-skyddade endpoints med den konfigurerade PIN:en kvar i
den lokala DPAPI-vaulten — fail-closed precis som i V16. Tom PIN ger fortfarande
no-auth. Inga GaGGo-fönster och ingen portlyssnare finns kvar efter stängning.

V17-smoken testar funktionellt: TTL-delning och invalidation i EPG-resolvern,
noll-TTL, redaction, batched deduplicering; boundade counters, defensiva
snapshots, reset/undo och redacterad rapport; Health Center-flödesrad utan
sockets; Smart Collections cache träffar/ogiltigförklaras och filtrerar bort
`url`-regler; flerordssökning i kommandoregistret. Dessutom finns
källkontrakt för alla åtta EPG-anropspunkter, guide-cachen, debounced timeline,
QSettings-status, flödesdialog/kommando, oförändrad V7-schema, format 6 och
fail-closed PIN.

---

## Del 4 — Synk, snapshot och leverans

`sync_v12.ps1` synkar kod/dokument mot `E:\hmm` utan lokal state eller
hemligheter: **SYNC copied=112 tracked=112 mismatch=0 dst_only=0**.
`snapshot_v17_code.ps1` skapar `v17_code_snapshot.zip` med **items=105**,
verifierat som **ZIP_VERIFY entries=105 checked=104 mismatch=0 leaks=0 missing=0**.
Ett-klicks-ZIP:en på skrivbordet byggs från samma rena källträd och innehåller
`INSTALL.bat`, `make_shortcut.ps1`, `START.bat` och `INSTALL_README.md`:
**entries=108 checked=104 mismatch=0 leaks=0 missing=0**, ca 0,80 MB.
Både `GaGGo_420_IPTV_Pro_v17_Ultimate_Installer.zip` och den tidigare
`..._v16_...zip` innehåller identisk V17-kod (samma SHA256), så den redan
uppladdade filen kan uppdateras utan att lämna kvar en gammal version.

**Status: ✅KLAR — verifierad och synkad.** Alla ändringar är ocommittade;
katalogen är inte ett git-repo.
