# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V11 "NEXT LEVEL XI"

## Självanalyserad och självutförd — 2026-11-24 — ✅KLAR

V10 gjorde appen orubblig, diskret och bekväm.
**V11 gör den låst, sammanhängande och suverän.**

Tre parallella auditorer (A: credentials i vila + remote, B: robusthet/prestanda,
C: arbetsflöden/UX) granskade den levande koden. Alla fynd nedan är verifierade
mot `file:line` före ändring. Inget har committats eller pushats.

---

## Del 1 — Självanalys (verifierade fakta)

### A. Credentials i vila & remote-yta

| ID | Fynd | Bevis |
|---|---|---|
| F01 | Xtream `username`/`password` låg som klartext i `media_sources.config` | `media_catalog/store.py:32-38`, `:232-264` |
| F02 | Xtream-uppspelnings-URL med `user:pass` lagrades i klartext | `media_catalog/providers.py:484-501`, `store.py:68-104` |
| F03 | Fjärr-PIN låg i klartext i QSettings | `settings_dialog.py:449-479`, `remote_server.py:285-290` |
| F04 | `/cmd` och `/schedule` muterade tillstånd via GET | `remote_server.py:416`, `:426-444`, `:518-555` |
| F05 | Ingen CSRF-token alls i remote-UI:t | `remote_server.py:95-99`, `:398-414` |
| F06 | `?pin=` accepterades (läcker PIN i historik/loggar) | `remote_server.py:386-389` |
| F08 | `play_rad:` blockerade bara IP-literaler — `127.1`, `127.0.0.1.nip.io`, `user:pass@host` passerade | `remote_server.py:304-320` |
| F10 | 63 + 10 `token=` URL:er låg i klartext i `iptv.db` | `database.py:37-47`, `:131-167` |
| F14 | `credential_vault.py` fanns men importerades av ingen modul | grep: 0 träffar |

### B. Robusthet & prestanda

| ID | Fynd | Bevis |
|---|---|---|
| V11-01 | EPG-parse höll hela XML-trädet i RAM; `elem.clear()` hoppades över vid cap | `epg_manager.py:35-43`, `:78-113` |
| V11-02 | `batch()` hade instansbred `_batch_depth` men släppte låset före `yield` — en tråd kunde committa en annans halvfärdiga import | `database.py:28`, `:79-104` |
| V11-04 | Remote-servern hade ingen stoppväg; timers kunde leva kvar efter stängning | `remote_server.py:631-634`, `gui_complete.py:4740-4766` |
| V11-08 | SQLite-anslutningar lämnades öppna på undantagsvägar | `remote_server.py:538-545`, `maintenance.py:31-53`, m.fl. |
| V11-09 | Profil-export föll tillbaka på **raw JSON** om sanering misslyckades | `maintenance.py:112-122`, `:184-188` |
| V11-12 | HTTP-probar stängde aldrig svaret — socketläcka vid upprepad health-check | `gui_complete.py:2770`, `:2854`, `:2862` |
| V11-16 | TLS-fallback provade alla fel (även certfel) utan verifiering | `gui_complete.py:2771-2783` |

### C. Arbetsflöden & UX

| ID | Fynd | Bevis |
|---|---|---|
| C-01 | `recordings` från mobilen öppnade **destruktiv städning**, inte biblioteket | `gui_complete.py:2606-2607` |
| C-02 | Spellista-hälsa var en död, read-only rapport | `gui_complete.py:4317-4337` |
| C-03 | Aktivitetsloggen gick inte att följa till källvyn | `gui_complete.py:4260-4315` |
| C-04 | EPG-overrides gick inte att exportera; provenans dolps | `epg_mapping.py:106-114` |
| C-05 | Skärm 2 (split) hade ingen tydlig A/B-identitet eller "skicka hit" | `gui_complete.py:2167-2175` |
| C-07 | Radering av inspelning använde `os.replace` rakt mot `.trash` — äldre fil med samma namn förstördes | `gui_complete.py:4226-4230` |
| C-12 | `recents` öppnade fel historikvy | `gui_complete.py:2604-2605` |

### D. Startgeometri (rapporterad regression under arbetet)

Fönstret kunde återställas från en liten/gammal rektangelsession och hamna som
en liten ruta uppe till vänster. Bevis: `state_vault.json` `window_geometry`
lästes i `gui_complete.py:353-376` utan centering eller skärmanpassning.

---

## Del 2 — Åtgärder (implementerade)

### 🔐 Låst — credentials & remote

1. **DPAPI-vault kopplad in på riktigt.** Ny `vault_path()` i
   `credential_vault.py`; TMDB-nyckel (`media_catalog/settings.py`),
   fjärr-PIN (`remote_server.py`, `settings_dialog.py`) och Xtream-uppgifter
   (`media_catalog/store.py`) går nu genom `CryptProtectData` med purpose-bound
   entropy. Klartextvärden migreras en gång och tas bort. Tomb PIN = no auth
   finns kvar avsiktligt; ingen användare låses ute.
2. **Xtream i vila är krypterat.** `encode_source_config()` /
   `decode_source_config()` i `store.py` wrappar `username`, `password`,
   `api_key` och `token`; playback-URL:ar wrappas per item. Gamla rader
   migreras automatiskt vid nästa läsning/skrivning.
3. **POST + CSRF för remote-mutationer.** `do_POST()` i `remote_server.py`,
   slumpmässig process-token inbakad i `/`, `X-Gaggo-CSRF` på alla
   `/cmd`- och `/schedule`-anrop. Lokal GET behålls för befintliga
   bokmärken och äldre telefoner; LAN får 405 och hänvisas till POST.
4. **SSRF-tätad `play_rad:`.** Ny `net_guard.py` slår upp DNS och kräver
   globala adresser, blocking userinfo, localhost, `.local`, numeriska
   shorthand och privata mål. Offline-objekt avvisas inte i onödan —
   spelaren misslyckas ändå naturligt.
5. **TLS fail-closed.** Ogiltigt certifikat avvisas som standard. En egen
   box med självsignerat cert kräver explicit kryssruta i Inställningar
   (`allow_insecure_tls`).
6. **Profilpaket fail-closed.** `maintenance.py` skriver aldrig raw JSON i
   ett bundle om saneringen misslyckas — filen utelämnas och loggas.
7. **Redaction oförändrad.** `safe_io.redact()` är fortfarande enda
   gränsen; inga råa URL:ar i loggar, export eller `/health`.

### 🧭 Sammanhängande — arbetsflöden

8. **A–B Compare Deck.** `Ctrl+B` eller "🅱 Skicka B" speglar aktuell kanal
   till skärm 2; tydliga 🅰/🅱-märken överlever kanalbyten (`player.py`),
   egen dialog med byt/stoppa samt remote-kommandona `compare` och `sendb`.
9. **Spellista-hälsa är åtgärdbar.** Ny `playlist_health.issues()` ger
   kolumnrader med kanal-ID, hopp till Live TV, blacklist, ta bort dubblett
   (med undo) och CSV-export.
10. **Aktivitetsloggen är navigerbar.** Dubbelklick/högerklick följer till
    Recordings, EPG-karta, History Pro, Diagnostik eller Underhåll.
    Datumfilter (Idag/7/30 dagar) och "Behåll 30 dagar" via `prune()`.
11. **EPG-karta med provenans & export.** Källa och datum visas per rad;
    CSV/JSON-export via `epg_mapping.export_csv/export_json`.
12. **Alla destruktiva åtgärder är ångringsbara.** Kollisionssäker
    `recording_library.trash()`, undo för historikradering och för
    avblockerade/rensade URL:er.
13. **Felriktade remote-kommandon.** `recordings` → bibliotek, `recents` →
    History Pro. Ingen read-command leder längre till städning.

### ⚙️ Suverän — robusthet

14. **Trådsäker `batch()`.** Thread-local depth + transaktionslås hålls under
    hela context manager; bakåtkompatibel `_batch_depth`-vy behålls.
15. **EPG-parse läcker inte minne.** `elem.clear()` i `finally` endast på
    kompletta `channel`/`programme`-poster (inner-taggar får behålla sin text).
16. **Resursstädning.** Alla `urlopen()` i health-probar stängs;
    `run_schedule()` stänger sin anslutning i `finally`; remote-loggfel
    går till `error_guard` i stället för att sväljas.
17. **Ren stängning.** `stop_remote_server()` + stopp av samtliga återkommande
    timers och MiniPlayer/OSD i `closeEvent`.
18. **Fönstret är alltid användbart.** Sparad geometry clampas till minst
    1280×800 (aldrig större än skärmen), centreras på nuvarande primära
    skärm och High-DPI-scaling aktiveras. Verifierat: 1616×979 vid (152,15).

---

## Del 3 — Verifiering

- `py_compile`: **53/53** filer, 0 fel.
- Regression: V4 29, V4 Settings OK, V5 26, V6 35, V7 35, V8 57,
  V9 76, V10 56, **V11 63 → 377 kontroller, 0 fel**.
- V11 live: appen kör, fönster centrerat 1616×979, RSS ~138 MB.
- Remote `/`, `/now`, `/epg`, `/macros`, `/recordings`, `/health`, `/rules`,
  `/api` → **HTTP 200**.
- Remote POST: 403 utan CSRF, 200 med CSRF, kommando dispatchat,
  lokal GET-kompatibilitet bevarad, okänd POST → 404.
- DPAPI: roundtrip, ciphertext-at-rest, purpose-binding, legacy-migrering,
  TMDB-clear och Xtream-credentials verifierade i isolerad vault.
- Synk till `E:\hmm`: **157 spårade filer, 0 mismatch, 0 dst-only**.
  Vault, session, loggar och databaser synkas avsiktligt inte.

### Medvetet senarelagt (dokumenterat, inte bortglömt)

V11-03 (stegad startup/virtualiserad kanalista), V11-05/06/07 (flytta
scheduler/scan till workers med annullering) och V11-11 (pinna DNS i
Xtream-anrop) är större arkitekturlyft. De är inte gjorda i V11 eftersom
de skulle ändra körbara beteenden som V4–V11-sviten just har låst fast.
User-konfigurerade privata Xtream-boxar blocks **inte** avsiktligt — en
expanding av `net_guard` dit skulle bryta legitim användning.
