# 🚀 GaGGo 420 IPTV Pro — MEGA PLAN V2: "NEXT LEVEL II"

> Delta: planen analyserades av agenten själv genom att läsa källkoden, inte
> från en önskelista. Alla punkter är genomförbara inom regeln:
> **endast auktoriserade källor** (egna filer, public domain, TMDB-metadata,
> egen Xtream). Ingen crawler, ingen HTML/m3u8-höstning.

---

## 🔍 Analys som gjordes (agentens egen)

Jag läste `gui_complete.py`, `player.py`, `theme.py`, `widgets.py`, `toast.py`,
`media_catalog/*`, `remote_server.py`, `settings_dialog.py`, `epg_manager.py`
och `background_update_manager.py`. Konkreta luckor jag hittade:

| # | Observation | Konsekvens |
|---|---|---|
| A1 | Sleep-timern (`_set_sleep_timer`) gör bara `self.close()` | Hård avstängning, ingen nedräkning, ingen chans att förlänga |
| A2 | `playback_positions` finns inte (enda spår finns i `_archive_old`) | Ingen återupptagning av filmer — Continue Watching visar bara pixlar |
| A3 | Ingen global excepthook | En oväntad Python-exception kan döda appen utan spår |
| A4 | Ingen startup-selfcheck | Saknade tabeller/DB-korruption upptäcks först när något klickas |
| A5 | Remote har volym +/- men ingen slider, ingen EPG-text, inga sleep-kommandon | Mobilen är fortfarande "second class" |
| A6 | Discover filterar bara på typ/sort — `MediaItem.tags` används aldrig i UI:t | Genre-data finns men är osynlig |
| A7 | `ℹ Details` visar metadata men inga liknande titlar | TMDB-metadata utnyttjas inte fullt ut |
| A8 | "ON AIR"-remsan är informativ men statisk till utseendet | Finns ingen riktig *ambient* now-playing-vy för chill-läge |
| A9 | Background errors hamnar i statuslabel som direkt skrivs över | Användaren missar fel |

### Kompletterande fynd (parallell kodgranskning)
| # | Observation | Allvarlighet |
|---|---|---|
| B1 | `remote_server.py`: reflekterad XSS i `/cmd` (raw `c` ekas in i HTML), ingen auth, bindings till `0.0.0.0`, godtycklig stream-injektion via `play_rad:` | **Hög** |
| B2 | `epg_manager.py` + `background_update_manager.py`: `ssl._create_unverified_context()` — MITM kan injicera EPG/playlists | **Hög** |
| B3 | `epg_manager.py`: tidszonsoffset kastas bort, `start=0` visas som "Nu", för lös namnmatchning, `get_now_next()` märker framtida program som "Nu", connection leak | **Hög** |
| B4 | `database.py`: `close()` förgiftar singleton, `get_database(path)` ignorerar path, saknade indexes, connection leaks | Medel |
| B5 | `background_update_manager.py`: `_busy` utan lås, `run_scan()` saknar except, cykel räknas dubbelt, sources markeras scanned före lyckad hämtning | Medel |
| B6 | `settings_dialog.py`: `soft_effects`, `video_fx`, `auto_surf`, `watch_region` sparas men används aldrig; "Återställ standard" fungerar inte; backup ignorerar WAL; inkonsekvent DB-sökväg; felaktigt påstående om "endast lokalt" | Medel |
| B7 | `settings_dialog.py`/`database.py`: WAL-unsafe restore (stale `-wal`/`-shm`), obegränsad zipläsning | Medel |

Dessa åtgärdas i Fas 0 (B1–B5) och Fas 5 (B6–B7).

---

## Fas 0 — FUNDAMENT & ROBUSTHET
| # | Funktion | Status |
|---|----------|--------|
| 0.1 | **Global excepthook** (`error_guard.py`) — traceback till lokal `crash_log.txt`, toast i GUI:t, appen överlever | ☐ |
| 0.2 | **Startup self-check** — verifiera/skapa tabeller, `PRAGMA quick_check`, toast vid problem | ☐ |
| 0.3 | **Bakgrundsfel till toast** — `_notify` istället för `status_label.setText` i worker-callbacks | ☐ |
| 0.4 | Åtgärda konkreta buggar från analysen | ☐ |

## Fas 1 — CHILL MODE (signaturfunktion)
| # | Funktion | Status |
|---|----------|--------|
| 1.1 | **Ambient Now Playing** (`ambient.py`) — frameless overlay med animerad gradient, stor equalizer, kanal/grupp, EPG med progressbar, klocka, transportkontroller (⏯ ⏮ ⏭ ⏺ 📸 🔊). **Ctrl+N** / header 🌙 / `ambient` | ☐ |
| 1.2 | **Pro sleep timer** — nedräkningschip i headern, 30 s volymfade, "förläng 15m" på klick, stoppar uppspelningen (inte appen) | ☐ |
| 1.3 | **🎲 Chill Roulette** — animerad slumpning med toast, även som remote-kommando `roulette` | ☐ |

## Fas 2 — PLAYBACK INTELLIGENCE
| # | Funktion | Status |
|---|----------|--------|
| 2.1 | **`playback_positions`-tabell** + spara position för seekbar media (lokalt/VOD, inte live) | ☐ |
| 2.2 | **Återuppta** — `⏱ Fortsätt` i player PRO-bar + pill i Discover, `play(..., resume_ms=...)` | ☐ |
| 2.3 | **PxR** — positionsrensning när media avslutas eller raderas | ☐ |

## Fas 3 — DISCOVER DEPTH
| # | Funktion | Status |
|---|----------|--------|
| 3.1 | **Genre-chips** — filtrera på `MediaItem.tags` (Action, Drama, Sci-Fi, …) | ☐ |
| 3.2 | **Liknande titlar** i Details-dialogen via TMDB recommendations (metadata only) | ☐ |
| 3.3 | **⏱ Fortsätt**-pillar visade i Discover (från Fas 2) | ☐ |

## Fas 4 — REMOTE 2.0
| # | Funktion | Status |
|---|----------|--------|
| 4.1 | **Volymslider** + EPG now/next + progress i `/now` | ☐ |
| 4.2 | Nya kommandon: `ambient`, `roulette`, `sleep:<min>`, `vol:<n>`, `resume` | ☐ |
| 4.3 | Uppdaterad `/api`-dokumentation | ☐ |

## Fas 5 — DATAHYGIEN & POLISH
| # | Funktion | Status |
|---|----------|--------|
| 5.1 | **Kanal-dedup** i health-panelen (ta bort exakta dubbletter per namn+URL) | ☐ |
| 5.2 | **Crash-logg**-knapp i Settings/Health | ☐ |
| 5.3 | Klaviatursgenvägar uppdaterade (Ctrl+N, sleep, roulette) + hjälptext | ☐ |

## Fas 6 — LEVERANS
| # | Funktion | Status |
|---|----------|--------|
| 6.1 | Full `py_compile` + offscreen GUI-smoke | ☐ |
| 6.2 | Live-källkontroll (Archive.org + EPG) | ☐ |
| 6.3 | Docs: `DISCOVER_AND_THEME.md`, `IPTV_PRO_README.md`, `MEGA_PLAN_V2.md` | ☐ |

---

## Designprinciper (gäller hela planen)
- **Auktoriserat ONLY** — TMDB = metadata/trailer/lagliga länkar, aldrig playback-URL.
- **Befintlig spelare & fönster** — vi bygger vidare, byter inte ut.
- **Allt lokalt** — credentials/config/crash-logg stannar på datorn.
- **Non-blocking** — nätverk/DB i trådar eller korta transaktioner.
- **Tema-styrt** — nya widgets använder `theme.palette()` / `build_stylesheet()`.
- **Verifiera varje fas** — `py_compile` + offscreen smoke innan nästa fas.

## Nya filer
- `error_guard.py`, `ambient.py`

## Ändrade filer
- `gui_complete.py`, `player.py`, `remote_server.py`, `settings_dialog.py`,
  `database.py`, `media_catalog/service.py`, docs
