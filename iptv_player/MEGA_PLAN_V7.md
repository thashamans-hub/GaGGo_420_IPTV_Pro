# 🦎 GaGGo 420 IPTV Pro — MEGA PLAN V7 "NEXT LEVEL VII"
## Självanalyserad och självutförd — 2026-11-23 — ✅ KLAR

V1 byggde. V2 stabiliserade. V3 gjorde pro. V4 gjorde personlig.
V5 gjorde den klok. V6 gjorde den automatisk och överallt-närvarande.
**V7 gör den självläkande, genremedveten och helt tangentbordsstyrd.**

---

## Del 1 — Självanalys (verifierad, med file:line-fakta)

| # | Gap (före V7) | Bevis | V7-åtgärd | Status |
|---|---------------|-------|-----------|--------|
| G1 | Ingen watchdog — VLC kan säga `Playing` med fryst klocka; health-kollen var engångs (4500 ms) | `player.py:42,356-419`; `stream_health.py:93-101` | `watchdog.py` + GUI-tick 3 s → byt till nästa reserv automatiskt | ✅ |
| G2 | Inget makrosystem; `Ctrl+Shift+1..9` lediga | `gui_complete.py:1428-1445` | `macros.py` + inspelning via Ctrl+Shift+M, 9 slots, endast remote-allowlistade kommandon | ✅ |
| G3 | Command Palette var substring, ingen historik | `gui_complete.py:888-896` | `fuzzy.py` poäng +MRU i QSettings | ✅ |
| G4 | EPG saknade genre — `<category>` ignoreras, 4-kolumnsschema, ingen migration | `epg_manager.py:45-68,77-80,139-145` | Separat `epg_genres`-tabell (4-kolumnskontraktet orört), genre-filter i Guide + genre i auto-record | ✅ |
| G5 | Inspelningar saknade metadata, kvot, resume och ångra-tagning | `player.py:449-469`; `gui_complete.py:3292-3346` | `recording_library.py`: sidecar, kvot → `.trash`, resume, undo, återställning | ✅ |
| G6 | Kanalnummer var flyktiga listindex | `gui_complete.py:2651-2668,1666-1682` | `channel_numbers.py`: persisterade nummer, syns i listan, quick-zap prioriterar dem | ✅ |
| G7 | Profilpaket saknade V6/V7-data | `maintenance.py:96-190` | Profil v5 med regler/makron/nummer — bakåtkompatibelt, inga credentials | ✅ |
| G8 | Ingen egen accentfärg; 6 hårdkodade färger i GUI | `theme.py:101-122` | Accent i QSettings + färgväljare i Inställningar och Palette | ✅ |

---

## Del 2 — Faserna (alla klara)

### Fas A — 🩺 Självläkande uppspelning
- [x] `watchdog.py` med konservativ stall-detektering (fönster clampat till ≥3 s)
- [x] GUI-tick 3 s; hoppar över paus, inspelning, lokalt och radio
- [x] Failover: markera fel i `stream_health`, byt till nästa reserv, OSD + toast

### Fas B — ⏺ Tangentbordskraft
- [x] `macros.py` med 9 slots, 48 steg, endast remote-allowlistade kommandon
- [x] Ctrl+Shift+M spelar in, Ctrl+Shift+1..9 kör, makropanel i paletten
- [x] Fuzzy-poäng + nyligen använt i Command Palette (6 nya V7-kommandon)

### Fas C — 🎭 Genremedveten guide
- [x] `epg_genres`-tabell med idempotent migration från den kortlivade 5-kolumnsvarianten
- [x] `<category>` parsas (max 3 kategorier per program), genre-chips i Guide
- [x] Genre-fält i auto-record-regler och genre-stödd sökning/listanvändning
- [x] **Bakåtkompatibilitet:** `epg_programs` har kvar exakt 4 kolumner — gamla `INSERT ... VALUES (?,?,?,?)` fungerar

### Fas D — 📼 Inspelningsbibliotek 2.0
- [x] Sidecar `.json` med kanal/titel/start, kvotstädning till `.trash` (1 h intervall)
- [x] Resume från `playback_positions`, radering via undo, återställning från trash

### Fas E — 🔢 Navigation & identitet
- [x] Persisterade kanalnummer (unika 1–9999), visas som `🔢0003`, prioriteras i quick-zap
- [x] Profilpaket v5: `v7_state.json` med regler/nummer/makron; gamla paket accepteras
- [x] Egen accentfärg med live preview (QColorDialog), nollställbar

### Fas F — Verifiering
- [x] py_compile: **37/37** moduler, 0 fel
- [x] V7 smoke **35/35**, V6 **35/35**, V5 **26/26**, V4 **29/29**
- [x] Docs uppdaterade + synk till `E:\\hmm` + appen igång (se nedan)

---

## Teknisk notis — EPG-schema utan broke-change
Under implementationen provades först en `genre`-kolumn i `epg_programs`. V6:s
regressionstest avslöjade att extern kod fortfarande gör positionsbaserade
4-värdes-INSERT. Genren flyttades därför till en egen `epg_genres`-tabell med
primärnyckel `(channel_key, start_ts)`. `EPGManager.__init__` rebuildar
epg_programs till 4 kolumner om en databas skapats med den kortlivade
5-kolumnsvarianten. Alla publika metoder returnerar fortfarande de ursprungliga
4-tuplerna; de nya `*_with_genre`-metoderna returnerar 5-tupler.

---

## Designprinciper
- Auktoriserade källor endast; allt lokalt; inga credentials i kod och aldrig i export.
- Migrationer är idempotenta och gamla data/profilpaket måste fortsätta fungera.
- Inga frågor — utfört som pro. Alla ändringar förblir ocommitade.
