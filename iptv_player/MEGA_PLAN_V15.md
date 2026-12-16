# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V15 "NEXT LEVEL XV"

## Självanalyserad och självutförd — 2026-11-24 — ✅KLAR

V14 gjorde appen självmedveten om sina egna steg.
**V15 gör den snabbare att köra, tryggare att ändra och roligare att använda — utan att någonsin lämna datorn.**

> Två parallella auditorier (UX/prestanda och safety/undo) kördes mot V14-koden.
> Alla fynd nedan är verifierade mot källan och är nu åtgärdade. Inga commits, inga pushes,
> inga nya beroenden, inga nätverksanrop i de nya funktionerna, ingen ny flik före Live TV.
> V7-schemat (`epg_programs` = 4 kolumner), `profile_meta.json` `format = 6` och
> `safe_io.redact()` som enda redaction-boundary är orörda.

---

## Del 1 — Självanalys

### A. En sanning om genvägar (högst ROI)

| Fynd (före åtgärd) | Effekt |
| --- | --- |
| Command palette, hjälpdialogen och handskrivna `QShortcut`-block innehöll tre separata kopior av samma genvägar | En ändring på ett ställe gjorde badge och verklig tangent olika — klassisk drift |
| `help.timings`-raden hade onormal indentation, `play.next`/`play.prev` hade omvända piltecken | Hjälpen såg amatörig ut trots att appen är pro |
| Paletten visade bara kommandon; chords och hjälp hade ingen gemensam datakälla | Omöjligt att lägga till en ny chord utan att röra tre filer |

**Åtgärd:** `command_registry.py` utökades med `binding`/`kind`; `shortcut` härleds ur binding,
`shortcuts()` och `shortcut_text()` tillagda. Alla registerrader i `gui_complete.py` fick
bindings/kind, och den handskrivna `QShortcut`-loopen ersattes av en registry-loop som
sparas i `self._installed_bindings`.

### B. Prestanda märktes men syntes inte

| Fynd (före åtgärd) | Effekt |
| --- | --- |
| `perf_utils.mark()` var en no-op utan `GAGGO_PROFILE=1` | V14:s "⏱ Visa startup-tider" visade alltid tomma mätningar för vanliga användare |
| Favoritlistan räknades om vid varje anrop | Onödigt arbete i den varmaste kanalvägen |

**Åtgärd:** `perf_utils.py` har nu en `deque(maxlen=240)` som alltid mäter lokalt;
`GAGGO_PROFILE` styr bara *verbo*-läget. `stats()`, `slowest(8)`, `timed()` och `reset()`
lades till utan att bryta V9-smokens `ms`-krav. GUI:n fick ett riktigt, read-only
prestanda-HUD med redacterad TXT-export. Favoriter går genom en `TimedCache(ttl=10)`
som invalideras vid favoritändring.

### C. Minnige kanaler saknades

| Fynd (före åtgärd) | Effekt |
| --- | --- |
| Inga lokala anteckningar, inga snabbprofiler, inga chords | Kraftanvändare tvingades återupptäcka samma kanal och samma look varje gång |

**Åtgärd:** `channel_notes.py` (nyckel via `playlist_lens.identity`, bara SHA256-fingerprint
av URL) och `quick_profiles.py` (8 QSettings-slots sanerade med `scene_studio.sanitize`).
Båda är lokala, boundade, redacterade och helt ångringsbara. Chords: `g g/g l/g s`,
`n n/n l`, `p 1–8`. Anteckningar märks med 📝 i listan och visas i OSD vid kanalbyte.

### D. Säkerhet och ärlighet

| Fynd (före åtgärd) | Effekt |
| --- | --- |
| Restore ersatte filer före all validering var klar och lämnade öppen DB-anslutning | En trasig backup kunde förstöra en fungerande installation |
| Kanalnummer och auto-record-regler saknade undo | Två destruktiva åtgärder i den vanligaste datavägen |
| `stop_remote_server()` returnerade `False` när inget fanns att stoppa | En graciös stängning kunde se ut som ett fel; fel kunde sväljas |
| OSD/toasts/status hade egna redaction-sinks | En framtida glapp kunde läcka credentials i UI:t |

**Åtgärd:** `settings_dialog.py` gör hela install-fasen transaktionell med byte-kopior i
`rollback/`, `db.reopen()` och redacterade felmeddelanden. `channel_numbers.restore_numbers()`
och `auto_record.restore_rule()`/`remove_rule()`/`set_enabled()` är exakta och sanna.
`remote_server.stop_remote_server()` är idempotent och felrapporterande, och GUI:n markerar
stängningen `incomplete` om remote-steget misslyckas. All UI-text går nu genom
`safe_io.redact()`.

---

## Del 2 — Åtgärder

### Nya/modifierade filer

| Fil | V15-ändring |
| --- | --- |
| `command_registry.py` | `binding`, `kind`, härledd `shortcut`, `shortcuts()`, `shortcut_text()`, 6–8 fält i `register()`/`add_many()` |
| `gui_complete.py` | Registry-driven bindings/hjälp, chords, `_show_timings`, antecknings- och profildialoger, first-run coaching, central redaction, undo för nummer/regler, ärlig remote-stop |
| `perf_utils.py` | Always-on ringbuffer, `stats()`, `slowest()`, `timed()`, `reset()`, legacy `report()`-sträng bevarad |
| `channel_notes.py` *(ny)* | `NOTES_PATH`, `VERSION=1`, `MAX_NOTES=2000`, `MAX_NOTE_CHARS=280`, `MAX_FILE_BYTES=512 KiB`, `identity`, `fingerprint`, `load`, `save`, `put`, `get`, `clear`, `to_text`, `to_csv` |
| `quick_profiles.py` *(ny)* | `STORE_KEY='quick_profiles/v1'`, `SLOTS=8`, `MAX_STORE_BYTES`, `clean`, `load`, `save`, `get`, `put`, `remove`, `name_for` |
| `channel_numbers.py` | `all_numbers()` + transaktionell `restore_numbers(snapshot)` som ogillar ogiltiga snapshots |
| `auto_record.py` | `rule_snapshot()`, `restore_rule()`, sann `remove_rule()` (returnerar hela snapshoten) och `set_enabled()` |
| `settings_dialog.py` | Transaktionell restore med rollback, `db.reopen()`, redaction av alla användarsynliga exceptions |
| `remote_server.py` | Idempotent, felrapporterande `stop_remote_server()` med loggad orsak |
| `v15_smoke.py`, `live_v15.ps1`, `snapshot_v12_code.ps1`, `IPTV_PRO_README.md`, `DISCOVER_AND_THEME.md` | V15-tester, live-test, snapshot-namn och releaseanteckningar |

### Nyckelbeslut

- **Registry-first:** chords, palett och hjälp konsumerar samma kommandoobjekt. Ingen ny hårdkodad genvägslista.
- **Lokalt först:** inga nätverksanrop i någon ny funktion, inga nya beroenden, all state på datorn.
- **Undo för allt destruktivt:** anteckningar, profiler, kanalnummer, regler och restore.
- **Behåll V14-drain-semantiken:** en kooperativ arbetare som bara driver ut en HTTP-request loggas men räknas inte som stängningsfel.
- **Tom PIN = no-auth:** coaching förklarar det men sätter aldrig någon PIN.

---

## Del 3 — Verifiering

```text
V15 SMOKE:       232 checks, 0 failures
HELA SVITEN:     971 checks, bad_versions=0
PY_COMPILE:      54/54
LIVE:            PORT_BEFORE=0
                 TITLE=?? GaGGo 420 IPTV Pro v15.0 Ultimate  •  Made by GaGGo
                 HTTP /=200 /api=200 /help=200 /now=503 /epg=503 /macros=503
                      /recordings=503 /health=503 /rules=503   (fail-closed PIN)
                 CLOSE_MAIN_WINDOW=True
                 PROCESS_ALIVE=False
                 SHUTDOWN_CLEAN=True PHASE=clean
                 PORT_AFTER=0  WINDOWS_LEFT=
```

V15-smoken täcker registry-derivation, always-on mätningar, anteckningarnas
identity/fingerprint/redaction/formelskydd, profilernas sanering, undo-exakthet,
transaktionell restore, ärlig remote-stop och GUI-kontrakten — inklusive att
V7-schemat, `format = 6`, redaction-boundaryn, tom PIN och "ingen ny flik före
Live TV" fortfarande gäller.

---

## Del 4 — Synk och status

Synkad med `sync_v12.ps1`: **SYNC copied=105 tracked=105 mismatch=0 dst_only=0**.
`snapshot_v12_code.ps1` skapade `v15_code_snapshot.zip` med
**SNAPSHOT items=99**, verifierat som **ZIP_VERIFY entries=99 mismatch=0 local_state=0**.
Lokal state (`state_vault.json`, `crash_log.txt`, `session.json`,
`.credentials.vault.json`, `session_timeline.json`, `channel_notes.json`, `iptv.db`)
ingår aldrig i vare sig synk eller snapshot. Målet `E:\hmm` innehåller fyra
äldre, fristående state-filer från 2026-11-23 (`crash_log.txt`, `session.json`,
`iptv_player/iptv.db` och en backup-`iptv.db`) — de har andra hashvärden än
källan, är inte synkade av V15 och har lämnats orörda.

**Status: ✅KLAR — synkad och verifierad.** Alla ändringar är ocommittade;
katalogen är inte ett git-repo.
