# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V13 "NEXT LEVEL XIII"

## Självanalyserad och självutförd — 2026-11-24 — ✅KLAR

V12 gjorde appen snabbare, smartare och mer personlig: ett kommandoindex,
regelbaserade samlingar och lokala insikter.
**V13 gör den Kirurgisk, Ångringsbar och Sömlös — pro utan att bli krånglig.**

> Tre auditorer kördes parallellt: (A) stabilitet/prestanda, (B) integritet/säkerhet,
> (C) UX och nya lokala funktioner. Alla fynd nedan är verifierade mot koden och
> är nu åtgärdade. Inga commits, inga pushes, inga nya beroenden, inga nätverksanrop
> i de nya funktionerna.

---

## Del 1 — Självanalys

### A. Stabilitet / livslängd (högsta risk)

| Fynd (före åtgärd) | Verifierad plats / effekt |
| --- | --- |
| `QTimer.singleShot` kunde köra efter `closeEvent()` | `gui_complete.py` hade 24 obevakade one-shots; toasts, listor och DB-skrivningar kunde köras på en stängd GUI. |
| `closeEvent()` markerade "clean shutdown" först, utförde arbetet sedan | `gui_complete.py:5865` (gammalt): flaggan skrevs före worker-/DB-avstängning. |
| `get_database()` återskapade DB:n efter `close()` | `database.py:19` (gammalt): sen worker kunde öppna en ny anslutning under nedstängning. |
| EPG-workern hade ingen avbokning | `epg_manager.py:246` (gammalt): skrev rader och prunade efter fönsterstängning. |
| Scan/archive emitterade och skrev efter `stopped()` | `background_update_manager.py:354,487` (gammalt): `scan_complete` och `vod_movies`-skrivningar kunde ske efter avbokning. |
| Player-resume var en omöjlig att avbryta `singleShot(700)` | `player.py:359` (gammalt): kunde träffa död VLC-instans. |
| Undo flyttade entry till redo **innan** aktionen kördes | `undo_manager.py:61-89` (gammalt): en misslyckad undo försvann tyst från historiken. |
| `OnAirBar._pulse` (700 ms) körde för alltid | `widgets.py:94` (gammalt). |
| EPG-pruning var global | En liten "full" källa kunde radera framtida program från en stor `bounded`-källa. |

### B. Integritet / säkerhet (P0)

| Fynd (före åtgärd) | Effekt |
| --- | --- |
| Korrupt DPAPI-token → `read_secret()` returnerade `''` → tolkades som **tom PIN = no-auth** | Fjärrkontrollen öppnades utan autentisering. |
| `origin_ok()` litade på whatever `Host` klienten skickade | DNS-rebinding: en ondske webbsida kunde läsa CSRF-token från `/` och styra fjärren. |
| Profilimport skrev `url`-innehåll rakt in i `v9_state.json` och exporterade historik utan sanering | Xtream-user/pass kunde läcka via profilpaket. |
| Smart Collections hade ingen undo och importen läste obegränsade filer | Förstörda regler gick inte att ångra; stor fil kunde minska minnet. |

### C. UX / nya lokala funktioner

Auditorins prioritet var **Cleanup Console → History 2.0 → Ambient Scene Studio**.
History 2.0 var redan täckt av V12 (Insights, historikpro, undo-timeline), så V13
levererade de två återstående: en förhandsvisad, ångringsbar städkonsol och
namngivna scener ovanpå befintlig wallpaper/theme/ambient/player. Ingen ny flik
före Live TV; allt nås via Command Palette, shortcuts och Inställningar.

---

## Del 2 — Åtgärder

### Stabilitet — "Safe State Guardian"

1. **Avbokningsbara callbacks.** `gui_complete.py:302` `_once()` registrerar varje
   timer i `_one_shots` + `_one_shot_refs`, ignorerar callbacks efter `_is_closed()`
   och loggar undantag. Alla 24 `QTimer.singleShot`-anrop är ersatta.
   `closeEvent()` (`gui_complete.py:6286`) stoppar alla one-shots, `_online_search_timer`
   och `_zap_timer`.
2. **Sann stängningsordning.** `shutdown_phase` är nu en giltig `state_vault`-nyckel
   (`state_vault.py:17`). Startup skriver `running`, close skriver `closing` och
   först **efter** worker/timer/player/DB-avstängning skrivs `shutdown_clean: true`
   + `clean` (`gui_complete.py:6374`).
3. **Worker-avbokning.** `epg_manager.py:248` `cancel_sync()` + `_sync_stopped()`
   kontroller före varje fetch, före `executemany`, före prune och före progress.
   `background_update_manager.py:174,354,361,367,488,511` returnerar without emit/write
   när stop är begärt.
4. **DB kan inte återuppstå.** `database.py:8,18,90,247,259` — `_closed_paths`,
   `get_database()` höjer `RuntimeError`, `ensure_open()` i alla publika metoder och
   en explicit `reopen()` för kontrollerad omstart.
5. **Playern dör inte sent.** `player.py:47,307,370,379,561,577` — egen
   `_resume_timer`, generation-säker `_resume_fired()`, stoppad i `shutdown()`.
   `widgets.py:122` `OnAirBar.stop() anropas i closeEvent (`gui_complete.py:6356`).
6. **Undo är replay-säkert.** `undo_manager.py:61,83` kör aktionen **före** stack-
   mutering; misslyckad undo ligger kvar i historiken. Bulk-undo i
   `gui_complete.py:2185` stoppar på första fel och rapporterar delvis misslyckande.

### Integritet — fail closed, inte utelåst

1. **Vault-fail-closed.** `remote_server.py:19,312,334` —
   `read_secret_state()` ger `failed` för en befintlig men odekrypterbar token.
   Då returneras sentineln `_VAULT_UNAVAILABLE` (aldrig `''`), `/` svarar 403 för
   PIN-skyddade endpoints och `pin_denied()` ger 503 med lokal åtgärdstext.
   En **avsiktligt tom** PIN är fortfarande no-auth. Om en legacy-PIN finns
   repareras vaulten; annars kan användaren sätta en ny PIN i Inställningar,
   vilket via `settings_dialog.py:460` `reset_pin_vault_failure()` nollställer
   spärren i samma process. GUI:n visar en lokal varning vid start.
2. **Host allowlist + Origin.** `remote_server.py:501,560,678` — giltiga Host-värden
   är `127.0.0.1`, `::1`, `localhost`, maskinens namn, LAN-IP och bind-adress.
   Kontrollen gäller **alla** GET-endpoints (även den publika `/`), så DNS-rebinding
   kan inte läsa CSRF-token. POST kräver matchande Origin för LAN-klienter;
   loopback behåller den legacy CSRF-flödet så lokala skript och gamla bokmärken
   fortsätter fungera. Felaktig Origin/Host → 403.
3. **Import/export sanerat.** `maintenance.py:315,353` profil-snapshot/restore med
   undo i `gui_complete.py`; v9-positioner hashade, `format=6` oförändrad,
   `_sanitize_json_text` på all export. `smart_collections.py:362` begränsar import
   till 2 MiB och redacterar namn genom `safe_io.redact()`.
4. **EPG multi-source.** `epg_manager.py:276,321,341` — pruning sker bara för de
   `channel_key`s som en *komplett* källa faktiskt äger, aldrig globalt.
   `epg_programs` har fortfarande exakt 4 kolumner; generer i `epg_genres`.

### Nya lokala funktioner

- **Cleanup Console** — `cleanup_console.py:187,439,528,593,615`.
  `scan()` hittar dubletter, ogiltiga URL:er, blockerade URL:er, gammal
  stream-health/historik/aktivitet i **en** databasläsning (0,237 s på 11 347
  kanaler / 1 268 döda URL:er). `apply()` raderar bara utvalda nycklar i en
  `BEGIN IMMEDIATE`-transaktion och returnerar en fullständig snapshott;
  `revert()` återställer exakt och idempotent. `to_text()`/`to_csv()` är
  redacterade, döljer interna `_keys` och skyddar mot CSV-formel-injektion.
  GUI: `gui_complete.py:5732`, shortcut `Ctrl+Shift+X`, kommando `data.cleanup`.
- **Scene Studio** — `scene_studio.py:58,217,241`.
  Strict `FIELDS`-allowlist, clampade värden, inga URL:er/tokens, 2 MiB importgräns,
  QSettings-lagring, inga nätverksanrop. Tre färdiga scener (Fokusläge, FilmAfton,
  Lugn natt). GUI: `gui_complete.py:2198,2271`, shortcut `Ctrl+Shift+A`,
  kommando `view.scenes`, undo för spara/applicera/ta bort.
- Båda finns även som knappar i Inställningar → Underhåll och i hjälptexten.

### Villkor som respekterats

Inga nya beroenden · inga nätverksanrop i nya funktioner · undo för allt destruktivt
som V13 introducerade · `safe_io.redact()` enda redaction-boundary · ingen ny flik
före Live TV · V7-schema orört · `profile_meta.json format = 6` · lokala
credentials/state synkas inte · tom PIN = no-auth · allt ocommittat.

---

## Del 3 — Verifiering

| Kontroll | Resultat |
| --- | --- |
| `py_compile` på alla aktiva `.py` | **50/50 OK, 0 fel** |
| V4-smoke | 29 kontroller, 0 fel |
| V4-settings-smoke | SETTINGS_SMOKE_OK |
| V5-smoke | 26 kontroller, 0 fel |
| V6-smoke | 35 kontroller, 0 fel |
| V7-smoke | 35 kontroller, 0 fel |
| V8-smoke | 57 kontroller, 0 fel |
| V9-smoke | 76 kontroller, 0 fel |
| V10-smoke | 56 kontroller, 0 fel |
| V11-smoke | 63 kontroller, 0 fel |
| V12-smoke | 71 kontroller, 0 fel |
| **V13-smoke** | **124 kontroller, 0 fel** |
| **Totalt V4–V13** | **572 kontroller, 0 fel** (+ V4-settings OK) |
| Cleanup backend smoke | SMOKE OK — detection, redaction, selectiv radering, snapshot, revert, repeat-revert |
| Kod-snapshot | `v13_code_snapshot.zip` — 93 poster, hash-verifierade mot källan, 0 mismatch (`ZipArchiveEntry.Dispose()`-felet i PowerShell 5.1 åtgärdat) |
| `profile_meta.json` | `format = 6` i export/import-roundtrip |
| `PRAGMA table_info(epg_programs)` | exakt 4 kolumner |
| Fjärrserver | 403 för främmande Host, 403 för fel Origin, 200 för loopback CSRF, 403 vid korrupt vault |
| Port 8420 | ledig efter avstängning |

### Live-verifiering

Appen startades med `.venv\Scripts\pythonw.exe app_entry.py`. Fönstret hade
titeln `🦎 GaGGo 420 IPTV Pro v13.0 Ultimate  •  Made by GaGGo`, geometri
1416×919 vid (252,45) och processen låg kvar tills den stoppades av testet.

Publik endpoints `/`, `/api` och `/help` svarade **200**. De PIN-skyddade
endpointsen `/now`, `/epg`, `/macros`, `/recordings`, `/health` och `/rules`
svarade **503** — korrekt fail-closed, eftersom den lokala DPAPI-token för
`remote_pin` i den här installationen är odekrypterbar (verifierat med
`read_secret_state(...) == 'failed'`). Appen visar då en lokal varning om att
sätta en ny PIN i Inställningar; tom PIN är fortfarande no-auth och verifierad
som sådan i V11/V12/V13-smoke. Efter avstängning var port `8420` ledig.

**Status: ✅KLAR — redo för synk till `E:\hmm`.**
