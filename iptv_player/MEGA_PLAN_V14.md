# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V14 "NEXT LEVEL XIV"

## Självanalyserad och självutförd — 2026-11-24 — ✅KLAR

V13 gjorde appen kirurgisk, ångringsbar och sömlös.
**V14 gör den självmedveten: den ser sina egna förändringar, minns sina egna steg och törs inte längre ljuga om sin egen stängning.**

> Två parallella auditorer (arkitektur och förbättringspotential) kördes mot V13-koden.
> Alla fynd nedan är verifierade mot källan och är nu åtgärdade. Inga commits, inga pushes,
> inga nya beroenden, inga nätverksanrop i de nya funktionerna, ingen ny flik före Live TV.
> V7-schemat (`epg_programs` = 4 kolumner), `profile_meta.json` `format = 6` och
> `safe_io.redact()` som enda redaction-boundary är orörda.

---

## Del 1 — Självanalys

### A. Livslängd och ärlighet (högsta risken)

| Fynd (före åtgärd) | Verifierad plats / effekt |
| --- | --- |
| Tusentals `pass`-handlers i aktiv kod, varav 13 i rad i `closeEvent()` | `gui_complete.py:6298–6371` (gammalt): alla steg kunde misslyckas och ändå skrevs `shutdown_clean: True` på `:6374`. `state_vault.recovery_hint()` (`state_vault.py:73–79`) blev då tyst när något faktiskt gått sönder. |
| ~20 fire-and-forget-daemontrådar | `gui_complete.py:253,542,593–595,868,1607,3787,3801,3828,3879,3902,3952,4764,4788,4820,4987,5052,5059,5222,5361`: ingen av dem stoppades eller joinades. Trådarna kunde skriva till DB:n och emittera signaler **efter** `self.db.close()`. |
| `_parallel_daemon()` återvände efter `join(timeout=30)` även om arbetare hängde kvar | `gui_complete.py:76–103` (gammalt): 120 URL-kontroller i auto-rensningen kunde fortleva långt in i nedstängningen. |
| Automatisk rensning startades 20 s efter uppstart utan förhandsvisning, bekräftelse eller undo | `gui_complete.py:3848–3879, 4064–4103` (gammalt): radering av kanaler och VOD-rader i bakgrunden gick inte att ångra. |
| `state_vault.was_clean_shutdown()` användes aldrig i GUI:t | `state_vault.py:65–79`: en trasig förra session märktes inte för användaren. |

### B. Destruktiva operationer utan undo

| Fynd (före åtgärd) | Verifierad plats / effekt |
| --- | --- |
| Makro överskrevs och raderades utan bekräftelse eller undo | `gui_complete.py:667,733` (gammalt). |
| Auto-record-regler kunde aktiveras/pausas/tas bort utan undo | `gui_complete.py:1365–1367` (gammalt). |
| Kanalnummer kunde sättas/rensas utan undo | `gui_complete.py:802,805–808` (gammalt). |
| Profilimport i Inställningar snapshot:ade inte till skillnad från GUI-tvillingen | `settings_dialog.py:702–715` vs `:1498–1516` (gammalt). |
| Dubblettradering, poster-cache rensad med `shutil.rmtree`, blockerade URL:er rensade | `settings_dialog.py:733–762, 792–805, 807–824` (gammalt): oåterkalleligt. |
| Full DB-restore hade ingen rollback | `settings_dialog.py:896–964` (gammalt): `installed`-listan användes aldrig. |

### C. UX / nya lokala funktioner

Två färdiga backendmoduler låg **helt oanvända** på disk: `playlist_lens.py` (217 rader)
och `session_timeline.py` (107 rader). `grep` gav noll referenser i GUI, registry, hjälp
eller genvägar. Auditorerna prioriterade att koppla in dem före nya påhitt:
lokal nytta redan betald, men osynlig.

Övriga UX-fynd: `help.timings` (`gui_complete.py:1758–1760`, gammalt) sa bara
"profilering avstängd" för vanliga användare, makropanelen hade ingen egen genväg,
och genvägar fanns i tre separata kopior (registry-badges, hjälptext, `QShortcut`).

**Villkorskontroll:** samtliga förslag är lokala, inga nya beroenden, inga nätverksanrop,
V7-schema och `format = 6` orörda, all redaction via `safe_io.redact()`, och varje
destruktiv åtgärd får undo.

---

## Del 2 — Åtgärder

### 1. 🔎 Playlist Lens — se din spellista förändras

**Backend** `playlist_lens.py`:
- `fingerprint(url)` (`:38`) — SHA256 av URL:en; **inga råa URL:er skrivs någonsin till disk**.
- `identity(name, group)` (`:46`) — stabil identitet för rename/move-detektering.
- `snapshot(channels, label)` (`:68`) + strikt `validate()` (`:90`), `save/load` (`:116,123`)
  med 2 MiB-gräns och 200 000 kanaler som tak.
- `diff(old, new)` (`:134`) → `added / removed / renamed / moved / changed` med sanna
  räknare; `compare_files()` (`:186`), `to_text()` (`:198`), `to_csv()` (`:239`).
- CSV-cellerna går igenom `_cell()` (`:232`): `safe_io.redact()` + `'`-prefix för
  `= + - @` (formel-injektionsskydd) + korrekt CSV-quoting.

**GUI** `gui_complete.py`:
- `_show_playlist_lens()` (`:2624`): ta snapshot av hela lokala kanalistan, bläddra till
  två snapshots, jämför, visa rapport och exportera redacterad TXT/CSV.
- Kommandon `data.playlist_lens` (`:1848`) och genväg **Ctrl+Shift+D** (`:3403`),
  hjälptext (`:2921`), knapp i Inställningar → Underhåll (`settings_dialog.py:402`).
- Att skriva över en befintlig snapshot sparar först originalet och pushar undo
  (`'ersätt playlist-snapshot'`), så även den operationen är ångringsbar.

### 2. 🕘 Session Timeline — appen minns sina egna steg

**Backend** `session_timeline.py`: `Timeline` (`:50`) med `record()` (`:55`),
`entries()` (`:65`), `replace()` (`:69`), `clear()` (`:87`), `steps_to()` (`:92`),
`summary()` (`:95`), `save/load` (`:99,104`) och `to_text()` (`:116`).
300 poster, 2 MiB importgräns, all text via `safe_io.redact()` + `atomic_write`.
`steps_to(total, index)` (`:35`) är 1-baserad och clampad.

**GUI** `gui_complete.py`:
- `_push_undo()` (`:1625`) journalför **varje** ångringsbar åtgärd automatiskt i
  `session_timeline.json` (`:159`), som exkluderas från synk och kod-snapshot.
- Den befintliga ångringsdialogen (`:2512`) har nu två kolumner: undo-stacken
  (dubbelklick = ångra ned till steg) och den beständiga journalen, med
  TXT-export och "Rensa journal" som pushar undo via `Timeline.replace()`.
- Kommandot `view.timeline` (`:1845`), **Ctrl+Shift+T** (`:3402`), hjälptext (`:2920`)
  och knapp i Inställningar (`settings_dialog.py:401`).
- Vid start: om föregående avslut inte var rent visas `state_vault.recovery_hint()`
  som en lokal toast (`:283`) — aldrig vid första start eller rent avslut.

### 3. 🛡 Lifecycle Guardian — ingen falsk "ren stängning"

- `_spawn()` (`:1599`) registrerar varje tråd med ett eget `threading.Event`;
  `pass_stop=True` ger arbetaren stop-flaggan som första argument.
- `_parallel_daemon(func, items, max_workers, stop=None)` (`:78`) slutar hämta nya
  URL:er i samma ögonblick stoppet sätts. En pågående HTTP-request får tima ut
  själv (6 s bounded join), men arbetaren kontrollerar stoppet igen före **varje**
  DB-mutation och emit.
- `closeEvent()` (`:6647`) kör varje steg via `step(label, fn)` (`:6649`) som loggar
  fel till `error_guard` i stället för att svälja dem. Ordningen är: session →
  tidslinje → one-shots → updater/EPG/debounce → **workers (stop + join)** →
  timers → remote → mini/OSD/ambient/on-air → players → DB → flagga.
- `shutdown_clean` skrivs bara om **inga** steg misslyckades (`:6733`); annars
  `shutdown_phase: incomplete`, så `recovery_hint()` fortsatt visas nästa start.
- En kooperativ arbetare som bara driver ut en HTTP-request loggas som
  "driver ut (stopp satt, inga skrivningar)" men räknas **inte** som ett fel —
  till skillnad från det beteende som live-testet avslöjade under utvecklingen
  (`crash_log.txt`: "Arbetare autoclean hann inte avslutas" → "OFULLSTÄNDIG").

### 4. ↩️ Undo Complete — destruktivt betyder ångringsbart

| Operation | Ångring |
| --- | --- |
| Auto-rensning av offline-kanaler (`gui_complete.py:4116`) | Exakt rad-snapshot + blockerade URL:er; stop-aware; undo-push på GUI-tråden via `_once(0, ...)`. |
| Auto-rensning av VOD (`gui_complete.py:4205`) | `SELECT *`-snapshot av alla 100 kandidater och `INSERT OR IGNORE` med samma kolumner vid undo. |
| Makro spara/radera (`gui_complete.py:688, 750`) | Föregående makro återställs; radering bekräftas. |
| Profilimport (`settings_dialog.py:713`) | `maintenance.snapshot_profile_state()` → `restore_profile_snapshot()`. |
| Dubbletter / poster-cache / blockerade (`settings_dialog.py:773, 838, 867`) | Exakt rad-återställning respective `.trash_…`-mapp och `INSERT OR IGNORE`. |
| Playlist-snapshot överskriven | Se ovan. Tidslinje rensad | `Timeline.replace()`. |

Arkiv-synk-tråden (`_sync_archive`) går nu också via `_spawn()` (`:252`), så den
får stopp-signal och räknas med i nedstängningen.

### 5. Oförändrade kontrakt

- `epg_programs` har exakt 4 kolumner; generer ligger i `epg_genres`.
- `profile_meta.json`/`v9_state.json` `format = 6`.
- `safe_io.redact()` är enda redaction-boundary även för de nya modulerna.
- Tom remote-PIN = no-auth; Host-allowlist, Origin-kontroll och fail-closed vault
  från V13 är intakta (verifierat i V11–V14-smoke och i live-anropen nedan).
- Ingen ny flik före Live TV; inga nya beroenden; inga nätverksanrop i V14-koden.

---

## Del 3 — Verifiering

| Kontroll | Resultat |
| --- | --- |
| `py_compile` (alla toppnivå-`.py`) | **52/52, 0 fel** (inkl. `playlist_lens.py`, `session_timeline.py`) |
| V4-smoke | 29 kontroller, 0 fel |
| V5-smoke | 26 kontroller, 0 fel |
| V6-smoke | 35 kontroller, 0 fel |
| V7-smoke | 35 kontroller, 0 fel |
| V8-smoke | 57 kontroller, 0 fel |
| V9-smoke | 76 kontroller, 0 fel |
| V10-smoke | 56 kontroller, 0 fel |
| V11-smoke | 63 kontroller, 0 fel |
| V12-smoke | 71 kontroller, 0 fel |
| V13-smoke | 124 kontroller, 0 fel |
| **V14-smoke** | **167 kontroller, 0 fel** |
| **Totalt V4–V14** | **739 kontroller, 0 fel** (+ V4-settings `SETTINGS_SMOKE_OK`) |
| `profile_meta.json` | `format = 6` i export/import-roundtrip |
| `epg_programs` | exakt 4 kolumner |
| Redaction | `hunter2` finns inte i snapshot, diff, TXT eller CSV; CSV-formler får `'`-prefix |

### Live-verifiering (riktig GUI + riktig fjärrserver)

Appen startades med `.venv\Scripts\pythonw.exe app_entry.py`. Fönstret hade titeln
`🦎 GaGGo 420 IPTV Pro v14.0 Ultimate  •  Made by GaGGo` (PID 13752).

| Endpoint | Status | Tolkning |
| --- | --- | --- |
| `/`, `/api`, `/help` | 200 | Publik information fungerar. |
| `/now`, `/epg`, `/macros`, `/recordings`, `/health`, `/rules` | 503 | Korrekt fail-closed: den lokala DPAPI-tokenen för `remote_pin` är odekrypterbar i denna installation. Tom PIN = no-auth är verifierat i smoke-sviten. |
| `CloseMainWindow()` | `True` | Graciös stängning accepterades. |
| `state_vault.json` efter stängning | `shutdown_clean: true`, `shutdown_phase: clean` | Lifecycle Guardian rapporterar ärligt efter att arbetarna stoppats. |
| Port `8420` | 0 lyssnare | Ingen fjärrserver eller tråd håller porten kvar. |
| GaGGo-fönster kvar | 0 | Inget spöke efter avslut. |

Under utvecklingen upptäcktes och åtgärdades en verklig bugg: första live-körningen
gav `shutdown_clean: false / phase: incomplete` eftersom autoclean-workern inte hann
avslutas inom 2 s. Efter stop-aware `_parallel_daemon` och drain-semantiken blev
samma graciösa stängning `clean`.

---

## Del 4 — Synk och status

Kod och dokument synkas till `E:\hmm` med `sync_v12.ps1`; lokala state-filer
(`session_timeline.json`, `state_vault.json`, `session.json`, DB, secrets m.fl.)
exkluderas. Resultat: **copied=102, tracked=102, mismatch=0, dst_only=0**.
Kod-snapshoten `v14_code_snapshot.zip` innehåller **96 poster** och är
hash-verifierad mot källan: **ZIP_VERIFY entries=96 mismatch=0**
(`ZipArchiveEntry.Dispose()` undviks fortfarande för PowerShell 5.1-kompatibilitet).
Alla ändringar lämnas **ocommittade**; katalogen är inte ett git-repo.

**Status: ✅KLAR — synkad och verifierad.**
