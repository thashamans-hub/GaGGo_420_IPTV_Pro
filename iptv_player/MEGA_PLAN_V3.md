# 🚀 GaGGo 420 IPTV Pro — MEGA PLAN V3: "NEXT LEVEL III"

> Agentens egen kodanalys efter V2. Allt bygger vidare på befintlig spelare/fönster.
> **Endast auktoriserade källor**: egna filer, public domain, TMDB-metadata, egen Xtream.
> Ingen crawler, ingen HTML/m3u8-höstning, inga hårdkodade credentials.

---

## 🔍 Analys (agenten läste koden igen)

| # | Fynd | Konsekvens | Fas |
|---|------|-----------|-----|
| C1 | V2 Fas 3–6 ej klart: genre-tags i `MediaItem` visas aldrig, Details saknar liknande titlar, Remote 2.0 saknar volymslider/progress i `/now` | Halvfärdig upplevelse | 0 |
| C2 | `player.py` sparar inte volym/hastighet/EQ/aspect/audiodevice — allt nollställs vid omstart | Pro-inställningar glöms | 1 |
| C3 | `Continue Watching` bygger bara på `watch_history`, inte på de nya `playback_positions` | Inga riktiga progresspillar | 1 |
| C4 | `XtreamProvider` är ren scaffold trots att UI:t samlar in credentials (egentlig, auktoriserad källa) | Paid IPTV ger noll träffar | 2 |
| C5 | `media_catalog.json`/`sources` importeras aldrig; `cache_ttl_hours`, `enabled`, `watch_region` ignoreras | Dokumenterad config är död | 2 |
| C6 | `models.from_row()` validerar inte enums; `to_channel()` saknar `id` → dead_url/failover fungerar inte för lokala objekt | Kraschrisk + utebliven failover | 3 |
| C7 | `service.refresh()` raderar LOCAL/ARCHIVE *före* providerkörning → dataförlust vid lås/fel | Katalog kan tömmas | 3 |
| C8 | `ArchiveOrgProvider` ignorerar `kind` och märker egna lokalimporterade filer som public domain | Felaktig filtrering/info | 3 |
| C9 | VLC-hälsokontrollen svartlistar URL:er vid `Opening`/långsam start utan retry/generation-guard | Falska blacklists | 3 |
| C10 | `settings_dialog.py`: Återställ standard fungerar inte, WAL-ignorant backup/restore, felaktigt "endast lokalt"-påstående, ingen crash-logg-knapp | Förlitande på fel data | 4 |

---

## Fas 0 — SLUTFÖR V2 (kvarvarande)
| # | Funktion | Status |
|---|----------|--------|
| 0.1 | Genre-chips i Discover (filtrera `MediaItem.tags`) | ✅ |
| 0.2 | "Liknande titlar" i Details (TMDB recommendations, metadata only) | ✅ |
| 0.3 | ⏱ Fortsätt-pillar i Discover + riktig progress i Continue Watching | ✅ |
| 0.4 | Remote 2.0 HTML: volymslider + EPG + progress i `/now` | ✅ |
| 0.5 | Uppdaterad hjälptext (Ctrl+N, sleep, roulette, vol) | ✅ |

## Fas 1 — PLAYER INTELLIGENCE
| # | Funktion | Status |
|---|----------|--------|
| 1.1 | **Settings persistence**: volym, hastighet, aspect, EQ-preset, ljudenhet, mute → QSettings, återställs vid start | ✅ |
| 1.2 | **Audio-device-felhantering** + spara valt device | ✅ |
| 1.3 | **Video FX/EQ även på split_player** (Multi-View) | ✅ |

## Fas 2 — AUTHORISED SOURCE DEPTH
| # | Funktion | Status |
|---|----------|--------|
| 2.1 | **XtreamProvider** via officiell `/player_api.php` (VOD + serier) — endast användarens egna credentials, aldrig loggade | ✅ |
| 2.2 | Importera `sources` från `media_catalog.json` + respektera `enabled`/`cache_ttl_hours` | ✅ |
| 2.3 | **watch_region** från Settings → TMDB watch-links (SE fungerar) | ✅ |
| 2.4 | TMDB-nyckel från Settings gäller direkt (provider-invalidering) | ✅ |

## Fas 3 — RESILIENS
| # | Funktion | Status |
|---|----------|--------|
| 3.1 | `models.py`: robust `from_row()`, `to_channel()` med `id`, source_type som str | ✅ |
| 3.2 | `service.refresh()`: rensa LOCAL/ARCHIVE **efter** lyckad providerkörning | ✅ |
| 3.3 | `providers.py`: respektera `kind`, avvisa directories, skydda mot felkällor | ✅ |
| 3.4 | `player.py`: generation-guard + retry på VLC-hälsa (inga falska blacklists) | ✅ |
| 3.5 | Begränsa `search_online`-tillväxt (behåll senaste N) | ✅ |

## Fas 4 — DATAHYGIEN & POLISH
| # | Funktion | Status |
|---|----------|--------|
| 4.1 | Kanal-dedup i health-panelen | ✅ |
| 4.2 | Crash-logg-knapp i Settings/Health | ✅ |
| 4.3 | WAL-säker backup/restore + ZIP-gräns + DB-header-validering | ✅ |
| 4.4 | "Återställ standard" fungerar på riktigt | ✅ |
| 4.5 | Korrekt text om fjärrserver + PIN-fält | ✅ |

## Fas 5 — LEVERANS
| # | Funktion | Status |
|---|----------|--------|
| 5.1 | Full `py_compile` + offscreen GUI-smoke | ✅ |
| 5.2 | Live-källkontroll (Archive.org + EPG) | ✅ |
| 5.3 | Docs uppdaterade + synk till E:\hmm | ✅ |

---

## ✅ Verifiering (utförd 2026-11-23)
- `py_compile`: 15 root-moduler + 6 `media_catalog`-moduler = **21/21 OK**
- Offscreen GUI-smoke: **29/29 PASS** (konstruktion, tabs, genre-chips, ambient,
  resume, genre, continue-watching, remote-state/cache, sleep, roulette, tema,
  FX/EQ på båda spelare, SettingsDialog, Remote-HTML, error-guard)
- Live: Archive.org advancedsearch → 116 träffar; EPGshare XMLTV HEAD → HTTP 200
- Alla ändringar **ej committade** (enligt instruktion)

## Designprinciper
- Auktoriserat ONLY. TMDB = metadata/trailer/lagliga länkar, aldrig playback-URL.
- Befintlig spelare & fönster — vi bygger vidare.
- Allt lokalt — credentials/config/crash-logg stannar på datorn.
- Non-blocking — nätverk/DB i trådar eller korta transaktioner.
- Tema-styrt — nya widgets använder `theme.palette()`.
- Verifiera varje fas — `py_compile` + offscreen smoke.
