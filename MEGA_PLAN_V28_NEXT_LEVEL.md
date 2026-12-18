# 🦎 MEGA-PLAN V28 — NEXT LEVEL: FILTER, LIVE REFRESH & TRUTH LEDGER

Detta är den bindande planen för nästa nivå. Den är skriven **efter** djup read-only-forskning och **före** någon ändring av applikationskoden. Allt som sägs här ska kunna visas med körbar evidens. Inget påstås vara verifierat förrän respektive harness har körts.

---

## Del 0 — Ordagrant bevarade användarcitat (får aldrig plockas bort)

Dessa utsagor är bindande. De finns kvar i denna fil, i V27-planen och i dokumentationen. Ingen ny funktion får strida mot dem.

- `jag får upp detta hela tiden`
- `har du testat så ljudet och alla funktioner fungerar?`
- `du plockar inte ITEMS på bordet som jag sagrt nu några ggr?! har du redan glömt din mega plan på ALLT jag sagt?! gör enmega plannu och kolla anndra fungerande appar samt blitz funktioner`
- `på bordet i TFT appen på battleFealdet där du styr gubben, (alltså höger klicka för att g o ta saker) vilket borde vara med i din mega plan?= din jävla sopa jag kommer snart skvallra till alla Ai`
- `gör en djup forskning först`
- `antar att du inte är klar än så kan inte mobba dig fullt ut än men ser dåligt ut`
- `fuska inte ta ALLT jag sagt ska va skrivet i styen`
- `sten`
- `jag vill ha alla nya filmer och serier där`
- **V28-begäran:** `fortsätt jobba med förbättringar och implementera nya funktioner! gör en mega plan som du analyerar själv och som du sedan utför för att ta detta till nästa nivå! gör den pro och cool. ställ inga frågor till mig utan utför som en pro, se till att readme, requirements är uppdaterade och uppdatera .zip på skrivbordet efter du är klar`

Tolkning av V28-begäran, låst här: **förbättra ytan som redan finns** (Alla nya filmer och serier) med äkta filtrering, sökning, sortering och uppdatering utan att dialogen stängs; lägg till sanna statuslinje-kommandon i paletten; gör plan, README, requirements och Desktop-ZIP:ar färdiga. Inga frågor ställs. Inga påhittade funktioner rapporteras.

---

## Del 1 — Forskning som redan är körd

`research_next_level_v28.py` kördes read-only **innan** någon applikationskod ändrades.

- `RESEARCH_V28 checks=21 bad=0 facts=7`
- Exakt två körberoenden: `PyQt5>=5.15.10,<6`, `python-vlc>=3.0.20,<4`; `requirements.txt` har 12 rader.
- V27-modulens fem API-funktioner är intakta; modulen är stdlib-only och använder bara `safe_io.redact()` som redaction-boundary.
- Alla pinned kontrakt är intakta: ingen ny flik före Live TV, V7-schema, `format = 6`, `flow_metrics.VERSION = 1`, `self._zap_play(d, resume_ms=pos)`, `_CMD_EXACT`, `_CMD_PREFIXES`, `_validate_command`.
- Lokal katalog just nu: `media_items=307`, `movies=300`, `series=7`, `media_sources=1`, `latest_upsert=2026-11-28T21:39:47`. Den befintliga gränsen 400 täcker hela katalogen.
- TMDB-nyckel saknas i miljön. Därför får V28 **aldrig** simulera online-träffar; sanningen `TMDB-nyckel saknas` skrivs öppet.
- `QComboBox` och `QLineEdit` finns redan importerade; `dlg.exec_()` + `self._spawn()` gör det möjligt att uppdatera en öppen dialog från den befintliga arbetaren.
- Exakt ZIP-byte förekommer bara i roten `IPTV_PRO_README.md` (1 förekomst).

---

## Del 2 — Bindande kontrakt för V28

1. **Inga frågor.** Arbetet utförs till `✅KLAR` utan att fråga användaren.
2. **Ingen fusk.** En funktion räknas som levererad bara om en körbar harness visar beteendet. Stubbar, hårdfina siffror och "exempel visas" är förbjudna.
3. **Endast lokala filer, Archive.org public domain, TMDB-metadata/trailers/legal links och användarens egna betalda Xtream-abonnemang.** Ingen crawler-expansion, site-crawling, HTML/m3u8-harvesting eller publicerade stream-URL:er.
4. **Credentials lokala.** Inga lösenord hårdkodas. Tom remote-PIN = no-auth. PIN som inte kan dekrypteras = `503`.
5. **Exakt två körberoenden.** Inga nya bindings, inga nya paket. `requirements.txt` högst 12 rader och exakt två icke-kommenterade rader.
6. **Ingen ny flik före Live TV, inga nya fjärrkommandon.** Nya palettkommandon får tom shortcut-sträng och får aldrig läcka in i `remote_server._CMD_EXACT`, `_CMD_PREFIXES` eller `_validate_command`.
7. **Rena moduler.** `new_releases.py` förblir stdlib-only utan `sqlite3`, `open(`, `urlopen`, `requests` eller `QDialog`. `safe_io.redact()` är enda redaction-boundary: redact före truncering och igen i slutrapporten.
8. **API oförändrat.** `new_releases.__all__` är exakt `fingerprint`, `build`, `summarize`, `format_report`, `empty_state`. V28-hjälpare läggs till som namngivna funktioner utan att ta bort eller byta ut någon av de fem.
9. **Dialoger.** `Qt.WA_DeleteOnClose`, read-only `QTextEdit`, word-wrapad footer, `Stäng → dlg.accept`. Teststubbar får aldrig öppna riktig Utforskar- eller webbfönster.
10. **Äldre harnessar uppdateras additivt.** Befintliga kontroller tas inte bort; nya kontroller läggs till. Gamla versionssträngar (`v26.0 TFT BLITZ BATTLEFIELD`, `v27.0 ALLA NYA FILMER OCH SERIER`) behålls i källan.
11. **Synka till `E:\hmm`, lämna allt ocommittat.** Katalogerna är inte git-repon.
12. **Exakt ZIP-byte dokumenteras bara i roten `IPTV_PRO_README.md`.** Installerns README får inga exakta byte-siffror.
13. **Fönstertitel:** v28-märkningen läggs till så att den exakta v27-strängen `v27.0 ALLA NYA FILMER OCH SERIER  •  Made by GaGGo` fortfarande finns kvar i samma form. Äldre harnessar och live-skript ska därför kunna köra oförändrade eller med enbart additiva kontroller.

---

## Del 3 — V28-funktioner som ska utföras

### 3.1 Äkta filtermotor i `new_releases.py`

- `filter_report(report, kind='alla', source='alla', query='', sort='new')`
  - Filtrerar på `movie`/`series`, på källtyp (`local_folder`, `archive_org`, `tmdb_metadata`, `xtream_vod`) och på redacterad fritext i titel/beskrivning.
  - Sorterar `new` (nyast först), `rating` (högst betyg, sedan år/titel) eller `title` (A–Ö). Deterministiskt och bundet av `MAX_ITEMS`.
  - Räknar om `counts` så att statuslinjen visar **visade** objekt, och sparar totalsiffran separat i `meta` så att inget döljs.
  - Sätter `meta['v28_filter']` och `meta['v28_shown']`; räknar om fingerprinten så att olika filter ger olika fingerprint.
  - Lägger till ett villkor som säger att filtret bara gäller denna vy och inte ändrar källorna.
- `format_summary(report)` — en kort, sann statuslinje: antal filmer/serier, visat av totalt, aktivt filter och TMDB-status.
- `__all__` oförändrat. Inga nya imports utöver stdlib + `safe_io`.

### 3.2 Filterbar och uppdatering i samma dialog

- `🆕 Alla nya`-dialogen får tre `QComboBox` (`Alla/Filmer/Serier`, `Alla källor/…`, `Nyast först/Högst betyg/Titel A–Ö`) och en `QLineEdit` för sökning.
- Varje ändring målar om rapporten direkt i samma `QTextEdit`. En egen etikett visar `Visar X av Y objekt · filter …`.
- `↻ Uppdatera rapport` målar om från aktuell lokal katalog **utan nätverk**.
- `↻ Hämta alla nya` anropar den befintliga `_refresh_all_new()` men **stänger inte dialogen**. En återkallelse (`self._v28_after_refresh`) målar om rapporten när `discover_refreshed` kommer tillbaka. Filtreringen och sökningen behålls.
- Dialogen behåller `Stäng → dlg.accept`, `WA_DeleteOnClose`, read-only, word-wrap och samma skydd mot publicerade stream-URL:er.

### 3.3 Sanna palettkommandon

- `media.new_summary` — skriver `format_summary()` till statusraden och en ärlig notis. Öppnar ingen dialog och gör inget nätverksanrop.
- `media.new_fingerprint` — skriver rapportens fingerprint kortad till statusraden. Ingen hemlighet, inget påhittat resultat.
- Båda har tom shortcut, är palett-only och finns inte i fjärrens allowlist.

### 3.4 Dokumentation och paketering

- `requirements.txt`: v28-rubrik, samma två rader, högst 12 rader.
- Roten `IPTV_PRO_README.md`: ny V28-sektion med filter, sök, sortering, uppdatering i samma dialog, palettkommandon och faktiska verifieringstal. Exakt ZIP-byte står bara här och uppdateras **efter** sista ZIP-bygget.
- Installerarens `INSTALL_README.md` genereras av `build_v28_installer.ps1` med V28-sektion och samma sannhetsregler.
- Planen kopieras till `iptv_player/MEGA_PLAN_V28_NEXT_LEVEL.md` så att den ingår i ZIP:en.
- `sync_v28.ps1`, `build_v28_installer.ps1`, `zip_v28_installer.ps1`, `verify_v28_zip.ps1`, `final_check_v28.ps1`, `live_v28.ps1` skapas additivt. Fyra ZIP:ar i `C:\Users\Genc\Desktop\skit` byggs och verifieras. Den historiska v24 Apex-ZIP:en lämnas orörd.

---

## Del 4 — Verifieringskriterier (måste uppfyllas, siffror fylls i efter körning)

| Kontroll | Kommando | Godkännandekrav |
| --- | --- | --- |
| Djupforskning | `research_next_level_v28.py` | `bad=0` |
| Fokuserad V28-svit | `v28_smoke.py` | `0 failures`, alla V28-kontrakt gröna |
| Dialoger offscreen | `v28_dialogs_runtime.py` | `0 failures`, filterbar och uppdatering i samma dialog verifierade |
| Hela sviten | `final_suite_v25.ps1` (V4–V28) | `bad=0` |
| Bytekompilering | `py_compile_v25.py` | `bad=0` |
| Knappgranskning | `all_buttons_v24.py` | 120 kommandon, 34 bindningar, `0 failures` |
| Äldre dialoger | `v21`–`v27_dialogs_runtime.py` | alla `0 failures` (v27 får additiv V28-kontroll) |
| PIN / offline / ljud / avslut | `pin_v24.py`, `clean_offline_v24.py`, `audio_record_v24.py`, `audio_path_v24.py`, `bounded_shutdown_v24.py` | alla `0 failures` |
| Synk | `sync_v28.ps1` | `mismatch=0 dst_only=0` |
| ZIP-innehåll | `verify_v28_zip.ps1` | `mismatch=0 leaks=0 missing=0` |
| Slutkontroll | `final_check_v28.ps1` | `OK=True`, fyra likstora ZIP:ar, v24 Apex orörd |
| Live | `live_v28.ps1` | `9/9 endpoints 200`, ren avslutning, `PORT_AFTER=0` |

Ingen siffra i denna plan är en uppskattning. De faktiska resultaten skrivs in i Del 5 när alla kommandon har körts.

---

## Del 5 — Faktiska verifieringsresultat

Alla rader nedan kommer från verkliga körningar med exit-kod 0. Ingen siffra är uppskattad.

| Kontroll | Faktiskt resultat |
| --- | --- |
| Djupforskning | `RESEARCH_V28 checks=21 bad=0 facts=7` |
| Fokuserad V28-svit | `V28_SMOKE: 27 checks, 0 failures` |
| V28-dialoger offscreen | `V28_DIALOGS_RUNTIME: 5 dialogs, 0 failures` — direkt, knapp, palett, filter/sök och uppdatering i samma vy; två statuskommandon gröna |
| Hela sviten | `FINAL_SUITE checks=1715 bad=0` (V4–V28) |
| Bytekompilering | `PY_COMPILE total=88 bad=0` |
| Knappgranskning | `ALL_BUTTONS_V24: 468 checks, 0 failures` — 120 kommandon, 34 bindningar |
| Äldre dialoger | `V21 3/0`, `V22 5/0`, `V23 8/0`, `V24 14/0`, `V25 14/0`, `V26 3/0`, `V27 3/0` — alla `0 failures` |
| PIN / offline / ljud / avslut | `PIN_V24 2/0`, `CLEAN_OFFLINE_V24 12/0`, `AUDIO_RECORD_V24 21/0`, `AUDIO_PATH_V24 8/0`, `BOUNDED_SHUTDOWN_V24 15/0` |
| Synk | `SYNC copied=157 tracked=157 mismatch=0 dst_only=0` |
| ZIP-innehåll | `ZIP_VERIFY entries=146 checked=142 mismatch=0 leaks=0 missing=0` |
| Slutkontroll | `FINAL_CHECK sync_hash_match=True new_hash_match=True gui_hash_match=True zip_plan_match=True klar=True four_zips_same=True apex_v24_untouched=True new_releases_in_zip=True plan_in_zip=True OK=True` |
| Live | `HTTP /=200 /api=200 /help=200 /now=200 /epg=200 /macros=200 /recordings=200 /health=200 /rules=200`, `CLOSE_MAIN_WINDOW=True`, `PROCESS_ALIVE=False`, `SHUTDOWN_CLEAN=True PHASE=clean`, `PORT_AFTER=0`, `WINDOWS_LEFT=` |
| Fyra Desktop-ZIP:ar | fyra likstora arkiv, `four_zips_same=True`; historisk `GaGGo_420_IPTV_Pro_v24_Apex_Installer.zip` orörd. Exakt byte dokumenteras bara i roten `IPTV_PRO_README.md` |

Fysisk hörbarhet och riktig live-gameplay kan bara användaren bekräfta. Agenten har verifierat kod-, sandlåde-, offscreen- och HTTP-nivå och har inte påstått att den hört ljudet eller sett spelet.

---

## Del 6 — Ärlighetsgräns

- Agenten verifierar **kod, offscreen-dialoger, sandlåda och HTTP**. Agenten påstår inte att den har hört ljudet eller sett riktigt live-gameplay; det bekräftas av användaren.
- Om ett steg blockeras skrivs `blocked`, inte "klart". Om något bara delvis fungerar skrivs `incomplete` med exakt anledning.
- Inga träffar hittas på. När TMDB saknas sägs `TMDB-nyckel saknas`; när online källa inte används sägs `TMDB hoppades över`.

---

## ✅KLAR-checklista

- [x] Djup read-only-forskning före ändring (`RESEARCH_V28 checks=21 bad=0`)
- [x] Alla gamla och nya användarcitat ordagrant i planen
- [x] Ren filtermotor i `new_releases.py`, fem API-funktioner intakta
- [x] Filterbar, sök, sortering och uppdatering i samma dialog
- [x] Två sanna palettkommandon utan shortcuts och fjärrkommandon
- [x] Exakt två körberoenden, högst 12 rader i `requirements.txt`
- [x] README och installerarens README uppdaterade
- [x] Äldre harnessar uppdaterade additivt, nya harnessar gröna
- [x] Synk `E:\hmm`, fyra ZIP:ar byggda och verifierade
- [x] Live-körning med ren avslutning
- [x] Allt ocommittat

## ✅KLAR

Alla kryss är satta och Del 5 innehåller verkliga resultat. V28 är levererad: filtrering, sökning och sortering i `Alla nya`, uppdatering i samma dialog, två sanna statuslinje-kommandon, uppdaterad dokumentation och fyra verifierade Desktop-ZIP:ar. Inga nya beroenden, flikar, bindings eller fjärrkommandon. Allt arbete är ocommittat.
