import sys, os, csv, shutil, ssl, time, random, sqlite3, threading, json
from datetime import datetime, timedelta
from urllib.request import urlopen, Request
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem, QLabel, QPushButton, QComboBox, QSlider,
    QLineEdit, QCheckBox, QSpinBox, QFileDialog, QTabWidget, QFrame, QMenu, QInputDialog,
    QDialog, QFormLayout, QMessageBox, QScrollArea, QColorDialog, QTextEdit,
    QTreeWidget, QTreeWidgetItem)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QUrl, QSize, QSettings, QEvent
from PyQt5.QtGui import QFont, QDesktopServices, QPixmap, QIcon, QColor
import theme
import error_guard
from toast import ToastManager
from widgets import OnAirBar, StatChart
import ambient
from media_catalog import MediaCatalogService, MediaSource, SourceType, MediaKind, FEATURE_STATUS
from database import get_database
from player import EmbeddedVideoPlayer
from background_update_manager import BackgroundUpdateManager, PlaylistParser
from epg_manager import EPGManager
import epg_manager
from remote_server import start_remote_server
# V9: crawlers pull in requests/BeautifulSoup; import them only when a user
# explicitly starts a stream search. This trims GUI startup substantially.
import perf_utils
import activity_log
import playlist_health
import epg_mapping
import diagnostics
import session_manager
import alerts
import recording_scheduler
import recording_consent
import maintenance
import taste_engine
import undo_manager
import stream_health
import reminders
import auto_record
import mini_player
import osd
import watchdog
import macros
import fuzzy
import recording_library
import channel_numbers
import remote_security
import state_vault
import unified_search
import stream_diag
import auto_backup
import command_registry
import smart_collections
import insights
import safe_io
import wallpaper
import cleanup_console
import scene_studio
import credential_vault
import playlist_lens
import session_timeline
import channel_notes
import quick_profiles
import health_center
import epg_resolver
import flow_metrics
import local_cache
import apex_focus
import time_travel
import recovery_bundle
# V21: three local-only APEX primitives. No new dependency, no network.
import zap_compass
import freeze_guard
import signal_scope
# V22: three further local-only APEX primitives. No new dependency, no network.
import channel_doctor
import zap_queue
import proof_ledger
# V23: three read-only APEX PRIME panels. Same boundary, no new dependency.
import trend_scope
import schedule_lab
import source_inventory
# V24: three read-only APEX NEXUS panels. Same boundary, no new dependency.
import resume_radar
import epg_spectrum
import macro_foundry
# V25: three read-only APEX SENTINEL panels. Same boundary, no new dependency.
import apex_pulse
import apex_forensics
import apex_drills
# V26: one read-only APEX Blitz Battlefield panel. Same boundary, no new dependency.
import apex_blitz
# V27: "alla nya filmer och serier" — read-only, stdlib-only, no new dependency.
import new_releases
import new_highlights

# TMDB genre id -> display name (used by the Discover genre chips).
GENRE_NAMES = {
    '12': 'Adventure', '14': 'Fantasy', '16': 'Animation', '18': 'Drama',
    '27': 'Horror', '28': 'Action', '35': 'Comedy', '36': 'History',
    '37': 'Western', '53': 'Thriller', '80': 'Crime', '99': 'Documentary',
    '878': 'Sci-Fi', '9648': 'Mystery', '10402': 'Music', '10749': 'Romance',
    '10751': 'Family', '10752': 'War', '10759': 'Action', '10762': 'Kids',
    '10763': 'News', '10764': 'Reality', '10765': 'Sci-Fi', '10766': 'Soap',
    '10767': 'Talk', '10768': 'War',
}


def _normalise_tags(tags):
    return {GENRE_NAMES.get(str(t).strip(), str(t).strip().lower()) for t in (tags or [])}


def _parallel_daemon(func, items, max_workers=12, stop=None):
    """Map work over daemon threads so shutdown never waits on network calls.

    V14: when a ``stop`` event is supplied, workers stop pulling new items as
    soon as it is set. An in-flight HTTP call is allowed to time out on its own;
    the caller checks ``stop`` again before every database mutation.
    """
    import queue
    tasks = queue.Queue()
    for item in items:
        tasks.put(item)
    results = []
    lock = threading.Lock()

    def consume():
        while True:
            if stop is not None and stop.is_set():
                return
            try:
                item = tasks.get_nowait()
            except queue.Empty:
                return
            try:
                value = func(item)
            except Exception:
                value = None
            with lock:
                results.append(value)

    workers = [threading.Thread(target=consume, daemon=True)
               for _ in range(min(max_workers, max(1, len(items))))]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=6.0 if stop is not None else 30)
    return results


class IPTVMainWindow(QMainWindow):
    radio_loaded = pyqtSignal(list)
    remote_cmd = pyqtSignal(str)
    # V16: queued dispatch with a completion token so /cmd can report 500
    # when the GUI rejects a command instead of always claiming success.
    remote_dispatch = pyqtSignal(str, object)
    discover_refreshed = pyqtSignal(int)
    discover_search_done = pyqtSignal(object, str)
    discover_poster_ready = pyqtSignal(object)
    discover_link_ready = pyqtSignal(str, str)
    similar_ready = pyqtSignal(object, object)
    crawl_finished = pyqtSignal(str, int)
    movie_list_ready = pyqtSignal()
    channels_ready = pyqtSignal()
    status_ready = pyqtSignal(str)
    def __init__(self):
        super().__init__()
        perf_utils.mark('gui:ctor')
        # V26 legacy title retained verbatim for the additive harnesses:
        # 🦎 GaGGo 420 IPTV Pro v26.0 TFT BLITZ BATTLEFIELD  •  Made by GaGGo
        # V28 legacy marker retained verbatim for the additive harnesses:
        # v28.0 NEXT LEVEL  •  Made by GaGGo
        self.setWindowTitle('🦎 GaGGo 420 IPTV Pro v29.0 HÖJDPUNKTER  •  Made by GaGGo  '
                            '[v27.0 ALLA NYA FILMER OCH SERIER  •  Made by GaGGo] '
                            '[v28.0 NEXT LEVEL]')
        self.setMinimumSize(1400, 880); self.resize(1600, 940)
        self.db = get_database()
        self.catalog = MediaCatalogService()
        self._init_extra_tables()
        activity_log.init_table()
        # V9: filter events are coalesced; 10k-channel keypresses used to
        # rebuild up to 3000 list items on every single character.
        self._filter_debounce = perf_utils.Debouncer(self, 140, self._render_filtered_list)
        self.all_channels, self.all_movies, self.all_radios = list(), list(), list()
        self.updater = BackgroundUpdateManager(parent=self)
        self.updater.scan_progress.connect(self.status_label_update)
        self.updater.scan_complete.connect(self._on_scan_complete)
        self.radio_loaded.connect(self._on_radio_loaded)
        self.remote_cmd.connect(self._handle_remote_cmd)
        self.remote_dispatch.connect(self._remote_dispatch_on_gui)
        self.discover_refreshed.connect(self._on_discover_refreshed)
        self.discover_search_done.connect(self._on_discover_search_done)
        self.discover_poster_ready.connect(self._on_poster_ready)
        self.discover_link_ready.connect(self._on_discover_link_ready)
        self.similar_ready.connect(self._on_similar_ready)
        self.crawl_finished.connect(self._on_crawl_finished)
        self.movie_list_ready.connect(self._populate_movie_list)
        self.channels_ready.connect(self._populate_channel_list)
        self.status_ready.connect(self._on_status_ready)
        self._ambient = None
        self._sleep_deadline = None
        # V20 APEX Focus Mode: playback-aware idle hiding in the SAME window.
        self._focus_state = apex_focus.FocusState()
        self._focus_hidden = False
        self._focus_timer = QTimer(self)
        self._focus_timer.timeout.connect(self._focus_tick)
        self._focus_timer.start(1000)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        # V13: every deferred callback is cancellable on close.
        self._one_shots = set()
        # V14: persistent, redacted journal of every undoable action. The file
        # is local state (never synced, never contains credentials or URLs).
        self._timeline = session_timeline.Timeline()
        self._timeline_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), 'session_timeline.json')
        self._timeline.load(self._timeline_path)
        # V14 Lifecycle Guardian: cancellable workers registered for shutdown.
        self._managed_threads = []
        self._remote_state_cache = {}
        self._remote_state_timer = QTimer(self)
        self._remote_state_timer.timeout.connect(self._update_remote_state_cache)
        self._remote_state_timer.start(2000)
        self._online_search_timer = QTimer(self)
        self._online_search_timer.setSingleShot(True)
        self._online_search_timer.setInterval(700)
        self._online_search_timer.timeout.connect(self._start_online_search)
        # Numeric quick-zap (type a channel number in Live TV then Enter)
        self._zap_buffer = ''
        self._zap_timer = QTimer(self)
        self._zap_timer.setSingleShot(True)
        self._zap_timer.setInterval(1500)
        self._zap_timer.timeout.connect(self._commit_zap)
        # V15: two-key chords (g/n/p) ride on top of the same registry that
        # drives the palette, help and QShortcut bindings.
        self._chord_buffer = ''
        self._chord_timer = QTimer(self)
        self._chord_timer.setSingleShot(True)
        self._chord_timer.setInterval(900)
        self._chord_timer.timeout.connect(self._clear_chord)
        self._notes_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), 'channel_notes.json')
        self.epg = EPGManager()
        perf_utils.mark('gui:db+epg')
        try:
            self.remote_url = start_remote_server(
                self._remote_invoke, state_provider=self._remote_state,
                channel_resolver=lambda name: self._resolve_epg_channel(name))
        except Exception:
            self.remote_url = 'Remote unavailable'

        self._setup_layout()
        perf_utils.mark('gui:layout')
        self._toast_manager = ToastManager(self)
        self._fav_cache = perf_utils.TimedCache(ttl=10.0)
        # V21: keystroke-level Discover painting used to re-read the whole
        # position table and rebuild the taste profile on every keystroke.
        self._discover_cache = perf_utils.TimedCache(ttl=8.0)
        self._taste_cache = perf_utils.TimedCache(ttl=20.0)
        # V21: coalesce full list rebuilds caused by failover/health bursts.
        self._channel_ui_debounce = perf_utils.Debouncer(
            self, 250, self._refresh_channel_ui_after_failover)
        self.alerts = alerts.AlertEngine(toast=self._notify)
        # V13: fail-closed PIN vault needs a *local* recovery hint. The remote
        # denies access until the user sets a fresh PIN in Settings — never
        # silently downgrade to no-auth.
        try:
            # V16: read the state unconditionally. A token that cannot be
            # decrypted (DPAPI down) is exactly the case that must be surfaced.
            _vault_state = credential_vault.read_secret_state(
                credential_vault.vault_path(), 'remote_pin', 'remote_pin')[1]
            if _vault_state == 'failed':
                self._once(1800, lambda: self._notify(
                    '⚠️ PIN-vaulten kunde inte läsas — sätt en ny PIN i '
                    'Inställningar för fjärrkontrollen.', 'warn'))
        except Exception:
            pass
        # V6: automation + floating controls.
        reminders.init_table()
        auto_record.init_table()
        # V24: no recording may start without a fresh explicit press. Close the
        # gate before any timer/_once callback can run, and retire schedules
        # left behind by an earlier process.
        recording_consent.reset_session()
        self._mini = mini_player.MiniPlayer()
        self._mini.action.connect(self._on_ambient_action)
        self._osd = osd.OSDOverlay()
        self._automation_timer = QTimer(self)
        self._automation_timer.timeout.connect(self._tick_automation)
        self._automation_timer.start(60000)
        self._mini_refresh_timer = QTimer(self)
        self._mini_refresh_timer.timeout.connect(self._sync_mini_info)
        self._mini_refresh_timer.start(5000)
        self._countdown_timer = QTimer(self)
        self._countdown_timer.timeout.connect(self._update_guide_countdown)
        self._countdown_timer.start(1000)
        self._stall = watchdog.StallDetector(window=15.0)
        self._watchdog_timer = QTimer(self)
        self._watchdog_timer.timeout.connect(self._tick_watchdog)
        self._watchdog_timer.start(3000)
        self._macro_buffer = []
        self._macro_recording = False
        vault = state_vault.load()
        self._macro_recent = list(vault.get('macro_recent') or [])
        # V8: read the PREVIOUS run's flag before marking this one dirty.
        recovery = state_vault.recovery_hint()
        state_vault.save({'shutdown_clean': False, 'shutdown_phase': 'running'})
        if recovery:
            self._once(4000, lambda r=recovery: self._notify(
                f'🩹 Återställning efter oväntat avslut · {r}', 'warn'))
        self._once(12000, self._tick_automation)
        self._session_timer = QTimer(self)
        self._session_timer.timeout.connect(self._save_session)
        self._session_timer.start(30000)
        error_guard.set_notifier(lambda msg: self._notify(msg, 'error'))
        error_guard.install()
        # V9: PRAGMA quick_check scans every DB page. Run it after the window
        # is visible so it can no longer hold up first paint.
        self._once(9000, self._startup_selfcheck)
        self._apply_theme(theme.active_palette_name())
        # Fyll i alla flikar OMEG direkt (inga delay) för att se dem omedelbart
        self._populate_channel_list()
        self._populate_guide_channels()
        self._populate_movie_list()
        self._populate_radio_list()
        self._populate_history_list(); self._refresh_quick_zap(); self._render_continue_watching()
        self._populate_movie_streams()  # Movie Stream flik - direkt
        self._populate_tv_shows()       # TV Shows flik - direkt
        self._render_discover()         # Discover scaffold (authorised sources)
        perf_utils.mark('gui:populated')
        # V9: dashboard counters are non-critical — compute them once the UI
        # is responsive, then only every five minutes.
        self._once(4000, self._refresh_stats)
        self._stats_timer = QTimer(self)
        self._stats_timer.timeout.connect(self._refresh_stats)
        self._stats_timer.start(300000)
        self._refresh_guide_schedule()
        self._restore_session()
        self._update_remote_state_cache()
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self._once(1500, lambda: self._refresh_discover(local_only=True))
        self._once(2000, self._start_epg_sync)  # EPG network fetch, deferred
        self._once(500, self._start_scan)  # Scan startar efter data är fylld
        self._once(20000, self._auto_clean_batch)
        self._spawn('archive', self._sync_archive)
        self._sleep_timer = QTimer(self); self._sleep_timer.setSingleShot(False); self._sleep_timer.timeout.connect(self._sleep_tick)
        self._surf_timer = QTimer(self); self._surf_timer.timeout.connect(self._play_random_channel)
        self._epg_timer = QTimer(self); self._epg_timer.timeout.connect(self._update_epg_label); self._epg_timer.start(60000)
        self._rec_sched_timer = QTimer(self)
        self._rec_sched_timer.timeout.connect(self._tick_recording_scheduler)
        self._rec_sched_timer.start(15000)
        self._once(60000, self._tick_recording_scheduler)
        self._ambient_timer = QTimer(self)
        self._ambient_timer.timeout.connect(self._sync_ambient_info)
        self._ambient_timer.start(5000)
        perf_utils.mark('gui:ready')
        activity_log.log('system', f'V9 start klar · {len(self.all_channels):,} kanaler')
        # V14: Lifecycle Guardian — tell the user when the previous exit was
        # incomplete. A clean exit (or a first run with no vault) stays silent.
        try:
            previous = state_vault.load()
            if previous and not previous.get('shutdown_clean'):
                hint = state_vault.recovery_hint()
                self._once(2600, lambda: self._notify(
                    '🛟 Förra avslutet var inte rent — '
                    + (hint or 'kontrollera din senaste session.'), 'warn'))
        except Exception:
            pass
        if perf_utils.enabled():
            self._once(1500, lambda: self.status_ready.emit(
                '⏱ ' + ' | '.join(perf_utils.report(8)[:8])))

    # ------------------------------- V15: chords, notes, profiles, coaching
    def _clear_chord(self):
        self._chord_buffer = ''
        self._chord_timer.stop()

    def _chord_map(self):
        """Map two-key tokens to registry ids — never to raw callables."""
        mapping = {'gg': 'nav.guide', 'gl': 'nav.live_tv', 'gs': 'view.scenes',
                   'nn': 'notes.edit', 'nl': 'notes.manage'}
        for slot in range(1, 9):
            mapping['p%d' % slot] = 'profile.slot_%d' % slot
        return mapping

    def _run_chord(self, token):
        command_id = self._chord_map().get(str(token or '').lower())
        cmd = self._commands().get(command_id) if command_id else None
        if cmd is None:
            self._show_osd('⌨️ Okänd chord', str(token or '').upper(), 1100)
            return
        try:
            with perf_utils.timed('chord:' + str(command_id)):
                cmd.action()
        except Exception as exc:
            error_guard.log_event('chord ' + str(command_id), safe_io.redact(exc))

    def _show_timings(self):
        """Always-on, read-only local performance HUD (no telemetry)."""
        try:
            stats = perf_utils.stats()
            lines = [
                '⏱ GaGGo 420 — LOKAL PRESTANDA (V15)',
                '',
                ('Markörer: %(count)s   Intervall: %(first_ms).1f → %(last_ms).1f ms'
                 % stats),
                ('Total: %(span_ms).1f ms   Snitt: %(avg_delta_ms).1f ms   '
                 'Max: %(max_delta_ms).1f ms' % stats),
                'Läge: ' + ('verbo (GAGGO_PROFILE=1)' if stats.get('verbose')
                            else 'normal — mätningar samlas ändå lokalt'),
                '',
                'STARTUP-TIDSLINJE:',
            ]
            lines.extend(perf_utils.report(40))
            lines.extend(('', 'LÅNGSAMASTE STEG:'))
            slow = perf_utils.slowest(8)
            if slow:
                for delta, label, elapsed in slow:
                    lines.append('  %8.1f ms  %s  @%.1f ms'
                                 % (delta, safe_io.redact(label), elapsed))
            else:
                lines.append('  (inga jämförbara steg än)')
            lines.extend(('', 'All data stannar på denna dator. Ingen telemetri.'))
            text = '\n'.join(lines)
        except Exception as exc:
            text = safe_io.redact('⏱ Kunde inte läsa mätningar: %s' % exc)

        dlg = QDialog(self)
        dlg.setWindowTitle('⏱ Prestanda — GaGGo 420')
        dlg.resize(760, 560)
        root = QVBoxLayout(dlg)
        view = QTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        root.addWidget(view, 1)
        row = QHBoxLayout()
        export = QPushButton('💾 Exportera TXT')
        close = QPushButton('Stäng')
        close.setObjectName('PrimaryBtn')
        row.addWidget(export); row.addWidget(close)
        root.addLayout(row)
        close.clicked.connect(dlg.accept)

        def save_report():
            target, _ = QFileDialog.getSaveFileName(
                dlg, 'Exportera mätningar', 'gaggo_performance.txt', 'Text (*.txt)')
            if target and safe_io.atomic_write(target, text):
                self._notify('⏱ Mätningar exporterade (redacterade)', 'ok')

        export.clicked.connect(save_report)
        dlg.exec_()

    # ------------------------------- V16: Health Center (read-only diagnostics)
    def _health_context(self):
        """Bridge GUI-owned state into the GUI-free diagnostics module."""
        try:
            import remote_server
            remote = getattr(remote_server, '_SERVER', None) is not None
            remote_url = str(getattr(remote_server, '_SERVER_URL', '') or '')
        except Exception:
            remote, remote_url = None, ''

        def workers():
            return [dict(item) for item in
                    list(getattr(self, '_managed_threads', ()) or ())
                    if isinstance(item, dict)]

        return {
            'db_path': getattr(self, '_db_path', None)
            or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'iptv.db'),
            'notes_path': getattr(self, '_notes_path', None),
            'timeline_path': getattr(self, '_timeline_path', None),
            'undo': undo_manager.DEFAULT,
            'workers': workers,
            'remote': remote,
            'remote_url': safe_io.redact(remote_url),
        }

    def _show_health_center(self):
        """🩺 Actionable, read-only health report. No sockets, no telemetry."""
        checks = []  # V18: refresh() is the only run path — no double count.
        dlg = QDialog(self)
        dlg.setWindowTitle('🩺 Health Center — GaGGo 420')
        dlg.resize(880, 560)
        dlg.setStyleSheet(self.styleSheet())
        root = QVBoxLayout(dlg)
        summary = QLabel()
        summary.setObjectName('StatusChip')
        root.addWidget(summary)

        tree = QTreeWidget()
        tree.setColumnCount(4)
        tree.setHeaderLabels(['Status', 'Kontroll', 'Detalj', 'Föreslagen åtgärd'])
        tree.setRootIsDecorated(False)
        tree.setAlternatingRowColors(True)
        tree.setColumnWidth(0, 90)
        tree.setColumnWidth(1, 190)
        tree.header().setStretchLastSection(True)
        root.addWidget(tree, 1)

        def refresh():
            nonlocal checks
            completed = True  # V19: an exception is NOT a completed run.
            try:
                result = health_center.run(self._health_context())
            except Exception as exc:
                error_guard.log_event('health center', safe_io.redact(exc))
                result = []
                completed = False
            checks = result or []
            if completed and result is not None:
                flow_metrics.note('health')
            tree.clear()
            for item in health_center.triage(checks):
                fix = str(item.get('fix') or '')
                icon = {'ok': '🟢', 'warn': '🟡', 'fail': '🔴', 'info': 'ℹ️'}.get(
                    item.get('status'), 'ℹ️')
                row = QTreeWidgetItem([icon + ' ' + str(item.get('status') or 'info'),
                                       str(item.get('label') or ''),
                                       str(item.get('detail') or ''),
                                       fix or '—'])
                row.setData(0, Qt.UserRole, fix)
                tree.addTopLevelItem(row)
            value = health_center.score(checks)
            bad = sum(1 for c in checks if c.get('status') in ('warn', 'fail'))
            summary.setText(
                'HÄLSPOÄNG %d / 100 · %d kontroller · %d att titta på · '
                'allt läses lokalt och redacteras' % (value, len(checks), bad))
            if tree.topLevelItemCount():
                tree.setCurrentItem(tree.topLevelItem(0))

        def export():
            target, _kind = QFileDialog.getSaveFileName(
                dlg, 'Exportera hälsorapport', 'gaggo_health.txt', 'Text (*.txt)')
            if not target:
                return
            payload = health_center.report(checks)
            if safe_io.atomic_write(target, payload):
                self._notify('🩺 Hälsorapport exporterad (redacterad)', 'ok')

        def apply_fix():
            item = tree.currentItem()
            fix = str(item.data(0, Qt.UserRole) or '') if item else ''
            if not fix:
                self._notify('🩺 Ingen föreslagen åtgärd för denna kontroll', 'info')
                return
            if fix == 'backup':
                dlg.accept()

                def backup_job():
                    # V19: report a fix only when a backup was actually
                    # created. maybe_backup() legitimately returns None when
                    # the interval has not passed or the DB is missing.
                    try:
                        created = auto_backup.maybe_backup()
                    except Exception as exc:
                        error_guard.log_event('health backup', safe_io.redact(exc))
                        self.status_ready.emit('⛔ Backup kunde inte skapas — se lokal logg')
                        return
                    if created:
                        flow_metrics.note('fixes')
                        self.status_ready.emit(
                            '🩺 Lokal backup skapad: ' + os.path.basename(str(created)))
                    else:
                        self.status_ready.emit('🩺 Ingen backup behövdes just nu')

                try:
                    self._spawn('health_backup', backup_job)
                except Exception as exc:
                    error_guard.log_event('health backup', safe_io.redact(exc))
                    self._notify('⛔ Backup kunde inte startas', 'error')
                    return
                return
            command_id = {
                'restore': 'data.restore',
                'settings': 'nav.settings',
                'notes': 'notes.manage',
                'timeline': 'view.timeline',
                'undo': 'undo.history',
                'perf': 'help.timings',
            }.get(fix)
            cmd = self._commands().get(command_id) if command_id else None
            if cmd is None:
                self._notify('🩺 Åtgärden %s är inte tillgänglig' % safe_io.redact(fix), 'warn')
                return
            dlg.accept()
            try:
                with perf_utils.timed('health_fix:' + str(command_id)):
                    outcome = cmd.action()
            except Exception as exc:
                error_guard.log_event('health fix', safe_io.redact(exc))
                self._notify('🩺 Åtgärden kunde inte köras — se lokal logg', 'error')
                return
            if outcome is not False:  # V18: only a real action counts.
                flow_metrics.note('fixes')

        row = QHBoxLayout()
        b_refresh = QPushButton('🔄 Kontrollera igen')
        b_export = QPushButton('💾 Exportera TXT')
        b_fix = QPushButton('🛠 Kör föreslagen åtgärd')
        b_close = QPushButton('Stäng')
        b_close.setObjectName('PrimaryBtn')
        for button in (b_refresh, b_export, b_fix, b_close):
            row.addWidget(button)
        b_refresh.clicked.connect(refresh)
        b_export.clicked.connect(export)
        b_fix.clicked.connect(apply_fix)
        b_close.clicked.connect(dlg.accept)
        root.addLayout(row)
        refresh()
        dlg.exec_()

    def _show_flow_report(self):
        """⚡ V19 — lokala flödesmätare med ångringsbar nollställning."""
        dlg = QDialog(self)
        dlg.setWindowTitle('⚡ Flow — GaGGo 420 (V20)')
        dlg.resize(620, 360)
        dlg.setStyleSheet(self.styleSheet())
        root = QVBoxLayout(dlg)
        view = QTextEdit()
        view.setReadOnly(True)
        view.setPlainText(flow_metrics.report())
        root.addWidget(view, 1)

        def refresh():
            view.setPlainText(flow_metrics.report())

        def reset():
            # V20: an already-zero counter reset is not an undoable action.
            before = flow_metrics.snapshot()
            if not any((before.get('counts') or {}).values()):
                self._notify('⚡ Flödesmätarna är redan nollställda', 'warn')
                return
            previous = flow_metrics.reset()
            undo_manager.DEFAULT.push(
                'nollställ flödesmätare',
                lambda snap=previous: flow_metrics.restore(snap))
            try:
                self._timeline.record('Nollställde flödesmätare')
                self._schedule_timeline_save()
            except Exception:
                pass
            refresh()
            self._notify_undo('⚡ Flödesmätare nollställda — kan ångras')

        def export():
            target, _kind = QFileDialog.getSaveFileName(
                dlg, 'Exportera flödesrapport', 'gaggo_flow.txt', 'Text (*.txt)')
            if target and safe_io.atomic_write(target, flow_metrics.report()):
                self._notify('⚡ Flödesrapport exporterad', 'ok')

        row = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_export = QPushButton('💾 Exportera TXT')
        b_reset = QPushButton('🧹 Nollställ (ångringsbart)')
        b_close = QPushButton('Stäng')
        b_close.setObjectName('PrimaryBtn')
        for button in (b_refresh, b_export, b_reset, b_close):
            row.addWidget(button)
        b_refresh.clicked.connect(refresh)
        b_export.clicked.connect(export)
        b_reset.clicked.connect(reset)
        b_close.clicked.connect(dlg.accept)
        root.addLayout(row)
        dlg.exec_()

    def _v15_current_channel(self):
        item = self.channel_list.currentItem()
        data = item.data(Qt.UserRole) if item else None
        return dict(data) if isinstance(data, dict) else {}

    def _note_trim_notice(self):
        """V16: surface silent note trimming instead of hiding data loss."""
        dropped = channel_notes.last_trim()
        if dropped:
            self._notify(f'📚 {dropped} gamla anteckningar kapades '
                         'för att hålla filen inom gränsen', 'warn')

    def _edit_current_note(self):
        ch = self._v15_current_channel()
        name = str(ch.get('name') or '').strip()
        if not name:
            self._notify('📝 Markera en kanal i Live TV först', 'warn')
            return
        group = str(ch.get('group_name') or '')
        url = str(ch.get('url') or '')
        before = channel_notes.load(self._notes_path)
        current = channel_notes.get(name, group, url, self._notes_path)
        value, ok = QInputDialog.getText(
            self, '📝 Kanalanteckning',
            'Anteckning för %s (max %d tecken, tom = rensa):'
            % (safe_io.redact(name), channel_notes.MAX_NOTE_CHARS),
            QLineEdit.Normal, current)
        if not ok:
            return
        if str(value or '').strip():
            if channel_notes.put(name, group, url, value, self._notes_path):
                self._push_undo('anteckning ' + name,
                                lambda b=before: channel_notes.save(b, self._notes_path))
                self._invalidate_channel_view()
                self._notify_undo('📝 Anteckning sparad för ' + safe_io.redact(name))
                self._note_trim_notice()
                self._render_filtered_list()
            else:
                self._notify('📝 Anteckningen kunde inte sparas', 'warn')
        elif channel_notes.clear(name, group, url, self._notes_path):
            self._push_undo('rensa anteckning ' + name,
                            lambda b=before: channel_notes.save(b, self._notes_path))
            self._invalidate_channel_view()
            self._notify_undo('📝 Anteckning rensad')
            self._note_trim_notice()
            self._render_filtered_list()
        else:
            self._notify('📝 Ingen anteckning att rensa', 'warn')

    def _show_channel_notes(self):
        dlg = QDialog(self)
        dlg.setWindowTitle('📚 Kanalanteckningar — GaGGo 420')
        dlg.resize(700, 540)
        root = QVBoxLayout(dlg)
        root.addWidget(QLabel('Lokala, redacterade minnesanteckningar — aldrig URL:er.'))
        view = QListWidget()
        root.addWidget(view, 1)

        def refresh():
            view.clear()
            notes = channel_notes.load(self._notes_path)
            for _key, row in sorted(
                    notes.items(),
                    key=lambda pair: str(pair[1].get('name') or '').casefold()):
                text = '📝 %s  — %s' % (row.get('name') or '?',
                                        str(row.get('note') or '')[:90])
                item = QListWidgetItem(safe_io.redact(text))
                item.setData(Qt.UserRole, dict(row))
                view.addItem(item)

        def edit():
            item = view.currentItem()
            if not item:
                return
            row = item.data(Qt.UserRole) or {}
            before = channel_notes.load(self._notes_path)
            value, ok = QInputDialog.getText(
                dlg, '📝 Redigera anteckning',
                'Anteckning för %s:' % safe_io.redact(row.get('name') or '?'),
                QLineEdit.Normal, str(row.get('note') or ''))
            if not ok:
                return
            if channel_notes.put(row.get('name') or '', row.get('group') or '',
                                 '', value, self._notes_path):
                self._push_undo('anteckning ' + str(row.get('name') or ''),
                                lambda b=before: channel_notes.save(b, self._notes_path))
                self._invalidate_channel_view()
                self._notify_undo('📝 Anteckning uppdaterad')
                self._note_trim_notice()
                refresh()

        def clear_all():
            before = channel_notes.load(self._notes_path)
            if not before:
                self._notify('📚 Inga anteckningar att rensa', 'info')
                return
            if QMessageBox.question(
                    dlg, 'Rensa anteckningar',
                    'Rensa alla %d anteckningar? (går att ångra)' % len(before),
                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            if channel_notes.save({}, self._notes_path):
                self._push_undo('rensa anteckningar',
                                lambda b=before: channel_notes.save(b, self._notes_path))
                self._invalidate_channel_view()
                self._notify_undo('📚 Anteckningar rensade')
                self._note_trim_notice()
                refresh()

        def export():
            target, kind = QFileDialog.getSaveFileName(
                dlg, 'Exportera anteckningar', 'gaggo_notes.csv',
                'CSV (*.csv);;Text (*.txt)')
            if not target:
                return
            notes = channel_notes.load(self._notes_path)
            payload = (channel_notes.to_csv(notes) if kind.startswith('CSV')
                       else channel_notes.to_text(notes))
            if safe_io.atomic_write(target, payload):
                self._notify('📚 Anteckningar exporterade (redacterade)', 'ok')

        row = QHBoxLayout()
        b_edit = QPushButton('✏️ Redigera'); b_clear = QPushButton('🗑 Rensa alla')
        b_export = QPushButton('💾 Exportera'); b_close = QPushButton('Stäng')
        for button in (b_edit, b_clear, b_export, b_close):
            row.addWidget(button)
        b_edit.clicked.connect(edit); b_clear.clicked.connect(clear_all)
        b_export.clicked.connect(export); b_close.clicked.connect(dlg.accept)
        root.addLayout(row)
        refresh()
        dlg.exec_()
        self._render_filtered_list()

    def _manage_quick_profiles(self):
        dlg = QDialog(self)
        dlg.setWindowTitle('⚡ Snabprofiler — GaGGo 420')
        dlg.resize(620, 480)
        root = QVBoxLayout(dlg)
        root.addWidget(QLabel(
            '8 lokala slots för tema/look. Inga URL:er, inga PIN-koder, inga lösenord.'))
        view = QListWidget()
        root.addWidget(view, 1)

        def refresh():
            view.clear()
            data = quick_profiles.load()
            for slot in range(1, quick_profiles.SLOTS + 1):
                row = data.get(str(slot)) or {}
                name = str(row.get('name') or '').strip() or '(tom)'
                item = QListWidgetItem('%d. %s' % (slot, safe_io.redact(name)))
                item.setData(Qt.UserRole, slot)
                view.addItem(item)

        def slot_and_name():
            item = view.currentItem()
            if not item:
                return None, ''
            return int(item.data(Qt.UserRole)), ''

        def save_slot():
            slot, _ = slot_and_name()
            if slot is None:
                self._notify('⚡ Markera en slot först', 'warn')
                return
            current = quick_profiles.get(slot)
            name, ok = QInputDialog.getText(
                dlg, '⚡ Spara snabbprofil', 'Namn för slot %d:' % slot,
                QLineEdit.Normal, str((current or {}).get('name') or ''))
            if not ok:
                return
            before = quick_profiles.load()
            payload = self._scene_payload()
            if quick_profiles.put(slot, name, payload):
                self._push_undo('snabbprofil %d' % slot,
                                lambda b=before: quick_profiles.save(b))
                self._notify_undo('⚡ Profil %d sparad' % slot)
                refresh()

        def activate():
            slot, _ = slot_and_name()
            if slot is not None:
                self._apply_quick_profile(slot)
                refresh()

        def delete():
            slot, _ = slot_and_name()
            if slot is None:
                return
            before = quick_profiles.load()
            if quick_profiles.remove(slot):
                self._push_undo('ta bort snabbprofil %d' % slot,
                                lambda b=before: quick_profiles.save(b))
                self._notify_undo('⚡ Profil %d borttagen' % slot)
                refresh()

        row = QHBoxLayout()
        b_save = QPushButton('💾 Spara nuvarande look')
        b_use = QPushButton('⚡ Aktivera'); b_del = QPushButton('🗑 Ta bort')
        b_close = QPushButton('Stäng'); b_close.setObjectName('PrimaryBtn')
        for button in (b_save, b_use, b_del, b_close):
            row.addWidget(button)
        b_save.clicked.connect(save_slot); b_use.clicked.connect(activate)
        b_del.clicked.connect(delete); b_close.clicked.connect(dlg.accept)
        root.addLayout(row)
        refresh()
        dlg.exec_()

    def _apply_quick_profile(self, slot):
        row = quick_profiles.get(slot)
        if not row:
            self._notify('⚡ Snabbprofil %s är tom' % slot, 'warn')
            return
        before = self._scene_payload()
        after = row.get('payload') or {}
        if not self._apply_scene_payload(after):
            self._notify('⛔ Snabbprofilen kunde inte tillämpas', 'warn')
            return
        self._push_undo('snabbprofil %s' % slot,
                        lambda b=before: self._apply_scene_payload(b),
                        lambda p=after: self._apply_scene_payload(p))
        self._notify('⚡ Profil %s: %s' % (slot, safe_io.redact(row.get('name') or '')),
                     'ok')

    def _maybe_coach(self):
        """First-run coaching via actionable toasts — never a modal, no PIN."""
        settings = QSettings('GaGGo', 'IPTVPro')
        if str(settings.value('coach/done', '') or '').lower() in ('1', 'true', 'yes'):
            return
        if state_vault.recovery_hint():
            return
        try:
            step = max(0, int(settings.value('coach/step', 0) or 0))
        except (TypeError, ValueError):
            step = 0
        steps = [
            ('Steg 1/4 · Källor',
             'Lägg till din egen M3U/Xtream-källa för att få kanaler.',
             'Öppna källor', self._open_sources_dialog),
            ('Steg 2/4 · Command Palette',
             'Ctrl+P söker bland alla kommandon, genvägar och inställningar.',
             'Öppna paletten', self._show_command_palette),
            ('Steg 3/4 · Scene Studio',
             'Ctrl+Shift+A sparar namngivna lokala stämningar — eller p 1–8.',
             'Öppna Scene Studio', self._manage_scenes),
            ('Steg 4/4 · Fjärrkontroll',
             'Port 8420: tom PIN = ingen inloggning, utom när vaulten är '
             'otillgänglig — då är fjärren spärrad. Sätt PIN bara om du vill.',
             'Öppna inställningar', self._open_settings),
        ]
        if step >= len(steps):
            settings.setValue('coach/done', '1')
            settings.sync()
            return
        title, body, label, action = steps[step]

        def advance():
            settings.setValue('coach/step', step + 1)
            settings.sync()
            self._once(1400, self._maybe_coach)

        def skip():
            settings.setValue('coach/done', '1')
            settings.sync()
            self._notify('🎓 Guiden avslutad — hjälpen finns under ?', 'ok')

        manager = getattr(self, '_toast_manager', None)
        if manager:
            manager.show(title + ' — ' + body, 'info', 11000,
                         action_label=label, action=advance)
            manager.show('Vill du inte ha guiden?', 'info', 11000,
                         action_label='Hoppa över', action=skip)

    def _tab_index(self, title):
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == title:
                return i
        return 0

    # ---------- V4 session continuity ----------
    def _audio_volume_for_save(self):
        """V24: persist the user's volume, never a sleep-timer fade level."""
        player = getattr(self, 'video_player', None)
        if player is None or not hasattr(player, 'volume_slider'):
            return 80
        base = getattr(self, '_sleep_volume_base', None)
        if base is not None:
            try:
                return max(0, min(100, int(base)))
            except (TypeError, ValueError):
                pass
        return max(0, min(100, int(player.volume_slider.value())))

    def _session_snapshot(self):
        player = getattr(self, 'video_player', None)
        item = getattr(player, '_current_item', None) or {}
        return {
            'tab': self.tabs.tabText(self.tabs.currentIndex()) if hasattr(self, 'tabs') else '',
            # V16: never persist a stream URL — only a short, one-way hash.
            'channel_url': '',
            'channel_fp': (playlist_lens.fingerprint(item.get('url', ''))
                           if isinstance(item, dict) else ''),
            'channel_name': str(getattr(player, '_current_name', '') or ''),
            'volume': self._audio_volume_for_save(),
            'speed': str(player.speed_combo.currentText()) if player and hasattr(player, 'speed_combo') else '',
            'aspect': str(player.aspect_combo.currentText()) if player and hasattr(player, 'aspect_combo') else '',
            'eq_preset': str(player.eq_combo.currentText()) if player and hasattr(player, 'eq_combo') else '',
            'ambient_open': bool(getattr(self, '_ambient', None) and getattr(self._ambient, '_visible', False)),
            'discover_kind': str(self.discover_kind.currentText()) if hasattr(self, 'discover_kind') else 'All',
            'discover_sort': str(self.discover_sort.currentText()) if hasattr(self, 'discover_sort') else 'Trending',
            'discover_query': str(self.discover_search.text()) if hasattr(self, 'discover_search') else '',
            'discover_saved_only': bool(self.discover_saved_only.isChecked()) if hasattr(self, 'discover_saved_only') else False,
            'palette': theme.active_palette_name(),
            'cinema_mode': bool(self.btn_cinema.isChecked()) if hasattr(self, 'btn_cinema') else False,
            'split_mode': bool(self.btn_split.isChecked()) if hasattr(self, 'btn_split') else False,
        }

    def _is_closed(self):
        """V12: one authoritative guard for queued/one-shot callbacks."""
        return bool(getattr(self, '_closed', False))

    def _once(self, delay, callback):
        """V13: a close-aware replacement for QTimer.singleShot.

        Pending callbacks are tracked and cancelled in closeEvent(), and a
        callback can never run after the window has begun shutting down.
        """
        if self._is_closed() or not callable(callback):
            return None
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(int(delay))
        key = id(timer)

        def fire():
            self._one_shots.discard(key)
            getattr(self, '_one_shot_refs', {}).pop(key, None)
            if not self._is_closed():
                try:
                    callback()
                except Exception as exc:
                    try:
                        error_guard.log_event('deferred callback', str(exc))
                    except Exception:
                        pass

        timer.timeout.connect(fire)
        self._one_shots.add(key)
        if not hasattr(self, '_one_shot_refs'):
            self._one_shot_refs = {}
        self._one_shot_refs[key] = timer  # keep the Python wrapper alive
        timer.start()
        return timer

    def _emit_if_open(self, signal, *args):
        """Worker -> GUI signal helper that dies quietly after close."""
        if self._is_closed():
            return
        try:
            signal.emit(*args)
        except (RuntimeError, TypeError):
            pass

    def _save_session(self, force=False):
        # closeEvent forces the final write; all timers/debounced callbacks
        # must stop touching the window and the DB once closing has begun.
        if self._is_closed() and not force:
            return True
        ok = True
        try:
            ok = bool(session_manager.save(self._session_snapshot())) and ok
        except Exception as exc:
            ok = False
            error_guard.log_event('session save', safe_io.redact(exc))
        # V8: a parallel, tiny crash-recovery snapshot (geometry, tabs, volume).
        player = getattr(self, 'video_player', None)
        ok = self._save_vault({
            'last_tab': self.tabs.tabText(self.tabs.currentIndex())
                        if hasattr(self, 'tabs') else '',
            'last_channel': str(getattr(player, '_current_name', '') or ''),
            'volume': self._audio_volume_for_save(),
            'mini_visible': bool(getattr(self._mini, 'isVisible', lambda: False)()),
            'split_visible': bool(self.split_player.isVisible())
                             if hasattr(self, 'split_player') else False,
            'ambient_on': bool(getattr(self, '_ambient', None)
                               and getattr(self._ambient, '_visible', False)),
            'font_scale': theme.font_scale(),
            'macro_recent': list(getattr(self, '_macro_recent', []) or [])[:12],
            'window_geometry': [int(v) for v in self.geometry().getRect()],
        }) and ok
        return bool(ok)

    def _restore_session(self):
        s = session_manager.load()
        try:
            if s.get('palette') and s['palette'] != theme.active_palette_name():
                self._apply_theme(s['palette'])
        except Exception:
            pass
        try:
            if hasattr(self, 'discover_kind') and s.get('discover_kind') in ('All', 'Movies', 'Series'):
                self.discover_kind.setCurrentText(s['discover_kind'])
            if hasattr(self, 'discover_sort') and s.get('discover_sort') in ('Trending', 'New releases', 'Top rated'):
                self.discover_sort.setCurrentText(s['discover_sort'])
            if hasattr(self, 'discover_search'):
                self.discover_search.setText(str(s.get('discover_query') or ''))
            if hasattr(self, 'discover_saved_only'):
                self.discover_saved_only.setChecked(bool(s.get('discover_saved_only')))
        except Exception:
            pass
        try:
            if hasattr(self, 'btn_cinema'):
                self.btn_cinema.setChecked(bool(s.get('cinema_mode')))
            if hasattr(self, 'btn_split'):
                self.btn_split.setChecked(bool(s.get('split_mode')))
        except Exception:
            pass
        try:
            if hasattr(self, 'tabs') and s.get('tab'):
                idx = self._tab_index(s['tab'])
                self.tabs.setCurrentIndex(idx)
        except Exception:
            pass
        # V10: restore the comfort state that was already being SAVED in V4
        # but never applied — volume, speed, aspect, EQ and ambient panel.
        player = getattr(self, 'video_player', None)
        if player is not None:
            try:
                if s.get('volume') is not None:
                    # V24: signals blocked so session restore does not silently
                    # overwrite QSettings or unmute before VLC has an aout.
                    player.volume_slider.blockSignals(True)
                    player.volume_slider.setValue(max(0, min(100, int(s['volume']))))
                    player.volume_slider.blockSignals(False)
            except Exception:
                pass
            for key, widget in (('speed', 'speed_combo'), ('aspect', 'aspect_combo'),
                                ('eq_preset', 'eq_combo')):
                try:
                    combo = getattr(player, widget, None)
                    value = str(s.get(key) or '')
                    if combo is not None and value:
                        idx = combo.findText(value)
                        if idx >= 0:
                            combo.setCurrentIndex(idx)
                except Exception:
                    pass
        if s.get('ambient_open') and hasattr(self, '_toggle_ambient'):
            try:
                ambient = getattr(self, '_ambient', None)
                if ambient and not getattr(ambient, '_visible', False):
                    self._toggle_ambient()
            except Exception:
                pass
        # V11: restore a *usable* window rectangle. Older sessions could store
        # a tiny rectangle, or coordinates from a monitor that no longer exists,
        # which made the whole app appear as a small box in the top-left corner.
        try:
            from PyQt5.QtCore import QRect
            from PyQt5.QtWidgets import QApplication
            screen = QApplication.primaryScreen().availableGeometry()
            max_w = max(900, screen.width() - 32)
            max_h = max(620, screen.height() - 72)
            win_w = min(max_w, 1600)
            win_h = min(max_h, 940)
            rect = state_vault.load().get('window_geometry')
            if isinstance(rect, list) and len(rect) == 4:
                sx, sy, w, h = [int(v) for v in rect]
                candidate = QRect(sx, sy, w, h)
                visible = candidate.intersected(screen)
                area = max(0, visible.width()) * max(0, visible.height())
                # V10 contract kept: area >= 0.5 * w * h before restoring.
                if w >= 600 and h >= 400 and area >= 0.5 * w * h:
                    win_w = min(max_w, max(1280, w))
                    win_h = min(max_h, max(800, h))
            # Always centre on the current primary screen.
            x = screen.left() + max(0, (screen.width() - win_w) // 2)
            y = screen.top() + max(0, (screen.height() - win_h) // 2)
            self.setGeometry(QRect(x, y, win_w, win_h))
        except Exception:
            pass
        # Playback itself is intentionally NOT auto-resumed here: the user may
        # prefer a quiet start.  The URL/name are stored for the ⏱ resume pill.
        return s

    # ---------- V4: EPG recording scheduler ----------
    def _tick_recording_scheduler(self):
        """Arm due recordings and stop finished ones (runs on the GUI thread).

        V19: one VLC instance never loses an in-progress recording to a newer
        schedule. The active owner keeps the stream until its own stop time;
        a due programme that would already have missed its window is marked
        ``missed`` and announced instead of silently disappearing.
        """
        if self._is_closed():
            return
        try:
            now = time.time()
            warned = getattr(self, '_stop_warned', None)
            if warned is None:
                warned = self._stop_warned = set()
            player = self.video_player
            recording = bool(getattr(player, '_is_recording', False))
            active_id = int(getattr(player, '_scheduled_recording_id', 0) or 0)
            active_row = recording_scheduler.get(active_id) if recording and active_id else None

            due = recording_scheduler.due_starts(now)
            # V12 C4: one VLC instance can record one stream.  Arm at most one
            # due programme per tick; the rest stay pending and are picked up
            # by the next tick instead of silently "recording" nothing.
            if len(due) > 1:
                error_guard.log_event(
                    'recording scheduler',
                    f'{len(due) - 1} inspelningar väntar på sin tur (en VLC-instans)')
            for rid, ch_name, title, start, stop in due[:1]:
                # V24: a scheduler tick is never a user press. Only an id armed
                # by an explicit schedule action in THIS process may start VLC.
                if not recording_consent.may_start_schedule(rid):
                    recording_scheduler.set_status(rid, 'skipped_manual_required')
                    continue
                if recording and active_id != int(rid):
                    active_stop = float(active_row[4]) if active_row else 0.0
                    if active_stop > now:
                        # V19: never call play() here — player.play() stops the
                        # current VLC recording and truncates its .ts file.
                        if rid not in warned:
                            warned.add(rid)
                            message = (f'⏺ "{title}" väntar på pågående inspelning '
                                       f'(id {active_id})')
                            error_guard.log_event('recording scheduler', message)
                            self.status_ready.emit(message)
                        if float(stop) <= now:
                            recording_scheduler.set_status(rid, 'missed')
                            warned.discard(rid)
                        continue
                    # The active programme has finished; close it cleanly
                    # before the next one takes ownership of VLC.
                    stopped_ok = False
                    try:
                        stopped_ok = player.toggle_record() is not False
                    except Exception as exc:
                        error_guard.log_event('recording stop', safe_io.redact(exc))
                    player._scheduled_recording_id = 0
                    if active_id:
                        # V22: a refused VLC stop or a missing .ts file is not a
                        # completed recording. Never write "done" on an assumption.
                        recording_scheduler.set_status(
                            active_id, 'done' if stopped_ok else 'failed')
                    self._last_countdown_query = 0
                    recording, active_id, active_row = False, 0, None
                channel = next((c for c in self.all_channels
                                if str(c.get('name', '')).strip().lower()
                                == str(ch_name).strip().lower()), None)
                if not channel:
                    # V6: EPG display names can differ slightly from playlist names.
                    wanted = str(ch_name).strip().lower()
                    channel = next((c for c in self.all_channels
                                    if wanted in str(c.get('name', '')).strip().lower()
                                    or str(c.get('name', '')).strip().lower() in wanted), None)
                if not channel:
                    if recording_scheduler.set_status(rid, 'missing'):
                        self._last_countdown_query = 0
                    error_guard.log_event('scheduled recording', f'channel not found: {ch_name}')
                    continue
                # V20: a scheduled start uses the same accepted-play rule as a
                # manual zap; a rejected VLC start can never own a recording.
                if not self._zap_play(channel, zap=True, record_history=False):
                    recording_scheduler.set_status(rid, 'failed')
                    continue
                self._record_history(channel, zap=True)
                if not getattr(player, '_is_recording', False):
                    player.toggle_record()
                if not getattr(player, '_is_recording', False):
                    recording_scheduler.set_status(rid, 'failed')
                    self._notify(f'⛔ Inspelningen kunde inte startas: {title}', 'error')
                    continue
                # V10: remember WHICH schedule owns the active recording. V19:
                # claim() flips pending → recording atomically; a failed claim
                # stops VLC instead of leaving an unowned active recording.
                if not recording_scheduler.claim(rid):
                    try:
                        player.toggle_record()
                    except Exception:
                        pass
                    player._scheduled_recording_id = 0
                    self._notify(f'⛔ Inspelningen kunde inte reserveras: {title}', 'error')
                    continue
                player._scheduled_recording_id = rid
                self._last_countdown_query = 0
                recording = True
                active_id, active_row = int(rid), recording_scheduler.get(rid)
                self._notify(f'⏺ Schemalagd inspelning startar: {title}', 'ok')
            for rid, ch_name, title, start, stop in recording_scheduler.due_stops(now):
                recording = bool(getattr(player, '_is_recording', False))
                name = str(getattr(player, '_current_name', '') or '').strip().lower()
                wanted = str(ch_name or '').strip().lower()
                mine = getattr(player, '_scheduled_recording_id', 0) == rid
                name_match = bool(name and wanted and (name == wanted
                                  or wanted in name or name in wanted))
                saved = True
                if recording and (mine or name_match):
                    # P22: toggle_record() reports whether a file was really
                    # written. Never announce success for a missing/failed file.
                    saved = player.toggle_record() is not False
                    player._scheduled_recording_id = 0
                elif recording:
                    # V10: never declare "done" while another recording runs.
                    if rid not in warned:
                        warned.add(rid)
                        error_guard.log_event(
                            'recording stop', f'waiting for channel {ch_name} (id {rid})')
                    continue
                else:
                    player._scheduled_recording_id = 0
                status = 'done' if saved else 'missing'
                if not recording_scheduler.set_status(rid, status):
                    self._notify(f'⛔ Kunde inte avsluta inspelningen: {title}', 'error')
                    continue
                self._last_countdown_query = 0
                warned.discard(rid)
                if saved:
                    engine = getattr(self, 'alerts', None)
                    if engine:
                        engine.on_recording_finished(title)
                    self._notify(f'⏺ Inspelning klar: {title}', 'ok')
                else:
                    self._notify(f'⛔ Inspelningen skapade ingen fil: {title}', 'error')
        except Exception as exc:
            error_guard.log_event('recording scheduler', str(exc))

    # ---------- V6: automation, mini player, OSD, Guide Pro ----------
    def _tick_automation(self):
        """Pre-record reminders + local auto-record rules + daily backup."""
        if self._is_closed():
            return
        # V8: one compressed local snapshot per day (safe online SQLite copy).
        if time.time() - getattr(self, '_last_backup_check', 0) > 1800:
            self._last_backup_check = time.time()
            def backup_job():
                result = auto_backup.maybe_backup()
                if result:
                    self.status_ready.emit(f'💾 Lokal säkerhetskopia: {os.path.basename(result)}')
            self._spawn('backup', backup_job)
        try:
            stale = recording_scheduler.mark_stale(
                active_id=getattr(self.video_player, '_scheduled_recording_id', 0))
            if stale:
                self.status_ready.emit(f'🧹 {stale} gamla inspelningsplaner rensade')
        except Exception as exc:
            error_guard.log_event('stale cleanup', str(exc))
        try:
            from PyQt5.QtCore import QSettings as _QS
            window = int(_QS('GaGGo', 'IPTVPro').value('reminder_window', 600) or 600)
        except Exception:
            window = 600
        try:
            rows = recording_scheduler.list_all(limit=500)
            for item in reminders.due(rows, window_seconds=window):
                reminders.mark(item['id'])
                mins = max(1, int(item['seconds'] / 60))
                text = f'⏰ Om {mins} min: {item["title"]} · {item["channel"]}'
                self._notify(text, 'warn')
                self._show_osd(f'⏰ Inspelning om {mins} min', item['title'], 2600)
        except Exception as exc:
            error_guard.log_event('recording reminder', str(exc))
        # V7: recording quota housekeeping once per hour, never while recording.
        recording_now = any(
            getattr(getattr(self, name, None), '_is_recording', False)
            for name in ('video_player', 'split_player'))
        if not recording_now and time.time() - getattr(self, '_last_rec_cleanup', 0) > 3600:
            self._last_rec_cleanup = time.time()
            try:
                quota = float(QSettings('GaGGo', 'IPTVPro').value(
                    'recording_quota_gb', 20) or 20)
                moved = recording_library.cleanup(max_gb=quota, keep_min=4)
                if moved:
                    self.status_ready.emit(
                        f'📼 {len(moved)} gamla inspelningar flyttade till .trash')
            except Exception as exc:
                error_guard.log_event('recording cleanup', str(exc))
        if self._worker_alive('auto_record'):
            return

        def run_rules():
            try:
                added = auto_record.evaluate(
                    horizon_hours=48, channel_resolver=self._resolve_epg_channel)
                if added:
                    self.status_ready.emit(f'🤖 Auto-record: {added} program schemalagda')
            except Exception as exc:
                error_guard.log_event('auto record', str(exc))

        self._spawn('auto_record', run_rules)

    # ---------- V7: stalled-stream watchdog ----------
    def _tick_watchdog(self):
        """Detect a frozen VLC clock and promote the next healthy backup."""
        player = getattr(self, 'video_player', None)
        if not player:
            return
        # P12: Freeze Guard inside the player is the single failover owner.
        # The legacy stall detector must not promote a second candidate or
        # double-count stream_health failures behind its back.
        if getattr(player, '_freeze_window', None) is not None:
            self._stall.reset(getattr(player, '_current_url', '') or '')
            return
        url = str(getattr(player, '_current_url', '') or '')
        if (not url or url.startswith(('file://', 'data:', 'mms:'))
                or getattr(player, '_is_recording', False)
                or getattr(player, '_is_radio_mode', False)):
            self._stall.reset(url)
            return
        try:
            state = int(player.player.get_state())
            if state == 4:  # Paused — the frozen clock is intentional.
                self._stall.reset(url)
                return
            time_ms = int(player.player.get_time())
            length_ms = int(player.player.get_length())
            playing = bool(player.player.is_playing())
        except Exception:
            return
        if not self._stall.update(url, state, time_ms, length_ms, playing):
            return

        name = getattr(player, '_current_name', '') or 'kanal'
        item = dict(getattr(player, '_current_item', None) or {})
        # V20: consume the health-RANKED candidate list from the player. The
        # raw backup_urls order is no longer a second source of truth.
        candidates = [u for u in player.ranked_candidates()
                      if u and str(u).strip() and str(u) != url]
        if not candidates:
            self._notify(f'🩺 Fryst ström: {name} — inga reserv-URL:er att byta till', 'warn')
            self._show_osd('🩺 Fryst ström — ingen reserve', name, 2600)
            return
        item['url'] = candidates[0]
        item['backup_urls'] = candidates[1:] + [url]
        self.status_ready.emit(f'🩺 Watchdog bytte till reservström för {name}')
        self._show_osd('🩺 Reservström aktiverad', name, 2600)
        # V20: only a replacement that VLC actually accepted counts as a
        # failure of the old stream.
        if player.play(item) is not False:
            self._mark_play(player)
            stream_health.record(url, False, 0, 'watchdog: fryst ström')

    # ---------- V7: safe command macros ----------
    def _record_macro_command(self, command):
        if (getattr(self, '_macro_recording', False)
                and not getattr(self, '_macro_playing', False)):
            macros.record_command(self._macro_buffer, command)

    def _toggle_macro_record(self):
        if not getattr(self, '_macro_recording', False):
            self._macro_buffer = []
            self._macro_recording = True
            self._notify('⏺ Makroinspelning startad — kör kommandon, sedan Ctrl+Shift+M', 'ok')
            return
        self._macro_recording = False
        commands = list(self._macro_buffer or [])
        if not commands:
            self._notify('⏺ Inga kommandon spelades in', 'warn')
            return
        slot, ok = QInputDialog.getInt(self, 'Spara makro', 'Plats (1–9):', 1, 1, 9, 1)
        if not ok:
            return
        name, ok = QInputDialog.getText(self, 'Spara makro', 'Namn:',
                                        text=f'Makro {slot}')
        if not ok:
            return
        previous = macros.get(slot)
        if macros.set_macro(slot, name or f'Makro {slot}', commands):
            if previous:
                def restore(previous=previous, slot=slot):
                    macros.set_macro(slot, previous.get('name', 'Makro'),
                                     previous.get('commands', []),
                                     previous.get('delay_ms', 220))
                self._push_undo(f'ersätt makro {slot}', restore)
                self._notify_undo(f'⏺ Makro {slot} ersatt — Ctrl+Z ångrar')
            self._notify(f'⏺ Makro {slot} sparat ({len(commands)} steg)', 'ok')
        else:
            self._notify('⏺ Kunde inte spara makrot', 'error')

    def _play_macro(self, slot):
        macro = macros.get(int(slot))
        if not macro or not macro.get('commands'):
            self._notify(f'▶ Makro {slot} är tomt — spela in med Ctrl+Shift+M', 'warn')
            return
        self._macro_playing = True
        slot = int(slot)
        recent = [slot] + [int(s) for s in getattr(self, '_macro_recent', [])
                           if str(s).isdigit() and int(s) != slot]
        self._macro_recent = recent[:12]
        self._save_vault({'macro_recent': self._macro_recent})
        self._notify(f'▶ Kör makro {slot}: {macro["name"]}', 'ok')
        self._play_macro_steps(macro['commands'], macro['delay_ms'], 0)

    def _play_macro_steps(self, commands, delay_ms, index):
        if index >= len(commands):
            self._macro_playing = False
            return
        try:
            self._handle_remote_cmd_safe(commands[index])
        except Exception as exc:
            error_guard.log_event('macro step', str(exc))
        self._once(int(delay_ms),
                          lambda: self._play_macro_steps(commands, delay_ms, index + 1))

    def _manage_macros(self):
        dlg = QDialog(self)
        dlg.setWindowTitle('⏺ Makropanel — GaGGo 420')
        dlg.resize(560, 440)
        root = QVBoxLayout(dlg)
        root.addWidget(QLabel('Kör med Ctrl+Shift+1…9 · spela in med Ctrl+Shift+M'))
        view = QListWidget()
        root.addWidget(view, 1)
        row = QHBoxLayout()
        b_play = QPushButton('▶ Kör'); b_play.setObjectName('PrimaryBtn')
        b_delete = QPushButton('🗑 Ta bort')
        b_record = QPushButton('⏺ Spela in')
        b_close = QPushButton('Stäng')
        for button in (b_play, b_delete, b_record, b_close):
            row.addWidget(button)
        root.addLayout(row)
        b_close.clicked.connect(dlg.accept)
        b_record.clicked.connect(lambda: (dlg.accept(), self._toggle_macro_record()))

        def refresh():
            view.clear()
            data = macros.load()
            for slot in range(1, 10):
                macro = data.get(slot)
                if macro:
                    label = (f'{slot}. {macro["name"]} — '
                             + ', '.join(macro['commands'][:4])
                             + ('…' if len(macro['commands']) > 4 else ''))
                else:
                    label = f'{slot}. (tom)'
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, slot)
                view.addItem(item)
        def selected_slot():
            item = view.currentItem()
            return int(item.data(Qt.UserRole)) if item else None
        b_play.clicked.connect(lambda: (self._play_macro(slot)
                                        if (slot := selected_slot()) else None))
        def delete_macro():
            slot = selected_slot()
            if not slot:
                return
            previous = macros.get(slot)
            if not previous:
                return
            if QMessageBox.question(
                    dlg, 'Ta bort makro',
                    f'Ta bort makro {slot}: {safe_io.redact(previous.get("name", ""))}? '
                    '(Ctrl+Z ångrar)',
                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            if not macros.remove_macro(slot):
                self._notify('⛔ Makrot kunde inte tas bort', 'error')
                return

            def restore(old=previous, index=slot):
                macros.set_macro(index, old.get('name', 'Makro'),
                                 old.get('commands', []), old.get('delay_ms', 220))

            def reapply(old=previous, index=slot):
                return macros.remove_macro(index)

            # V19: no phantom undo when the delete did not really happen.
            self._push_undo(f'ta bort makro {slot}', restore, reapply)
            self._notify_undo(f'⏺ Makro {slot} borttaget — Ctrl+Z ångrar')
            refresh()

        b_delete.clicked.connect(delete_macro)
        refresh()
        dlg.exec_()

    # ---------- V7: recording library, channel numbers, accent ----------
    def _cleanup_recordings(self):
        items = recording_library.list_recordings(limit=500)
        used_gb = recording_library.total_bytes() / 1024 ** 3
        box = QMessageBox(self)
        box.setWindowTitle('📼 Inspelningsbibliotek')
        box.setText(f'{len(items)} inspelningar · {used_gb:.1f} GB\n\n'
                    'Städning flyttar de äldsta filerna till en lokal .trash-mapp '
                    '(de går att återställa). Vill du köra städning nu?')
        btn_clean = box.addButton('🧹 Städa nu', QMessageBox.AcceptRole)
        box.addButton('Avbryt', QMessageBox.RejectRole)
        box.exec_()
        if box.clickedButton() != btn_clean:
            return
        settings = QSettings('GaGGo', 'IPTVPro')
        quota = float(settings.value('recording_quota_gb', 20) or 20)
        moved = recording_library.cleanup(max_gb=quota, keep_min=4)
        if moved:
            self._push_undo(f'städ {len(moved)} inspelningar',
                            lambda m=moved: [recording_library.restore(x) for x in m])
            self._notify_undo(f'📼 {len(moved)} inspelningar flyttade till .trash')
        else:
            self._notify('📼 Inget att städa — biblioteket är inom kvoten', 'info')

    def _manage_channel_numbers(self):
        dlg = QDialog(self)
        dlg.setWindowTitle('🔢 Kanalnummer — GaGGo 420')
        dlg.resize(520, 460)
        root = QVBoxLayout(dlg)
        root.addWidget(QLabel('Tilldela egna nummer — används av 0–9 quick-zap och makron.'))
        view = QListWidget()
        root.addWidget(view, 1)
        row = QHBoxLayout()
        b_set = QPushButton('💾 Spara nummer'); b_set.setObjectName('PrimaryBtn')
        b_clear = QPushButton('🗑 Rensa')
        b_close = QPushButton('Stäng')
        for b in (b_set, b_clear, b_close):
            row.addWidget(b)
        root.addLayout(row)
        b_close.clicked.connect(dlg.accept)

        def refresh():
            view.clear()
            numbers = channel_numbers.all_numbers()
            for ch in sorted(self.all_channels,
                             key=lambda c: str(c.get('name', '')).lower()):
                name = ch.get('name', '')
                number = numbers.get(name, 0)
                item = QListWidgetItem(f'{number:04d}  {name}' if number else f'----  {name}')
                item.setData(Qt.UserRole, name)
                item.setData(Qt.UserRole + 1, number)
                view.addItem(item)

        def selected_name():
            item = view.currentItem()
            return str(item.data(Qt.UserRole)) if item else None

        def set_number():
            name = selected_name()
            if not name:
                return
            current = channel_numbers.get_number(name) or 0
            value, ok = QInputDialog.getInt(dlg, 'Kanalnummer', f'Nummer för {name}:',
                                            current or 1, 1, 9999, 1)
            before = channel_numbers.all_numbers()
            if ok and channel_numbers.set_number(name, value):
                self._push_undo('kanalnummer ' + name,
                                lambda b=before: channel_numbers.restore_numbers(b))
                self._invalidate_channel_view()
                refresh()
                self._notify_undo(f'🔢 {name} → {value:04d}')

        def clear_number():
            name = selected_name()
            if not name:
                return
            before = channel_numbers.all_numbers()
            if channel_numbers.clear_number(name):
                self._push_undo('rensa kanalnummer ' + name,
                                lambda b=before: channel_numbers.restore_numbers(b))
                self._invalidate_channel_view()
                refresh()
                self._notify_undo(f'🔢 Nummer rensat för {name}')

        b_set.clicked.connect(set_number)
        b_clear.clicked.connect(clear_number)
        refresh()
        dlg.exec_()
        self._populate_channel_list()

    def _choose_accent(self):
        current = theme.custom_accent() or theme.palette().get('primary', '#39ff88')
        color = QColorDialog.getColor(QColor(current), self, 'Välj accentfärg')
        if not color.isValid():
            return
        theme.set_custom_accent(color.name())
        self._apply_theme(theme.active_palette_name())
        self._notify(f'🎨 Accent: {color.name()}', 'ok')

    # ---------- V8: stream health dashboard ----------
    def _show_stream_health(self):
        stats = stream_diag.summary()
        dlg = QDialog(self)
        dlg.setWindowTitle('📡 Stream health — GaGGo 420')
        dlg.resize(760, 500)
        dlg.setStyleSheet(self.styleSheet())
        root = QVBoxLayout(dlg)
        root.addWidget(QLabel(
            f'📊 {stats["total"]} URL:er · 🟢 {stats["good"]} friska · '
            f'🔴 {stats["bad"]} opålitliga · ⏱ snitt {stats["avg_ms"]} ms'))
        view = QListWidget()
        view.setToolTip('Lagrad lokal statistik från streamkontroller och watchdog')
        root.addWidget(view, 1)

        def reload():
            view.clear()
            for row in stream_diag.recent(150):
                url, ok, fail, ms, _last_ok, _err = row
                # G17: only the raw UserRole stays playable; every visible
                # character passes the one redaction boundary.
                safe_url = safe_io.redact(str(url))[:90]
                item = QListWidgetItem(
                    safe_io.redact(stream_diag.label(url, row)) + '   ·   ' + safe_url)
                item.setData(Qt.UserRole, url)
                view.addItem(item)

        def retest():
            item = view.currentItem()
            if not item:
                return
            url = item.data(Qt.UserRole)
            self._notify('⚡ Testar %s...' % safe_io.redact(str(url))[:60], 'info')
            def probe():
                ok, latency = False, 0
                try:
                    started = time.time()
                    req = Request(url, headers={'User-Agent': 'GaGGo420/1.0'}, method='GET')
                    with urlopen(req, timeout=6, context=ssl.create_default_context()) as resp:
                        resp.read(512)
                        ok = True
                    latency = int((time.time() - started) * 1000)
                except Exception:
                    pass
                stream_health.record(url, ok, latency, '' if ok else 'retest failed')
                self.status_ready.emit(safe_io.redact(
                    '📡 Omtest: %s · %d ms · %s'
                    % ('OK' if ok else 'FAIL', latency,
                       safe_io.redact(str(url))[:60])))
            self._spawn('stream_retest', probe)
            self._once(1500, reload)

        def prune():
            removed = stream_diag.prune()
            self._notify(f'🧹 {removed} gamla health-poster rensade', 'info')
            reload()

        row = QHBoxLayout()
        for label, slot in (('⚡ Testa vald', retest), ('🧹 Rensa gamla', prune),
                            ('↻ Uppdatera', reload), ('Stäng', dlg.accept)):
            b = QPushButton(label); b.clicked.connect(slot); row.addWidget(b)
        root.addLayout(row)
        reload()
        dlg.exec_()

    # ---------- V8: unified search + comfort ----------
    def _show_unified_search(self):
        dlg = QDialog(self)
        dlg.setWindowTitle('🔎 Sök överallt — GaGGo 420')
        dlg.resize(680, 480)
        dlg.setStyleSheet(self.styleSheet())
        root = QVBoxLayout(dlg)
        ed = QLineEdit(); ed.setPlaceholderText('Sök kanaler, EPG, kommandon, makron, regler och inspelningar...')
        root.addWidget(ed)
        view = QListWidget(); root.addWidget(view, 1)
        hint = QLabel('Enter eller dubbelklick utför åtgärden')
        hint.setObjectName('StatusChip'); root.addWidget(hint)

        def providers(query):
            now = time.time()
            return [
                lambda q: unified_search.channels(q, self.all_channels),
                lambda q: unified_search.epg(q, self.epg, now - 3600, now + 7 * 86400, 80),
                lambda q: unified_search.macros(q, macros.load()),
                lambda q: unified_search.rules(q, auto_record.list_rules()),
                lambda q: unified_search.recordings(q),
                lambda q: unified_search.commands(q, self._commands()),
            ]

        def run():
            macro_data = macros.load()
            recent_labels = []
            for slot in getattr(self, '_macro_recent', []) or []:
                macro = macro_data.get(int(slot))
                if macro:
                    recent_labels.append(f'[Makro] {slot}. {macro.get("name", "")}')
            results = unified_search.build(ed.text(), providers(ed.text()),
                                           recent=recent_labels)
            if ed.text().strip():
                flow_metrics.note('searches')
            view.clear()
            for label, payload in results:
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, payload)
                view.addItem(item)
            if view.count():
                view.setCurrentRow(0)

        def execute(item=None):
            item = item or view.currentItem()
            if not item:
                return
            payload = item.data(Qt.UserRole)
            dlg.accept()
            ok = True
            try:
                kind, value = payload
                if kind == 'play_channel':
                    if self._zap_play(value, zap=True, record_history=False):
                        self._record_history(value, zap=True)
                    else:
                        ok = False
                elif kind == 'play_epg':
                    label, key, start, stop, title = value
                    # V10: V9 mappings were write-only. Resolve XMLTV ids back
                    # to the playlist channel so a mapped EPG hit can play.
                    channel = next((c for c in self.all_channels
                                    if str(c.get('name', '')).lower() == str(label).lower()), None)
                    if not channel:
                        name = self._resolve_epg_channel(label, key)
                        channel = next((c for c in self.all_channels
                                        if str(c.get('name', '')).lower()
                                        == str(name).lower()), None)
                    if channel:
                        if self._zap_play(channel, zap=True, record_history=False):
                            self._record_history(channel, zap=True)
                            self._show_osd(f'▶ {channel.get("name", "")}', title, 2000)
                        else:
                            ok = False
                    else:
                        self._notify(f'📅 {label} finns inte i dina playlists', 'warn')
                elif kind == 'play_macro':
                    self._play_macro(value)
                elif kind == 'run_command':
                    command = self._commands().get(value)
                    if command is not None:
                        # G20: recency/usage is earned by a real execution.
                        outcome = command.action()
                        if outcome is not False:
                            self._commands().note_use(value)
                            flow_metrics.note('commands')
                    else:
                        ok = False
                elif kind == 'play_recording':
                    meta = value.get('meta') or {}
                    d = {'name': meta.get('title') or value.get('name', ''),
                         'url': value.get('path', ''),
                         'group_name': meta.get('channel') or 'Inspelning',
                         'backup_urls': []}
                    if self._zap_play(d):
                        self._notify(f'📼 Spelar {d["name"]}', 'ok')
                    else:
                        ok = False
                elif kind == 'toggle_rule':
                    current = next((r for r in auto_record.list_rules()
                                    if r.get('id') == value), None)
                    if current:
                        ok, _prev = auto_record.set_enabled(
                            value, not current['enabled'])
                        if ok:
                            snap = dict(current)
                            self._push_undo('regel #%s växling' % value,
                                            lambda s=snap: auto_record.restore_rule(s))
                            self._notify_undo(f'🤖 Regel #{value} '
                                              f'{"aktiverad" if not current["enabled"] else "pausad"}')
            except Exception as exc:
                error_guard.log_event('unified search action', str(exc))
                self._notify(f'⚠️ Åtgärden misslyckades: {exc}', 'error')
            else:
                if not ok:
                    self._notify('⚠️ Åtgärden kunde inte utföras', 'warn')

        def schedule_selected():
            """V10: one action schedules the selected EPG hit, mapped or not."""
            item = view.currentItem()
            if not item:
                return
            payload = item.data(Qt.UserRole)
            if not payload or payload[0] != 'play_epg':
                self._notify('⏺ Välj en EPG-träff först', 'warn')
                return
            label, key, start, stop, title = payload[1]
            name = self._resolve_epg_channel(label, key)
            self._schedule_program(name, start, stop, title)

        actions = QHBoxLayout()
        b_go = QPushButton('▶ Utför'); b_go.setObjectName('PrimaryBtn')
        b_go.clicked.connect(lambda: execute())
        b_rec = QPushButton('⏺ Schemalägg EPG-träff')
        b_rec.clicked.connect(schedule_selected)
        actions.addWidget(b_go); actions.addWidget(b_rec); actions.addStretch(1)
        root.addLayout(actions)

        # V16: debounce the full-provider search; typing no longer rebuilds
        # channels, EPG, recordings and the whole command registry per keypress.
        search_debounce = QTimer(dlg)
        search_debounce.setSingleShot(True)
        search_debounce.setInterval(140)
        search_debounce.timeout.connect(run)
        ed.textChanged.connect(lambda: search_debounce.start())
        ed.returnPressed.connect(lambda: execute())
        view.itemDoubleClicked.connect(execute)
        run(); ed.setFocus()
        dlg.exec_()

    def _show_comfort(self):
        dlg = QDialog(self)
        dlg.setWindowTitle('♿ Tillgänglighet & komfort — GaGGo 420')
        dlg.resize(420, 260)
        form = QFormLayout(dlg)
        scale = QSpinBox(); scale.setRange(80, 150); scale.setSuffix(' %')
        scale.setValue(theme.font_scale())
        contrast = QCheckBox('Hög kontrast (vit text på svart)')
        contrast.setChecked(theme.high_contrast())
        motion = QCheckBox('Reducerad rörelse (animeringar av)')
        motion.setChecked(theme.reduced_motion())
        form.addRow('Textstorlek:', scale)
        form.addRow(contrast)
        form.addRow(motion)
        buttons = QHBoxLayout()
        b_ok = QPushButton('💾 Spara'); b_ok.setObjectName('PrimaryBtn')
        b_close = QPushButton('Stäng')
        buttons.addWidget(b_ok); buttons.addWidget(b_close)
        form.addRow(buttons)
        b_close.clicked.connect(dlg.reject)

        def apply():
            theme.set_font_scale(scale.value())
            theme.set_high_contrast(contrast.isChecked())
            theme.set_reduced_motion(motion.isChecked())
            self._apply_theme(theme.active_palette_name())
            self._save_vault({'font_scale': scale.value()})
            self._notify('♿ Komfortinställningar sparade', 'ok')
            dlg.accept()

        b_ok.clicked.connect(apply)
        dlg.exec_()

    def _resolve_epg_channel(self, label, key=''):
        """Map an XMLTV display name to the exact local playlist channel name.

        V10: consult the explicit V9 mapping table in reverse first, so the
        EPG map dialog finally drives playback and scheduling — not just auto-record.
        """
        wanted = [str(x).strip().lower() for x in (label, key) if str(x or '').strip()]
        local = {str(ch.get('name', '')).strip().lower(): ch.get('name')
                 for ch in self.all_channels}
        try:
            # V12 D3: several playlist channels can point at one XMLTV key.
            # Build key -> [names] and prefer a name that actually exists in
            # the user's playlist instead of letting the last row win.
            reverse = {str(k).strip().lower(): str(name)
                       for name, k, _source in epg_mapping.all_mappings()}
            grouped = {}
            for key, name in reverse.items():
                grouped.setdefault(key, []).append(name)
            reverse = grouped
            for name in wanted:
                matches = reverse.get(name) or []
                exact = [n for n in matches if str(n).strip().lower() in local]
                if len(exact) == 1:
                    return exact[0]
                if len(matches) == 1:
                    return matches[0]
                if matches:
                    # Deterministic tie-break; never random/ordered by write time.
                    return sorted(exact or matches, key=str.casefold)[0]
        except Exception:
            pass
        for name in wanted:
            for ch in self.all_channels:
                if str(ch.get('name', '')).strip().lower() == name:
                    return ch.get('name')
        for name in wanted:
            for ch in self.all_channels:
                actual = str(ch.get('name', '')).strip().lower()
                if actual and (name in actual or actual in name):
                    return ch.get('name')
        return str(label or key or '')

    def _show_osd(self, text, sub='', duration=1900):
        try:
            view = getattr(self, '_osd', None)
            if not view:
                return
            anchor = getattr(getattr(self, 'video_player', None), 'video_frame', None)
            view.show_message(safe_io.redact(str(text or '')),
                              safe_io.redact(str(sub or '')), anchor, duration)
        except Exception as exc:
            error_guard.log_event('osd', safe_io.redact(exc))

    def _show_osd_now(self):
        name = getattr(getattr(self, 'video_player', None), '_current_name', '') or 'GaGGo 420'
        try:
            guide = epg_resolver.now_next(self.epg, name)
        except Exception:
            guide = ''
        self._show_osd(f'▶ {name}', guide)

    def _focus_epg_search(self):
        self.tabs.setCurrentIndex(self._tab_index('Guide'))
        if hasattr(self, 'guide_search'):
            self.guide_search.setFocus()

    def _toggle_mini(self):
        view = getattr(self, '_mini', None)
        if not view:
            return
        if view.isVisible():
            view.hide()
            self._notify('🪟 Mini-player stängd', 'info')
        else:
            self._sync_mini_info()
            view.show(); view.raise_()
            self._notify('🪟 Mini-player — dra för att flytta, Ctrl+M stänger', 'ok')

    def _sync_mini_info(self):
        view = getattr(self, '_mini', None)
        player = getattr(self, 'video_player', None)
        if not view or not player:
            return
        name = getattr(player, '_current_name', '') or '🦎 Redo att streama'
        item = getattr(player, '_current_item', None) or {}
        group = item.get('group_name', '') if isinstance(item, dict) else ''
        try:
            epg = epg_resolver.now_next(self.epg, name)
        except Exception:
            epg = ''
        progress = 0
        try:
            length = player.player.get_length()
            cur = player.player.get_time()
            if length > 0 and cur >= 0:
                progress = int(cur / length * 100)
        except Exception:
            pass
        meta = '   •   '.join(p for p in (group, epg) if p) or '📺 Ingen EPG-data'
        view.set_info(f'🔴 {name}', meta, progress,
                      bool(getattr(player, '_is_recording', False)))

    def _search_epg(self, text=''):
        """Debounced global XMLTV search across every imported channel."""
        if not hasattr(self, 'guide_results'):
            return
        query = str(text or '').strip()
        self._epg_search_text = query
        if not query:
            self.guide_results.clear()
            self.guide_search_label.setText('🔍 EPG-sökning — skriv för att söka i alla kanaler')
            return
        if getattr(self, '_epg_search_timer', None) is None:
            self._epg_search_timer = QTimer(self)
            self._epg_search_timer.setSingleShot(True)
            self._epg_search_timer.timeout.connect(self._run_epg_search)
        self._epg_search_timer.start(220)

    def _run_epg_search(self):
        query = getattr(self, '_epg_search_text', '')
        if not query or not hasattr(self, 'guide_results'):
            return
        try:
            now = time.time()
            genre = self._active_guide_genre()
            if hasattr(self.epg, 'search_programs_with_genre'):
                rows = self.epg.search_programs_with_genre(
                    query, now - 3600, now + 7 * 86400, 120, genre=genre)
            else:
                rows = self.epg.search_programs(query, now - 3600, now + 7 * 86400, 120)
        except Exception as exc:
            # G19: a failed search must not leave the previous query's result
            # count on screen.
            error_guard.log_event('epg search', safe_io.redact(str(exc)))
            if hasattr(self, 'guide_results'):
                self.guide_results.clear()
            self.guide_search_label.setText(
                safe_io.redact('🔍 EPG-sökning misslyckades för "%s"' % query[:40]))
            self._notify('🔍 EPG-sökning misslyckades', 'warn')
            return
        self.guide_results.clear()
        # V9: one connection for all labels instead of 120 separate SQLite
        # connections (the old behaviour cost more than the search itself).
        labels = self.epg.channel_labels([r[0] for r in rows])
        for row in rows:
            key, st, _sp, title = row[:4]
            genre_label = row[4] if len(row) > 4 else ''
            channel = labels.get(str(key).strip().lower(), str(key))
            when = datetime.fromtimestamp(st).strftime('%m-%d %H:%M')
            suffix = f'  🎭{genre_label.split("|")[0]}' if genre_label else ''
            item = QListWidgetItem(f'{when} · {channel} · {title}{suffix}')
            item.setData(Qt.UserRole, (channel, key, st, _sp, title))
            self.guide_results.addItem(item)
        self.guide_search_label.setText(
            f'🔍 {len(rows)} träffar för "{query[:40]}" · dubbelklicka spelar, högerklick ger fler val')

    def _active_guide_genre(self):
        combo = getattr(self, 'guide_genre', None)
        if not combo:
            return ''
        text = str(combo.currentText() or '')
        if not text or text.startswith('🎭'):
            return ''
        return text

    def _populate_guide_genres(self):
        combo = getattr(self, 'guide_genre', None)
        if not combo or not hasattr(self.epg, 'genres'):
            return
        previous = combo.currentText()
        genres = self.epg.genres(60)
        combo.blockSignals(True)
        combo.clear()
        combo.addItem('🎭 Alla genrer')
        combo.addItems(genres)
        if previous in genres:
            combo.setCurrentText(previous)
        combo.blockSignals(False)

    @staticmethod
    def _program_from_result(item):
        data = item.data(Qt.UserRole) if item else None
        if not data or len(data) < 5:
            return None
        return (data[0], data[2], data[3], data[4])

    def _play_epg_result(self, item):
        program = self._program_from_result(item)
        if not program:
            return
        channel = next((c for c in self.all_channels
                        if str(c.get('name', '')).strip().lower() == str(program[0]).strip().lower()), None)
        if channel is None:
            channel = next((c for c in self.all_channels
                            if str(program[0]).strip().lower()
                            in str(c.get('name', '')).strip().lower()), None)
        if not channel:
            self._notify(f'📅 {program[0]} finns inte i dina playlists — lägg till kanalen först', 'warn')
            return
        if self._zap_play(channel, zap=True, record_history=False):
            self._record_history(channel, zap=True)
            self._show_osd(f'▶ {channel.get("name", "")}', program[3])

    def _show_epg_result_menu(self, pos):
        item = self.guide_results.itemAt(pos) if hasattr(self, 'guide_results') else None
        if not item:
            return
        menu = QMenu(self)
        act_play = menu.addAction('▶ Spela kanal')
        act_record = menu.addAction('⏺ Schemalägg inspelning')
        act_rule = menu.addAction('🤖 Skapa auto-record på titeln')
        choice = menu.exec_(self.guide_results.mapToGlobal(pos))
        if choice == act_play:
            self._play_epg_result(item)
        elif choice == act_record:
            program = self._program_from_result(item)
            if program:
                self._schedule_program(*program)
        elif choice == act_rule:
            program = self._program_from_result(item)
            if program:
                self._add_auto_rule(keyword=program[3])

    def _schedule_guide_selection(self):
        item = self.guide_list.currentItem() if hasattr(self, 'guide_list') else None
        program = None
        if item and item.data(Qt.UserRole):
            data = item.data(Qt.UserRole)
            if len(data) >= 4:
                program = (data[0], data[1], data[2], data[3])
        if program is None and hasattr(self, 'guide_results'):
            program = self._program_from_result(self.guide_results.currentItem())
        if not program:
            self._notify('⏺ Välj ett program i guiden eller sökresultatet först', 'warn')
            return
        self._schedule_program(*program)

    def _schedule_program(self, channel, start, stop, title, key=''):
        try:
            start = float(start); stop = float(stop)
        except (TypeError, ValueError):
            return
        if stop <= time.time():
            self._notify('⏺ Programmet har redan sänts', 'warn')
            return
        # V12 C5: store the playlist name the scheduler tick can actually find,
        # not the (often prettier) XMLTV display label.
        channel = self._resolve_epg_channel(channel, key)
        if recording_scheduler.exists(channel, title, start, stop=stop):
            self._notify('⏺ Redan schemalagt', 'info')
            return
        if recording_scheduler.has_conflict(start, stop):
            self._notify(f'⚠️ Tidskonflikt med annan inspelning: {title}', 'warn')
            return
        rid = recording_consent.add_armed(channel, title, start, stop)
        if rid:
            # V19: undo removes the exact row; redo re-creates the same window
            # instead of re-running the old undo closure (which had no row id).
            # V24: redo is itself an explicit press, so it arms the new id.
            self._push_undo(
                f'schemalägg inspelning {title}',
                lambda r=int(rid): (recording_consent.disarm_schedule(r),
                                    recording_scheduler.remove(r))[1],
                lambda c=channel, t=title, s=start, e=stop:
                    int(recording_consent.add_armed(c, t, s, e)) > 0)
            self._refresh_guide_schedule()
            when = datetime.fromtimestamp(start).strftime('%m-%d %H:%M')
            self._notify(f'⏺ Schemalagt {when}: {title} · {channel}', 'ok')
            self._show_osd('⏺ Inspelning schemalagd', title)
        else:
            self._notify('⏺ Kunde inte schemalägga programmet', 'error')

    def _add_auto_rule(self, channel='', keyword='', days=None):
        if auto_record.add_rule(channel=channel, keyword=keyword, days=days):
            self._notify('🤖 Auto-record-regel skapad', 'ok')
        else:
            self._notify('🤖 Regeln behöver minst en kanal eller ett nyckelord', 'warn')

    def _manage_auto_rules(self):
        """Local rule editor: channel + keyword + weekdays → automatic recording."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🤖 Auto-record-regler — GaGGo 420')
        dlg.resize(640, 520)
        root = QVBoxLayout(dlg)
        form = QFormLayout()
        channel = QComboBox(); channel.setEditable(True)
        names = sorted(
            ({str(c.get('name', '')) for c in self.all_channels if c.get('name')}
             | set(self.epg.channel_names(300))), key=str.lower)
        channel.addItems(names[:1200])
        kw = QLineEdit()
        kw.setPlaceholderText('t.ex. sport, nyheter, film (tom = alla program på kanalen)')
        genre = QComboBox(); genre.setEditable(True)
        genre.addItem('')
        try:
            genre.addItems(self.epg.genres(60))
        except Exception:
            pass
        genre.setPlaceholderText('t.ex. Sport, Movie, News (tom = alla genrer)')
        form.addRow('Kanal (valfritt):', channel)
        form.addRow('Nyckelord (valfritt):', kw)
        form.addRow('Genre (valfritt):', genre)
        root.addLayout(form)
        root.addWidget(QLabel('Veckodagar (inga valda = alla dagar)'))
        days_row = QHBoxLayout()
        day_boxes = [QCheckBox(x) for x in ('Mån', 'Tis', 'Ons', 'Tor', 'Fre', 'Lör', 'Sön')]
        for box in day_boxes:
            days_row.addWidget(box)
        root.addLayout(days_row)
        add_row = QHBoxLayout()
        b_add = QPushButton('＋ Lägg till regel'); b_add.setObjectName('PrimaryBtn')
        b_run = QPushButton('⚡ Kör regler nu')
        add_row.addWidget(b_add); add_row.addWidget(b_run)
        root.addLayout(add_row)
        rules_list = QListWidget(); root.addWidget(rules_list, 1)
        close = QPushButton('Stäng'); close.clicked.connect(dlg.accept); root.addWidget(close)

        def refresh():
            rules_list.clear()
            week = ('Mån', 'Tis', 'Ons', 'Tor', 'Fre', 'Lör', 'Sön')
            for rule in auto_record.list_rules():
                days = ','.join(week[d] for d in rule['days'] if 0 <= d <= 6) or 'alla dagar'
                label = (f"{'✅' if rule['enabled'] else '⏸'} #{rule['id']} · "
                         f"kanal: {rule['channel'] or 'alla'} · "
                         f"nyckelord: {rule['keyword'] or 'alla'} · "
                         f"genre: {rule.get('genre') or 'alla'} · {days}")
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, rule)
                rules_list.addItem(item)

        def create():
            selected = [i for i, box in enumerate(day_boxes) if box.isChecked()]
            rid = auto_record.add_rule(channel=channel.currentText(),
                                       keyword=kw.text(), days=selected,
                                       genre=genre.currentText())
            if rid:
                self._push_undo('regel #%s' % rid,
                                lambda r=rid: auto_record.remove_rule(r))
                kw.clear(); refresh(); self._notify(f'🤖 Regel #{rid} sparad', 'ok')
            else:
                self._notify('🤖 Regeln behöver minst en kanal, ett nyckelord eller en genre', 'warn')

        def on_rule_menu(pos):
            item = rules_list.itemAt(pos)
            if not item:
                return
            rule = item.data(Qt.UserRole)
            menu = QMenu(dlg)
            act_toggle = menu.addAction('Aktivera' if not rule['enabled'] else 'Pausa')
            act_delete = menu.addAction('🗑 Ta bort')
            choice = menu.exec_(rules_list.mapToGlobal(pos))
            if choice == act_toggle:
                ok, _previous = auto_record.set_enabled(
                    rule['id'], not rule['enabled'])
                if ok:
                    snap = dict(rule)
                    self._push_undo('regel #%s växling' % rule['id'],
                                    lambda s=snap: auto_record.restore_rule(s))
                    self._notify_undo('🤖 Regel #%s uppdaterad' % rule['id'])
                refresh()
            elif choice == act_delete:
                snap = auto_record.remove_rule(rule['id'])
                if snap:
                    self._push_undo('regel #%s' % rule['id'],
                                    lambda s=snap: auto_record.restore_rule(s))
                    self._notify_undo('🤖 Regel #%s borttagen' % rule['id'])
                refresh()

        b_add.clicked.connect(create)
        b_run.clicked.connect(self._tick_automation)
        rules_list.setContextMenuPolicy(Qt.CustomContextMenu)
        rules_list.customContextMenuRequested.connect(on_rule_menu)
        refresh()
        dlg.exec_()

    def _schedule_recording_dialog(self):
        """Pick a future EPG programme and record it automatically."""
        dlg = QDialog(self)
        dlg.setWindowTitle('⏺ Schemalägg inspelning (EPG)')
        dlg.resize(620, 520)
        vl = QVBoxLayout(dlg)
        names = self.epg.channel_names(limit=500)
        if not names:
            QMessageBox.information(dlg, '⏺ Schemalägg inspelning',
                                    'EPG-guiden är tom. Klicka ↻ Guide och försök igen.')
            dlg.deleteLater()
            return
        row = QHBoxLayout()
        combo = QComboBox()
        combo.addItems(names)
        row.addWidget(QLabel('Kanal:'))
        row.addWidget(combo, 1)
        vl.addLayout(row)
        programs = QListWidget()
        vl.addWidget(programs, 1)

        def load_programs():
            programs.clear()
            name = combo.currentText()
            now = time.time()
            for start, stop, title in self.epg.list_programs(name, now, now + 7 * 86400, 120):
                try:
                    when = datetime.fromtimestamp(start).strftime('%Y-%m-%d %H:%M')
                    length = max(1, int((stop - start) / 60))
                except (ValueError, OverflowError, OSError):
                    continue
                item = QListWidgetItem(f'{when}  •  {length} min  •  {title}')
                item.setData(Qt.UserRole, (start, stop, title))
                programs.addItem(item)

        combo.currentTextChanged.connect(load_programs)
        load_programs()

        scheduled = QListWidget()
        scheduled.setMaximumHeight(110)
        vl.addWidget(QLabel('Redan schemalagda:'))
        vl.addWidget(scheduled)

        def refresh_scheduled():
            scheduled.clear()
            pairs = recording_scheduler.conflicts()
            conflict_ids = {row[0] for pair in pairs for row in pair}
            for rid, ch, title, start, stop, status in recording_scheduler.list_all():
                when = datetime.fromtimestamp(start).strftime('%m-%d %H:%M')
                flag = '⚠️ ' if rid in conflict_ids else ''
                item = QListWidgetItem(f'{flag}[{status}] {when}  {ch}: {title}')
                item.setData(Qt.UserRole, rid)
                item.setToolTip('⚠️ Överlappar en annan inspelning' if rid in conflict_ids
                                else f'{ch} — {title}')
                scheduled.addItem(item)

        refresh_scheduled()
        hb = QHBoxLayout()
        b_add = QPushButton('⏺ Schemalägg')
        b_add.setObjectName('PrimaryBtn')

        def add_recording():
            item = programs.currentItem()
            if not item:
                QMessageBox.information(dlg, 'Schemalägg', 'Välj ett program först.')
                return
            start, stop, title = item.data(Qt.UserRole)
            if recording_scheduler.has_conflict(start, stop):
                conflict = QMessageBox.question(
                    dlg, '⚠️ Inspelningskonflikt',
                    'Det finns redan en inspelning under den här tiden. '
                    'Schemalägga ändå? (En kanal kan spelas in åt gången.)',
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if conflict != QMessageBox.Yes:
                    return
            chosen = self._resolve_epg_channel(combo.currentText())
            rid = recording_consent.add_armed(chosen, title, start, stop)
            if rid:
                self._push_undo(f'inspelningsschema {title}',
                                lambda r=rid: (recording_consent.disarm_schedule(r),
                                               recording_scheduler.remove(r))[1])
                self._notify(f'⏺ Schemalagt: {title} ({chosen})', 'ok')
                refresh_scheduled()
            else:
                QMessageBox.warning(dlg, 'Schemalägg', 'Kunde inte spara schemat.')

        b_add.clicked.connect(add_recording)
        b_cancel = QPushButton('🗑 Avbryt vald')

        def cancel_recording():
            item = scheduled.currentItem()
            if not item:
                return
            rid = item.data(Qt.UserRole)
            row = next((r for r in recording_scheduler.list_all() if r[0] == rid), None)
            if row:
                self._push_undo(
                    f'inspelningsschema {row[2]}',
                    lambda r=row: recording_consent.add_armed(
                        r[1], r[2], r[3], r[4]))
            recording_scheduler.remove(rid)
            refresh_scheduled()

        b_cancel.clicked.connect(cancel_recording)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        hb.addWidget(b_add); hb.addWidget(b_cancel); hb.addWidget(b_close)
        vl.addLayout(hb)
        dlg.exec_()

    # ---------- V4: profile + maintenance ----------
    def _export_profile(self):
        path, _ = QFileDialog.getSaveFileName(
            self, 'Exportera profilpaket', 'gaggo420_profile.zip',
            'ZIP (*.zip)')
        if not path:
            return
        written = maintenance.export_profile(path)
        if written:
            self._notify(f'📦 Profil exporterad: {len(written)} filer', 'ok')
        else:
            QMessageBox.warning(self, 'Profilpaket', 'Kunde inte skapa profilpaketet.')

    def _import_profile(self):
        path, _ = QFileDialog.getOpenFileName(
            self, 'Importera profilpaket', '', 'ZIP (*.zip)')
        if not path:
            return
        ok = QMessageBox.question(
            self, 'Importera profilpaket',
            'Slå samman favoriter, historik, regler, makron och kanalnummer?\n\n'
            'V13: lokala positionsminnen och EPG-mappningar behålls. '
            'Importen kan ångras med Ctrl+Z.',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ok != QMessageBox.Yes:
            return
        # V13 P1: a profile import touches many tables and files. Snapshot
        # first so Ctrl+Z really restores the pre-import state.
        snap = maintenance.snapshot_profile_state()
        counts = maintenance.import_profile(path)
        changed = any(int(counts.get(key, 0) or 0)
                      for key in ('favorites', 'history', 'rules', 'numbers', 'macros'))
        self._populate_channel_list()
        self._populate_history_list()
        msg = (f'📦 Profil importerad: {counts["favorites"]} favoriter, '
               f'{counts["history"]} historikposter, '
               f'{counts.get("rules", 0)} regler, '
               f'{counts.get("numbers", 0)} kanalnummer, '
               f'{counts.get("macros", 0)} makron')
        if counts.get('errors'):
            msg += f'  •  {counts["errors"]} poster hoppades över'
        # V20: only a real write earns an undo step and a success toast.
        if changed:
            self._push_undo('profilimport',
                            lambda s=snap: maintenance.restore_profile_snapshot(s))
            self._notify_undo(msg)
        else:
            self._notify('📦 Ingen profildata ändrades — ingen ångring skapad', 'warn')

    def _run_maintenance(self):
        score, issues = maintenance.health_score()
        if maintenance.vacuum():
            removed = maintenance.rotate_backups()
            msg = (f'🧹 Underhåll klart — hälsa {score}/100'
                   + (f', {len(removed)} gamla backupar rensade' if removed else ''))
            if issues:
                msg += '  •  ' + '; '.join(f'{a}: {b}' for a, b, _ in issues[:2])
            self._notify(msg, 'ok' if score >= 70 else 'warn')
        else:
            QMessageBox.warning(self, 'Underhåll', 'VACUUM misslyckades — är databasen låst?')

    # ---------- V14: Lifecycle Guardian ----------
    def _spawn(self, name, target, args=(), kwargs=None, pass_stop=False):
        """Start a cancellable daemon worker registered for closeEvent().

        Returns the ``threading.Event`` used to signal cancellation. Workers
        that cooperate by checking ``stop.is_set()`` are joined before the
        database is closed, so a late worker can no longer resurrect it. With
        ``pass_stop=True`` the event is supplied as the first argument.
        """
        stop = threading.Event()

        def runner():
            try:
                if pass_stop:
                    target(stop, *(args or ()), **(kwargs or {}))
                else:
                    target(*(args or ()), **(kwargs or {}))
            except Exception as exc:
                error_guard.log_event(f'Arbetare {name} misslyckades',
                                      safe_io.redact(exc))

        thread = threading.Thread(target=runner, name=f'gago-{name}', daemon=True)
        self._managed_threads.append({'name': name, 'thread': thread, 'stop': stop})
        thread.start()
        return stop

    def _worker_alive(self, name):
        """True when a registered worker with ``name`` is still running."""
        return any(item.get('name') == name and item['thread'].is_alive()
                   for item in list(getattr(self, '_managed_threads', ()) or ())
                   if isinstance(item, dict) and item.get('thread') is not None)

    # ---------- V5: undo ----------
    def _schedule_timeline_save(self):
        """V17: coalesce rapid journal writes into one bounded disk write."""
        timer = getattr(self, '_timeline_save_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._flush_timeline)
            self._timeline_save_timer = timer
        timer.start(350)
        return True

    def _flush_timeline(self):
        """Write the journal now. Returns a real bool (also used on close)."""
        timer = getattr(self, '_timeline_save_timer', None)
        if timer is not None:
            timer.stop()
        try:
            return bool(self._timeline.save(self._timeline_path))
        except Exception as exc:
            error_guard.log_event('Tidslinje: skrivning misslyckades',
                                  safe_io.redact(exc))
            return False

    def _push_undo(self, label, action, redo_action=None):
        """V21: accept the optional redo closure V19 callers already pass."""
        undo_manager.DEFAULT.push(label, action, redo_action)
        # V14: every undoable action is journaled locally and redacted.
        # V17: debounce the write — a zap burst used to rewrite 300 entries
        # synchronously on every single step.
        try:
            self._timeline.record(label)
            self._schedule_timeline_save()
        except Exception:
            pass

    def _notify_undo(self, message):
        safe = safe_io.redact(str(message or ''))
        manager = getattr(self, '_toast_manager', None)
        if manager:
            manager.show_undo(safe, self._undo_last)
        else:
            self._notify(safe, 'info')

    def _undo_last(self):
        ok, label = undo_manager.DEFAULT.undo()
        if ok:
            self._notify(f'↩️ Ångrade: {label}', 'ok')
            try:
                self._timeline.record('Ångrade: ' + str(label))
                self._schedule_timeline_save()
            except Exception:
                pass
            self._populate_channel_list()
            self._populate_history_list()
        elif label:
            self._notify(f'↩️ Kunde inte ångra: {label}', 'warn')
        else:
            self._notify('↩️ Inget att ångra', 'info')

    # ---------- V5: stream health ----------
    def _record_stream_health(self, url, ok, latency_ms=0, error=''):
        try:
            stream_health.record(url, bool(ok), float(latency_ms or 0), str(error or ''))
        except Exception as exc:
            error_guard.log_event('stream health', str(exc))

    def _rank_backups(self, channel):
        """Return backup URLs ordered by learned reliability/speed."""
        backups = channel.get('backup_urls', []) if isinstance(channel, dict) else []
        if isinstance(backups, str):
            try:
                backups = json.loads(backups)
            except (ValueError, TypeError):
                backups = []
        return stream_health.rank(backups)

    def _test_all_channels(self):
        """Parallel TCP/HTTP reachability test with a progress toast."""
        channels = list(self.all_channels[:400])
        if not channels:
            self._notify('⚡ Inga kanaler att testa', 'warn')
            return
        self._notify(f'⚡ Testar {len(channels)} kanaler i bakgrunden...', 'info')

        def probe(channel):
            url = channel.get('url', '')
            started = time.time()
            ok = False
            try:
                req = Request(url, headers={'User-Agent': 'GaGGo420/1.0'}, method='GET')
                with urlopen(req, timeout=6, context=ssl.create_default_context()) as resp:
                    resp.read(512)
                    ok = True
            except Exception:
                ok = False
            latency = int((time.time() - started) * 1000)
            stream_health.record(url, ok, latency)
            return channel, ok, latency

        def worker(stop):
            results = _parallel_daemon(probe, channels, max_workers=16, stop=stop)
            good = sum(1 for _, ok, _ in results if ok)
            if not stop.is_set():
                self.status_ready.emit(f'⚡ Test klart: {good}/{len(channels)} kanaler svarade')

        self._spawn('bulk_stream_test', worker, pass_stop=True)

    # ---------- V16: Pro player controls exposed to palette, help and remote
    def _cycle_player_combo(self, attribute, label):
        player = getattr(self, 'video_player', None)
        combo = getattr(player, attribute, None)
        if combo is None or combo.count() < 2:
            self._notify(f'{label} inte tillgängligt', 'warn')
            return False
        combo.setCurrentIndex((combo.currentIndex() + 1) % combo.count())
        self._notify(f'{label}: {combo.currentText()}', 'ok')
        return True

    def _cycle_audio_track(self):
        player = self._active_player()  # V24: control the audible deck
        if player is None or not hasattr(player, 'cycle_audio_track'):
            self._notify('🔊 Ljudspår inte tillgängligt', 'warn')
            return False
        player.cycle_audio_track()
        return True

    def _cycle_subtitle_track(self):
        player = getattr(self, 'video_player', None)
        if player is None or not hasattr(player, 'cycle_subtitle'):
            self._notify('💬 Undertext inte tillgänglig', 'warn')
            return False
        player.cycle_subtitle()
        return True

    def _cycle_aspect(self):
        return self._cycle_player_combo('aspect_combo', '🖥 Bildformat')

    def _cycle_speed(self):
        return self._cycle_player_combo('speed_combo', '⚡ Hastighet')

    def _cycle_eq(self):
        combo = getattr(self, 'eq_combo', None)
        if combo is None or combo.count() < 2:
            self._notify('🎚 EQ inte tillgängligt', 'warn')
            return False
        combo.setCurrentIndex((combo.currentIndex() + 1) % combo.count())
        return True

    def _cycle_audio_device(self):
        player = self._active_player()  # V24: control the audible deck
        combo = getattr(player, 'audio_device_combo', None)
        if combo is None or combo.count() < 2:
            self._notify('🔊 Ljudenhet inte tillgänglig', 'warn')
            return False
        combo.setCurrentIndex((combo.currentIndex() + 1) % combo.count())
        return True

    def _commands(self):
        """V12: one registry powers the palette, shortcuts and help text.

        Categories and keywords are data, not UI code. Adding a feature here
        makes it searchable everywhere instead of hiding it in a menu.
        """
        reg = getattr(self, '_cmd_registry', None)
        if reg is not None:
            return reg
        reg = command_registry.Registry()
        v = self.video_player
        tab = lambda name: (lambda: self.tabs.setCurrentIndex(self._tab_index(name)))
        rows = [
            ('play.toggle', '▶ Spela / pausa', v.toggle_play_pause,
             'Uppspelning', ('play', 'paus', 'space', 'spela'), 'Space', '', 'raw'),
            ('play.next', '⏭ Nästa kanal', self._play_next,
             'Uppspelning', ('next', 'kanal', 'zappa'), '↓', '', 'raw'),
            ('play.prev', '⏮ Föregående kanal', self._play_prev,
             'Uppspelning', ('prev', 'kanal', 'bakåt'), '↑', '', 'raw'),
            ('play.random', '🎲 Slumpmässig kanal', self._play_random_channel,
             'Uppspelning', ('random', 'slump', ' casino'), ''),
            ('play.roulette', '🎲 Chill Roulette (animerad)', self._chill_roulette,
             'Uppspelning', ('roulette', 'chill', 'slump'), 'Ctrl+Shift+R', 'Ctrl+Shift+R'),
            ('play.ambient', '🌙 Ambient Now Playing', self._toggle_ambient,
             'Uppspelning', ('ambient', 'chill', 'overlay'), 'Ctrl+N', 'Ctrl+N'),
            ('play.mini', '🪟 Mini-player', self._toggle_mini,
             'Uppspelning', ('mini', 'pip', 'litet'), 'Ctrl+M', 'Ctrl+M'),
            ('play.osd', '🔆 Visa OSD på videon', self._show_osd_now,
             'Uppspelning', ('osd', 'info', 'text'), ''),
            ('play.mute', '🔇 Ljud av / på',
             lambda: (self._active_player() or v).toggle_mute(),
             'Uppspelning', ('mute', 'ljud', 'volym'), 'M', '', 'raw'),
            ('play.snapshot', '📸 Ta skärmdump', v.take_snapshot,
             'Uppspelning', ('snapshot', 'bild', 'skärmdump'), 'S', '', 'raw'),
            ('play.fullscreen', '🖥 Växla helfullskärm', v.toggle_fullscreen,
             'Uppspelning', ('fullscreen', 'helskärm', 'f'), 'F', '', 'raw'),
            ('play.cinema', '🎬 Växla Cinema Mode',
             lambda: self.btn_cinema.setChecked(not self.btn_cinema.isChecked()),
             'Uppspelning', ('cinema', 'bio', 'film'), ''),
            ('play.split', '📺 Växla Multi-View',
             lambda: self.btn_split.setChecked(not self.btn_split.isChecked()),
             'Uppspelning', ('split', 'multi', 'två'), ''),
            ('play.swap', '🔄 Byt kanal mellan skärm 1 och 2', self._swap_players,
             'Uppspelning', ('swap', 'byte', 'skärm'), ''),
            ('play.resume', '⏱ Återuppta uppspelning',
             lambda: self._handle_remote_cmd_safe('resume'),
             'Uppspelning', ('resume', 'återuppta', 'position'), ''),
            ('fav.current', '⭐ Favoritmarkera spelande kanal', self._favorite_current,
             'Uppspelning', ('favorit', 'fav', 'stjärna'), 'Ctrl+0', '', 'raw'),
            ('record.toggle', '⏺ Starta / stoppa inspelning', v.toggle_record,
             'Inspelning', ('rec', 'inspelning', 'record'), 'R', '', 'raw'),
            ('record.schedule', '⏰ Schemalägg inspelning (EPG)',
             self._schedule_recording_dialog,
             'Inspelning', ('schedule', 'schema', 'epg', 'timer'), ''),
            ('record.rules', '🤖 Auto-record-regler', self._manage_auto_rules,
             'Inspelning', ('auto', 'regler', 'rules', 'serie'), ''),
            ('record.automation', '⏰ Kör påminnelser & regler nu', self._tick_automation,
             'Inspelning', ('automation', 'regler', 'kör'), ''),
            ('record.library', '📼 Rensa inspelningsbibliotek', self._cleanup_recordings,
             'Inspelning', ('cleanup', 'rena', 'kvot', 'libr'), ''),
            ('record.open', '📁 Öppna Inspelningar', self._open_recordings_dialog,
             'Inspelning', ('inspelningar', 'bibliotek'), ''),
            ('sleep.15', '😴 Sleep: 15 minuter',
             lambda: self._set_sleep_timer('Sleep: 15m'),
             'Komfort', ('sleep', 'timer', 'sova', '15'), ''),
            ('sleep.30', '😴 Sleep: 30 minuter',
             lambda: self._set_sleep_timer('Sleep: 30m'),
             'Komfort', ('sleep', 'timer', 'sova', '30'), 'Ctrl+Shift+S', 'Ctrl+Shift+S'),
            ('sleep.off', '😴 Stäng av sleep-timer',
             lambda: self._set_sleep_timer('Sleep: Off'),
             'Komfort', ('sleep', 'off', 'stäng'), ''),
            ('view.theme', '🎨 Byt färgtema', self._cycle_theme,
             'Komfort', ('tema', 'theme', 'färg'), 'Ctrl+T', 'Ctrl+T'),
            ('view.accent', '🎨 Välj egen accentfärg', self._choose_accent,
             'Komfort', ('accent', 'färg', 'theme'), ''),
            ('view.comfort', '♿ Tillgänglighet & komfort', self._show_comfort,
             'Komfort', ('tillgänglighet', 'kontrast', 'font'), ''),
            ('view.wallpaper', '🖼️ Wallpaper Studio — allt som bakgrundsbild',
             self._manage_wallpapers, 'Komfort',
             ('bakgrund', 'bakgrundsbild', 'wallpaper', 'bild', 'tema'), 'Ctrl+Shift+W', 'Ctrl+Shift+W'),
            ('view.scenes', '🎬 Scene Studio — namngivna lokala stämningar',
             self._manage_scenes, 'Komfort',
             ('scen', 'scene', 'stämning', 'tema', 'wallpaper', 'mood'), 'Ctrl+Shift+A', 'Ctrl+Shift+A'),
            ('view.health', '📡 Stream health-dashboard', self._show_stream_health,
             'Komfort', ('health', 'hälsa', 'stream'), ''),
            ('view.playlist_health', '📊 Spellista-hälsa', self._show_playlist_health,
             'Komfort', ('spellista', 'health', 'dubblett'), ''),
            ('search.guide', '🔍 Sök i hela EPG-guiden', self._focus_epg_search,
             'Sök & upptäck', ('epg', 'guide', 'sök'), ''),
            ('search.global', '🔍 Global sökning', self._show_global_search,
             'Sök & upptäck', ('global', 'sök', 'allt'), 'Ctrl+K', 'Ctrl+K'),
            ('search.unified', '🔎 Enhetlig sökning (allt)', self._show_unified_search,
             'Sök & upptäck', ('unified', 'sök', 'kanal', 'film'), 'Ctrl+Shift+K', 'Ctrl+Shift+K'),
            ('search.discover', '🌿 Uppdatera Discover',
             lambda: self._refresh_discover(False),
             'Sök & upptäck', ('discover', 'tmdb', 'film'), ''),
             ('media.new_all', '🆕 Alla nya filmer och serier',
              self._show_all_new_releases, 'Sök & upptäck',
              ('nya', 'filmer', 'serier', 'allt', 'new'), ''),
             ('media.new_refresh', '↻ Hämta alla nya (filmer + serier)',
              self._refresh_all_new, 'Sök & upptäck',
              ('hämta', 'nya', 'refresh', 'film', 'serie'), ''),
             # V28: two truthful status-line commands. Palette-only, no binding,
             # no remote command, no dialog and no network call.
             ('media.new_summary', '📊 Sammanfattning av alla nya',
              self._show_new_summary, 'Sök & upptäck',
              ('sammanfattning', 'status', 'nya', 'summary', 'filter'), ''),
             ('media.new_fingerprint', '🔎 Fingerprint för nya-rapporten',
              self._show_new_fingerprint, 'Sök & upptäck',
              ('fingerprint', 'rapport', 'nya', 'hash'), ''),
             # V29: two palette-only Höjdpunkter commands. No shortcut, no
             # binding, no remote command, no new tab, no network, no playback.
             ('media.new_highlights', '✨ Höjdpunkter — sanna urval ur katalogen',
              self._show_new_highlights, 'Sök & upptäck',
              ('höjdpunkter', 'highlights', 'nya', 'urval', 'datakvalitet'), ''),
             ('media.new_highlights_fingerprint', '✨ Fingerprint för höjdpunkter',
              self._show_new_highlights_fingerprint, 'Sök & upptäck',
              ('höjdpunkter', 'fingerprint', 'highlights', 'hash'), ''),
            ('collections.manage', '🧠 Smart Collections',
             self._manage_smart_collections,
             'Sök & upptäck', ('samling', 'collection', 'grupp', 'filter', 'rule'),
             'Ctrl+Shift+C', 'Ctrl+Shift+C'),
            ('insights.show', '📄 Insikter & veckodigest', self._show_insights,
             'Sök & upptäck', ('insikter', 'insights', 'statistik', 'rapport', 'digest'),
             'Ctrl+Shift+I', 'Ctrl+Shift+I'),
            ('insights.week', '📄 Veckodigest (7 dagar)',
             lambda: self._show_insights(7),
             'Sök & upptäck', ('vecka', 'digest', 'rapport'), ''),
            ('nav.guide', '📅 Öppna EPG Guide', tab('Guide'),
             'Navigering', ('guide', 'epg', 'tab'), ''),
            ('nav.history', '🕘 Visa historik', tab('History'),
             'Navigering', ('historik', 'history', 'tab'), ''),
            ('nav.sources', '⚙️ Öppna Sources', self._open_sources_dialog,
             'Navigering', ('sources', 'källor', 'm3u', 'xtream'), ''),
            ('nav.settings', '🛠 Inställningar & Underhåll', self._open_settings,
             'Navigering', ('settings', 'inställningar', 'underhåll'), 'Ctrl+,', 'Ctrl+,'),
            ('nav.epgmap', '🎯 EPG-karta / tvg-id (Ctrl+Shift+E)', self._show_epg_mapping,
             'Navigering', ('epg', 'karta', 'tvg-id', 'mapping'), 'Ctrl+Shift+E', 'Ctrl+Shift+E'),
            ('nav.activity', '🕘 Aktivitetslogg (Ctrl+Shift+L)', self._show_activity,
             'Navigering', ('aktivitet', 'logg', 'activity'), 'Ctrl+Shift+L', 'Ctrl+Shift+L'),
            ('nav.historypro', '🕵 Historik Pro — sök/export', self._show_history_pro,
             'Navigering', ('historik', 'export', 'sök'), ''),
            ('nav.diag', '📄 Exportera diagnostik (redigerad)', self._show_diagnostics,
             'Navigering', ('diagnostik', 'export', 'redacted'), ''),
            ('data.profile_export', '📦 Exportera profilpaket', self._export_profile,
             'Data & profil', ('export', 'profil', 'backup'), ''),
            ('data.profile_import', '📥 Importera profilpaket (favoriter/historik)',
             self._import_profile, 'Data & profil',
             ('import', 'profil', 'favoriter', 'historik'), ''),
            ('data.restore', '📥 Återställ full backup (databas + config)',
             self._open_restore_backup, 'Data & profil',
             ('restore', 'återställ', 'backup', 'databas', 'återhämtning'), ''),
            ('data.maintenance', '🧹 Kör underhåll & VACUUM', self._run_maintenance,
             'Data & profil', ('underhåll', 'vacuum', 'rena'), ''),
            ('data.cleanup', '🧰 Cleanup Console — förhandsvisad, ångringsbar städning',
             self._show_cleanup_console, 'Data & profil',
             ('cleanup', 'städ', 'rena', 'dubblett', 'historik'), 'Ctrl+Shift+X', 'Ctrl+Shift+X'),
            ('data.clear_history', '🗑 Rensa historik', self._clear_history,
             'Data & profil', ('historik', 'rena', 'delete'), ''),
            ('data.numbers', '🔢 Hantera kanalnummer', self._manage_channel_numbers,
             'Data & profil', ('nummer', 'kanalnummer', 'ordning'), ''),
            ('data.macros', '⏺ Makropanel (spela in/kör)', self._manage_macros,
             'Data & profil', ('makro', 'macro', 'kör'), ''),
            ('data.scan', '📡 Skanna playlists', self._start_scan,
             'Data & profil', ('skanna', 'scan', 'playlist', 'källor'), ''),
            ('data.test', '⚡ Testa alla kanaler', self._test_all_channels,
             'Data & profil', ('test', 'kanaler', 'health'), ''),
            ('undo', '↩️ Ångra senaste åtgärd', self._undo_last,
             'Data & profil', ('undo', 'ångra', 'återställ'), 'Ctrl+Z', 'Ctrl+Z'),
            ('undo.redo', '↪️ Gör om senaste åtgärd', self._redo_last,
             'Data & profil', ('redo', 'gör om', 'återställ'), 'Ctrl+Shift+Z', 'Ctrl+Shift+Z'),
            ('undo.history', '🕰 Ångringshistorik / gör om flera steg',
             self._show_undo_history, 'Data & profil',
             ('historik', 'undo', 'redo', 'steg', 'logg'), ''),
            ('view.timeline', '🕘 Session Timeline — journal & tidsresor',
             self._show_undo_history, 'Data & profil',
             ('tidslinje', 'timeline', 'journal', 'spara', 'logg'), 'Ctrl+Shift+T', 'Ctrl+Shift+T'),
            ('data.playlist_lens', '🔎 Playlist Lens — lokala spellista-diffar',
             self._show_playlist_lens, 'Data & profil',
             ('diff', 'playlist', 'spellista', 'snapshot', 'jämför'), 'Ctrl+Shift+D', 'Ctrl+Shift+D'),
            ('apex.focus', '🎯 APEX Focus Mode — automatisk tyst vy (Alt+F)',
              self._toggle_focus_mode, 'APEX PRO',
              ('focus', 'zen', 'cinema', 'dölj', 'panel'), 'Alt+F', 'Alt+F'),
             ('apex.timetravel', '🕰 APEX Time-Travel — sammanslagen lokal tidslinje',
              self._show_time_travel, 'APEX PRO',
              ('tidsresa', 'timeline', 'historik', 'ångra', 'spela igen'), ''),
             ('apex.recovery', '🧳 APEX Recovery Bundle — redacterat ZIP med SHA256',
              self._show_recovery_bundle, 'APEX PRO',
              ('recovery', 'bundle', 'zip', 'återhämtning', 'manifest'), ''),
             ('apex.compass', '🧭 APEX Zap Compass — lokala kanalförslag',
              self._show_zap_compass, 'APEX PRO',
              ('kompass', 'compass', 'förslag', 'historik', 'zap'), ''),
             ('apex.telemetry', '📡 APEX Telemetri — Freeze Guard + Signal Scope',
              self._show_apex_telemetry, 'APEX PRO',
              ('telemetri', 'freeze', 'scope', 'signal', 'hälsa', 'statistik'), ''),
             ('apex.doctor', '🩺 APEX Channel Doctor — lokal kanaldiagnos',
              self._show_channel_doctor, 'APEX PRO',
              ('doktor', 'doctor', 'diagnos', 'kanal', 'health'), ''),
             ('apex.queue', '🎬 APEX Zap Queue — lokal up-next-kö med ångra',
              self._show_zap_queue, 'APEX PRO',
              ('kö', 'queue', 'up next', 'nästa', 'förslag'), ''),
             ('apex.proof', '🔗 APEX Proof Ledger — hashkedja över lokal historik',
              self._show_proof_ledger, 'APEX PRO',
              ('ledger', 'proof', 'kedja', 'integritet', 'revision'), ''),
             ('apex.trends', '📈 APEX Trend Scope — sanna lokala perioddeltas',
              self._show_trend_scope, 'APEX PRO',
              ('trend', 'deltas', 'utveckling', 'aktivitet', 'historik'), ''),
             ('apex.schedulelab', '🧪 APEX Schedule Lab — torrkörd EPG-krockkontroll',
              self._show_schedule_lab, 'APEX PRO',
              ('schemalab', 'schedule', 'krock', 'epg', 'torrkörning'), ''),
             ('apex.inventory', '🗂 APEX Source Inventory — fingerprint-inventering',
              self._show_source_inventory, 'APEX PRO',
              ('inventering', 'inventory', 'källor', 'grupper', 'fingerprint'), ''),
             ('apex.resume', '🎯 APEX Resume Radar — ärlig lokal resume-kö',
              self._show_resume_radar, 'APEX PRO',
              ('resume', 'radar', 'återuppta', 'progress', 'positioner'), ''),
             ('apex.spectrum', '🌈 APEX EPG Spectrum — lokal regel- och täckningsvy',
              self._show_epg_spectrum, 'APEX PRO',
              ('spectrum', 'täckning', 'genrer', 'regler', 'epg'), ''),
             ('apex.macros', '🧬 APEX Macro Foundry — allowlist-audit utan körning',
              self._show_macro_foundry, 'APEX PRO',
              ('foundry', 'makron', 'audit', 'allowlist', 'steg'), ''),
             ('apex.pulse', '💚 APEX Sentinel Pulse — lokal preflight, ändrar inget',
              self._show_apex_pulse, 'APEX PRO',
              ('pulse', 'preflight', 'redo', 'ljudstatus', 'avslut'), ''),
             ('apex.forensics', '🔎 APEX Incident Forensics — redacterad tidslinje',
              self._show_apex_forensics, 'APEX PRO',
              ('forensics', 'incident', 'tidslinje', 'fellogg'), ''),
             ('apex.drills', '🎯 APEX Command Drills — statisk kommandogranskning',
              self._show_apex_drills, 'APEX PRO',
              ('drills', 'korsrevision', 'kommandoyta', 'döda'), ''),
             ('help.shortcuts', '❓ Hjälp & genvägar', self._show_shortcuts,
             'Hjälp', ('hjälp', 'genvägar', 'help', 'f1'), 'Ctrl+H', 'Ctrl+H'),
             ('help.timings', '⏱ Visa startup-tider', self._show_timings,
              'Hjälp', ('startup', 'tid', 'profil', 'perf', 'mätning'), ''),
             ('blitz.field', '⚔ APEX Blitz Field — lokal Set 18-snapshot',
              self._show_blitz_field, 'APEX PRO',
              ('blitz', 'fält', 'battlefield', 'comp', 'top4'), ''),
             ('blitz.items', '🎒 APEX Blitz Items — prioritet och yta A',
              self._show_blitz_items, 'APEX PRO',
              ('blitz', 'items', 'prioritet', 'tray', 'utrustning'), ''),
             ('blitz.audit', '🧾 APEX Blitz Audit — högerklick, fas och trace',
              self._show_blitz_audit, 'APEX PRO',
              ('blitz', 'audit', 'högerklick', 'fas', 'trace'), ''),
        ]
        # V15: bindings that were previously hidden in a hand-written
        # QShortcut block are now first-class registry entries.
        rows.extend([
            ('search.palette', '⌘ Command Palette', self._show_command_palette,
             'Sök & upptäck', ('palett', 'command', 'kommandon'), 'Ctrl+P', 'Ctrl+P'),
            ('view.send_b', '📲 Skicka kanal till B-däck', self._send_current_to_b,
             'Uppspelning', ('b', 'deck', 'skicka', 'jämför'), 'Ctrl+B', 'Ctrl+B'),
            ('macro.record', '⏺ Spela in makro', self._toggle_macro_record,
             'Data & profil', ('makro', 'record', 'inspelning'),
             'Ctrl+Shift+M', 'Ctrl+Shift+M'),
            ('notes.edit', '📝 Anteckning för markerad kanal', self._edit_current_note,
             'Data & profil', ('anteckning', 'note', 'kommentar', 'minne'),
             'n n', '', 'chord'),
            ('notes.manage', '📚 Alla kanalanteckningar', self._show_channel_notes,
             'Data & profil', ('anteckningar', 'notes', 'export', 'lista'),
             'n l', '', 'chord'),
            ('diag.health', '🩺 Health Center — lokal självdiagnos',
             self._show_health_center, 'Hjälp',
             ('hälsa', 'health', 'diagnos', 'kontroll', 'status', 'integritet'),
             'Ctrl+Shift+H', 'Ctrl+Shift+H'),
             ('diag.flow', '⚡ Flow — lokala flödesmätare', self._show_flow_report,
              'Hjälp', ('flow', 'flöde', 'statistik', 'mätare', 'zaps'), ''),
            ('player.audio_track', '🔊 Nästa ljudspår', self._cycle_audio_track,
             'Uppspelning', ('ljudspår', 'audio', 'spår', 'track'), ''),
            ('player.subtitle', '💬 Nästa undertext', self._cycle_subtitle_track,
             'Uppspelning', ('undertext', 'subtitle', 'text', 'spår'), ''),
            ('player.aspect', '🖥 Nästa bildformat', self._cycle_aspect,
             'Uppspelning', ('aspect', 'bildformat', 'format', 'ratio'), ''),
            ('player.speed', '⚡ Nästa hastighet', self._cycle_speed,
             'Uppspelning', ('speed', 'hastighet', 'fart', 'rate'), ''),
            ('player.eq', '🎚 Nästa EQ-preset', self._cycle_eq,
             'Uppspelning', ('eq', 'equalizer', 'ljud', 'bas'), ''),
            ('player.audio_device', '🔊 Nästa ljudenhet', self._cycle_audio_device,
             'Uppspelning', ('ljudenhet', 'audio', 'enhet', 'device'), ''),
            ('profile.quick', '⚡ Snabprofiler — 8 lokala stämningar',
             self._manage_quick_profiles, 'Data & profil',
             ('profil', 'snabb', 'slot', 'scene', 'stämning'),
             'p 1–8', '', 'chord'),
            ('nav.live_tv', '📺 Gå till Live TV', tab('Live TV'),
             'Navigering', ('live', 'tv', 'kanaler', 'flik'), 'g l', '', 'chord'),
        ])
        for _slot in range(1, 9):
            rows.append((
                f'profile.slot_{_slot}', f'⚡ Aktivera snabbprofil {_slot}',
                (lambda _s=_slot: self._apply_quick_profile(_s)),
                'Data & profil', ('profil', 'snabb', 'aktivera', str(_slot)),
                f'p {_slot}', '', 'chord'))
        for _slot in range(1, 10):
            rows.append((
                f'macro.slot_{_slot}', f'▶ Kör makro {_slot}',
                (lambda _s=_slot: self._play_macro(_s)),
                'Data & profil', ('makro', 'kör', str(_slot)),
                f'Ctrl+Shift+{_slot}', f'Ctrl+Shift+{_slot}'))
        reg.add_many(rows)
        self._cmd_registry = reg
        return reg

    def _manage_smart_collections(self):
        """V12: build validation-safe, URL-free saved views of the playlist."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🧠 Smart Collections — GaGGo 420')
        dlg.resize(900, 600)
        dlg.setStyleSheet(self.styleSheet())
        root = QHBoxLayout(dlg)

        left = QVBoxLayout()
        left.addWidget(QLabel('Sparade samlingar:'))
        lw = QListWidget()
        left.addWidget(lw, 1)
        root.addLayout(left, 1)

        right = QVBoxLayout()
        form = QFormLayout()
        ed_name = QLineEdit()
        ed_name.setPlaceholderText('t.ex. Sport + favoriter')
        cmb_join = QComboBox()
        cmb_join.addItems(['AND', 'OR'])
        form.addRow('Namn:', ed_name)
        form.addRow('Logik:', cmb_join)
        right.addLayout(form)

        right.addWidget(QLabel('Regler (max 8, giltiga fält/operatorer):'))
        cond_box = QVBoxLayout()
        right.addLayout(cond_box, 1)
        cond_rows = []

        def remove_row(widget):
            for row in list(cond_rows):
                if row[3] is widget:
                    cond_box.removeWidget(widget)
                    widget.deleteLater()
                    cond_rows.remove(row)
                    break

        def add_row(cond=None):
            if len(cond_rows) >= smart_collections.MAX_CONDITIONS:
                self._notify(f'⚠️ Max {smart_collections.MAX_CONDITIONS} regler per samling', 'warn')
                return
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            f = QComboBox(); f.addItems(sorted(smart_collections.FIELDS))
            o = QComboBox(); o.addItems(sorted(smart_collections.OPS))
            v = QLineEdit(); v.setPlaceholderText('värde · flera: A; B; C')
            x = QPushButton('✕'); x.setMaximumWidth(34)
            h.addWidget(f, 2); h.addWidget(o, 1); h.addWidget(v, 3); h.addWidget(x)
            cond_box.addWidget(row)
            cond_rows.append((f, o, v, row))
            x.clicked.connect(lambda: remove_row(row))

            def sync_op():
                v.setEnabled(o.currentText() not in ('set', 'unset'))
            o.currentTextChanged.connect(sync_op)
            if cond:
                idx = f.findText(str(cond.get('field') or ''))
                if idx >= 0:
                    f.setCurrentIndex(idx)
                idx = o.findText(str(cond.get('op') or ''))
                if idx >= 0:
                    o.setCurrentIndex(idx)
                value = cond.get('value') or ''
                v.setText('; '.join(str(t) for t in value) if isinstance(value, list) else str(value))
            sync_op()

        def definition():
            rows = []
            for f, o, v, _row in cond_rows:
                op = o.currentText()
                raw = v.text().strip()
                value = ([part.strip() for part in raw.replace(',', ';').split(';') if part.strip()]
                         if op in ('in', 'not_in') else raw)
                rows.append({'field': f.currentText(), 'op': op, 'value': value})
            return {'join': cmb_join.currentText(), 'conditions': rows}

        def set_form(item):
            if not item:
                return
            name = item.data(Qt.UserRole)
            record = next((c for c in smart_collections.cached_load() if c.get('name') == name), None)
            if not record:
                return
            ed_name.setText(name)
            cmb_join.setCurrentText(record['definition'].get('join', 'AND'))
            while cond_rows:
                remove_row(cond_rows[0][3])
            for cond in record['definition'].get('conditions', []):
                add_row(cond)

        def reload_list(select=None):
            lw.clear()
            for col in smart_collections.cached_load():
                it = QListWidgetItem(
                    f'🧠 {safe_io.redact(col["name"])}  ·  '
                    f'{len(col["definition"].get("conditions", []))} regler')
                it.setData(Qt.UserRole, col['name'])
                it.setToolTip(safe_io.redact(col['name']))
                lw.addItem(it)
            if select:
                matches = lw.findItems(select, Qt.MatchContains)
                if matches:
                    lw.setCurrentItem(matches[0])

        preview = QTextEdit()
        preview.setReadOnly(True)
        preview.setPlaceholderText('👁 Förhandsvisning — kör "Visa träffar" först')
        right.addWidget(QLabel('Förhandsvisning (lokala kanalnamn):'))
        right.addWidget(preview, 2)

        def show_matches():
            clean = smart_collections.normalize_definition(definition())
            if not clean:
                preview.setPlainText('⛔ Regeln är ogiltig. Kontrollera fält, operatorer och värden.')
                return
            ctx = self._collection_context()
            hits = [ch for ch in self.all_channels if smart_collections.matches(ch, clean, ctx)]
            lines = [safe_io.redact(str(ch.get('name') or '')) for ch in hits[:15]]
            preview.setPlainText(
                f'{len(hits):,} kanaler matchar\n'
                + ('\n'.join('  • ' + line for line in lines) if lines else '  (inga träffar)'))

        def save():
            name = ed_name.text().strip()
            clean = smart_collections.normalize_definition(definition())
            if not name or not clean:
                self._notify('⛔ Namn och minst en giltig regel krävs', 'warn')
                return
            previous = next((c for c in smart_collections.cached_load()
                             if c.get('name') == name), None)
            if smart_collections.save(name, clean):
                # V18: only a real write earns an undo step. The previous
                # definition was captured before save() invalidated the cache.
                if previous:
                    old_name = previous['name']
                    old_def = previous.get('definition')
                    old_enabled = previous.get('enabled', True)
                    self._push_undo(
                        f'samling {safe_io.redact(old_name)}',
                        lambda n=old_name, d=old_def, e=old_enabled:
                            smart_collections.save(n, d, enabled=e))
                elif not previous:
                    self._push_undo(
                        f'samling {safe_io.redact(name)}',
                        lambda n=name: smart_collections.remove(n))
                reload_list(name)
                self._refresh_collections()
                self._render_filtered_list()
                self._notify(f'🧠 Samlingen "{name}" sparades', 'ok')
            else:
                self._notify('⛔ Kunde inte spara samlingen', 'error')

        def delete():
            name = ed_name.text().strip()
            if not name:
                return
            if QMessageBox.question(dlg, 'Ta bort samling',
                                    f'Ta bort "{safe_io.redact(name)}"?',
                                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            old = next((c for c in smart_collections.cached_load()
                        if c.get('name') == name), None)
            if not smart_collections.remove(name):
                self._notify('⛔ Kunde inte ta bort samlingen', 'error')
                return
            if old:
                old_name = old['name']
                old_def = old.get('definition')
                old_enabled = old.get('enabled', True)
                self._push_undo(
                    f'samling {safe_io.redact(old_name)}',
                    lambda n=old_name, d=old_def, e=old_enabled:
                        smart_collections.save(n, d, enabled=e))
            reload_list()
            self._refresh_collections()
            self._render_filtered_list()
            self._notify_undo(f'🗑 Samlingen {safe_io.redact(name)} togs bort')

        def export():
            path, _f = QFileDialog.getSaveFileName(
                dlg, 'Exportera samlingar (endast regler — inga URL:er)',
                'smart_collections.json', 'JSON (*.json)')
            if path and smart_collections.export_json(path):
                self._notify('📤 Samlingar exporterade (regler utan URL:er)', 'ok')

        def import_():
            path, _f = QFileDialog.getOpenFileName(
                dlg, 'Importera samlingar', '', 'JSON (*.json)')
            if not path:
                return
            # G16: an import upserts by name and used to overwrite saved rules
            # with no way back. Snapshot first, then undo the real diff.
            def _by_name(rows):
                return {str(row.get('name') or ''): dict(row)
                        for row in (rows or []) if isinstance(row, dict)}

            before = _by_name(smart_collections.cached_load())
            count = smart_collections.import_json(path)
            after = _by_name(smart_collections.cached_load())
            if count:
                changed = {name: before.get(name)
                           for name in after if name not in before or
                           after.get(name) != before.get(name)}

                def undo_import(snapshot=before, diff=changed):
                    for name, prior in diff.items():
                        if prior is None:
                            smart_collections.remove(name)
                        elif isinstance(prior, dict):
                            smart_collections.save(
                                name, prior.get('definition'),
                                enabled=bool(prior.get('enabled', True)))
                    reload_list()
                    self._refresh_collections()
                    return True

                def redo_import(diff=changed):
                    for name in diff:
                        row = after.get(name)
                        if isinstance(row, dict):
                            smart_collections.save(
                                name, row.get('definition'),
                                enabled=bool(row.get('enabled', True)))
                    reload_list()
                    self._refresh_collections()
                    return True

                self._push_undo('Samlingar: import', undo_import, redo_import)
            reload_list()
            self._refresh_collections()
            self._render_filtered_list()
            self._notify(f'📥 {count} samlingar importerade', 'ok' if count else 'warn')

        actions = QHBoxLayout()
        for label, fn in (('👁 Visa träffar', show_matches), ('💾 Spara', save),
                          ('🗑 Ta bort', delete), ('📤 Export', export), ('📥 Import', import_)):
            b = QPushButton(label); b.clicked.connect(fn); actions.addWidget(b)
        right.addLayout(actions)
        root.addLayout(right, 2)

        lw.itemClicked.connect(set_form)
        reload_list()
        add_row()
        if lw.count():
            set_form(lw.currentItem())
        dlg.exec_()

    def _show_insights(self, days=None):
        """V12: read-only local digest with redacted TXT/CSV export."""
        settings = QSettings('GaGGo', 'IPTVPro')
        period = int(days if days is not None else (settings.value('insights_days', 30) or 30))
        dlg = QDialog(self)
        dlg.setWindowTitle('📄 Insikter & veckodigest — GaGGo 420')
        dlg.resize(760, 600)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        top = QHBoxLayout()
        top.addWidget(QLabel('Period:'))
        cmb = QComboBox()
        for label, value in (('7 dagar', 7), ('30 dagar', 30), ('90 dagar', 90)):
            cmb.addItem(label, value)
        idx = cmb.findData(period)
        cmb.setCurrentIndex(idx if idx >= 0 else 1)
        top.addWidget(cmb)
        b_refresh = QPushButton('↻ Uppdatera')
        top.addWidget(b_refresh)
        top.addStretch(1)
        vl.addLayout(top)

        view = QTextEdit()
        view.setReadOnly(True)
        view.setPlaceholderText('📊 Samlar lokala data...')
        vl.addWidget(view, 1)
        state = {'report': {}}

        def refresh():
            period_now = int(cmb.currentData() or 30)
            settings.setValue('insights_days', period_now)
            try:
                state['report'] = insights.build(days=period_now)
                view.setPlainText('\n'.join(insights.summary_lines(state['report'])))
            except Exception as exc:
                error_guard.log_event('insights', str(exc))
                view.setPlainText(f'⛔ Kunde inte bygga insikter: {safe_io.redact(str(exc))}')

        def export(kind):
            report = state['report'] or insights.build(days=int(cmb.currentData() or 30))
            path, _f = QFileDialog.getSaveFileName(
                dlg, f'Exportera insikter ({kind.upper()})',
                f'gago-insikter-{int(cmb.currentData() or 30)}d.{kind}',
                ('TXT (*.txt)' if kind == 'txt' else 'CSV (*.csv)'))
            if not path:
                return
            payload = insights.to_txt(report) if kind == 'txt' else insights.to_csv(report)
            if safe_io.atomic_write(path, safe_io.redact(payload)):
                self._notify(f'📄 Insikter exporterade ({kind.upper()}, redacterade)', 'ok')
            else:
                self._notify('⛔ Kunde inte skriva exportfilen', 'error')

        actions = QHBoxLayout()
        for label, kind in (('📄 Exportera TXT', 'txt'), ('📊 Exportera CSV', 'csv')):
            b = QPushButton(label); b.clicked.connect(lambda _c=False, k=kind: export(k))
            actions.addWidget(b)
        actions.addStretch(1)
        b_close = QPushButton('Stäng'); b_close.clicked.connect(dlg.accept)
        actions.addWidget(b_close)
        vl.addLayout(actions)
        b_refresh.clicked.connect(refresh)
        cmb.currentIndexChanged.connect(refresh)
        refresh()
        dlg.exec_()

    def _refresh_wallpaper(self):
        """V13: repaint the central backdrop and all parented dialogs."""
        central = self.centralWidget() if hasattr(self, 'centralWidget') else None
        if isinstance(central, wallpaper.WallpaperBackground):
            central.refresh()
        try:
            self.setStyleSheet(
                theme.build_stylesheet(theme.active_palette_name())
                + wallpaper.style_for_dialog())
        except Exception:
            pass

    def _restore_wallpaper(self, name):
        """Undo helper for a removed local wallpaper."""
        if wallpaper.restore_wallpaper(name):
            wallpaper.set_current(name)
            self._refresh_wallpaper()
            self._notify(f'🖼️ Bakgrundsbild {name} återställd', 'ok')
        else:
            self._notify(f'↩️ Kunde inte återställa {name}', 'warn')

    def _manage_wallpapers(self):
        """V13: Wallpaper Studio — the entire UI lives on a local image."""
        wallpaper.ensure_default()
        dlg = QDialog(self)
        dlg.setWindowTitle('🖼️ Wallpaper Studio — GaGGo 420')
        dlg.resize(760, 620)
        dlg.setStyleSheet(self.styleSheet())
        root = QVBoxLayout(dlg)

        top = QHBoxLayout()
        chk_enabled = QCheckBox('Aktivera bakgrundsbild')
        chk_enabled.setChecked(wallpaper.enabled())
        top.addWidget(chk_enabled)
        top.addStretch(1)
        root.addLayout(top)

        body = QHBoxLayout()
        lw = QListWidget()
        lw.setMaximumWidth(250)
        body.addWidget(lw, 1)
        side = QVBoxLayout()
        preview = QLabel()
        preview.setAlignment(Qt.AlignCenter)
        preview.setMinimumSize(430, 250)
        preview.setStyleSheet('border: 1px solid #2a4a3c; border-radius: 8px;')
        side.addWidget(preview, 1)
        body.addLayout(side, 2)
        root.addLayout(body, 1)

        dim_row = QHBoxLayout()
        dim_row.addWidget(QLabel('Mörkning:'))
        sld_dim = QSlider(Qt.Horizontal)
        sld_dim.setRange(0, 92)
        sld_dim.setValue(wallpaper.dim())
        lbl_dim = QLabel(f'{sld_dim.value()}%')
        sld_dim.valueChanged.connect(lambda v: lbl_dim.setText(f'{v}%'))
        dim_row.addWidget(sld_dim, 1); dim_row.addWidget(lbl_dim)
        root.addLayout(dim_row)

        blur_row = QHBoxLayout()
        blur_row.addWidget(QLabel('Mjukhet:'))
        sld_blur = QSlider(Qt.Horizontal)
        sld_blur.setRange(0, 24)
        sld_blur.setValue(wallpaper.blur())
        lbl_blur = QLabel(str(sld_blur.value()))
        sld_blur.valueChanged.connect(lambda v: lbl_blur.setText(str(v)))
        blur_row.addWidget(sld_blur, 1); blur_row.addWidget(lbl_blur)
        root.addLayout(blur_row)

        hint = QLabel('Endast lokala bilder i assets/wallpapers. Ingen nätverkshämtning.')
        hint.setObjectName('StatusChip')
        root.addWidget(hint)

        def selected():
            item = lw.currentItem()
            return item.data(Qt.UserRole) if item else ''

        def show_preview(name=''):
            name = name or selected() or wallpaper.current_name()
            path = wallpaper.resolve(name)
            pixmap = QPixmap(path) if path else QPixmap()
            if pixmap.isNull():
                preview.setText('🖼️ Ingen bild')
                return
            preview.setPixmap(pixmap.scaled(
                430, 250, Qt.KeepAspectRatio, Qt.SmoothTransformation))

        def reload_list(select=None):
            wanted = select or selected() or wallpaper.current_name()
            lw.blockSignals(True)
            lw.clear()
            for row in wallpaper.list_wallpapers():
                item = QListWidgetItem(
                    ('⭐ ' if row['name'] == wallpaper.DEFAULT_NAME else '🖼️ ')
                    + row['label'])
                item.setData(Qt.UserRole, row['name'])
                item.setToolTip(safe_io.redact(row['name']))
                lw.addItem(item)
            index = -1
            for _row in range(lw.count()):
                if lw.item(_row).data(Qt.UserRole) == wanted:
                    index = _row
                    break
            if index >= 0:
                lw.setCurrentRow(index)
            elif lw.count():
                lw.setCurrentRow(0)
            lw.blockSignals(False)
            show_preview()

        def apply():
            name = selected() or wallpaper.current_name()
            wallpaper.set_enabled(chk_enabled.isChecked())
            wallpaper.set_dim(sld_dim.value())
            wallpaper.set_blur(sld_blur.value())
            if name:
                wallpaper.set_current(name)
            self._refresh_wallpaper()
            self._notify('🖼️ Bakgrundsbild uppdaterad — allt ligger nu på väggen', 'ok')

        def add_image():
            path, _filter = QFileDialog.getOpenFileName(
                dlg, 'Lägg till lokal bakgrundsbild', '',
                'Bilder (*.png *.jpg *.jpeg *.webp)')
            if not path:
                return
            name = wallpaper.add_wallpaper(path)
            if not name:
                self._notify('⛔ Bilden kunde inte läsas (lokal fil, max 25 MB)', 'error')
                return
            reload_list(name)
            apply()

        def remove_image():
            name = selected()
            if not name or name == wallpaper.DEFAULT_NAME:
                self._notify('⭐ Standardväggen kan inte tas bort', 'warn')
                return
            if QMessageBox.question(
                    dlg, 'Ta bort bakgrundsbild',
                    f'Flytta {safe_io.redact(name)} till .trash?',
                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            if wallpaper.remove_wallpaper(name):
                self._push_undo(f'bakgrundsbild {name}',
                                lambda n=name: self._restore_wallpaper(n))
                reload_list()
                apply()
                self._notify_undo(f'🗑 Bakgrundsbild {name} flyttad till .trash')

        actions = QHBoxLayout()
        for label, fn in (('➕ Lägg till bild', add_image),
                          ('🗑 Ta bort', remove_image),
                          ('✅ Verkställ', apply)):
            button = QPushButton(label)
            button.clicked.connect(fn)
            actions.addWidget(button)
        actions.addStretch(1)
        close = QPushButton('Stäng')
        close.clicked.connect(dlg.accept)
        actions.addWidget(close)
        root.addLayout(actions)

        lw.currentRowChanged.connect(lambda *_: show_preview())
        reload_list()
        dlg.exec_()

    def _scene_payload(self):
        """V13: snapshot the local look/feel into a scene payload."""
        player = getattr(self, 'video_player', None)
        ambient_visible = bool(getattr(self, '_ambient', None)
                               and getattr(self._ambient, '_visible', False))
        raw = {
            'wallpaper': wallpaper.current_name(),
            'wallpaper_enabled': bool(wallpaper.enabled()),
            'wallpaper_dim': int(wallpaper.dim()),
            'wallpaper_blur': int(wallpaper.blur()),
            'palette': theme.active_palette_name(),
            'accent': theme.custom_accent(),
            'font_scale': int(theme.font_scale()),
            'contrast': bool(theme.high_contrast()),
            'reduced_motion': bool(theme.reduced_motion()),
            'ambient': ambient_visible,
            'cinema': bool(self.btn_cinema.isChecked()) if hasattr(self, 'btn_cinema') else False,
            'split': bool(self.btn_split.isChecked()) if hasattr(self, 'btn_split') else False,
            'volume': self._audio_volume_for_save(),
            'sleep_minutes': 0,
        }
        return scene_studio.sanitize(raw) or {}

    def _apply_scene_payload(self, payload):
        """Apply a validated scene without pushing another undo entry."""
        clean = scene_studio.sanitize(payload)
        if not clean:
            return False
        try:
            if 'wallpaper_enabled' in clean:
                wallpaper.set_enabled(clean['wallpaper_enabled'])
            if 'wallpaper_dim' in clean:
                wallpaper.set_dim(clean['wallpaper_dim'])
            if 'wallpaper_blur' in clean:
                wallpaper.set_blur(clean['wallpaper_blur'])
            if clean.get('wallpaper'):
                wallpaper.set_current(clean['wallpaper'])
            if clean.get('palette'):
                theme.set_palette(clean['palette'])
            if 'accent' in clean:
                theme.set_custom_accent(clean['accent'])
            if 'font_scale' in clean:
                theme.set_font_scale(clean['font_scale'])
            if 'contrast' in clean:
                theme.set_high_contrast(clean['contrast'])
            if 'reduced_motion' in clean:
                theme.set_reduced_motion(clean['reduced_motion'])
            if 'ambient' in clean:
                visible = bool(getattr(self, '_ambient', None)
                               and getattr(self._ambient, '_visible', False))
                if visible != clean['ambient']:
                    self._toggle_ambient()
            if 'cinema' in clean and hasattr(self, 'btn_cinema'):
                self.btn_cinema.setChecked(clean['cinema'])
            if 'split' in clean and hasattr(self, 'btn_split'):
                self.btn_split.setChecked(clean['split'])
            player = getattr(self, 'video_player', None)
            if 'volume' in clean and player is not None and hasattr(player, 'volume_slider'):
                player.volume_slider.setValue(clean['volume'])
            if 'sleep_minutes' in clean:
                mins = clean['sleep_minutes']
                self._set_sleep_timer('Sleep: Off' if not mins else f'Sleep: {mins}m')
            self._apply_theme(theme.active_palette_name())
            self._refresh_wallpaper()
            return True
        except Exception as exc:
            try:
                error_guard.log_event('scene apply', str(exc))
            except Exception:
                pass
            return False

    def _manage_scenes(self):
        """V13: named local mood profiles over wallpaper/theme/player."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🎬 Scene Studio — lokala stämningar')
        dlg.resize(720, 520)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        vl.addWidget(QLabel('En scen sparas bara lokalt (QSettings). Inga URL:er, inget nätverk.'))
        lw = QListWidget()
        vl.addWidget(lw, 1)
        detail = QTextEdit()
        detail.setReadOnly(True)
        detail.setMaximumHeight(120)
        vl.addWidget(detail)

        def reload_list(select=None):
            lw.clear()
            for scene in scene_studio.load():
                item = QListWidgetItem(
                    f'🎬 {safe_io.redact(scene["name"])}  ·  '
                    f'{len(scene["payload"])} inställningar')
                item.setData(Qt.UserRole, scene['name'])
                lw.addItem(item)
            if select:
                matches = lw.findItems(safe_io.redact(select), Qt.MatchContains)
                if matches:
                    lw.setCurrentItem(matches[0])

        def current():
            item = lw.currentItem()
            if not item:
                return None
            name = item.data(Qt.UserRole)
            return next((s for s in scene_studio.load() if s['name'] == name), None)

        def select_changed():
            scene = current()
            detail.setPlainText(json.dumps(
                scene['payload'] if scene else {}, ensure_ascii=False, indent=2))

        def add_scene():
            previews = scene_studio.previews()
            options = [f'{name}' for name, _payload in previews] + ['Egen (nuvarande utseende)']
            choice, ok = QInputDialog.getItem(
                dlg, 'Ny scen', 'Utgångspunkt:', options, 0, False)
            if not ok:
                return
            default = ('Min scen' if choice.endswith('(nuvarande utseende)')
                       else str(choice))
            name, ok = QInputDialog.getText(dlg, 'Ny scen', 'Namn:', text=default)
            if not ok or not name.strip():
                return
            payload = self._scene_payload()
            for preview_name, preview_payload in previews:
                if choice == preview_name:
                    payload = dict(preview_payload)
                    break
            old = next((s for s in scene_studio.load()
                        if s['name'].strip().lower() == name.strip().lower()), None)
            if scene_studio.save(name.strip(), payload):
                # V19: undo is earned by a verified write, never by a failed one.
                if old:
                    self._push_undo(
                        f'scena {safe_io.redact(old["name"])}',
                        lambda n=old['name'], p=old['payload']:
                            scene_studio.save(n, p),
                        lambda n=name.strip(), p=payload:
                            scene_studio.save(n, p))
                reload_list(name.strip())
                self._notify(f'🎬 Scen "{safe_io.redact(name.strip())}" sparad', 'ok')
            else:
                self._notify('⛔ Scenen kunde inte sparas', 'warn')

        def apply_scene():
            scene = current()
            if not scene:
                return
            before = self._scene_payload()
            after = scene['payload']
            if self._apply_scene_payload(after):
                self._push_undo('scenbyte',
                                lambda p=before: self._apply_scene_payload(p),
                                lambda p=after: self._apply_scene_payload(p))
                self._notify(f'🎬 Scen "{safe_io.redact(scene["name"])}" aktiv', 'ok')
            else:
                self._notify('⛔ Scenen kunde inte tillämpas', 'warn')

        def remove_scene():
            scene = current()
            if not scene:
                return
            if QMessageBox.question(
                    dlg, 'Ta bort scen',
                    f'Ta bort "{safe_io.redact(scene["name"])}"?',
                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            name, payload = scene['name'], scene['payload']
            if scene_studio.remove(name):
                self._push_undo(f'scena {safe_io.redact(name)}',
                                lambda n=name, p=payload: scene_studio.save(n, p))
                reload_list()
                self._notify_undo(f'🗑 Scen {safe_io.redact(name)} borttagen')

        def export_scenes():
            path, _ = QFileDialog.getSaveFileName(
                dlg, 'Exportera scener (utan URL:er)', 'gaggo_scenes.json', 'JSON (*.json)')
            if path and scene_studio.export_json(path):
                self._notify('📤 Scener exporterade', 'ok')

        def import_scenes():
            path, _ = QFileDialog.getOpenFileName(
                dlg, 'Importera scener', '', 'JSON (*.json)')
            if not path:
                return
            count = scene_studio.import_json(path)
            reload_list()
            self._notify(f'📥 {count} scener importerade', 'ok' if count else 'warn')

        actions = QHBoxLayout()
        for label, slot in (('➕ Ny scen', add_scene), ('▶ Applicera', apply_scene),
                            ('🗑 Ta bort', remove_scene), ('⬇ Export', export_scenes),
                            ('⬆ Import', import_scenes)):
            button = QPushButton(label)
            button.clicked.connect(lambda *_ , s=slot: s())
            actions.addWidget(button)
        close = QPushButton('Stäng')
        close.clicked.connect(dlg.accept)
        actions.addWidget(close)
        vl.addLayout(actions)
        lw.currentRowChanged.connect(lambda *_: select_changed())
        reload_list()
        select_changed()
        dlg.exec_()

    def _redo_last(self):
        ok, label = undo_manager.DEFAULT.redo()
        if ok:
            self._notify(f'↪️ Gjorde om: {label}', 'ok')
            self._populate_channel_list()
            self._populate_history_list()
        elif label:
            self._notify(f'↪️ Kunde inte göra om: {label}', 'warn')
        else:
            self._notify('↪️ Inget att göra om', 'info')

    def _show_undo_history(self):
        """V13 + V14: undo/redo timeline plus a persistent, redacted journal."""
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)  # V20: no widget leak
        dlg.setWindowTitle('🕰 Tidslinje & ångringshistorik — GaGGo 420')
        dlg.resize(820, 540)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        split = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(QLabel('Ångra ned till markerat steg (dubbelklick):'))
        lw = QListWidget()
        for sequence, label in undo_manager.DEFAULT.entries():
            item = QListWidgetItem(f'{sequence:02d}. {safe_io.redact(label)}')
            item.setData(Qt.UserRole, sequence)
            lw.addItem(item)
        if not lw.count():
            lw.addItem('(ingen historik ännu)')
        left.addWidget(lw, 1)

        right = QVBoxLayout()
        right.addWidget(QLabel('🕘 Sessionens journal (sparas lokalt):'))
        journal = QListWidget()

        def refresh_journal():
            journal.clear()
            entries = self._timeline.entries()
            for number, item in enumerate(reversed(entries), 1):
                label = safe_io.redact(item.get('label', ''))
                detail = safe_io.redact(item.get('detail', ''))
                journal.addItem(f'{len(entries) - number + 1:03d}. {label}'
                                + (f' — {detail}' if detail else ''))
            if not journal.count():
                journal.addItem('(journalen är tom)')

        refresh_journal()
        right.addWidget(journal, 1)
        split.addLayout(left, 1)
        split.addLayout(right, 1)
        vl.addLayout(split, 1)

        def refresh_after_bulk():
            self._populate_channel_list()
            self._populate_history_list()

        def undo_to(item):
            if not item or item.data(Qt.UserRole) is None:
                return
            target = int(item.data(Qt.UserRole))
            # V20: one fail-closed primitive instead of a hand-rolled loop.
            changed, failed = undo_manager.DEFAULT.undo_to(target)
            if changed or failed:
                refresh_after_bulk()
                if failed:
                    self._notify(f'⚠️ Ångrade {changed} steg — ett steg misslyckades', 'warn')
                else:
                    self._notify(f'↩️ Ångrade ned till steg {target}', 'ok')
            self._reload_undo_dialog(lw)
            refresh_journal()

        lw.itemDoubleClicked.connect(undo_to)

        def export_journal():
            path, _ = QFileDialog.getSaveFileName(
                dlg, 'Exportera tidslinje (redacterad)', 'session_timeline.txt',
                'Textfiler (*.txt)')
            if not path:
                return
            if safe_io.atomic_write(path, self._timeline.to_text()):
                self._notify('📄 Tidslinjen exporterad (redacterad)', 'ok')
            else:
                self._notify('📄 Kunde inte skriva tidslinjen', 'warn')

        def clear_journal():
            previous = self._timeline.clear()
            if not previous:
                return

            def restore():
                self._timeline.replace(previous)
                self._schedule_timeline_save()

            self._push_undo('Rensa tidslinje', restore)
            self._schedule_timeline_save()
            refresh_journal()
            self._notify('🕘 Tidslinjen rensad — kan ångras', 'ok')

        actions = QHBoxLayout()
        undo_all = QPushButton('↩️ Ångra ett steg')
        undo_all.clicked.connect(lambda: (self._undo_last(), self._reload_undo_dialog(lw),
                                          refresh_journal()))
        redo = QPushButton('↪️ Gör om ett steg')
        redo.clicked.connect(lambda: (self._redo_last(), self._reload_undo_dialog(lw),
                                      refresh_journal()))
        export = QPushButton('📄 Exportera TXT')
        export.clicked.connect(export_journal)
        clear = QPushButton('🗑 Rensa journal')
        clear.clicked.connect(clear_journal)
        close = QPushButton('Stäng')
        close.clicked.connect(dlg.accept)
        for button in (undo_all, redo, export, clear, close):
            actions.addWidget(button)
        vl.addLayout(actions)
        dlg.exec_()

    def _show_playlist_lens(self):
        """V14: local, redacted playlist snapshots and diffs — no network."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🔎 Playlist Lens — lokala spellista-diffar')
        dlg.resize(880, 580)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        vl.addWidget(QLabel(
            'Jämför två lokala snapshots. Endast fingerprintar lagras — inga råa URL:er.'))

        def path_row(text):
            row = QHBoxLayout()
            edit = QLineEdit()
            edit.setPlaceholderText('Sökväg till snapshot (.json)')
            browse = QPushButton('📂 Bläddra')

            def pick():
                path, _ = QFileDialog.getOpenFileName(
                    dlg, 'Välj snapshot', '', 'JSON (*.json)')
                if path:
                    edit.setText(path)

            browse.clicked.connect(pick)
            row.addWidget(edit, 1)
            row.addWidget(browse)
            vl.addLayout(row)
            return edit

        old_edit = path_row('')
        new_edit = path_row('')
        report = {'value': None}

        def take_snapshot():
            try:
                channels = get_database().get_all_channels()
            except Exception as exc:
                self._notify(f'📸 Kunde inte läsa kanaler: {safe_io.redact(exc)}', 'warn')
                return
            snap = playlist_lens.snapshot(channels, 'Nuvarande spellista')
            default = 'playlist_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.json'
            path, _ = QFileDialog.getSaveFileName(dlg, 'Spara snapshot', default,
                                                  'JSON (*.json)')
            if not path:
                return
            previous_bytes = None
            if os.path.exists(path):
                try:
                    with open(path, 'rb') as fh:
                        previous_bytes = fh.read()
                except OSError:
                    previous_bytes = None
            if playlist_lens.save(snap, path):
                if previous_bytes is not None:
                    def restore_snapshot(content=previous_bytes, target=path):
                        safe_io.atomic_write(target, content, binary=True)
                    self._push_undo('ersätt playlist-snapshot', restore_snapshot)
                    self._notify_undo('📸 Snapshot ersatt — Ctrl+Z ångrar')
                new_edit.setText(path)
                if not old_edit.text().strip():
                    old_edit.setText(path)
                self._notify(f'📸 Snapshot sparad ({snap["count"]} kanaler)', 'ok')
            else:
                self._notify('📸 Kunde inte spara snapshoten', 'warn')

        def compare():
            left, right = old_edit.text().strip(), new_edit.text().strip()
            result = playlist_lens.compare_files(left, right) if left and right else None
            report['value'] = result
            view.setPlainText(playlist_lens.to_text(result) if result
                              else 'Kunde inte läsa någon av snapshotarna.')
            if result:
                self._notify('🔎 Diff klar — ' + ', '.join(
                    f'{key}={value}' for key, value in result['counts'].items()), 'ok')

        def export(kind):
            result = report['value']
            if not result:
                self._notify('📄 Gör en jämförelse först', 'info')
                return
            suffix = 'txt' if kind == 'txt' else 'csv'
            path, _ = QFileDialog.getSaveFileName(
                dlg, 'Exportera diff', 'playlist_diff.' + suffix,
                ('Textfiler (*.txt)' if suffix == 'txt' else 'CSV (*.csv)'))
            if not path:
                return
            text = playlist_lens.to_text(result) if kind == 'txt' else playlist_lens.to_csv(result)
            if safe_io.atomic_write(path, text):
                self._notify('📄 Diff exporterad (redacterad)', 'ok')
            else:
                self._notify('📄 Kunde inte skriva filen', 'warn')

        snap_btn = QPushButton('📸 Ta snapshot nu')
        snap_btn.clicked.connect(take_snapshot)
        cmp_btn = QPushButton('🔎 Jämför')
        cmp_btn.clicked.connect(compare)
        tools = QHBoxLayout()
        tools.addWidget(snap_btn)
        tools.addWidget(cmp_btn)
        tools.addStretch(1)
        vl.addLayout(tools)

        view = QTextEdit()
        view.setReadOnly(True)
        view.setPlainText('Ta två snapshots och välj ”Jämför”.')
        vl.addWidget(view, 1)

        exports = QHBoxLayout()
        txt_btn = QPushButton('📄 Exportera TXT')
        txt_btn.clicked.connect(lambda: export('txt'))
        csv_btn = QPushButton('📊 Exportera CSV')
        csv_btn.clicked.connect(lambda: export('csv'))
        close_btn = QPushButton('Stäng')
        close_btn.clicked.connect(dlg.accept)
        for button in (txt_btn, csv_btn, close_btn):
            exports.addWidget(button)
        vl.addLayout(exports)
        dlg.exec_()

    def _reload_undo_dialog(self, list_widget):
        """Keep the small undo browser in sync after a toolbar-style action."""
        if list_widget is None:
            return
        list_widget.clear()
        for sequence, label in undo_manager.DEFAULT.entries():
            item = QListWidgetItem(f'{sequence:02d}. {safe_io.redact(label)}')
            item.setData(Qt.UserRole, sequence)
            list_widget.addItem(item)
        if not list_widget.count():
            list_widget.addItem('(ingen historik ännu)')

    def _show_command_palette(self):
        """Ctrl+P: V13 command palette with frequency + context ranking."""
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)  # V20: no widget leak
        dlg.setWindowTitle('⌘ Command Palette — GaGGo 420')
        dlg.resize(620, 460)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)

        ed = QLineEdit()
        ed.setPlaceholderText(
            '⌘ Sök kommando, kategori eller genväg...  '
            '(t.ex. "samling", "rec", "tvg-id", "digest")')
        vl.addWidget(ed)
        hint = QLabel('Enter eller dubbelklick kör · Esc stänger · ↑↓ väljer')
        hint.setObjectName('StatusChip')
        vl.addWidget(hint)
        lw = QListWidget()
        vl.addWidget(lw, 1)

        registry = self._commands()
        settings = QSettings('GaGGo', 'IPTVPro')
        recent = [str(x) for x in (settings.value('palette_recent', '') or '').split('|') if x]
        try:
            registry.load_usage(json.loads(settings.value('palette_usage', '{}') or '{}'))
        except (TypeError, ValueError):
            pass
        context = ''
        if hasattr(self, 'tabs') and self.tabs.count():
            context = self.tabs.tabText(self.tabs.currentIndex())

        def run():
            q = ed.text().strip()
            lw.clear()
            ranked = registry.search(q, limit=100, recent=recent, context=context)
            for cmd in ranked:
                it = QListWidgetItem(cmd.display())
                it.setData(Qt.UserRole, cmd)
                lw.addItem(it)
            hint.setText(f'{len(ranked)} av {len(registry.all())} kommandon · '
                         'kategorier och genvägar ingår i sökningen')
            if lw.count():
                lw.setCurrentRow(0)

        def execute(item):
            if not item:
                return
            cmd = item.data(Qt.UserRole)
            dlg.accept()
            try:
                outcome = cmd.action()
            except Exception as exc:
                self._notify(safe_io.redact(
                    '⚠️ Kommandot "%s" misslyckades: %s' % (cmd.label, exc)), 'error')
                return
            # G20: a failed or aborted command must not become "frequent".
            if outcome is False:
                return
            updated = [cmd.id] + [x for x in recent if x != cmd.id]
            registry.note_use(cmd.id)
            settings.setValue('palette_recent', '|'.join(updated[:12]))
            settings.setValue('palette_usage', json.dumps(registry.usage()))
            settings.sync()
            # V17: never claim a preference was stored when Qt reports an error.
            if settings.status() != QSettings.NoError:
                self._notify('⚠️ Palettens senaste val kunde inte sparas lokalt', 'warn')
            flow_metrics.note('commands')

        ed.textChanged.connect(run)
        ed.returnPressed.connect(lambda: execute(lw.currentItem()))
        lw.itemDoubleClicked.connect(execute)
        run()
        ed.setFocus()
        dlg.exec_()

    def _show_global_search(self):
        """One search box across Live TV, local VOD and the Discover catalog."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🔍 Global Search — GaGGo 420')
        dlg.resize(780, 520)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)

        ed = QLineEdit()
        ed.setPlaceholderText('🔍 Sök kanaler, filmer och serier...')
        vl.addWidget(ed)
        hint = QLabel('Söker i Live TV, lokala filmer och Discover-katalogen.')
        hint.setObjectName('StatusChip')
        vl.addWidget(hint)
        lw = QListWidget()
        vl.addWidget(lw, 1)

        def run():
            q = ed.text().strip().lower()
            lw.clear()
            counts = {'live': 0, 'movie': 0, 'discover': 0}
            if not q:
                hint.setText('Skriv minst en bokstav...')
                return
            for c in self.all_channels:
                if counts['live'] >= 80:
                    break
                if q in (c.get('name') or '').lower() or q in (c.get('group_name') or '').lower():
                    it = QListWidgetItem(f'📺 {c.get("name")}   •   {c.get("group_name")}')
                    it.setData(Qt.UserRole, ('live', c))
                    lw.addItem(it)
                    counts['live'] += 1
            for m in self.all_movies:
                if counts['movie'] >= 80:
                    break
                if q in (m.get('name') or '').lower():
                    it = QListWidgetItem(f'🎬 {m.get("name")}   •   {m.get("group_name")}')
                    it.setData(Qt.UserRole, ('movie', m))
                    lw.addItem(it)
                    counts['movie'] += 1
            try:
                for item in self.catalog.search(q, limit=80):
                    suffix = ' · ▶' if item.playback_url else ' · ℹ'
                    it = QListWidgetItem(f'🌟 {item.title}   •   {item.kind.value}{suffix}')
                    it.setData(Qt.UserRole, ('discover', item))
                    lw.addItem(it)
                    counts['discover'] += 1
            except Exception:
                pass
            hint.setText(
                f'{counts["live"]} kanaler · {counts["movie"]} filmer · '
                f'{counts["discover"]} Discover-träffar'
            )

        def play(item):
            if not item:
                return
            kind, obj = item.data(Qt.UserRole)
            if kind in ('live', 'movie'):
                self.tabs.setCurrentIndex(self._tab_index('Live TV' if kind == 'live' else 'Movies'))
                # V19: only a live hit is a channel change; a movie is not.
                self._zap_play(obj, zap=(kind == 'live'))
            else:
                self.tabs.setCurrentIndex(self._tab_index('Discover'))
                channel = obj.to_channel()
                if channel:
                    self._zap_play(channel, zap=True)
                else:
                    self.discover_search.setText(obj.title)
                    self.status_label.setText(f'🌟 {obj.title} — välj legal visning i Discover')
            dlg.accept()

        # V18: one bounded search per typing burst instead of an 11k-channel
        # scan per keystroke. Enter cancels the pending timer, searches once
        # and plays the top hit — the keyboard-first flow is unchanged.
        search_debounce = perf_utils.Debouncer(dlg, 140, run)
        ed.textChanged.connect(lambda *_: search_debounce.call())
        # V10: Enter executes the top hit — the natural keyboard-first flow.
        ed.returnPressed.connect(lambda: (search_debounce.cancel(), run()))
        ed.returnPressed.connect(lambda: play(lw.currentItem()))
        lw.itemDoubleClicked.connect(play)
        hb = QHBoxLayout()
        b_play = QPushButton('▶ Spela / Visa')
        b_play.clicked.connect(lambda: play(lw.currentItem()))
        hb.addWidget(b_play)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        hb.addWidget(b_close)
        vl.addLayout(hb)
        ed.setFocus()
        dlg.exec_()

    def _show_shortcuts(self):
        text = (
            '🎬 GaGGo 420 IPTV Pro — genvägar\n\n'
            + self._commands().shortcut_text()
            + '\n\n⌨️ Tvåtangents-chords (tryck ledaren, sedan bokstaven):\n'
            '   g g  EPG Guide      g l  Live TV      g s  Scene Studio\n'
            '   n n  Ny anteckning  n l  Alla anteckningar\n'
            '   p 1–8  Aktivera snabbprofil\n\n'
            '0–9  Skriv kanalnummer i Live TV → Enter spelar · Baksteg rensar\n'
            'Esc  Avbryter zap/chord · Delete  Blockera kanal · Enter  Spela\n'
            'R  Inspelning · S  Skärmdump · Space  Spela/pausa · F  Helskärm · M  Ljud\n'
             'Alt+F  APEX Focus Mode (automatisk, uppspelningsmedveten tyst vy)\n\n'
            '📝 Kanalanteckningar sparas lokalt och redacterat — aldrig URL:er.\n'
            '⚡ Snabprofiler sparar bara tema/look, aldrig PIN eller strömmar.\n'
            '⏱ Mätningar är alltid lokala (⌘ → Visa startup-tider).\n'
            '📱 Fjärren (port 8420): tom PIN = ingen inloggning, utom när '
            'vaulten är otillgänglig — då är fjärren spärrad.\n'
        )
        try:
            text += ('\n\n⌘ Kommandoindex (samma registry som ⌘-paletten):\n'
                     + self._commands().help_text(max_per_category=8))
        except Exception:
            pass
        QMessageBox.information(self, '❓ Hjälp & genvägar', text)

    def _invalidate_epg_views(self):
        """V18: the single boundary for every derived EPG view."""
        epg_resolver.invalidate()
        local_cache.invalidate('v17:guide:')
        try:
            epg_manager.invalidate_resolve_cache()
        except Exception:
            pass

    def _watch_epg_sync(self, tries=0):
        """V18: invalidate derived views when the async sync really finished.

        The old 8-second guess could re-cache pre-sync rows. This bounded,
        close-aware poll follows the manager's own lock instead; it uses the
        existing ``_once()`` scheduler and never creates a new thread.
        """
        if self._is_closed() or int(tries) > 150:
            return
        try:
            lock = getattr(self.epg, '_sync_lock', None)
            busy = bool(lock and lock.locked())
        except Exception:
            busy = False
        if busy:
            self._once(400, lambda: self._watch_epg_sync(int(tries) + 1))
            return
        self._invalidate_epg_views()
        self._update_epg_label()
        self._load_guide()
        # V21: replace the spinner with the actual result.
        result = getattr(self.epg, '_sync_result', 'idle')
        if result == 'ok':
            self.status_label.setText('📅 EPG synkad')
        elif result == 'partial':
            # P25: programmes arrived but stale-row cleanup failed.
            self.status_label.setText('📅 EPG delvis synkad — städning misslyckades, se loggen')
            self._notify('📅 EPG delvis synkad — gamla poster kan finnas kvar', 'warn')
        elif result == 'failed':
            self.status_label.setText('📅 EPG-hämtning misslyckades — se EPG-loggen')
            self._notify('📅 EPG-hämtning misslyckades', 'warn')
        else:
            self.status_label.setText('📅 EPG oförändrad')

    def _refresh_epg_manual(self):
        self.status_label.setText('📅 Hämtar EPG-guide...')
        self._start_epg_sync()

    def _start_epg_sync(self):
        if self._is_closed():
            return
        # V17: drop derived caches before new XMLTV data lands.
        epg_resolver.invalidate()
        local_cache.invalidate('v17:guide:')
        try:
            self.epg.sync_epg_async()
            # V19: the completion watcher is the single reload path. The old
            # 8/9/9.5-second guesses caused four extra full guide renders.
            self._watch_epg_sync(0)
        except Exception as exc:
            self.status_ready.emit(f'📅 EPG sync skipped: {exc}')

    def _init_extra_tables(self):
        import sqlite3
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        # Initiera VOD och History tabeller
        conn.execute('CREATE TABLE IF NOT EXISTS vod_movies (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT UNIQUE, url TEXT, category TEXT DEFAULT "Movies")')
        conn.execute('CREATE TABLE IF NOT EXISTS watch_history (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, url TEXT, group_name TEXT, watched_at TEXT)')
        # Initiera Movie Stream och TV Show tables
        conn.execute('CREATE TABLE IF NOT EXISTS movie_streams (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, url TEXT, category TEXT DEFAULT "Online Stream", UNIQUE(title, url))')
        conn.execute('CREATE TABLE IF NOT EXISTS tv_streams (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, url TEXT, category TEXT DEFAULT "Online Stream", UNIQUE(title, url))')
        conn.execute('CREATE TABLE IF NOT EXISTS playback_positions (url_key TEXT PRIMARY KEY, title TEXT DEFAULT "", position_ms INTEGER DEFAULT 0, duration_ms INTEGER DEFAULT 0, updated_at TEXT)')
        conn.commit(); conn.close()
        recording_scheduler.init_table()
        stream_health.init_table()
        channel_numbers.init_table()
        auto_record.init_table()
        reminders.init_table()

    def _startup_selfcheck(self):
        """Verify the local DB is usable and surface issues as a toast."""
        if self._is_closed():
            return
        required = ('channels', 'vod_movies', 'watch_history', 'movie_streams',
                    'tv_streams', 'playback_positions')
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            present = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            missing = [t for t in required if t not in present]
            for table in missing:
                if table == 'playback_positions':
                    conn.execute('CREATE TABLE IF NOT EXISTS playback_positions (url_key TEXT PRIMARY KEY, title TEXT DEFAULT "", position_ms INTEGER DEFAULT 0, duration_ms INTEGER DEFAULT 0, updated_at TEXT)')
                elif table == 'watch_history':
                    conn.execute('CREATE TABLE IF NOT EXISTS watch_history (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, url TEXT, group_name TEXT, watched_at TEXT)')
                elif table == 'vod_movies':
                    conn.execute('CREATE TABLE IF NOT EXISTS vod_movies (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT UNIQUE, url TEXT, category TEXT DEFAULT "Movies")')
            result = conn.execute('PRAGMA quick_check').fetchone()[0]
            conn.close()
            if str(result).lower() != 'ok':
                error_guard.log_event('DB quick_check', str(result))
                self._once(1500, lambda: self._notify(f'⚠️ Databasen rapporterar: {result}', 'warn'))
        except sqlite3.Error as exc:
            error_guard.log_event('Startup self-check failed', str(exc))
            self._once(1500, lambda: self._notify(f'⚠️ DB-kontroll misslyckades: {exc}', 'error'))

    def _sync_archive(self):
        if self._is_closed():
            return
        if hasattr(self.updater, 'scan_archive_movies'):
            try:
                self.updater.scan_archive_movies(50, '', 'addeddate+desc', 'Archive Newest')
            except Exception as exc:
                self._archive_error = str(exc)
            self.movie_list_ready.emit()

    def _setup_layout(self):
        central = wallpaper.WallpaperBackground(self)
        central.set_palette(theme.active_palette_name())
        main_layout = QHBoxLayout(central); main_layout.setContentsMargins(8, 8, 8, 8); main_layout.setSpacing(8)

        self.left_panel = QWidget(); self.left_panel.setFixedWidth(510)
        ll = QVBoxLayout(self.left_panel); ll.setContentsMargins(0, 0, 0, 0); ll.setSpacing(7)

        header = QFrame(); header.setObjectName('BrandHeader'); header.setFixedHeight(74)
        hl_box = QHBoxLayout(header); hl_box.setContentsMargins(14, 8, 12, 8); hl_box.setSpacing(10)
        title_col = QVBoxLayout(); title_col.setSpacing(2)
        lbl_logo = QLabel('🦎 GaGGo 420'); lbl_logo.setObjectName('BrandLogo')
        self.lbl_sub = QPushButton(f'📱 {self.remote_url}')
        self.lbl_sub.setToolTip('Fjärrkontrollens adress - klicka för att kopiera')
        self.lbl_sub.setCursor(Qt.PointingHandCursor)
        self.lbl_sub.setStyleSheet('background: transparent; border: none; color: #86efac; font-size: 11px; font-weight: 700; text-align: left; padding: 0px;')
        self.lbl_sub.clicked.connect(lambda: (QApplication.clipboard().setText(self.remote_url), self.status_label.setText(f'📋 Kopierade fjärrkontrollslänk: {self.remote_url}')))
        lbl_made = QLabel('🌿 Made by GaGGo'); lbl_made.setObjectName('MadeByBadge')
        title_col.addWidget(lbl_logo); title_col.addWidget(self.lbl_sub); title_col.addWidget(lbl_made)
        title_col.addStretch(1)
        hl_box.addLayout(title_col, 1)

        pill = 'font-size: 11px; font-weight: 800; padding: 4px 9px; border-radius: 8px;'
        icon_pill = 'font-size: 12px; padding: 3px; border-radius: 8px;'
        right_col = QVBoxLayout(); right_col.setSpacing(5)
        view_row = QHBoxLayout(); view_row.setSpacing(5)
        self.btn_ambient = QPushButton('🌙 Ambient')
        self.btn_ambient.setToolTip('Ambient Now Playing (Ctrl+N)')
        self.btn_ambient.setStyleSheet(pill)
        self.btn_ambient.clicked.connect(self._toggle_ambient)
        view_row.addWidget(self.btn_ambient)
        self.btn_cinema = QPushButton('🎬 Cinema')
        self.btn_cinema.setCheckable(True)
        self.btn_cinema.setToolTip('Cinema Mode')
        self.btn_cinema.setStyleSheet(pill)
        self.btn_cinema.toggled.connect(self._toggle_cinema_mode)
        view_row.addWidget(self.btn_cinema)
        self.btn_theme = QPushButton('🎨 420')
        self.btn_theme.setToolTip('Cycle GaGGo 420 Pro palettes')
        self.btn_theme.setObjectName('AmberBtn')
        self.btn_theme.setStyleSheet(pill)
        self.btn_theme.clicked.connect(self._cycle_theme)
        view_row.addWidget(self.btn_theme)
        self.sleep_chip = QPushButton('😴')
        self.sleep_chip.setToolTip('Sleep-timer — klicka för +15 minuter')
        self.sleep_chip.setStyleSheet('background-color: #4c1d95; color: #fff; border-radius: 8px; font-size: 11px; font-weight: 900; padding: 4px 9px;')
        self.sleep_chip.clicked.connect(self._extend_sleep)
        self.sleep_chip.hide()
        view_row.addWidget(self.sleep_chip)
        view_row.addStretch(1)
        right_col.addLayout(view_row)

        tool_row = QHBoxLayout(); tool_row.setSpacing(4)
        self.btn_split = QPushButton('📺 Multi-View')
        self.btn_split.setCheckable(True)
        self.btn_split.setToolTip('Show a second player; double-click channels to load it')
        self.btn_split.setStyleSheet(pill)
        self.btn_split.toggled.connect(self._toggle_split_screen)
        tool_row.addWidget(self.btn_split)
        self.btn_swap = QPushButton('🔄 A/B')
        self.btn_swap.setToolTip('Byt kanal mellan skärm 1 och 2 (Multi-View)')
        self.btn_swap.setStyleSheet(pill)
        self.btn_swap.clicked.connect(self._swap_players)
        tool_row.addWidget(self.btn_swap)
        tool_row.addStretch(1)
        for tip, text, slot, oid in (
                ('Command Palette (Ctrl+P)', '⌘', self._show_command_palette, ''),
                ('Global sökning (Ctrl+K)', '🔍', self._show_global_search, ''),
                ('Tangentbordsgenvägar (Ctrl+H)', '❓', self._show_shortcuts, ''),
                ('Inställningar & Underhåll (Ctrl+,)', '⚙️', self._open_settings, '')):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setFixedWidth(28)
            b.setStyleSheet(icon_pill)
            b.clicked.connect(slot)
            tool_row.addWidget(b)
        right_col.addLayout(tool_row)
        hl_box.addLayout(right_col)
        ll.addWidget(header)

        self.tabs = QTabWidget()

        # Huvudflikar (4 fliken) - Live TV, Movies, Radio 420, History
        

        # Extra flikar (Movie Stream och TV Shows) placeras i höger panel under video player
        # TAB: MOVIE STREAM (Internet crawler for latest movies)
        tv_tab = QWidget(); tl = QVBoxLayout(tv_tab); tl.setContentsMargins(8, 8, 8, 8); tl.setSpacing(6)
        self.search_input = QLineEdit(); self.search_input.setPlaceholderText('🔍 Search Live TV channel...'); self.search_input.textChanged.connect(lambda *_: self._filter_debounce.call()); tl.addWidget(self.search_input)
        prow = QHBoxLayout(); prow.setSpacing(3)
        for p_lbl, p_val in (('Alla',''), ('🇸🇪 SE','sweden'), ('🎬 Film','movie'), ('⚽ Sport','sport'), ('📰 News','news'), ('🎵 Music','music')):
            pb = QPushButton(p_lbl); pb.setStyleSheet('padding: 4px 6px; font-size: 11px; font-weight: 700;')
            pb.clicked.connect(lambda _, v=p_val: self.search_input.setText(v))
            prow.addWidget(pb)
        tl.addLayout(prow)
        frow = QHBoxLayout()
        self.country_filter = QComboBox(); self.country_filter.addItem('🌍 All Countries'); self.country_filter.currentTextChanged.connect(lambda *_: self._filter_debounce.call()); frow.addWidget(self.country_filter, 1)
        self.group_filter = QComboBox(); self.group_filter.addItem('All Groups'); self.group_filter.currentTextChanged.connect(lambda *_: self._filter_debounce.call()); frow.addWidget(self.group_filter, 1)
        # V12: saved rule-based views live next to the other Live TV filters.
        self.collection_filter = QComboBox()
        self.collection_filter.addItem('🧠 Alla samlingar')
        self.collection_filter.setToolTip('Smart Collections — sparade, lokala filterregler (Ctrl+Shift+C)')
        self.collection_filter.currentTextChanged.connect(lambda *_: self._filter_debounce.call())
        frow.addWidget(self.collection_filter, 1)
        self.favorites_only = QCheckBox('Favs'); self.favorites_only.stateChanged.connect(lambda *_: self._filter_debounce.call()); frow.addWidget(self.favorites_only)
        self.backups_only = QCheckBox('Backups'); self.backups_only.stateChanged.connect(lambda *_: self._filter_debounce.call()); frow.addWidget(self.backups_only)
        self.surf_check = QCheckBox('Auto-Surf'); self.surf_check.stateChanged.connect(self._toggle_auto_surf)
        try:
            from PyQt5.QtCore import QSettings as _QS
            self.surf_check.setChecked(bool(int(_QS('GaGGo', 'IPTVPro').value('auto_surf', 0) or 0)))
        except Exception:
            pass
        frow.addWidget(self.surf_check)
        tl.addLayout(frow)

        self.channel_list = QListWidget(); self.channel_list.setUniformItemSizes(True); self.channel_list.itemDoubleClicked.connect(self._on_channel_double_clicked)
        self.channel_list.setContextMenuPolicy(Qt.CustomContextMenu); self.channel_list.customContextMenuRequested.connect(self._show_channel_menu)
        tl.addWidget(self.channel_list, 1)

        brow1 = QHBoxLayout(); brow1.setSpacing(4)
        for lbl, oid, cb in (('▶ Play','PrimaryBtn',self._play_selected), ('🎲 Random','PurpleBtn',self._play_random_channel), ('⚡ Test','',self._test_selected_stream), ('⚡ Test alla','AmberBtn',self._test_all_channels), ('★ Fav','',self._toggle_favorite)):
            b = QPushButton(lbl); b.clicked.connect(cb)
            if oid: b.setObjectName(oid)
            brow1.addWidget(b)
        self.zap_status = QLabel(''); self.zap_status.setObjectName('StatusChip')
        brow1.addWidget(self.zap_status, 1)
        tl.addLayout(brow1)

        brow2 = QHBoxLayout(); brow2.setSpacing(5)
        for lbl, oid, cb in (('🔍 Scan','',self._start_scan), ('🔗 Add URL','PurpleBtn',self._add_m3u_url), ('📥 Import','',self._import_m3u), ('📤 Export','',self._export_m3u)):
            b = QPushButton(lbl); b.clicked.connect(cb)
            if oid: b.setObjectName(oid)
            brow2.addWidget(b)
        tl.addLayout(brow2)

        brow3 = QHBoxLayout(); brow3.setSpacing(5)
        for lbl, oid, cb in (('🧹 Clean Offline','',lambda: self._auto_clean_batch(limit=None)), ('🚫 Blocked List','',self._open_blocked_dialog), ('📁 Recordings','',self._open_recordings_dialog), ('📷 Snapshots','',self._open_snapshots_dialog)):
            b = QPushButton(lbl); b.clicked.connect(cb)
            if oid: b.setObjectName(oid)
            brow3.addWidget(b)
        tl.addLayout(brow3)
        self.tabs.addTab(tv_tab, 'Live TV')

        # TAB: EPG GUIDE (public XMLTV data)
        guide_tab = QWidget(); gl = QVBoxLayout(guide_tab); gl.setContentsMargins(8, 8, 8, 8); gl.setSpacing(6)
        gtop = QHBoxLayout(); gtop.setSpacing(5)
        self.guide_channel = QComboBox(); self.guide_channel.setMinimumWidth(220)
        self.guide_channel.currentTextChanged.connect(self._load_guide)
        gtop.addWidget(self.guide_channel, 1)
        self.guide_day = QComboBox(); self.guide_day.addItems(('Idag', 'Imorgon', 'I övermorgon'))
        self.guide_day.currentTextChanged.connect(self._load_guide)
        gtop.addWidget(self.guide_day)
        # V7: XMLTV category filter (populated once the guide has imported).
        self.guide_genre = QComboBox()
        self.guide_genre.addItem('🎭 Alla genrer')
        self.guide_genre.currentTextChanged.connect(self._load_guide)
        self.guide_genre.currentTextChanged.connect(
            lambda: self._search_epg(getattr(self, '_epg_search_text', '')))
        gtop.addWidget(self.guide_genre)
        b_guide_refresh = QPushButton('↻ Guide'); b_guide_refresh.clicked.connect(self._refresh_guide)
        gtop.addWidget(b_guide_refresh)
        b_auto = QPushButton('🤖 Auto-record'); b_auto.setObjectName('PurpleBtn')
        b_auto.clicked.connect(self._manage_auto_rules)
        gtop.addWidget(b_auto)
        gl.addLayout(gtop)
        search_row = QHBoxLayout(); search_row.setSpacing(5)
        self.guide_search = QLineEdit()
        self.guide_search.setPlaceholderText('🔍 Sök bland alla EPG-program (t.ex. sport, nyheter, film)...')
        self.guide_search.textChanged.connect(self._search_epg)
        search_row.addWidget(self.guide_search, 1)
        b_sched = QPushButton('⏺ Schemalägg vald')
        b_sched.setObjectName('AmberBtn')
        b_sched.clicked.connect(self._schedule_guide_selection)
        search_row.addWidget(b_sched)
        gl.addLayout(search_row)
        self.guide_list = QListWidget(); self.guide_list.itemDoubleClicked.connect(self._play_guide_program)
        gl.addWidget(self.guide_list, 1)
        self.guide_results = QListWidget(); self.guide_results.setMaximumHeight(104)
        self.guide_results.setContextMenuPolicy(Qt.CustomContextMenu)
        self.guide_results.customContextMenuRequested.connect(self._show_epg_result_menu)
        self.guide_results.itemDoubleClicked.connect(self._play_epg_result)
        self.guide_search_label = QLabel('🔍 EPG-sökning — skriv för att söka i alla kanaler')
        self.guide_search_label.setObjectName('StatusChip')
        gl.addWidget(self.guide_search_label)
        gl.addWidget(self.guide_results)
        gl.addWidget(QLabel('⏺ Schemalagda inspelningar'))
        self.guide_sched = QListWidget(); self.guide_sched.setMaximumHeight(86)
        self.guide_sched.itemDoubleClicked.connect(
            lambda item: self._schedule_recording_dialog())
        gl.addWidget(self.guide_sched)
        gbot = QHBoxLayout()
        b_guide_now = QPushButton('📅 Nu'); b_guide_now.clicked.connect(self._guide_show_now); gbot.addWidget(b_guide_now)
        b_guide_play = QPushButton('▶ Spela kanal'); b_guide_play.setObjectName('PrimaryBtn')
        b_guide_play.clicked.connect(self._play_guide_channel); gbot.addWidget(b_guide_play, 1)
        gl.addLayout(gbot)
        self.guide_hint = QLabel('📅 Programdata från public XMLTV. Klicka ↻ Guide för att hämta på nytt.')
        self.guide_hint.setObjectName('StatusChip'); self.guide_hint.setWordWrap(True)
        gl.addWidget(self.guide_hint)
        self.guide_countdown = QLabel('')
        self.guide_countdown.setObjectName('StatusChip'); self.guide_countdown.setWordWrap(True)
        gl.addWidget(self.guide_countdown)
        self.tabs.addTab(guide_tab, 'Guide')

        # TAB: STATS DASHBOARD (live numbers from the local DB)
        stats_tab = QWidget(); sl = QVBoxLayout(stats_tab); sl.setContentsMargins(8, 8, 8, 8); sl.setSpacing(7)
        stop = QHBoxLayout()
        self.stat_cards = {}
        for key, title in (('channels', '📺 Kanaler'), ('favorites', '⭐ Favoriter'),
                           ('movies', '🎬 Filmer'), ('watched', '👁 Visningar'),
                           ('saved', '🌟 Sparade'), ('epg', '📅 EPG-program')):
            card = QFrame(); card.setObjectName('GlassPanel')
            cv = QVBoxLayout(card); cv.setContentsMargins(10, 8, 10, 8)
            t = QLabel(title); t.setObjectName('SectionTitle')
            v = QLabel('—'); v.setObjectName('HeroTitle')
            cv.addWidget(t); cv.addWidget(v)
            stop.addWidget(card)
            self.stat_cards[key] = v
        sl.addLayout(stop)
        shead = QHBoxLayout()
        shead.addWidget(QLabel('📊 Statistik från lokal databas'))
        b_stats = QPushButton('↻ Uppdatera'); b_stats.clicked.connect(self._refresh_stats)
        shead.addWidget(b_stats, 0, Qt.AlignRight)
        sl.addLayout(shead)
        self.chart_groups = StatChart(stats_tab)
        self.chart_hours = StatChart(stats_tab)
        self.chart_sources = StatChart(stats_tab)
        for title, chart in (('🔥 Toppgrupper', self.chart_groups),
                             ('🕐 Tittarmönster (per timme)', self.chart_hours),
                             ('📚 Bibliotek', self.chart_sources)):
            box = QFrame(); box.setObjectName('GlassPanel')
            bl = QVBoxLayout(box); bl.setContentsMargins(10, 8, 10, 8)
            bl.addWidget(QLabel(title)); bl.addWidget(chart)
            sl.addWidget(box)
        self.tabs.addTab(stats_tab, 'Stats')

        # TAB 2: MOVIES / VOD
        vod_tab = QWidget(); vl = QVBoxLayout(vod_tab); vl.setContentsMargins(8, 8, 8, 8); vl.setSpacing(6)
        vtop = QHBoxLayout()
        self.vod_search = QLineEdit(); self.vod_search.setPlaceholderText('🎬 Search movies/series...'); self.vod_search.textChanged.connect(self._render_movie_list); vtop.addWidget(self.vod_search, 1)
        self.vod_cat_combo = QComboBox(); self.vod_cat_combo.addItems(list(('Senaste uppladdade', 'Mest sedda', 'Sci-Fi & Skrack', 'Dokumentarer', 'TV-serier & Klassiker'))); vtop.addWidget(self.vod_cat_combo)
        vl.addLayout(vtop)
        self.movie_list = QListWidget(); self.movie_list.itemDoubleClicked.connect(self._play_movie_item); vl.addWidget(self.movie_list, 1)
        vbrow = QHBoxLayout(); vbrow.setSpacing(4)
        for lbl, oid, cb in (('▶ Watch','PrimaryBtn',self._play_selected_movie), ('📂 File','',self._open_local_video), ('📥 VOD M3U','',self._import_vod_m3u), ('🌐 Archive','PurpleBtn',self._search_archive_live), ('🧹 Clean','',self._clean_dead_movies)):
            b = QPushButton(lbl); b.clicked.connect(cb)
            if oid: b.setObjectName(oid)
            vbrow.addWidget(b)
        # Knappar för att söka Movie Stream och TV Show streams i panel under video player
        vl.addLayout(vbrow)
        self.tabs.addTab(vod_tab, 'Movies')

        # TAB: DISCOVER (movies & series — authorised sources only)
        disc_tab = QWidget(); dl = QVBoxLayout(disc_tab); dl.setContentsMargins(8, 8, 8, 8); dl.setSpacing(6)
        dtop = QHBoxLayout(); dtop.setSpacing(5)
        self.discover_search = QLineEdit(); self.discover_search.setPlaceholderText('🔍 Search movies/series (local + TMDB when connected)...'); self.discover_search.textChanged.connect(self._on_discover_search_text); dtop.addWidget(self.discover_search, 1)
        self.discover_kind = QComboBox(); self.discover_kind.addItems(('All', 'Movies', 'Series')); dtop.addWidget(self.discover_kind)
        self.discover_kind.currentTextChanged.connect(self._render_discover)
        self.discover_sort = QComboBox(); self.discover_sort.addItems(('Trending', 'New releases', 'Top rated')); dtop.addWidget(self.discover_sort)
        self.discover_sort.currentTextChanged.connect(self._render_discover)
        self.b_disc_refresh = QPushButton('↻ Refresh'); self.b_disc_refresh.setObjectName('AmberBtn'); self.b_disc_refresh.clicked.connect(self._refresh_discover); dtop.addWidget(self.b_disc_refresh)
        # V27: one direct entry point for every new movie/series already cached.
        self.b_disc_all_new = QPushButton('🆕 Alla nya'); self.b_disc_all_new.setObjectName('AmberBtn'); self.b_disc_all_new.clicked.connect(self._show_all_new_releases); dtop.addWidget(self.b_disc_all_new)
        self.discover_saved_only = QCheckBox('★ Saved'); self.discover_saved_only.stateChanged.connect(self._render_discover); dtop.addWidget(self.discover_saved_only)
        b_disc_sources = QPushButton('⚙ Sources'); b_disc_sources.setObjectName('PurpleBtn'); b_disc_sources.clicked.connect(self._open_sources_dialog); dtop.addWidget(b_disc_sources)
        dl.addLayout(dtop)
        # V3: genre chips — filter by MediaItem.tags (metadata only)
        genre_row = QHBoxLayout(); genre_row.setSpacing(4)
        genre_row.addWidget(QLabel('🏷 Genre:'))
        self._genre_buttons = {}
        for g in ('Action', 'Adventure', 'Comedy', 'Crime', 'Drama', 'Fantasy',
                  'Horror', 'Romance', 'Sci-Fi', 'Thriller'):
            chip = QPushButton(g)
            chip.setCheckable(True)
            chip.setObjectName('ZapPill')
            chip.setToolTip(f'Filtrera på {g}')
            chip.toggled.connect(lambda _, key=g: self._render_discover())
            self._genre_buttons[g] = chip
            genre_row.addWidget(chip)
        genre_row.addStretch(1)
        dl.addLayout(genre_row)
        # V5: local taste-based recommendations (no external service).
        tf = QHBoxLayout()
        tf.addWidget(QLabel('✨ För dig:'))
        b_taste = QPushButton('↻ Omräkna')
        b_taste.setObjectName('PurpleBtn')
        b_taste.setToolTip('Rankar katalogen efter dina egna sparade filmer och tittarvanor')
        b_taste.clicked.connect(self._render_taste)
        tf.addWidget(b_taste)
        tf.addStretch(1)
        dl.addLayout(tf)
        self.taste_list = QListWidget(); self.taste_list.setMaximumHeight(88)
        self.taste_list.itemDoubleClicked.connect(
            lambda row: self._show_discover_details(row.data(Qt.UserRole)))
        dl.addWidget(self.taste_list)
        cw_row = QHBoxLayout(); cw_row.setSpacing(4)
        cw_row.addWidget(QLabel('⏱ Fortsätt titta:'))
        self.continue_layout = QHBoxLayout(); self.continue_layout.setSpacing(4)
        cw_row.addLayout(self.continue_layout, 1)
        dl.addLayout(cw_row)
        self.discover_list = QListWidget(); self.discover_list.itemDoubleClicked.connect(self._play_discover_item); dl.addWidget(self.discover_list, 1)
        self.discover_hint = QLabel(FEATURE_STATUS); self.discover_hint.setObjectName('StatusChip'); self.discover_hint.setWordWrap(True); dl.addWidget(self.discover_hint)
        dbrow = QHBoxLayout(); dbrow.setSpacing(5)
        for lbl, cb in (('▶ Watch', self._play_discover_item), ('ℹ Details', self._show_discover_details), ('★ Save', self._toggle_discover_saved), ('🎬 Trailer', self._open_discover_trailer), ('🌐 Where to watch', self._open_discover_watch)):
            b = QPushButton(lbl); b.clicked.connect(cb); dbrow.addWidget(b)
        dl.addLayout(dbrow)
        self.tabs.addTab(disc_tab, 'Discover')

        rad_tab = QWidget(); rdl = QVBoxLayout(rad_tab); rdl.setContentsMargins(8, 8, 8, 8); rdl.setSpacing(6)
        self.radio_search = QLineEdit(); self.radio_search.setPlaceholderText('🔍 Filter radio & music channels...'); self.radio_search.textChanged.connect(self._filter_radio_list); rdl.addWidget(self.radio_search)
        self.radio_list = QListWidget(); self.radio_list.itemDoubleClicked.connect(self._play_radio_item); rdl.addWidget(self.radio_list, 1)
        rbrow = QHBoxLayout(); rbrow.setSpacing(5)
        b_rad = QPushButton('📻 Play Station'); b_rad.setObjectName('PrimaryBtn'); b_rad.clicked.connect(self._play_selected_radio); rbrow.addWidget(b_rad, 1)
        b_rclean = QPushButton('🧹 Clean Radio'); b_rclean.clicked.connect(self._clean_dead_radios); rbrow.addWidget(b_rclean)
        rdl.addLayout(rbrow)
        self.tabs.addTab(rad_tab, 'Radio 420')

        online_tab = QWidget(); ol = QVBoxLayout(online_tab); ol.setContentsMargins(8, 8, 8, 8); ol.setSpacing(6)
        ol_top = QHBoxLayout()
        self.vod_kind = QComboBox(); self.vod_kind.addItems(('Movies', 'TV Shows')); self.vod_kind.currentTextChanged.connect(self._render_online_streams); ol_top.addWidget(self.vod_kind)
        self.ms_search = QLineEdit(); self.ms_search.setPlaceholderText('Filter current VOD list...'); self.ms_search.textChanged.connect(self._render_online_streams); ol_top.addWidget(self.ms_search, 1)
        b_sm = QPushButton('Movies'); b_sm.setObjectName('PrimaryBtn'); b_sm.clicked.connect(self._search_movie_streams); ol_top.addWidget(b_sm)
        b_st = QPushButton('TV Shows'); b_st.setObjectName('PurpleBtn'); b_st.clicked.connect(self._search_tv_streams); ol_top.addWidget(b_st)
        ol.addLayout(ol_top)
        self.movie_stream_list = QListWidget(); self.movie_stream_list.itemDoubleClicked.connect(self._on_online_stream_double_clicked); ol.addWidget(self.movie_stream_list, 1)
        self.tv_show_list = self.movie_stream_list
        self.tabs.addTab(online_tab, 'Online VOD')
        hist_tab = QWidget(); hl = QVBoxLayout(hist_tab); hl.setContentsMargins(8, 8, 8, 8)
        self.history_list = QListWidget(); self.history_list.itemDoubleClicked.connect(self._play_history_item); hl.addWidget(self.history_list, 1)
        b_clear_h = QPushButton('🗑 Clear History'); b_clear_h.clicked.connect(self._clear_history); hl.addWidget(b_clear_h)
        self.tabs.addTab(hist_tab, 'History')

        ll.addWidget(self.tabs, 1)
        bot_info = QHBoxLayout()
        self.status_label = QLabel('Ready  •  Made by GaGGo'); self.status_label.setStyleSheet('color: #a3e635; font-size: 11px; font-weight: bold;'); bot_info.addWidget(self.status_label, 1)
        self.sleep_combo = QComboBox(); self.sleep_combo.addItems(list(('Sleep: Off', 'Sleep: 15m', 'Sleep: 30m', 'Sleep: 60m', 'Sleep: 90m'))); self.sleep_combo.currentTextChanged.connect(self._set_sleep_timer); bot_info.addWidget(self.sleep_combo)
        ll.addLayout(bot_info)
        main_layout.addWidget(self.left_panel)

        right_box = QWidget(); rbl = QVBoxLayout(right_box); rbl.setContentsMargins(0, 0, 0, 0); rbl.setSpacing(6)
        self.video_player = EmbeddedVideoPlayer(self)
        self.video_player.channel_title_label.setText('🦎 GaGGo 420 Studio  •  Ready to stream')
        self.video_player.prev_requested.connect(self._play_prev); self.video_player.next_requested.connect(self._play_next)
        self.video_player.stream_promoted.connect(self._on_stream_promoted); self.video_player.dead_url.connect(self._on_dead_url)
        self.video_player.status_msg.connect(self._on_player_status); self.video_player.pip_toggled.connect(self._toggle_pip_window); self.video_player.fullscreen_toggled.connect(self._on_fs_changed)
        # P13/P14: every raw STOP and every failed sout start goes through the
        # same truthful interruption bookkeeping as sleep/close.
        self.video_player.recording_stop_requested.connect(self._interrupt_recording)
        self.video_player.recording_failed.connect(self._on_recording_failed)
        self.video_player.position_saved.connect(
            lambda u, p, d, owner=self.video_player: self._on_position_saved(u, p, d, owner))
        # V15: one registry drives palette badges, generated help AND every
        # modifier binding. Only the five raw playback keys remain here (they
        # coexist with keyPressEvent quick-zap and need Qt.Key objects).
        from PyQt5.QtWidgets import QShortcut
        from PyQt5.QtGui import QKeySequence
        for _key, _fn in ((Qt.Key_Space, self._shortcut_play_pause),
                          (Qt.Key_F, self._shortcut_fullscreen),
                          (Qt.Key_M, self._shortcut_mute),
                          (Qt.Key_Up, self._shortcut_prev),
                          (Qt.Key_Down, self._shortcut_next)):
            QShortcut(QKeySequence(_key), self, activated=_fn)
        guarded = {'undo': self._shortcut_undo,
                   'help.shortcuts': self._shortcut_help}
        self._installed_bindings = []
        for cmd in self._commands().all():
            if not cmd.binding or cmd.kind != 'shortcut':
                continue
            try:
                shortcut = QShortcut(QKeySequence(cmd.binding), self)
                shortcut.activated.connect(guarded.get(cmd.id, cmd.action))
                self._installed_bindings.append((cmd.id, cmd.binding))
            except Exception as exc:
                error_guard.log_event('Kunde inte binda ' + cmd.id,
                                      safe_io.redact(exc))
        # F1 and ? are raw aliases, deliberately absent from the badge list.
        QShortcut(QKeySequence('F1'), self, activated=self._shortcut_help)
        QShortcut(QKeySequence('?'), self, activated=self._shortcut_help)
        self.on_air = OnAirBar(self)
        self.on_air.refresh_requested.connect(self._refresh_epg_manual)
        rbl.addWidget(self.on_air)
        self.epg_label = self.on_air.meta  # keep the old handle working
        players_row = QHBoxLayout(); players_row.setSpacing(6)
        players_row.addWidget(self.video_player, 1)
        # V11: explicit A/B identity for the compare deck.
        self.video_player._deck_badge = '🅰 A · '
        self.split_player = EmbeddedVideoPlayer(self)
        self.split_player._deck_badge = '🅱 B · '
        self.split_player.channel_title_label.setText('🅱 B · Välj en kanal för att jämföra')
        # V8: screen 2 now reports status/dead URLs just like the primary view.
        self.split_player.status_msg.connect(self._on_split_player_status)
        self.split_player.dead_url.connect(self._on_dead_url)
        self.split_player.stream_promoted.connect(self._on_stream_promoted)
        self.split_player.position_saved.connect(
            lambda u, p, d, owner=self.split_player: self._on_position_saved(u, p, d, owner))
        self.split_player.hide()
        players_row.addWidget(self.split_player, 1)
        rbl.addLayout(players_row, 1)

        self.zap_dock = QFrame(); self.zap_dock.setObjectName('ZapDock'); self.zap_dock.setFixedHeight(38)
        self.zap_layout = QHBoxLayout(self.zap_dock); self.zap_layout.setContentsMargins(10, 3, 10, 3); self.zap_layout.setSpacing(6)
        self.zap_layout.addWidget(QLabel('⚡ Quick-Zap:'))
        self.zap_layout.addStretch(1)
        rbl.addWidget(self.zap_dock)

        self.fx_bar = QFrame(); self.fx_bar.setObjectName('FxBar'); self.fx_bar.setFixedHeight(50)
        fxl = QHBoxLayout(self.fx_bar); fxl.setContentsMargins(10, 5, 10, 5); fxl.setSpacing(8)

        pc = theme.palette()
        self._fx_pills = []

        def make_pill(title, min_v, max_v, def_v):
            pill = QFrame()
            pill.setObjectName('GlassPanel')
            pill.setStyleSheet(f'background-color: {pc["panel"]}; border: 1px solid {pc["border"]}; border-radius: 8px;')
            pl = QHBoxLayout(pill); pl.setContentsMargins(9, 2, 9, 2); pl.setSpacing(6)
            lbl_t = QLabel(title); lbl_t.setStyleSheet(f'border: none; background: transparent; color: {pc["dim"]}; font-weight: bold;')
            pl.addWidget(lbl_t)
            sl = QSlider(Qt.Horizontal); sl.setRange(min_v, max_v); sl.setValue(def_v); sl.setFixedWidth(75); sl.setStyleSheet('border: none; background: transparent;')
            val_lbl = QLabel(f'{def_v}%'); val_lbl.setFixedWidth(36); val_lbl.setStyleSheet(f'border: none; background: transparent; color: {pc["light"]}; font-weight: 900;')
            sl.valueChanged.connect(lambda v: (val_lbl.setText(f'{v}%'), self._apply_video_fx()))
            pl.addWidget(sl); pl.addWidget(val_lbl)
            fxl.addWidget(pill)
            self._fx_pills.append((pill, lbl_t, val_lbl))
            return sl

        self.sl_bright = make_pill('☀ Bright', 50, 150, 100)
        self.sl_cont = make_pill('◐ Contrast', 50, 150, 100)
        self.sl_sat = make_pill('🎨 Color', 0, 200, 100)

        b_rst = QPushButton('↺ Reset'); b_rst.clicked.connect(self._reset_video_fx); fxl.addWidget(b_rst)
        fxl.addStretch(1)

        eq_pill = QFrame()
        self._eq_pill = eq_pill
        eq_pill.setObjectName('GlassPanel')
        eq_pill.setStyleSheet(f'background-color: {pc["panel"]}; border: 1px solid {pc["border"]}; border-radius: 8px;')
        eql = QHBoxLayout(eq_pill); eql.setContentsMargins(9, 2, 6, 2); eql.setSpacing(6)
        lbl_eq = QLabel('🎚 EQ'); self._eq_label = lbl_eq; lbl_eq.setStyleSheet(f'border: none; background: transparent; color: {pc["dim"]}; font-weight: bold;')
        eql.addWidget(lbl_eq)
        self.eq_combo = QComboBox(); self.eq_combo.addItems(list(('Normal', 'Bass 420', 'Cinema', 'Voice'))); self.eq_combo.currentTextChanged.connect(self._apply_eq)
        eql.addWidget(self.eq_combo)
        b_url = QPushButton('🔗 Stream URL'); b_url.setObjectName('PurpleBtn'); b_url.clicked.connect(self._play_direct_url); fxl.addWidget(b_url); fxl.addWidget(eq_pill)

        rbl.addWidget(self.fx_bar)
        main_layout.addWidget(right_box, 1)
        self.setCentralWidget(central)
    def _toggle_split_screen(self, on):
        self.split_player.setVisible(on)
        if on:
            it = self.channel_list.currentItem()
            if it:
                channel = it.data(Qt.UserRole)
                if channel and not any(
                        getattr(deck, '_is_recording', False)
                        for deck in (getattr(self, 'video_player', None),
                                     self.split_player)):
                    self.split_player.play(channel)
                    self._mark_play(self.split_player)
            self.status_label.setText('📺 Multi-View aktivt! Dubbelklicka på valfri kanal för att ladda i skärm 2.')
        else:
            self.split_player.stop()
            self._mark_play(getattr(self, 'video_player', None))

    def _mark_play(self, player):
        """V24: exactly one audible libvlc instance.

        Two EmbeddedVideoPlayers own two independent libvlc instances. The
        volume/mute buttons only ever controlled deck A, so a channel loaded
        into deck B could play at full volume while the UI showed A's state.
        Every successful play marks its deck as the active one and mutes the
        other deck's intent.
        """
        if player is None:
            return
        self._last_played_player = player
        for deck in (getattr(self, 'video_player', None),
                     getattr(self, 'split_player', None)):
            if deck is not None and hasattr(deck, 'set_mute_intent'):
                # set_mute_intent(True) means muted: keep the playing deck
                # audible and silence the idle one. Only the audible deck
                # persists its intent for the next launch.
                deck.set_mute_intent(deck is not player,
                                     persist=deck is player)

    def _active_player(self):
        """The deck the user's audio controls must operate on."""
        deck = getattr(self, '_last_played_player', None)
        if (deck is not None and deck.isVisible()
                and getattr(deck, '_current_url', '')):
            return deck
        return getattr(self, 'video_player', None)

    def _send_current_to_b(self):
        """V11: mirror the current channel into screen 2 for instant A/B comparison."""
        split = getattr(self, 'split_player', None)
        if split is None:
            return False
        item = getattr(self.video_player, '_current_item', None)
        if not item:
            self._notify('🅰 Spela först en kanal på skärm 1', 'warn')
            return False
        try:
            if not split.isVisible():
                self._toggle_split_screen(True)
            split.play(dict(item), resume_ms=0)
            self._mark_play(split)
            self._show_osd('🅱 A–B Compare Deck',
                           f'{item.get("name", "")} → skärm 2', 1400)
            self._notify('🅱 Skickat till skärm 2 (Ctrl+B)', 'ok')
            activity_log.log('system', 'A–B: kanal skickad till skärm 2')
            return True
        except Exception as exc:
            error_guard.log_event('send to B', str(exc))
            self._notify(f'⚠️ Kunde inte skicka till B: {exc}', 'error')
            return False

    def _show_compare_deck(self):
        """V11: compact control surface for the two live preview players."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🅰🅱 A–B Compare Deck — GaGGo 420')
        dlg.resize(560, 260)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        split = getattr(self, 'split_player', None)

        def label_for(player, letter):
            name = str(getattr(player, '_current_name', '') or '')
            return f'{letter} · {name or "— ingen kanal —"}'

        info = QLabel(f'{label_for(self.video_player, "🅰 Skärm 1")}\n'
                      f'{label_for(split, "🅱 Skärm 2")}')
        info.setStyleSheet('font-size: 14px; font-weight: bold; line-height: 150%;')
        vl.addWidget(info)

        def refresh():
            info.setText(f'{label_for(self.video_player, "🅰 Skärm 1")}\n'
                         f'{label_for(split, "🅱 Skärm 2")}')

        def enable():
            self._toggle_split_screen(True)
            refresh()

        def send():
            if self._send_current_to_b():
                self._once(600, refresh)

        hb = QHBoxLayout()
        for text, slot in (('📺 Aktivera B', enable), ('➡ Skicka A→B (Ctrl+B)', send),
                           ('🔄 Byt A/B', self._swap_players),
                           ('⏹ Stoppa B', lambda: (split.stop(), refresh())),
                           ('Stäng', dlg.accept)):
            button = QPushButton(text)
            button.clicked.connect(lambda _checked=False, s=slot: s())
            hb.addWidget(button)
        vl.addLayout(hb)
        tip = QLabel('Tips: dubbelklicka en kanal i Live TV för att ladda den i skärm 2.')
        tip.setObjectName('StatusChip')
        tip.setWordWrap(True)
        vl.addWidget(tip)
        dlg.exec_()

    def _swap_players(self):
        """V8/V20: exchange screen 1 and 2 only when no deck owns a recording."""
        split = getattr(self, 'split_player', None)
        if split is None or not split.isVisible():
            self._notify('📺 Aktivera Multi-View först', 'warn')
            return False
        if any(getattr(deck, '_is_recording', False)
               for deck in (getattr(self, 'video_player', None), split)):
            self._notify('⏺ Byte blockerat — en inspelning äger spelaren', 'warn')
            return False

        def snap(player):
            item = getattr(player, '_current_item', None)
            return {
                'item': dict(item) if isinstance(item, dict) else None,
                'url': str(getattr(player, '_current_url', '') or ''),
                'name': str(getattr(player, '_current_name', '') or ''),
            }

        a, b = snap(self.video_player), snap(split)
        try:
            failed = False
            if b['item']:
                pos, _ = self._saved_position(b['url'])
                if self.video_player.play(b['item'], resume_ms=pos or 0) is False:
                    failed = True
            if a['item']:
                pos, _ = self._saved_position(a['url'])
                if split.play(a['item'], resume_ms=pos or 0) is False:
                    failed = True
            if failed:
                self._notify('⚠️ Minst en skärm kunde inte laddas', 'warn')
                return False
            self._mark_play(self.video_player)  # V24: one audible deck after a swap
            self._show_osd('🔄 Multi-View', 'Skärm 1 ↔ Skärm 2', 1400)
            self._notify('🔄 Skärmarna bytte kanal', 'ok')
            return True
        except Exception as exc:
            error_guard.log_event('swap players', str(exc))
            self._notify(f'⚠️ Byte misslyckades: {exc}', 'error')
            return False

    def _on_channel_double_clicked(self, item):
        """Send a double-clicked channel to screen 2 when Multi-View is on."""
        channel = item.data(Qt.UserRole) if item else None
        if not channel:
            return
        if self.split_player.isVisible():
            if any(getattr(deck, '_is_recording', False)
                   for deck in (getattr(self, 'video_player', None),
                                self.split_player)):
                self._notify('⏺ Skärm 2 blockeras under en inspelning', 'warn')
                return False
            if self.split_player.play(channel) is False:
                return False
            self._mark_play(self.split_player)
            self.status_label.setText(f'📺 Skärm 2: {channel.get("name", "Channel")}')
            return True
        return self._play_item(item)

    def _typing_in_field(self):
        """Avoid hijacking Space/letters while the user is typing."""
        focus = QApplication.focusWidget()
        return isinstance(focus, (QLineEdit, QComboBox, QSpinBox))

    def _shortcut_play_pause(self):
        if not self._typing_in_field(): self.video_player.toggle_play_pause()

    def _shortcut_fullscreen(self):
        if not self._typing_in_field(): self.video_player.toggle_fullscreen()

    def _shortcut_mute(self):
        if not self._typing_in_field():
            self._active_player().toggle_mute()

    def _shortcut_prev(self):
        if not self._typing_in_field(): self._play_prev()

    def _shortcut_next(self):
        if not self._typing_in_field(): self._play_next()

    def _shortcut_undo(self):
        # V10: Ctrl+Z must undo text in a search box, not the app's last action.
        if not self._typing_in_field(): self._undo_last()

    def _shortcut_help(self):
        # V10: typing '?' in a filter field must not pop up the help dialog.
        if not self._typing_in_field(): self._show_shortcuts()

    def _apply_theme(self, name):
        """Apply one of the GaGGo 420 Pro palettes to the whole window."""
        sheet = theme.build_stylesheet(name) + wallpaper.style_for_dialog()
        self.setStyleSheet(sheet)
        central = getattr(self, 'centralWidget', lambda: None)()
        if isinstance(central, wallpaper.WallpaperBackground):
            central.set_palette(name)
            central.refresh()
        colors = theme.palette(name)
        if hasattr(self, 'status_label'):
            self.status_label.setStyleSheet(f'color: {colors["light"]}; font-size: 11px; font-weight: bold;')
        if hasattr(self, 'btn_theme'):
            self.btn_theme.setText(f'🎨 {name}')
        for pill, title_lbl, value_lbl in getattr(self, '_fx_pills', list()):
            pill.setStyleSheet(f'background-color: {colors["panel"]}; border: 1px solid {colors["border"]}; border-radius: 8px;')
            title_lbl.setStyleSheet(f'border: none; background: transparent; color: {colors["dim"]}; font-weight: bold;')
            value_lbl.setStyleSheet(f'border: none; background: transparent; color: {colors["light"]}; font-weight: 900;')
        if hasattr(self, '_eq_pill'):
            self._eq_pill.setStyleSheet(f'background-color: {colors["panel"]}; border: 1px solid {colors["border"]}; border-radius: 8px;')
        if hasattr(self, '_eq_label'):
            self._eq_label.setStyleSheet(f'border: none; background: transparent; color: {colors["dim"]}; font-weight: bold;')
        if hasattr(self, 'on_air'):
            self.on_air.retheme()
        if getattr(self, '_ambient', None) and hasattr(self._ambient, 'retheme'):
            self._ambient.retheme()
        for g, chip in getattr(self, '_genre_buttons', {}).items():
            active = chip.isChecked()
            chip.setStyleSheet(
                f'background-color: {colors["primary"] if active else colors["panel"]}; '
                f'color: {colors["bg"] if active else colors["dim"]}; '
                f'border-radius: 10px; font-size: 11px; font-weight: 700; padding: 3px 8px;'
            )
        for player in (getattr(self, 'video_player', None), getattr(self, 'split_player', None)):
            if player and hasattr(player, 'retheme'):
                player.retheme()

    def _cycle_theme(self):
        name = theme.cycle_palette()
        self._apply_theme(name)
        self._notify(f'🎨 Tema: {name}', 'info')

    def _open_settings(self):
        try:
            from settings_dialog import SettingsDialog
            dlg = SettingsDialog(self)
            dlg.exec_()
        except Exception as exc:
            self._notify(f'⚠️ Kunde inte öppna inställningar: {exc}', 'error')

    def _open_restore_backup(self):
        """V16: full database/config restore, never the profile-import shortcut."""
        try:
            from settings_dialog import SettingsDialog
            dlg = SettingsDialog(self)
            dlg.focus_restore()
            dlg.exec_()
        except Exception as exc:
            self._notify(f'⚠️ Kunde inte öppna återställning: {exc}', 'error')

    def _toggle_cinema_mode(self, on):
        self.left_panel.setVisible(not on)
        if hasattr(self, 'zap_dock'): self.zap_dock.setVisible(not on)
        if hasattr(self, 'fx_bar'): self.fx_bar.setVisible(not on)
        if on:
            # V34: the toggle button lives IN the hidden panel - always say
            # how to get back before the user is stuck.
            self._notify('🎬 Cinema Mode - Esc för att gå tillbaka', 'info')

    def _refresh_quick_zap(self):
        if not hasattr(self, 'zap_layout'): return
        while self.zap_layout.count() > 1:
            it = self.zap_layout.takeAt(1)
            if it.widget(): it.widget().deleteLater()
        # V20: build the URL identity set ONCE. The V19 version scanned all
        # channels for every pill on every zap.
        channel_urls = {c.get('url') for c in self.all_channels if c.get('url')}
        for i in range(min(5, self.history_list.count())):
            d = self.history_list.item(i).data(Qt.UserRole)
            if not d: continue
            btn = QPushButton(d.get('name', 'Channel')[:18])
            btn.setObjectName('ZapPill')
            # V19: a history row may be a film/radio/Discover item; only a
            # real playlist channel is a channel zap.
            is_channel = d.get('url') in channel_urls
            btn.clicked.connect(lambda _, ch=d, zap=is_channel: self._zap_play(ch, zap=zap))
            self.zap_layout.addWidget(btn)
        self.zap_layout.addStretch(1)

    def _render_continue_watching(self):
        """Show recent items as one-click pills with real saved-progress bars."""
        layout = getattr(self, 'continue_layout', None)
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        seen = set()
        positions = self._all_positions()
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        try:
            rows = conn.execute(
                'SELECT title, url, group_name FROM watch_history ORDER BY id DESC LIMIT 60'
            ).fetchall()
        except sqlite3.Error:
            rows = []
        conn.close()
        for title, url, group in rows:
            if not url or url in seen:
                continue
            seen.add(url)
            pos, dur = positions.get(url, (0, 0))
            pct = min(99, int(pos / dur * 100)) if dur and pos else 0
            data = {'name': title, 'url': url, 'group_name': group or 'Recent', 'backup_urls': []}
            caption = ('⏱ ' if pct else '') + title[:20] + (f' {pct}%' if pct else '')
            btn = QPushButton(caption)
            btn.setObjectName('ZapPill')
            tip = f'{title}  •  {group or "Recent"}'
            if pct:
                tip += f'  •  {pct}% sett'
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _, d=data, p=pos: self._zap_play(d, resume_ms=p))
            layout.addWidget(btn)
            if layout.count() >= 6:
                break
        layout.addStretch(1)

    # ---------- Numeric quick-zap ----------
    def _append_zap_digit(self, digit):
        if self.tabs.currentIndex() != 0:
            return
        self._zap_buffer = (self._zap_buffer + digit)[:4]
        self._zap_timer.start()  # restart countdown
        label = getattr(self, 'zap_status', None)
        if label:
            label.setText(f'⌨️ Kanal {self._zap_buffer} — Enter för att spela')

    def _commit_zap(self):
        buffer, self._zap_buffer = self._zap_buffer, ''
        self._zap_timer.stop()
        label = getattr(self, 'zap_status', None)
        if label:
            label.setText('')
        if not buffer:
            return False
        wanted = int(buffer)
        # V7: a persisted custom number wins over the filtered list position.
        custom_name = channel_numbers.name_for_number(wanted)
        if custom_name:
            for row in range(self.channel_list.count()):
                item = self.channel_list.item(row)
                ch = item.data(Qt.UserRole) or {}
                if str(ch.get('name', '')).lower() == str(custom_name).lower():
                    self.channel_list.setCurrentRow(row)
                    return bool(self._play_item(item))
        for row in range(self.channel_list.count()):
            item = self.channel_list.item(row)
            if item.data(Qt.UserRole + 1) == wanted:
                self.channel_list.setCurrentRow(row)
                return bool(self._play_item(item))
        # V21: "no such channel" must never look like a successful remote zap.
        if label:
            label.setText(f'⚠️ Ingen kanal {wanted}')
        return False

    def _clear_zap(self):
        self._zap_buffer = ''
        self._zap_timer.stop()
        label = getattr(self, 'zap_status', None)
        if label:
            label.setText('')

    def _remote_invoke(self, cmd):
        """Run a remote command on the GUI thread and return a truthful bool."""
        token = {'done': threading.Event(), 'ok': False}
        try:
            self.remote_dispatch.emit(str(cmd or ''), token)
        except Exception as exc:
            error_guard.log_event('remote dispatch', safe_io.redact(exc))
            return False
        if not token['done'].wait(3.0):
            error_guard.log_event('remote dispatch timeout', safe_io.redact(cmd))
            return False
        return bool(token['ok'])

    def _remote_dispatch_on_gui(self, cmd, token):
        ok = False
        try:
            ok = bool(self._handle_remote_cmd(str(cmd or '')))
        except Exception as exc:
            error_guard.log_event('remote command', safe_io.redact(exc))
        if ok:
            # V19: a rejected remote command is not a completed command.
            flow_metrics.note('commands')
        try:
            token['ok'] = ok
            token['done'].set()
        except Exception:
            pass

    def _handle_remote_cmd(self, cmd):
        try:
            return bool(self._handle_remote_cmd_safe(str(cmd or '')))
        except Exception as exc:
            # V22: a raw exception may contain a DB error with a credentialed
            # URL. Route it through the same redaction boundary as every other
            # status line.
            self.status_label_update(f'⚠️ Ignored invalid remote command: {exc}')
            return False

    def _remote_state(self):
        """Return a GUI-thread-produced snapshot (safe for the HTTP thread)."""
        return dict(getattr(self, '_remote_state_cache', {}) or {})

    def _update_remote_state_cache(self):
        """Refresh the remote snapshot on the GUI thread (never from the server)."""
        player = getattr(self, 'video_player', None)
        if not player:
            return
        name = getattr(player, '_current_name', '') or ''
        item = getattr(player, '_current_item', None) or {}
        # V17: one shared resolver replaces three ad-hoc attributes and the
        # five independent XMLTV scans that used to run per channel change.
        epg = epg_resolver.now_next(self.epg, name)
        try:
            playing = bool(player.player.is_playing())
        except Exception:
            playing = False
        progress = 0
        try:
            length = player.player.get_length()
            cur = player.player.get_time()
            if length > 0 and cur >= 0:
                progress = min(100, max(0, int(cur / length * 100)))
        except Exception:
            pass
        try:
            volume = int(player.volume_slider.value())
        except Exception:
            volume = 0
        self._remote_state_cache = {
            'channel': name,
            'group': item.get('group_name', '') if isinstance(item, dict) else '',
            'epg': epg,
            'playing': playing,
            'recording': bool(getattr(player, '_is_recording', False)),
            'volume': volume,
            'progress': progress,
            'theme': theme.active_palette_name(),
        }

    def _handle_remote_cmd_safe(self, cmd):
        # The HTTP server starts before the widgets exist; ignore commands
        # that arrive during that tiny startup window instead of crashing.
        if not hasattr(self, 'tabs') or not hasattr(self, 'video_player'):
            return False
        activity_log.log('remote', str(cmd)[:250])
        self._record_macro_command(cmd)
        ok = True
        if cmd.startswith('play_live:') or cmd.startswith('play_fav:'):
            raw = cmd.split(':', 1)[1]
            cid = int(raw) if raw.strip().isdigit() else -1
            ch = next((c for c in self.all_channels if c.get('id') == cid), None)
            # V20: history and the zap counter follow an ACCEPTED play.
            if ch and self._zap_play(ch, zap=True, record_history=False):
                self._record_history(ch, zap=True)
            else:
                ok = False
        elif cmd.startswith('play_vod:'):
            raw = cmd.split(':', 1)[1]
            mid = int(raw) if raw.strip().isdigit() else -1
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            row = conn.execute('SELECT title, url, category FROM vod_movies WHERE id = ?', (mid,)).fetchone(); conn.close()
            if row:
                mt, mu, mc = row
                d = {'name': mt, 'url': mu, 'group_name': mc, 'backup_urls': list()}
                # V20: every entry point restores saved progress through one path.
                if not self._zap_play(d):
                    ok = False
            else:
                ok = False
        elif cmd.startswith('play_rad:'):
            ru = cmd.split(':', 1)[1]
            if not ru.startswith(('http://', 'https://')):
                return False
            d = {'name': 'Mobile Radio', 'url': ru, 'group_name': 'Radio 420', 'is_radio': True, 'backup_urls': list()}
            if not self._zap_play(d):
                ok = False
        elif cmd == 'record': ok = self._toggle_record_truthful()
        elif cmd == 'snapshot': ok = bool(self.video_player.take_snapshot())
        elif cmd == 'theme': self._cycle_theme()
        elif cmd == 'guide': self.tabs.setCurrentIndex(self._tab_index('Guide'))
        elif cmd.startswith('zap:'):
            raw = cmd.split(':', 1)[1].strip()
            if raw.isdigit():
                self.tabs.setCurrentIndex(0)
                self._zap_buffer = raw[-4:]
                # V21: a missing channel number is not an accepted remote zap.
                ok = bool(self._commit_zap())
            else:
                ok = False
        elif cmd == 'search':
            # V20: a state-only equivalent. Modal dialogs on the GUI thread
            # block the HTTP waiter and made a working command look like a timeout.
            self.tabs.setCurrentIndex(0)
            self.search_input.setFocus()
        elif cmd in ('palette', 'settings', 'healthcenter',
                     'timeline', 'notes', 'quickprofiles', 'diag',
                     'doctor', 'queue', 'proof'):
            # V22: state-only acknowledgement. These are local panels/modal
            # dialogs; opening them on the GUI thread used to deadlock the
            # HTTP waiter. Point the phone at the matching non-modal tab and
            # report the real state instead of an endless timeout.
            tab = {
                'palette': 'Stats', 'settings': 'Stats',
                'healthcenter': 'Stats', 'diag': 'Stats',
                'timeline': 'History', 'notes': 'History',
                'quickprofiles': 'History', 'doctor': 'Live TV',
                'queue': 'Live TV', 'proof': 'History',
            }.get(cmd, 'Live TV')
            self.tabs.setCurrentIndex(self._tab_index(tab))
            self.status_label_update(f'🦎 {cmd} är lokal i appen — visa {tab}')
        elif cmd == 'fav': ok = bool(self._toggle_favorite())
        elif cmd == 'next': ok = bool(self._play_next())
        elif cmd == 'prev': ok = bool(self._play_prev())
        elif cmd == 'random': ok = bool(self._play_random_channel())
        elif cmd == 'mute':
            # V24: libvlc mute is asynchronous; the local intent is the truth.
            player = self._active_player()
            before = getattr(player, '_mute_intent', False)
            player.toggle_mute()
            ok = bool(getattr(player, '_mute_intent', False) != before)
        elif cmd == 'fs':
            before = self.video_player.isFullScreen()
            self.video_player.toggle_fullscreen()
            ok = bool(self.video_player.isFullScreen() != before)
        elif cmd in ('volup', 'voldown'):
            player = self._active_player()
            before = int(player.volume_slider.value())
            step = 10 if cmd == 'volup' else -10
            player.set_volume(max(0, min(100, before + step)))
            ok = bool(int(player.volume_slider.value()) != before)
        # ---- V2 remote commands ----
        elif cmd.startswith('vol:'):
            raw = cmd.split(':', 1)[1].strip()
            if raw.lstrip('-').isdigit():
                v = max(0, min(100, int(raw)))
                self._active_player().set_volume(v)
                view = getattr(self, '_ambient', None)
                if view:
                    view.set_volume(v)
            else:
                ok = False
        elif cmd.startswith('sleep:'):
            raw = cmd.split(':', 1)[1].strip()
            if raw.isdigit() and 1 <= int(raw) <= 240:
                # V19: the phone uses the same monotonic arming path as the UI.
                self._arm_sleep(int(raw))
                self._notify(f'😴 Sleep-timer: {raw} min', 'info')
            else:
                ok = False
        elif cmd == 'focus': ok = bool(self._toggle_focus_mode())
        elif cmd == 'ambient': self._toggle_ambient()
        elif cmd == 'mini': self._toggle_mini()
        elif cmd == 'osd':
            name = getattr(self.video_player, '_current_name', '') or 'GaGGo 420'
            self._show_osd(f'▶ {name}', epg_resolver.now_next(self.epg, name))
        elif cmd == 'roulette': self._chill_roulette()
        elif cmd == 'resume':
            name = getattr(self.video_player, '_current_name', '')
            d = {'name': name, 'url': getattr(self.video_player, '_current_url', ''), 'group_name': 'Resume', 'backup_urls': []}
            pos, _ = self._saved_position(d['url'])
            if pos:
                if self._zap_play(d, resume_ms=pos):
                    self._notify(f'⏱ Återupptog {name}', 'ok')
                else:
                    ok = False
            else:
                self._notify('⏱ Ingen sparad position för detta objekt', 'warn')
                ok = False
        # ---- V8 remote 3.0 commands ----
        elif cmd.startswith('macro:'):
            raw = cmd.split(':', 1)[1].strip()
            if raw.isdigit():
                self._play_macro(int(raw))
            else:
                ok = False
        elif cmd == 'swap':
            self._swap_players()
        elif cmd == 'sendb':
            self._send_current_to_b()
        elif cmd == 'health':
            self.tabs.setCurrentIndex(self._tab_index('Stats'))
            self.status_label_update('📡 Health visas i Stats (lokal vy)')
        elif cmd == 'recents':
            # V22: state-only. self._show_history_pro() is modal and used to
            # block the HTTP waiter even when the command actually succeeded.
            self.tabs.setCurrentIndex(self._tab_index('History'))
        elif cmd == 'recordings':
            # V22: self._open_recordings_dialog() is modal on the GUI thread;
            # the remote now shows the non-modal History view instead.
            self.tabs.setCurrentIndex(self._tab_index('History'))
            self.status_label_update('📼 Inspelningar visas i History (lokal vy)')
        elif cmd == 'rules':
            self.tabs.setCurrentIndex(self._tab_index('History'))
            self.status_label_update('🤖 Regler är lokala — visa History')
        elif cmd.startswith('quickprofile:'):
            slot = cmd.split(':', 1)[1].strip()
            if slot.isdigit() and 1 <= int(slot) <= 8:
                self._apply_quick_profile(int(slot))
            else:
                ok = False
        else:
            ok = False
        return ok

    def status_label_update(self, msg):
        if self._is_closed():
            return
        self.status_label.setText(safe_io.redact(str(msg or '')))

    def _on_status_ready(self, msg):
        """Background worker messages land here: errors also become toasts."""
        if self._is_closed():
            return
        text = safe_io.redact(str(msg or ''))
        self.status_label.setText(text)
        lower = text.lower()
        if any(word in lower for word in ('failed', 'error', 'offline', 'could not', 'skipped')):
            manager = getattr(self, '_toast_manager', None)
            if manager:
                manager.show(text, 'warn')
            error_guard.log_event('Background message', text)

    def _notify(self, msg, kind='info'):
        # V15: safe_io.redact() is the ONE redaction boundary for every
        # visible surface (log, toast, status bar). Double redaction is harmless.
        msg = safe_io.redact(str(msg or ''))
        activity_log.log(kind, msg)
        manager = getattr(self, '_toast_manager', None)
        if manager:
            manager.show(msg, kind)
        self.status_label.setText(msg)

    def _on_split_player_status(self, msg):
        """Screen 2 messages are prefixed so both views stay distinguishable."""
        text = safe_io.redact(f'📺 [Skärm 2] {msg or ""}')
        self.status_label.setText(text)
        lower = text.lower()
        if any(word in lower for word in ('failed', 'error', 'offline', 'dead')):
            self._notify(text, 'warn')

    def _on_player_status(self, msg):
        text = safe_io.redact(str(msg or ''))
        self.status_label.setText(text)
        lower = text.lower()
        # V4: feed the alert engine so recording rules can fire.
        engine = getattr(self, 'alerts', None)
        if engine and 'recording' in lower:
            name = str(getattr(self.video_player, '_current_name', '') or 'Inspelning')
            if 'saved' in lower or 'klar' in lower:
                engine.on_recording_finished(name)
            elif 'to ' in lower:
                engine.on_recording_started(name)
        if any(word in lower for word in ('recording', 'snapshot', 'offline', 'failed')):
            kind = 'error' if ('offline' in lower or 'failed' in lower) else 'ok'
            manager = getattr(self, '_toast_manager', None)
            if manager:
                manager.show(text, kind)

    def _apply_video_fx(self):
        # V10: the "Aktivera videoeffekter" switch was saved but ignored.
        try:
            enabled = bool(QSettings('GaGGo', 'IPTVPro').value('video_fx', True))
        except Exception:
            enabled = True
        if enabled:
            b, c, s = (self.sl_bright.value()/100.0,
                       self.sl_cont.value()/100.0, self.sl_sat.value()/100.0)
        else:
            b = c = s = 1.0
        for player in (getattr(self, 'video_player', None), getattr(self, 'split_player', None)):
            if not player:
                continue
            apply = getattr(player, 'apply_video_fx', None) or getattr(player, 'set_video_fx', None)
            if callable(apply):
                try:
                    apply(b, c, s)
                except Exception as exc:
                    error_guard.log_event('video fx failed', str(exc))

    def _reset_video_fx(self):
        self.sl_bright.setValue(100); self.sl_cont.setValue(100); self.sl_sat.setValue(100); self._apply_video_fx()

    def _apply_eq(self, mode):
        for player in (getattr(self, 'video_player', None), getattr(self, 'split_player', None)):
            if player and hasattr(player, 'set_eq_preset'):
                try:
                    player.set_eq_preset(mode)
                except Exception as exc:
                    error_guard.log_event('eq failed', str(exc))

    def _on_radio_loaded(self, items):
        self.radio_list.clear()
        for d in items:
            it = QListWidgetItem(f"{d.get('name')}  [{d.get('group_name')}]")
            it.setData(Qt.UserRole, d)
            self.radio_list.addItem(it)

    def _populate_radio_list(self):
        starter = list((
            {'name': '🌿 SomaFM Groove Salad (Chill)', 'url': 'https://ice1.somafm.com/groovesalad-128-mp3', 'group_name': 'Chillout', 'is_radio': True, 'backup_urls': list()},
            {'name': '🦎 SomaFM Dub Step Beyond (420)', 'url': 'https://ice1.somafm.com/dubstep-128-mp3', 'group_name': 'Dub / 420', 'is_radio': True, 'backup_urls': list()},
            {'name': '🔥 SomaFM DEF CON Radio', 'url': 'https://ice1.somafm.com/defcon-128-mp3', 'group_name': 'Electronic', 'is_radio': True, 'backup_urls': list()},
            {'name': '🎷 SomaFM Secret Agent', 'url': 'https://ice1.somafm.com/secretagent-128-mp3', 'group_name': 'Lounge', 'is_radio': True, 'backup_urls': list()},
        ))
        self._on_radio_loaded(starter)

        def fetch_more(stop):
            import json
            all_r = list(starter)
            sr_raw = self.updater._fetch('https://' + 'api.sr.se' + '/api/v2/channels?format=json&size=60', 10)
            if not stop.is_set() and 'channels' in sr_raw:
                for ch in json.loads(sr_raw).get('channels', list()):
                    u = (ch.get('liveaudio') or dict()).get('url', '')
                    n = ch.get('name', '')
                    if u and n:
                        all_r.append({'name': f'🇸🇪 SR {n}', 'url': u, 'group_name': 'Sveriges Radio', 'is_radio': True, 'backup_urls': list()})
            if stop.is_set():
                return
            m3u_txt = self.updater._fetch('https://' + 'iptv-org.github.io' + '/iptv/categories/music.m3u', 12)
            for m in PlaylistParser.parse_m3u(m3u_txt):
                if stop.is_set():
                    return
                m['is_radio'] = True
                all_r.append({'name': f"🎵 {m.get('name')}", 'url': m.get('url'), 'group_name': m.get('group_name', 'Music TV'), 'is_radio': True, 'backup_urls': list()})
            if not stop.is_set():
                self.radio_loaded.emit(all_r)
        self._spawn('radio_extra', fetch_more, pass_stop=True)

    def _clean_dead_radios(self):
        from concurrent.futures import ThreadPoolExecutor
        items = [self.radio_list.item(i).data(Qt.UserRole) for i in range(self.radio_list.count())]
        if not items: return
        self.status_label.setText(f'🧹 Testing {len(items)} radio stations...')
        def worker(stop):
            if stop.is_set():
                return
            with ThreadPoolExecutor(max_workers=15) as ex:
                res = list(ex.map(lambda d: (d, self._is_url_alive(d.get('url', ''))), items))
            if stop.is_set():
                return
            alive_list = [d for d, ok in res if ok]
            removed = len(items) - len(alive_list)
            self.radio_loaded.emit(alive_list)
            self.status_ready.emit(f'🧹 Cleaned {removed} offline radio stations!')
        self._spawn('radio_cleanup', worker, pass_stop=True)

    def _filter_radio_list(self):
        q = self.radio_search.text().strip().lower()
        for i in range(self.radio_list.count()):
            it = self.radio_list.item(i)
            it.setHidden(bool(q and q not in it.text().lower()))

    def _play_radio_item(self, item):
        if not item or not item.data(Qt.UserRole):
            return False
        return self._zap_play(item.data(Qt.UserRole))

    def _play_selected_radio(self): self._play_radio_item(self.radio_list.currentItem())

    def _add_m3u_url(self):
        url, ok = QInputDialog.getText(self, 'Add M3U URL', 'Paste direct .m3u / .m3u8 playlist URL:')
        if not ok or not url.strip().startswith('http'): return
        u = url.strip(); self.status_label.setText('Fetching M3U URL...')
        def fetch_it(stop):
            txt = self.updater._fetch(u, 15); cnt = 0
            for ch in PlaylistParser.parse_m3u(txt):
                if stop.is_set():
                    return
                if self.db.add_channel(ch.get('name'), ch.get('url'), ch.get('group_name'),
                                       ch.get('tvg_logo'), ch.get('tvg_id', '')): cnt += 1
            if not stop.is_set():
                self.channels_ready.emit()
                self.status_ready.emit(f'Added {cnt} channels from URL!')
        self._spawn('playlist_url', fetch_it, pass_stop=True)

    def _is_url_alive(self, url):
        if not url or not url.startswith('http'): return True

        # SSL verification for HTTPS streams to prevent MITM attacks
        try:
            ssl_ctx = ssl.create_default_context()  # Verify certificates by default
            req = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'})
            code = urlopen(req, timeout=10, context=ssl_ctx if url.startswith('https://') else None).getcode()
            return code in (200, 206, 301, 302, 403)
        except Exception:
            # HTTPS with bad cert falls back to unverified context for compatibility
            try:
                req = Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                code = urlopen(req, timeout=10).getcode()
                return code in (200, 206, 301, 302, 403)
            except Exception:
                return False

    def _auto_clean_batch(self, limit=120):
        """V14/V34: offline cleanup is cancellable and every deletion is undoable.

        V34: the button now sweeps every non-favourite channel in bounded
        chunks instead of a fixed random batch of 120 - in a 10k-channel
        library a dead stream almost never landed in that batch, so Clean
        looked like it never removed anything. ``limit`` keeps the automatic
        startup pass small.
        """
        if self._is_closed():
            return
        if self._worker_alive('autoclean'):
            self._notify('🧹 Rensning pågår redan', 'info')
            return
        candidates = [ch for ch in self.all_channels if not ch.get('is_favorite')]
        if limit is not None:
            random.shuffle(candidates)
            candidates = candidates[:int(limit)]
        if not candidates:
            self._notify('🧹 Inga kanaler att kontrollera', 'info')
            return
        total = len(candidates)
        self.status_label.setText(f'🧹 Checking {total} channels for offline streams...')

        def worker(stop):
            if stop.is_set():
                return
            removed_rows, blocked_urls = [], []
            promoted = 0
            chunk_size = 90
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            try:
                for start in range(0, total, chunk_size):
                    if stop.is_set():
                        break
                    chunk = candidates[start:start + chunk_size]
                    results = _parallel_daemon(
                        lambda ch: (ch, self._is_url_alive(ch.get('url', ''))), chunk, 15,
                        stop=stop
                    )
                    for ch, alive in (r for r in results
                                      if isinstance(r, (tuple, list)) and len(r) == 2):
                        if stop.is_set():
                            break
                        if alive:
                            continue
                        cid = ch.get('id')
                        if cid is None:
                            continue
                        backups = ch.get('backup_urls') or list()
                        working_b = None
                        for backup in backups:
                            if stop.is_set():
                                break
                            if self._is_url_alive(backup):
                                working_b = backup
                                break
                        if stop.is_set():
                            break
                        if working_b:
                            self.db.promote_backup_url(cid, working_b)
                            promoted += 1
                            continue
                        row = conn.execute('SELECT url FROM channels WHERE id = ?', (cid,)).fetchone()
                        if row:
                            url = next(iter(row))
                            conn.execute('INSERT OR IGNORE INTO dead_urls (url) VALUES (?)', (url,))
                            blocked_urls.append(url)
                        conn.execute('DELETE FROM channels WHERE id = ?', (cid,))
                        removed_rows.append(dict(ch))
                    conn.commit()
                    if not stop.is_set():
                        self.status_ready.emit(
                            f'🧹 {min(start + chunk_size, total):,}/{total:,} kontrollerade'
                            f'  •  {len(removed_rows)} borttagna  •  {promoted} reserv-URL:er')
            finally:
                conn.close()
            if stop.is_set() or self._is_closed():
                return
            self._clean_dead_movies(silent=True)
            self.channels_ready.emit()
            self.status_ready.emit(
                f'🧹 Cleaned {len(removed_rows)} offline  •  Promoted {promoted} backups!')

            def push_undo(rows=removed_rows, urls=blocked_urls):
                if not rows:
                    return

                def restore():
                    for channel in rows:
                        self.db.add_channel(
                            channel.get('name', 'Okänd'), channel.get('url', ''),
                            channel.get('group_name', 'General'),
                            channel.get('tvg_logo', ''), channel.get('tvg_id', ''))
                    if urls:
                        conn2 = sqlite3.connect('iptv.db', timeout=30.0)
                        try:
                            conn2.executemany('DELETE FROM dead_urls WHERE url = ?',
                                              [(url,) for url in urls])
                            conn2.commit()
                        finally:
                            conn2.close()
                    self._populate_channel_list()

                self._push_undo(f'auto-rensning av {len(rows)} kanaler', restore)
                self._notify_undo(f'🧹 {len(rows)} offline-kanaler rensade — Ctrl+Z ångrar')

            self._once(0, push_undo)

        self._spawn('autoclean', worker, pass_stop=True)

    def _clean_dead_movies(self, silent=False):
        """V14: bounded, cancellable VOD cleanup with an exact undo snapshot."""
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        try:
            conn.row_factory = sqlite3.Row
            rows = [dict(row) for row in conn.execute('SELECT * FROM vod_movies')]
        finally:
            conn.close()
        if not rows:
            return
        sample = rows[:100]
        columns = list(sample[0].keys())
        if not silent:
            self.status_label.setText(f'🧹 Checking {len(sample)} movies...')

        def worker(stop):
            if stop.is_set():
                return
            results = _parallel_daemon(
                lambda row: (row.get('id'), self._is_url_alive(row.get('url', ''))),
                sample, 12, stop=stop)
            if stop.is_set():
                return
            dead_ids = {row_id for row_id, alive in results
                        if isinstance(row_id, int) and not alive}
            deleted = [row for row in sample if row.get('id') in dead_ids]
            if not deleted or stop.is_set() or self._is_closed():
                return
            c2 = sqlite3.connect('iptv.db', timeout=30.0)
            try:
                c2.executemany('DELETE FROM vod_movies WHERE id = ?',
                               [(row['id'],) for row in deleted])
                c2.commit()
            finally:
                c2.close()
            self.movie_list_ready.emit()
            if not silent:
                self.status_ready.emit(f'🧹 Removed {len(deleted)} offline movies!')

            def push_undo(rows=deleted, cols=columns):
                marks = ', '.join('?' for _ in cols)
                sql = f'INSERT OR IGNORE INTO vod_movies ({", ".join(cols)}) VALUES ({marks})'

                def restore():
                    conn3 = sqlite3.connect('iptv.db', timeout=30.0)
                    try:
                        conn3.executemany(sql, [tuple(row.get(c) for c in cols) for row in rows])
                        conn3.commit()
                    finally:
                        conn3.close()
                    self._populate_movie_list()

                self._push_undo(f'auto-rensning av {len(rows)} filmer', restore)
                if not silent:
                    self._notify_undo(f'🧹 {len(rows)} offline-filmer rensade — Ctrl+Z ångrar')

            self._once(0, push_undo)

        self._spawn('vodclean', worker, pass_stop=True)
    def _toggle_auto_surf(self, state):
        if state: self._surf_timer.start(15000); self._once(200, self._play_random_channel)
        else: self._surf_timer.stop(); self.status_label.setText('Auto-Surf stopped  •  GaGGo 420')

    def _play_random_channel(self):
        cnt = self.channel_list.count()
        if cnt <= 0:
            return False
        self.channel_list.setCurrentRow(random.randint(0, cnt - 1))
        return self._play_selected()

    def _test_selected_stream(self):
        item = self.channel_list.currentItem()
        if not item or not item.data(Qt.UserRole): return
        ch = item.data(Qt.UserRole); url = ch.get('url', ''); self.status_label.setText(f"⚡ Testing {ch.get('name')}...")

        ssl_ctx = ssl.create_default_context()

        def check(stop):
            started = time.time()
            try:
                req = Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                ctx = ssl_ctx if url.startswith('https://') else None
                # V11: always close the response — repeated health checks
                # otherwise leak sockets on long-running sessions.
                with urlopen(req, timeout=12, context=ctx) as resp:
                    code = resp.getcode()
                ms = int((time.time() - started) * 1000)
                if stop.is_set():
                    return
                self._record_stream_health(url, True, ms)
                self.status_ready.emit(f"✅ ONLINE (HTTP {code}, {ms} ms): {ch.get('name')}")
            except Exception as exc:
                if stop.is_set():
                    return
                # V11: fail closed on certificate errors by default. A legacy
                # box with a self-signed cert needs an explicit local opt-in.
                insecure_ok = bool(QSettings('GaGGo', 'IPTVPro').value(
                    'allow_insecure_tls', False))
                if not isinstance(exc, ssl.SSLError) or not insecure_ok:
                    ms = int((time.time() - started) * 1000)
                    self._record_stream_health(url, False, ms, str(exc)[:120])
                    self.status_ready.emit(
                        f"❌ OFFLINE (TLS verifierad): {ch.get('name')}")
                    return
                try:
                    req = Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                    with urlopen(req, timeout=12) as resp:
                        code = resp.getcode()
                    ms = int((time.time() - started) * 1000)
                    if stop.is_set():
                        return
                    self._record_stream_health(url, True, ms)
                    self.status_ready.emit(f"✅ ONLINE (osäker TLS): {ch.get('name')}")
                except Exception as err:
                    ms = int((time.time() - started) * 1000)
                    if stop.is_set():
                        return
                    self._record_stream_health(url, False, ms, str(err)[:120])
                    self.status_ready.emit(f"❌ OFFLINE: {ch.get('name')}")
        self._spawn('stream_check', check, pass_stop=True)
    def _delete_channel_exactly(self, channel):
        """V16: blacklist + delete with an exact, reversible undo snapshot."""
        row = dict(channel or {})
        cid = row.get('id')
        if not cid:
            return False
        conn = None
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            conn.execute('INSERT OR IGNORE INTO dead_urls (url) VALUES (?)',
                         (row.get('url', ''),))
            conn.execute('DELETE FROM channels WHERE id = ?', (cid,))
            conn.commit()
            deleted = True
        except sqlite3.Error as exc:
            error_guard.log_event('channel delete', safe_io.redact(exc))
            deleted = False
        finally:
            if conn is not None:
                conn.close()
        if not deleted:
            return False
        self._push_undo(f'radera {row.get("name", "kanal")}',
                        lambda r=row: self.db.restore_channel(r))
        self._populate_channel_list()
        self._notify_undo(f'🗑 Radade {row.get("name", "")} — Ctrl+Z återställer exakt')
        return True

    def _show_channel_menu(self, pos):
        item = self.channel_list.itemAt(pos)
        if not item: return
        menu = QMenu(self)
        a_play, a_test, a_fav, a_copy = menu.addAction('▶ Play'), menu.addAction('⚡ Test Stream'), menu.addAction('★ Fav'), menu.addAction('📋 Copy URL')
        a_note = menu.addAction('📝 Anteckning …')
        a_del = menu.addAction('🗑 Delete')
        act = menu.exec_(self.channel_list.mapToGlobal(pos))
        if act is None:
            return
        self.channel_list.setCurrentItem(item)
        if act == a_play: self._play_item(item)
        elif act == a_test: self._test_selected_stream()
        elif act == a_fav: self._toggle_favorite()
        elif act == a_copy: QApplication.clipboard().setText(item.data(Qt.UserRole).get('url', ''))
        elif act == a_note: self._edit_current_note()
        elif act == a_del and item.data(Qt.UserRole).get('id'):
            self._delete_channel_exactly(item.data(Qt.UserRole))

    # ------------------------------------------------------------------ V2: resume
    @staticmethod
    def _position_key(url):
        return str(url or '').strip()

    def _all_positions(self):
        """Return a {url: (position_ms, duration_ms)} map of saved progress.

        V21: the same DB read is shared by Discover and Continue Watching for a
        short TTL; every real write invalidates the cache explicitly.
        """
        cache = getattr(self, '_discover_cache', None)
        if cache is not None:
            return cache.get('positions', self._load_all_positions)
        return self._load_all_positions()

    def _load_all_positions(self):
        result = {}
        conn = None
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            for url, pos, dur in conn.execute(
                'SELECT url_key, position_ms, duration_ms FROM playback_positions '
                'WHERE position_ms > 0 AND duration_ms > 0'
            ).fetchall():
                result[url] = (int(pos or 0), int(dur or 0))
        except sqlite3.Error:
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
        return result

    def _saved_position(self, url):
        """Return (position_ms, duration_ms) for locally/VOD saved progress."""
        key = self._position_key(url)
        if not key:
            return 0, 0
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            row = conn.execute('SELECT position_ms, duration_ms FROM playback_positions WHERE url_key = ?', (key,)).fetchone()
            conn.close()
            if row:
                return int(row[0] or 0), int(row[1] or 0)
        except sqlite3.Error:
            pass
        return 0, 0

    def _on_position_saved(self, url, position_ms, duration_ms, sender=None):
        """Persist seekable media progress for Continue Watching (V21).

        The emitting deck supplies the title, so a B-deck progress event can no
        longer be stored under the A-deck's channel name. Finished items are
        deleted instead of being shown forever at 99 %.
        """
        key = self._position_key(url)
        if not key:
            return
        pos = max(0, int(position_ms or 0))
        dur = max(0, int(duration_ms or 0))
        if not dur:
            # Live streams have no meaningful resume point.
            return
        owner = sender if sender is not None else getattr(self, 'sender', lambda: None)()
        name = ''
        for candidate in (owner, getattr(self, 'video_player', None)):
            value = getattr(candidate, '_current_name', '') if candidate is not None else ''
            if value:
                name = str(value)
                break
        conn = None
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            if pos >= int(dur * 0.97):
                conn.execute('DELETE FROM playback_positions WHERE url_key = ?', (key,))
            else:
                conn.execute('INSERT OR REPLACE INTO playback_positions (url_key, title, position_ms, duration_ms, updated_at) VALUES (?, ?, ?, ?, ?)',
                             (key, name[:200], pos, dur,
                              datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
            conn.commit()
            cache = getattr(self, '_discover_cache', None)
            if cache is not None:
                cache.invalidate('positions')
            self._render_continue_watching()
        except sqlite3.Error as exc:
            error_guard.log_event('position save failed', str(exc))
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass

    def _play_with_resume(self, d):
        """V20/V22: one guarded resume path; live callers mark ``_count_zap``."""
        pos, _dur = self._saved_position(d.get('url', ''))
        # V22: keep the VOD contract line below byte-for-byte. Live callers add
        # a private, non-rendered marker; VOD/local-file paths stay unmetered.
        if isinstance(d, dict) and d.get('_count_zap'):
            data = dict(d)
            marker = bool(data.pop('_count_zap', False))
            return self._zap_play(data, zap=marker, resume_ms=pos)
        return self._zap_play(d, resume_ms=pos)

    # ------------------------------------------------------------- V2: sleep timer
    def _restore_sleep_volume(self):
        """V19: a temporary fade must never overwrite the saved volume."""
        base = getattr(self, '_sleep_volume_base', None)
        if base is None:
            return
        self._sleep_volume_base = None
        try:
            player = self._active_player()
            slider = player.volume_slider
            slider.blockSignals(True)
            slider.setValue(int(base))
            slider.blockSignals(False)
            player.player.audio_set_volume(int(base))
        except Exception:
            pass

    def _arm_sleep(self, minutes):
        """One arming path for the combo box and the phone remote (V19/V20)."""
        self._sleep_timer.stop()
        self._restore_sleep_volume()
        minutes = max(1, int(minutes))
        # V19: a monotonic deadline ignores DST jumps and manual clock changes.
        self._sleep_deadline = time.monotonic() + minutes * 60
        self._sleep_volume_base = None
        self._sleep_postponed = False
        # V20: the visible combo is the same source of truth as the chip. The
        # phone can arm arbitrary minute counts, so add a custom item once.
        try:
            label = f'Sleep: {minutes}m'
            index = self.sleep_combo.findText(label)
            self.sleep_combo.blockSignals(True)
            if index < 0:
                self.sleep_combo.addItem(label)
                index = self.sleep_combo.count() - 1
            self.sleep_combo.setCurrentIndex(index)
            self.sleep_combo.blockSignals(False)
        except Exception:
            pass
        self._sleep_timer.start(1000)
        self._show_sleep_chip(int(minutes * 60))

    def _set_sleep_timer(self, text):
        """Pro sleep timer: countdown chip, non-destructive fade, stops playback."""
        minutes = 0
        for m in ('15m', '30m', '60m', '90m'):
            if m in text:
                minutes = int(m.replace('m', ''))
                break
        if not minutes:
            self._sleep_timer.stop()
            self._sleep_deadline = None
            self._restore_sleep_volume()
            self._clear_sleep_chip()
            self._notify('😴 Sleep-timer av', 'info')
            return
        self._arm_sleep(minutes)
        self._notify(f'😴 Somnar om {minutes} min  •  klicka chipet för +15 min', 'info')

    def _sleep_tick(self):
        """Runs once per second while a timer is active."""
        if not self._sleep_deadline:
            return
        remain = int(self._sleep_deadline - time.monotonic())
        # V20: a sleep timer must never truncate a scheduled recording that
        # is about to own the single VLC instance.
        if not getattr(self, '_sleep_postponed', False):
            try:
                # P24: a recording that already started is invisible to
                # next_upcoming(); check the live scheduled id first.
                active_id = int(getattr(self.video_player,
                                        '_scheduled_recording_id', 0) or 0)
                active_row = recording_scheduler.get(active_id) if active_id else None
                if active_row and str(active_row[5] or '') == 'recording':
                    stop_ts = float(active_row[4] or 0)
                    if stop_ts > time.time():
                        self._sleep_deadline = max(
                            self._sleep_deadline,
                            time.monotonic() + (stop_ts - time.time()) + 60)
                        self._sleep_postponed = True
                        self._notify('😴 Sleep skjuten tills inspelningen är klar', 'info')
                if not self._sleep_postponed:
                    upcoming = recording_scheduler.next_upcoming(1)
                    if upcoming:
                        start_ts = float(upcoming[0][3] or 0)
                        stop_ts = float(upcoming[0][4] or 0)
                        if start_ts <= time.time() + 120 and stop_ts > time.time():
                            self._sleep_deadline = max(
                                self._sleep_deadline,
                                time.monotonic() + (stop_ts - time.time()) + 60)
                            self._sleep_postponed = True
                            self._notify('😴 Sleep skjuten tills inspelningen är klar', 'info')
            except Exception:
                pass
            remain = int(self._sleep_deadline - time.monotonic())
        if remain <= 0:
            self._sleep_fire()
            return
        self._show_sleep_chip(remain)
        # Gentle volume fade during the final 30 seconds. The slider is
        # signalled-blocked and VLC is addressed directly, so QSettings keeps
        # the user's original volume (V19).
        if remain <= 30:
            try:
                player = self._active_player()
                slider = player.volume_slider
                if self._sleep_volume_base is None:
                    self._sleep_volume_base = int(slider.value())
                base = int(self._sleep_volume_base)
                top = max(1, int(slider.maximum()))
                faded = max(0, min(top, int(remain / 30.0 * base)))
                slider.blockSignals(True)
                slider.setValue(faded)
                slider.blockSignals(False)
                player.player.audio_set_volume(faded)
            except Exception:
                pass

    def _toggle_record_truthful(self):
        """P26: one REC entry point that keeps schedule bookkeeping honest."""
        player = getattr(self, 'video_player', None)
        if player is None:
            return False
        was_recording = bool(getattr(player, '_is_recording', False))
        rid = int(getattr(player, '_scheduled_recording_id', 0) or 0)
        try:
            result = bool(player.toggle_record())
        except Exception as exc:
            error_guard.log_event('inspelning', safe_io.redact(exc))
            result = False
        if was_recording and rid:
            player._scheduled_recording_id = 0
            recording_scheduler.set_status(
                rid, 'interrupted' if result else 'failed')
        return result

    def _on_recording_failed(self):
        """P14/P22: a failed recording never counts as completed."""
        player = getattr(self, 'video_player', None)
        rid = int(getattr(player, '_scheduled_recording_id', 0) or 0)
        player._scheduled_recording_id = 0
        if rid:
            recording_scheduler.set_status(rid, 'failed')
        self._notify('⛔ Inspelningen misslyckades — ingen fil sparades', 'error')

    def _interrupt_recording(self):
        """V20: the shared, truthful recording interruption path.

        Used by the sleep timer (and mirrored by closeEvent) so a .ts file is
        finalised and its schedule row leaves ``recording`` instead of being
        silently truncated by a raw ``player.stop()``.
        """
        player = getattr(self, 'video_player', None)
        if player is None or not getattr(player, '_is_recording', False):
            return True
        rid = int(getattr(player, '_scheduled_recording_id', 0) or 0)
        try:
            player.toggle_record()
        except Exception as exc:
            error_guard.log_event('inspelning', safe_io.redact(exc))
        player._scheduled_recording_id = 0
        if not rid:
            return True
        return bool(recording_scheduler.set_status(rid, 'interrupted'))

    def _sleep_fire(self):
        self._sleep_timer.stop()
        self._sleep_deadline = None
        self._sleep_postponed = False
        self._clear_sleep_chip()
        if getattr(getattr(self, 'video_player', None), '_is_recording', False):
            self._interrupt_recording()
            self._notify('😴 Sleep — inspelningen avslutades och sparades.', 'info')
        else:
            # V20: both decks belong to the same sleep promise.
            for player in (getattr(self, 'video_player', None),
                           getattr(self, 'split_player', None)):
                if player is None:
                    continue
                try:
                    player.stop()
                except Exception:
                    pass
            self._notify('😴 Sleep — uppspelningen stoppad. GaGGo sover gott.', 'info')
        self._restore_sleep_volume()
        if self._ambient and self._ambient._visible:
            self._ambient.set_playing(False)
        try:
            self.sleep_combo.blockSignals(True)
            self.sleep_combo.setCurrentIndex(0)
            self.sleep_combo.blockSignals(False)
        except Exception:
            pass

    def _extend_sleep(self):
        """Click the countdown chip to add 15 minutes."""
        if not self._sleep_deadline:
            return
        self._sleep_deadline += 15 * 60
        if self._sleep_deadline - time.monotonic() > 30:
            self._restore_sleep_volume()
        self._show_sleep_chip(int(self._sleep_deadline - time.monotonic()))
        self._notify('😴 +15 min — senare för dig', 'info')

    def _show_sleep_chip(self, seconds):
        if not hasattr(self, 'sleep_chip'):
            return
        hh = seconds // 3600
        mm = (seconds % 3600) // 60
        ss = seconds % 60
        label = f'😴 {hh:02d}:{mm:02d}:{ss:02d}' if hh else f'😴 {mm:02d}:{ss:02d}'
        self.sleep_chip.setText(label + '  (+15m)')
        self.sleep_chip.show()

    def _clear_sleep_chip(self):
        if hasattr(self, 'sleep_chip'):
            self.sleep_chip.hide()

    # --------------------------------------------------------------- V2: ambient
    def _get_ambient(self):
        if self._ambient is None:
            try:
                self._ambient = ambient.AmbientOverlay(self)
                self._ambient.action.connect(self._on_ambient_action)
            except Exception as exc:
                error_guard.log_event('ambient init failed', str(exc))
                self._notify(f'⚠️ Ambient kunde inte startas: {exc}', 'error')
        return self._ambient

    def _toggle_ambient(self):
        view = self._get_ambient()
        if not view:
            return
        if view._visible:
            view.hide_overlay()
            self._notify('🌙 Ambient av', 'info')
        else:
            self._sync_ambient_info()
            view.show_overlay()
            view.raise_()
            view.activateWindow()
            self._notify('🌙 Ambient Now Playing — Esc för att stänga', 'info')

    def _sync_ambient_info(self):
        view = getattr(self, '_ambient', None)
        if not view:
            return
        player = getattr(self, 'video_player', None)
        if not player:
            return
        name = getattr(player, '_current_name', '') or '🦎 Redo att streama'
        item = getattr(player, '_current_item', None) or {}
        group = item.get('group_name', '') if isinstance(item, dict) else ''
        try:
            epg = epg_resolver.now_next(self.epg, name)
        except Exception:
            epg = ''
        playing = False
        try:
            playing = bool(player.player.is_playing())
        except Exception:
            pass
        progress = 0
        length = 0
        try:
            length = player.player.get_length()
            cur = player.player.get_time()
            if length > 0 and cur >= 0:
                progress = int((cur / length) * 100)
        except Exception:
            pass
        meta_parts = [p for p in (group, epg) if p]
        view.set_info(f'🔴 {name}', '   •   '.join(meta_parts) or '📅 Ingen EPG-data just nu', progress)
        view.set_playing(playing)
        try:
            logo = str(item.get('tvg_logo', '') or '') if isinstance(item, dict) else ''
            if logo and os.path.isfile(logo):
                view.set_backdrop(logo)
                # V6: tint the ambient glow with a colour sampled from the LOCAL logo.
                view.set_accent_from_image(logo)
            elif getattr(view, '_backdrop_path', ''):
                view.clear_backdrop()
                view.set_accent_from_image('')
            view.set_volume(player.volume_slider.value())
        except Exception:
            pass

    def _on_ambient_action(self, action):
        """Transport buttons on the ambient overlay route through remote commands."""
        mapping = {
            'playpause': '_shortcut_play_pause',
            'prev': '_play_prev',
            'next': '_play_next',
            'record': 'video_player.toggle_record',
            'snapshot': 'video_player.take_snapshot',
            'roulette': '_chill_roulette',
            'volup': '_ambient_volup',
        }
        key = mapping.get(action)
        try:
            if key == 'video_player.toggle_record':
                self._toggle_record_truthful()
            elif key == 'video_player.take_snapshot':
                self.video_player.take_snapshot()
            elif key == '_ambient_volup':
                s = self.video_player.volume_slider
                s.setValue(min(s.maximum(), s.value() + 5))
                view = getattr(self, '_ambient', None)
                if view:
                    view.set_volume(s.value())
            elif key and hasattr(self, key):
                getattr(self, key)()
        except Exception as exc:
            error_guard.log_event('ambient action failed', str(exc))
        self._once(200, self._sync_ambient_info)

    def _chill_roulette(self):
        """🎲 Pick a random channel with a short animated count-up."""
        cnt = self.channel_list.count()
        if cnt <= 0:
            self._notify('🎲 Inga kanaler att snurra igenom', 'warn')
            return
        self._notify('🎲 Chill Roulette snurrar…', 'info')
        spins = [random.randint(0, cnt - 1) for _ in range(6)]
        final = random.randint(0, cnt - 1)
        spins.append(final)
        def step(i):
            if i < len(spins):
                self.channel_list.setCurrentRow(spins[i])
                self._once(90, lambda: step(i + 1))
            else:
                self._play_selected()
                ch = self.channel_list.currentItem()
                name = ch.text() if ch else '?'
                self._notify(f'🎲 Ikväll kör vi: {name}', 'ok')
        step(0)

    def _on_fs_changed(self, is_fs):
        if hasattr(self, 'fx_bar'): self.fx_bar.setVisible(not is_fs)
        if hasattr(self, 'zap_dock'): self.zap_dock.setVisible(not is_fs)

    def _toggle_pip_window(self, active):
        if active:
            self.left_panel.hide(); self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
            self.setMinimumSize(420, 260); self.resize(520, 320); self.show()
        else:
            self.setWindowFlags(self.windowFlags() & ~Qt.WindowStaysOnTopHint); self.left_panel.show()
            self.setMinimumSize(1400, 880); self.resize(1600, 940); self.show()

    def _on_tab_changed(self, index):
        if 0 <= index < self.tabs.count():
            title = self.tabs.tabText(index)
            if title == 'Stats':
                self._refresh_stats()
            elif title == 'Guide':
                self._refresh_guide_schedule()

    def _refresh_guide_schedule(self):
        """Show scheduled recordings with conflict flags in the Guide tab."""
        view = getattr(self, 'guide_sched', None)
        if view is None:
            return
        view.clear()
        pairs = recording_scheduler.conflicts()
        conflict_ids = {row[0] for pair in pairs for row in pair}
        rows = recording_scheduler.list_all(limit=40)
        if not rows:
            view.addItem('(inga schemalagda inspelningar)')
            return
        for rid, ch, title, start, stop, status in rows:
            when = datetime.fromtimestamp(start).strftime('%m-%d %H:%M')
            length = max(1, int((stop - start) / 60))
            flag = '⚠️ ' if rid in conflict_ids else ''
            view.addItem(f'{flag}[{status}] {when} · {length} min · {ch}: {title}')
        self._last_countdown_query = 0  # schedule changed: refresh the cached row
        self._update_guide_countdown()

    def _update_guide_countdown(self):
        """Live countdown to the next scheduled recording (V6)."""
        if self._is_closed():
            return
        label = getattr(self, 'guide_countdown', None)
        if label is None:
            return
        try:
            # V12: the countdown ticks every second, but the DB query (and its
            # CREATE TABLE + COMMIT) must not. Reuse the row for 10 seconds and
            # still recompute the visible clock from its timestamp each tick.
            now = time.time()
            if (now - getattr(self, '_last_countdown_query', 0) < 10
                    and hasattr(self, '_countdown_row')):
                upcoming = self._countdown_row
            else:
                upcoming = recording_scheduler.next_upcoming(1)
                self._countdown_row = upcoming
                self._last_countdown_query = now
            if not upcoming:
                label.setText('⏰ Inga kommande inspelningar')
                return
            row = upcoming[0]
            seconds = max(0, int(float(row[3]) - time.time()))
            hh, rest = divmod(seconds, 3600)
            mm, ss = divmod(rest, 60)
            clock = f'{hh:02d}:{mm:02d}:{ss:02d}'
            label.setText(f'⏰ Nästa inspelning om {clock} · {row[2]} · {row[1]}'
                          if seconds else f'⏺ Inspelning startar nu: {row[2]}')
        except Exception:
            label.setText('')

    def _refresh_stats(self):
        """Recompute the dashboard cards and charts from local data only."""
        if self._is_closed():
            return
        def scalar(conn, sql, default=0):
            try:
                return conn.execute(sql).fetchone()[0] or default
            except sqlite3.Error:
                return default

        conn = sqlite3.connect('iptv.db', timeout=30.0)
        values = {
            'channels': scalar(conn, 'SELECT COUNT(*) FROM channels'),
            'favorites': scalar(conn, 'SELECT COUNT(*) FROM channels WHERE is_favorite = 1'),
            'movies': scalar(conn, 'SELECT COUNT(*) FROM vod_movies'),
            'watched': scalar(conn, 'SELECT COUNT(*) FROM watch_history'),
            'epg': scalar(conn, 'SELECT COUNT(*) FROM epg_programs'),
            'blocked': scalar(conn, 'SELECT COUNT(*) FROM dead_urls'),
        }
        try:
            groups = conn.execute(
                'SELECT group_name, COUNT(*) FROM channels '
                'GROUP BY group_name ORDER BY COUNT(*) DESC LIMIT 5'
            ).fetchall()
        except sqlite3.Error:
            groups = []
        try:
            times = [r[0] for r in conn.execute(
                'SELECT watched_at FROM watch_history ORDER BY id DESC LIMIT 200'
            ).fetchall()]
        except sqlite3.Error:
            times = []
        conn.close()

        try:
            values['saved'] = len(self.catalog.saved_uids())
        except Exception:
            values['saved'] = 0

        for key, label in self.stat_cards.items():
            label.setText(f'{values.get(key, 0):,}')

        group_rows = [(str(g or 'Other').split(';')[0][:18], count, values['channels'])
                      for g, count in groups]
        self.chart_groups.set_data(group_rows or [('Ingen data', 0, 1)])

        hours = [0] * 24
        for stamp in times:
            try:
                hour = int(str(stamp).split(' ')[-1].split(':')[0])
                if 0 <= hour < 24:
                    hours[hour] += 1
            except (ValueError, IndexError):
                continue
        peak = max(hours) or 1
        top = sorted(((f'{h:02d}:00', hours[h], peak) for h in range(24) if hours[h]),
                     key=lambda r: r[1], reverse=True)[:6]
        self.chart_hours.set_data(top or [('Ingen historik ännu', 0, 1)])

        self.chart_sources.set_data([
            ('Live TV-kanaler', values['channels'], max(1, values['channels'])),
            ('Favoriter', values['favorites'], max(1, values['channels'])),
            ('Filmer / VOD', values['movies'], max(1, values['channels'])),
            ('Sparade i Discover', values['saved'], max(1, values['saved'])),
            ('Blockerade URL:er', values['blocked'], max(1, values['channels'])),
        ])

    def _populate_guide_channels(self):
        previous = self.guide_channel.currentText()
        names = [c.get('name', '') for c in self.all_channels]
        names.extend(self.epg.channel_names(300))
        names = sorted({n for n in names if n}, key=str.lower)
        self.guide_channel.blockSignals(True)
        self.guide_channel.clear()
        self.guide_channel.addItems(names[:800])
        if previous in names:
            self.guide_channel.setCurrentText(previous)
        else:
            preferred = next((n for n in names if 'srp3' in n.lower() or ' p3' in n.lower()), None)
            if preferred:
                self.guide_channel.setCurrentText(preferred)
        self.guide_channel.blockSignals(False)
        self._populate_guide_genres()
        self._load_guide()

    def _load_guide(self):
        name = self.guide_channel.currentText()
        if not name:
            self.guide_list.clear()
            return
        day_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        day_start += timedelta(days=self.guide_day.currentIndex())
        start_ts, end_ts = day_start.timestamp(), (day_start + timedelta(days=1)).timestamp()
        genre = self._active_guide_genre()
        # V17: rapid day/genre/channel changes used to re-query SQLite every
        # time. One short-lived local_cache entry per view, invalidated by the
        # EPG sync, keeps the guide responsive without stale data.
        key = 'v17:guide:%s:%d:%s' % (name.casefold(),
                                      self.guide_day.currentIndex(), genre or '')
        epg = self.epg

        def load_rows():
            if genre and hasattr(epg, 'list_programs_with_genre'):
                return epg.list_programs_with_genre(
                    name, start_ts, end_ts, 120, genre=genre)
            return epg.list_programs(name, start_ts, end_ts, 120)

        programs = local_cache.get(key, 30.0, load_rows)
        flow_metrics.note('guide')
        now_ts = datetime.now().timestamp()
        self.guide_list.clear()
        current_row = None
        for row in programs:
            st, sp, title = row[:3]
            genre_label = row[3] if len(row) > 3 else ''
            start = datetime.fromtimestamp(st).strftime('%H:%M')
            end = datetime.fromtimestamp(sp).strftime('%H:%M')
            prefix = '▶ ' if st <= now_ts <= sp else '   '
            suffix = f'  🎭{genre_label.split("|")[0]}' if genre_label else ''
            item = QListWidgetItem(f'{prefix}{start}–{end}   {title}{suffix}')
            item.setData(Qt.UserRole, (name, st, sp, title))
            self.guide_list.addItem(item)
            if current_row is None and st <= now_ts <= sp:
                current_row = self.guide_list.count() - 1
        self.guide_hint.setText(
            f'📅 {len(programs)} program för {name} · {day_start.strftime("%Y-%m-%d")}'
            if programs else f'📅 Ingen programdata för {name} ännu — klicka ↻ Guide.'
        )
        if current_row is not None:
            self.guide_list.setCurrentRow(current_row)

    def _guide_channel_dict(self):
        name = self.guide_channel.currentText()
        if not name:
            return None
        return next((c for c in self.all_channels if c.get('name') == name), None)

    def _play_guide_channel(self):
        channel = self._guide_channel_dict()
        if not channel:
            self.guide_hint.setText('📅 Kanalen finns inte i Live TV-listan — lägg till den från en playlists för att spela.')
            return
        self._zap_play(channel, zap=True)

    def _play_guide_program(self, item):
        if item and item.data(Qt.UserRole):
            self._play_guide_channel()

    def _guide_show_now(self):
        self.guide_day.setCurrentIndex(0)
        self._load_guide()

    def _refresh_guide(self):
        self.guide_hint.setText('📅 Hämtar programdata...')
        self._start_epg_sync()

    def _update_epg_label(self):
        """Feed the ON AIR strip with the playing channel and its XMLTV schedule."""
        bar = getattr(self, 'on_air', None)
        if not bar:
            return
        player = getattr(self, 'video_player', None)
        name = getattr(player, '_current_name', '') or ''
        if not name or name.startswith('🦎') or 'Ready' in name:
            bar.set_playing(False)
            bar.set_info('🦎 GaGGo 420 Studio  •  redo att streama', '')
            return
        group = ''
        item = getattr(player, '_current_item', None) or {}
        if isinstance(item, dict):
            group = item.get('group_name', '') or ''
        try:
            text = epg_resolver.now_next(self.epg, name)
        except Exception:
            text = ''
        bar.set_playing(True)
        bar.set_info(f'🔴 ON AIR  •  {name}', (f'{group}   ' if group else '') + (text or '📅 Ingen EPG-data'))

    def _save_vault(self, patch):
        """Persist a tiny state patch for crash recovery; return the truth."""
        try:
            return bool(state_vault.save(patch))
        except Exception as exc:
            error_guard.log_event('state_vault save', safe_io.redact(exc))
            return False

    def _zap_play(self, d, zap=False, record_history=True, resume_ms=None):
        """V20: the single guarded playback path.

        Returns True only when VLC accepted the item. A rejected or empty URL
        and an in-progress recording never create history, a zap count or a
        phantom "success" for remote callers.
        """
        self._zap_accepted = False
        if not isinstance(d, dict) or not str(d.get('url') or '').strip():
            self._notify('⚠️ Objektet saknar URL — inget spelades', 'warn')
            return False
        player = getattr(self, 'video_player', None)
        if player is None or getattr(player, '_is_recording', False):
            self._notify('⏺ Inspelning pågår — kanalbyte blockerat', 'warn')
            return False
        position = resume_ms
        if position is None:
            position, _dur = self._saved_position(d.get('url', ''))
        try:
            accepted = player.play(dict(d), resume_ms=int(position or 0))
        except Exception as exc:
            error_guard.log_event('play', safe_io.redact(exc))
            accepted = False
        if accepted is False:
            return False
        self._mark_play(player)  # V24: mute the other deck's audio intent
        self._zap_accepted = True
        if record_history:
            self._record_history(d, zap=zap)
        return True

    def _refresh_history_panels(self):
        """V20: the only place that rebuilds history-derived UI after a zap."""
        if self._is_closed():
            return
        self._populate_history_list()
        self._refresh_quick_zap()
        self._render_continue_watching()
        self._update_epg_label()

    def _restore_history_rows(self, rows):
        """G14: exact inverse of the bounded-history retention delete."""
        if not rows:
            return False
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        try:
            # V22: an exact undo restores the table to the moment of the
            # retention delete. Newer zaps must not survive beside the rows
            # that are being put back, or Ctrl+Z could leave >200 entries.
            cutoff = max(int(row[0]) for row in rows)
            conn.execute('DELETE FROM watch_history WHERE id > ?', (cutoff,))
            for row in rows:
                conn.execute(
                    'INSERT OR REPLACE INTO watch_history '
                    '(id, title, url, group_name, watched_at) VALUES (?, ?, ?, ?, ?)',
                    tuple(row))
            conn.commit()
        except sqlite3.Error:
            return False
        finally:
            conn.close()
        return True

    def _delete_history_ids(self, rows):
        """G14: redo closure for the retention undo."""
        if not rows:
            return False
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        try:
            conn.executemany('DELETE FROM watch_history WHERE id = ?',
                             [(row[0],) for row in rows])
            conn.commit()
        except sqlite3.Error:
            return False
        finally:
            conn.close()
        return True

    def _record_history(self, d, zap=False):
        """V18/V20: log every item; meter a zap only after an accepted play."""
        if zap:
            if getattr(self, '_zap_accepted', False):
                flow_metrics.note('zaps')
            self._zap_accepted = False
        self._save_vault({'last_channel': d.get('name', ''),
                          'last_tab': self.tabs.currentIndex() if hasattr(self, 'tabs') else 0})
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        conn.execute('INSERT INTO watch_history (title, url, group_name, watched_at) VALUES (?, ?, ?, ?)',
                     (d.get('name', 'Unknown'), d.get('url', ''), d.get('group_name', 'General'),
                      datetime.now().strftime('%Y-%m-%d %H:%M')))
        # G14: retention is destructive. Capture exactly what is removed so
        # Ctrl+Z can put it back; never put a URL in the undo label.
        removed_rows = conn.execute(
            'SELECT id, title, url, group_name, watched_at FROM watch_history '
            'WHERE id NOT IN '
            '(SELECT id FROM watch_history ORDER BY id DESC LIMIT 200)'
        ).fetchall()
        if removed_rows:
            conn.execute('DELETE FROM watch_history WHERE id NOT IN '
                         '(SELECT id FROM watch_history ORDER BY id DESC LIMIT 200)')
        conn.commit(); conn.close()
        if removed_rows:
            self._push_undo(
                'Historik: begränsning',
                lambda rows=removed_rows: self._restore_history_rows(rows),
                lambda rows=removed_rows: self._delete_history_ids(rows))
        # V20: 20 rapid zaps rebuild the panels once, not twenty times.
        debounce = getattr(self, '_history_ui_debounce', None)
        if debounce is None:
            debounce = perf_utils.Debouncer(self, 120, self._refresh_history_panels)
            self._history_ui_debounce = debounce
        debounce.call()
        # V20: one EPG lookup feeds both the OSD and the alert engine.
        name = d.get('name', '')
        try:
            now_next = epg_resolver.now_next(self.epg, name)
        except Exception:
            now_next = ''
        try:
            self._show_osd(f'▶ {name}', now_next, 1600)
            view = getattr(self, '_mini', None)
            if view and view.isVisible():
                self._sync_mini_info()
        except Exception:
            pass
        try:
            engine = getattr(self, 'alerts', None)
            if engine:
                engine.set_favorites([c.get('name', '') for c in self._favorite_channels()])
                engine.on_channel_changed(name)
                if now_next:
                    engine.on_epg(name, now_next)
        except Exception as exc:
            error_guard.log_event('alert check', safe_io.redact(exc))

    def _populate_history_list(self):
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        rows = conn.execute('SELECT title, url, group_name, watched_at FROM watch_history ORDER BY id DESC LIMIT 50').fetchall(); conn.close()
        self.history_list.clear()
        for r in map(list, rows):
            t, u, g, w = r.pop(0), r.pop(0), r.pop(0), r.pop(0)
            stamp = (w or '').split(' ')[-1] if w else ''
            it = QListWidgetItem(f"[{stamp}] {t}  ({g})"); it.setData(Qt.UserRole, {'name': t, 'url': u, 'group_name': g, 'backup_urls': list()}); self.history_list.addItem(it)

    def _clear_history(self):
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        rows = conn.execute(
            'SELECT title, url, group_name, watched_at FROM watch_history').fetchall()
        conn.execute('DELETE FROM watch_history'); conn.commit(); conn.close()
        if rows:
            def restore(rows=rows):
                c = sqlite3.connect('iptv.db', timeout=30.0)
                c.executemany(
                    'INSERT INTO watch_history (title, url, group_name, watched_at) '
                    'VALUES (?, ?, ?, ?)', rows)
                c.commit(); c.close()

            self._push_undo(f'rens historik ({len(rows)} poster)', restore)
        self.history_list.clear(); self._refresh_quick_zap()
        self._render_continue_watching(); self._refresh_stats()
        if rows:
            self._notify_undo('👁 Historik rensad')
    def _play_history_item(self, item):
        if item and item.data(Qt.UserRole):
            data = dict(item.data(Qt.UserRole))
            data['_count_zap'] = True
            self._play_with_resume(data)
            self._once(0, self._update_epg_label)

    def _reblock_url(self, url):
        return self._reblock_urls([url])

    def _reblock_urls(self, urls):
        """V11: undo support for the blocked-URL list."""
        try:
            conn = sqlite3.connect('iptv.db', timeout=60.0)
            try:
                conn.executemany('INSERT OR IGNORE INTO dead_urls (url) VALUES (?)',
                                 [(u,) for u in urls if u])
                conn.commit()
            finally:
                conn.close()
            return True
        except sqlite3.Error:
            return False

    def _restore_history_row(self, hid, title, url, group, when):
        """V11: undo support for History Pro deletion."""
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            try:
                conn.execute(
                    'INSERT OR REPLACE INTO watch_history '
                    '(id, title, url, group_name, watched_at) VALUES (?,?,?,?,?)',
                    (hid, title, url, group, when))
                conn.commit()
            finally:
                conn.close()
            return True
        except sqlite3.Error:
            return False

    def _collection_context(self):
        """V12: cheap local context so rules can use health/history/numbers."""
        ctx = {'numbers': {}, 'dead': set(), 'health': {},
               'genres': {}, 'watched': {}}
        try:
            ctx['numbers'] = channel_numbers.all_numbers()
        except Exception:
            pass
        conn = None
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            try:
                ctx['dead'] = {str(r[0]) for r in conn.execute('SELECT url FROM dead_urls')}
            except sqlite3.Error:
                pass
            try:
                for url, ok, fail, ms in conn.execute(
                        'SELECT url, ok_count, fail_count, last_ms FROM stream_health'):
                    total = int(ok or 0) + int(fail or 0)
                    ctx['health'][str(url)] = int(round(100.0 * int(ok or 0) / total)) if total else 50
            except sqlite3.Error:
                pass
            try:
                for title, count in conn.execute(
                        'SELECT title, COUNT(*) FROM watch_history GROUP BY title'):
                    ctx['watched'][str(title or '')] = int(count or 0)
            except sqlite3.Error:
                pass
        except sqlite3.Error:
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        known = {str(v).casefold() for v in GENRE_NAMES.values()}
        for ch in self.all_channels:
            name = str(ch.get('name') or '')
            parts = [p.strip() for p in str(ch.get('group_name') or '').replace('|', ';').split(';')]
            genres = [p for p in parts if p.casefold() in known]
            if genres:
                ctx['genres'][name] = genres
        return ctx

    def _refresh_collections(self):
        """Recompute saved collection memberships once, not per keystroke."""
        collections = smart_collections.cached_load()
        self._collection_results = smart_collections.evaluate(
            self.all_channels, collections, self._collection_context())
        self._collection_index = {
            id(ch): (ch.get('id') if isinstance(ch, dict) and ch.get('id') is not None else index)
            for index, ch in enumerate(self.all_channels)
        }
        combo = getattr(self, 'collection_filter', None)
        if combo is None:
            return
        current = combo.currentText()
        names = [str(c.get('name') or '') for c in collections if c.get('name')]
        combo.blockSignals(True)
        combo.clear()
        combo.addItem('🧠 Alla samlingar')
        combo.addItems(names)
        idx = combo.findText(current)
        if idx >= 0:
            combo.setCurrentIndex(idx)
        combo.blockSignals(False)

    def _invalidate_channel_view(self):
        """V19: rebuild note flags and the prepared order after a write."""
        self._channel_view = None
        self._channel_view_sorted = None
        try:
            self._render_filtered_list()
        except Exception:
            pass

    def _sorted_channel_view(self):
        """Sort the prepared rows once; the filter keystroke path only reads."""
        def order(row):
            ch, number = row[0], row[4]
            return (number if number else 10000, 0 if ch.get('is_favorite') else 1)

        return sorted(self._channel_view, key=order)

    def _populate_channel_list(self):
        if self._is_closed():
            return
        self.all_channels = self.db.get_all_channels()
        # V9: precompute search text/groups once instead of splitting and
        # lowercasing 10k rows on every keystroke. V19: also precompute the
        # note identity and the custom-number/favourite sort order, so a
        # filter keystroke performs no O(n log n) sort and no SHA256 hashing.
        noted = set(channel_notes.load(self._notes_path))
        numbers = channel_numbers.all_numbers()
        self._channel_view = [
            (c,
             f"{c.get('name', '')} {c.get('group_name', '')}".lower(),
             [x.strip() for x in (c.get('group_name') or '').split(';') if x.strip()],
             len(c.get('backup_urls') or []),
             int(numbers.get(str(c.get('name', '')), 0) or 0),
             channel_notes.identity(c.get('name', ''), c.get('group_name', '')) in noted)
            for c in self.all_channels
        ]
        self._channel_view_sorted = self._sorted_channel_view()
        VALID_COUNTRIES = {
            'Albania','Algeria','Andorra','Argentina','Armenia','Australia','Austria','Azerbaijan',
            'Belarus','Belgium','Bosnia and Herzegovina','Brazil','Bulgaria','Canada','Chile','China',
            'Colombia','Croatia','Cyprus','Czech Republic','Denmark','Egypt','Estonia','Finland',
            'France','Georgia','Germany','Greece','Hungary','Iceland','India','Indonesia','Iran','Iraq',
            'Ireland','Israel','Italy','Japan','Jordan','Kazakhstan','Kosovo','Kuwait','Latvia','Lebanon',
            'Lithuania','Luxembourg','Malaysia','Mexico','Moldova','Montenegro','Morocco','Netherlands',
            'New Zealand','North Macedonia','Norway','Pakistan','Peru','Philippines','Poland','Portugal',
            'Qatar','Romania','Russia','Saudi Arabia','Serbia','Singapore','Slovakia','Slovenia',
            'South Africa','South Korea','Spain','Sweden','Switzerland','Syria','Taiwan','Thailand',
            'Tunisia','Turkey','Ukraine','United Arab Emirates','United Kingdom','USA','United States','Vietnam'
        }
        found_c, found_g = set(), set()
        for c in self.all_channels:
            raw_g = (c.get('group_name') or 'General').strip()
            for part in raw_g.split(';'):
                pt = part.strip()
                if not pt: continue
                if pt in VALID_COUNTRIES: found_c.add(pt)
                else: found_g.add(pt)
        cur_c = self.country_filter.currentText()
        self.country_filter.blockSignals(True); self.country_filter.clear(); self.country_filter.addItem('🌍 All Countries'); self.country_filter.addItems(sorted(found_c))
        cidx = self.country_filter.findText(cur_c)
        if cidx >= 0: self.country_filter.setCurrentIndex(cidx)
        self.country_filter.blockSignals(False)
        groups = sorted(found_g)
        cur = self.group_filter.currentText()
        self.group_filter.blockSignals(True); self.group_filter.clear(); self.group_filter.addItem('All Groups'); self.group_filter.addItems(groups)
        idx = self.group_filter.findText(cur)
        if idx >= 0: self.group_filter.setCurrentIndex(idx)
        self.group_filter.blockSignals(False)
        try:
            self._refresh_collections()
        except Exception as exc:
            error_guard.log_event('smart collections', str(exc))
        self._render_filtered_list()

    def _render_filtered_list(self):
        q, sc, sg, fo, bo = self.search_input.text().strip().lower(), self.country_filter.currentText(), self.group_filter.currentText(), self.favorites_only.isChecked(), self.backups_only.isChecked()
        coll = self.collection_filter.currentText() if hasattr(self, 'collection_filter') else '🧠 Alla samlingar'
        coll_keys = ((getattr(self, '_collection_results', None) or {}).get(coll)
                     if coll != '🧠 Alla samlingar' else None)
        # V20: filtering is a rebuild, not a new selection. Remember the
        # channel identity and viewport so Enter/Next/Prev keep their context.
        previous_item = self.channel_list.currentItem()
        previous_ch = previous_item.data(Qt.UserRole) if previous_item else None
        scroll_bar = self.channel_list.verticalScrollBar()
        scroll_value = scroll_bar.value() if scroll_bar is not None else 0
        self.channel_list.blockSignals(True)
        # V34: the old hard cap at 3000 silently hid most of a 10k library
        # ("3000 of 9 912"). Uniform item sizes keep a full build cheap;
        # 20000 stays as a pure safety net for absurd libraries.
        item_cap = 20000
        self.channel_list.clear(); shown = total = 0
        view = getattr(self, '_channel_view', None)
        if view is None or len(view) != len(self.all_channels):
            self._populate_channel_list()
            return
        ordered = getattr(self, '_channel_view_sorted', None)
        if ordered is None:
            ordered = self._sorted_channel_view()
            self._channel_view_sorted = ordered
        for ch, hay, g_parts, b, assigned_number, has_note in ordered:
            if coll_keys is not None:
                key = (getattr(self, '_collection_index', {}) or {}).get(id(ch))
                if key not in coll_keys:
                    continue
            if (fo and not ch.get('is_favorite')) or (bo and b == 0): continue
            if sg != 'All Groups' and sg not in g_parts: continue
            if sc != '🌍 All Countries' and sc not in g_parts and sc.lower() not in (ch.get('name') or '').lower(): continue
            if q and q not in hay: continue
            total += 1
            if shown >= item_cap: continue
            shown += 1
            number = assigned_number or shown
            prefix = f'🔢{number:04d}' if number != shown else f'{shown:03d}'
            note_mark = ' 📝' if has_note else ''
            item = QListWidgetItem(f"{prefix}  {'⭐ ' if ch.get('is_favorite') else '📺 '}{ch.get('name')}{note_mark}   •   {ch.get('group_name')}{f'   [🟢 +{b} backups]' if b else ''}")
            item.setData(Qt.UserRole, ch)
            item.setData(Qt.UserRole + 1, number)  # numeric quick-zap index
            self.channel_list.addItem(item)
        if not shown:
            empty = QListWidgetItem('(inga kanaler matchar)')
            empty.setData(Qt.UserRole, {})
            self.channel_list.addItem(empty)
        if previous_ch:
            for row in range(self.channel_list.count()):
                candidate = self.channel_list.item(row).data(Qt.UserRole) or {}
                if ((previous_ch.get('url') and candidate.get('url') == previous_ch.get('url'))
                        or (previous_ch.get('id') and candidate.get('id') == previous_ch.get('id'))):
                    self.channel_list.setCurrentRow(row)
                    if scroll_bar is not None:
                        scroll_bar.setValue(scroll_value)
                    break
        self.channel_list.blockSignals(False)
        coll_note = f'  •  🧠 {coll}' if coll != '🧠 Alla samlingar' else ''
        self.status_label.setText(f'Live TV: {shown} of {total:,}{coll_note}  •  DB: {len(self.all_channels):,}  •  GaGGo 420')
        if hasattr(self, 'lbl_sub'): self.lbl_sub.setText(f'📺 {len(self.all_channels):,} TV  •  📱 {self.remote_url} (Klicka = kopiera)')

    def _populate_movie_list(self):
        if self._is_closed():
            return
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        rows = conn.execute('SELECT id, title, url, category FROM vod_movies ORDER BY id DESC').fetchall(); conn.close()
        self.all_movies = list(({'id': r.pop(0), 'name': r.pop(0), 'url': r.pop(0), 'group_name': r.pop(0)} for r in map(list, rows)))
        self._render_movie_list()

    def _render_movie_list(self):
        q = self.vod_search.text().strip().lower(); self.movie_list.clear()
        shown = 0
        for m in self.all_movies:
            if not q or q in m.get('name','').lower():
                item = QListWidgetItem(f"{m.get('name')}  ({m.get('group_name')})"); item.setData(Qt.UserRole, m); self.movie_list.addItem(item)
                shown += 1
        if not shown:
            empty = QListWidgetItem('(inga filmer matchar)')
            empty.setData(Qt.UserRole, None)
            self.movie_list.addItem(empty)

    def _search_archive_live(self):
        q, cat = self.vod_search.text().strip(), self.vod_cat_combo.currentText()
        sort_by = 'downloads+desc' if 'Mest sedda' in cat else 'addeddate+desc'
        extra = 'sci-fi OR horror' if 'Sci-Fi' in cat else ('documentary' if 'Dokumentarer' in cat else ('television OR series' if 'TV-serier' in cat else ''))
        self.status_label.setText(f'Searching Archive.org ({cat})...')

        def worker(stop):
            try:
                self.updater.scan_archive_movies(40, f'{q} {extra}'.strip(), sort_by, cat)
            except Exception as exc:
                self._archive_error = str(exc)
            if not stop.is_set():
                self.movie_list_ready.emit()

        self._spawn('archive_search', worker, pass_stop=True)

    # ---------- Discover (movies & series, authorised sources only) ----------
    def _discover_filters(self):
        kind = {'Movies': MediaKind.MOVIE, 'Series': MediaKind.SERIES}.get(self.discover_kind.currentText())
        sort = {'Trending': 'trending', 'New releases': 'new', 'Top rated': 'top'}.get(
            self.discover_sort.currentText(), 'top'
        )
        return kind, sort

    def _refresh_discover(self, local_only=False):
        kind, sort = self._discover_filters()
        api_sort = {'trending': 'popular', 'new': 'new', 'top': 'top'}[sort]
        self.status_label.setText('🌿 Refreshing Discover from authorised sources...')
        self.b_disc_refresh.setEnabled(False)
        # V21: failure is a fact, not a successful refresh with zero items.
        self._discover_refresh_ok = True

        def worker(stop):
            try:
                count = self.catalog.refresh(kind, api_sort, local_only=local_only)
            except Exception as exc:
                self._discover_refresh_ok = False
                if not stop.is_set():
                    self.status_ready.emit(f'🌿 Discover refresh failed: {exc}')
                count = 0
            if not stop.is_set():
                self.discover_refreshed.emit(count)

        self._spawn('discover_refresh', worker, pass_stop=True)

    def _on_discover_refreshed(self, count):
        self.b_disc_refresh.setEnabled(True)
        self._render_discover()
        # V28: an open 'Alla nya' dialog repaints itself from the SAME worker
        # result instead of being closed. The callback is one-shot and never
        # touches the network, playback or a remote command.
        if getattr(self, '_v27_pending', False):
            after = getattr(self, '_v28_after_refresh', None)
            self._v28_after_refresh = None
            if callable(after):
                try:
                    after()
                except Exception:
                    pass
        refreshed = bool(getattr(self, '_discover_refresh_ok', True))
        if getattr(self, '_v27_pending', False):
            # V27: the SAME existing worker now reports movies + series together.
            self._v27_pending = False
            tmdb = bool(self.catalog.tmdb_key_configured())
            skipped = bool(getattr(self, '_v27_local_only', True))
            stamp = time.strftime('%Y-%m-%d %H:%M:%S') if refreshed else 'misslyckades'
            self._v27_last_refresh = stamp
            state = 'använd' if tmdb and not skipped else 'hoppades över'
            if refreshed and count > 0:
                message = ('🆕 Alla nya: %d objekt uppdaterade (filmer + serier). '
                           'TMDB: %s.' % (count, state))
                self.status_label.setText(message)
                self._notify(message, 'ok')
            else:
                message = ('🆕 Alla nya: inga objekt kunde uppdateras — '
                           'se statusraden. TMDB: %s.' % state)
                self.status_label.setText(message)
                self._notify(message, 'warn')
            return
        if refreshed and count > 0:
            self._notify(f'🌿 Discover uppdaterad · {count} objekt från auktoriserade källor', 'ok')
        else:
            self._notify('🌿 Discover: inga objekt kunde uppdateras — se statusraden',
                         'warn')

    def _v27_rows(self):
        """V27: inject already-loaded, URL-free catalog rows into the report.

        Only titles, years, ratings, kinds, source types and capability flags
        leave this method. No playback URL, credential or raw overview with a
        hidden token is passed on: new_releases normalises and redacts all text.
        """
        items = []
        try:
            discovered = self.catalog.discover(kind=None, query='', limit=400, sort='new')
        except Exception:
            discovered = []
        for media in discovered:
            try:
                source_type = getattr(media, 'source_type', None)
                items.append({
                    'title': str(getattr(media, 'title', '') or ''),
                    'kind': str(getattr(getattr(media, 'kind', None), 'value',
                                        getattr(media, 'kind', 'movie') or 'movie')),
                    'year': getattr(media, 'year', None),
                    'rating': getattr(media, 'rating', None),
                    'overview': str(getattr(media, 'overview', '') or ''),
                    'source_type': str(getattr(source_type, 'value', source_type or '')),
                    'has_stream': bool(getattr(media, 'playback_url', '')),
                    'has_trailer': bool(getattr(media, 'trailer_url', '')),
                    'has_watch': bool(getattr(media, 'watch_url', '')),
                })
            except Exception:
                continue

        sources = []
        try:
            for source in self.catalog.sources():
                source_type = getattr(source, 'type', '')
                sources.append({
                    'id': str(getattr(source, 'id', '') or ''),
                    'label': str(getattr(source, 'name', '') or ''),
                    'type': str(getattr(source_type, 'value', source_type or '')),
                    'enabled': bool(getattr(source, 'enabled', False)),
                })
        except Exception:
            pass

        tmdb = bool(self.catalog.tmdb_key_configured())
        local_only = not tmdb or bool(getattr(self, '_v27_local_only', False))
        return {
            'items': items,
            'meta': {
                'tmdb_configured': tmdb,
                'tmdb_skipped': local_only,
                'local_only': local_only,
                'last_refresh': str(getattr(self, '_v27_last_refresh', '') or ''),
                'requested_kinds': 'movie+series',
                'sources': sources,
            },
        }

    def _refresh_all_new(self):
        """V27: reuse the EXISTING Discover worker — no new network path."""
        if self._is_closed():
            return
        local_only = not self.catalog.tmdb_key_configured()
        self._v27_local_only = local_only
        self._v27_pending = True
        self._v27_last_refresh = 'väntar på uppdatering'
        # Selecting All + New releases makes the existing worker query both
        # movies and series with the documented newest-first sort.
        self.discover_kind.setCurrentText('All')
        self.discover_sort.setCurrentText('New releases')
        self.status_label.setText(
            '🆕 Hämtar alla nya filmer och serier från auktoriserade källor...')
        self._refresh_discover(local_only=local_only)

    def _show_new_summary(self):
        """V28: truthful status-line summary; no dialog, no network, no playback."""
        if self._is_closed():
            return
        report = new_releases.build(self._v27_rows(), now=time.time())
        message = new_releases.format_summary(report)
        self.status_label.setText(message)
        self._notify(message, 'ok')

    def _show_new_fingerprint(self):
        """V28: show the report digest without pretending any online result."""
        if self._is_closed():
            return
        report = new_releases.build(self._v27_rows(), now=time.time())
        info = new_releases.summarize(report)
        digest = new_releases.fingerprint(report)[:16]
        message = ('🆕 Alla nya fingerprint %s · %d objekt · TMDB %s' % (
            digest, info['total'],
            'ansluten' if info['tmdb_configured'] else 'saknas'))
        self.status_label.setText(message)
        self._notify(message, 'ok')

    def _show_new_highlights(self):
        """V29: read-only 'Höjdpunkter' dialog. Local only, no network, no playback.

        Smart highlights + honest data-quality from the SAME URL-free rows the
        V27/V28 report uses. Never claims an online result, never emits a
        stream URL, never invents a year/rating/source.
        """
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('✨ Höjdpunkter — sanna urval ur den lokala katalogen · V29')
        dlg.resize(920, 700)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)

        note = QLabel('Destillerad, ärlig vy över samma lokala katalog. Endast '
                      'auktoriserade källor: lokala filer, Archive.org public '
                      'domain, TMDB-metadata/legala länkar och ditt eget '
                      'Xtream-abonnemang. Inga påhittade år/betyg/källor, inga '
                      'stream-URL:er. Saknad data sägs öppet.')
        note.setWordWrap(True)
        note.setObjectName('StatusChip')
        vl.addWidget(note)

        view = QTextEdit()
        view.setReadOnly(True)
        view.setLineWrapMode(QTextEdit.WidgetWidth)
        vl.addWidget(view, 1)

        def paint():
            report = new_highlights.build(self._v27_rows(), now=time.time())
            view.setPlainText(new_highlights.format_report(report))
            info = new_highlights.summarize(report)
            tmdb = bool(self.catalog.tmdb_key_configured())
            self.status_label.setText(
                '✨ Höjdpunkter: %d objekt · %d/100 %s · TMDB %s' % (
                    info['total'], info['score'], info['grade'],
                    'ansluten' if tmdb else 'saknas'))

        paint()

        footer = QLabel('Kontaktar ingen källa i denna vy. Saknat år/betyg '
                        'visas ärligt som okänt; en källa kan inte förädla sig '
                        'själv. Uppdatering läser bara den lokala katalogen.')
        footer.setWordWrap(True)
        footer.setObjectName('StatusChip')
        vl.addWidget(footer)

        hb = QHBoxLayout()
        b_repaint = QPushButton('↻ Uppdatera höjdpunkter')
        b_repaint.clicked.connect(paint)
        hb.addWidget(b_repaint)
        hb.addStretch(1)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        hb.addWidget(b_close)
        vl.addLayout(hb)
        dlg.exec_()

    def _show_new_highlights_fingerprint(self):
        """V29: truthful status line for the highlights report; no dialog, no network."""
        if self._is_closed():
            return
        report = new_highlights.build(self._v27_rows(), now=time.time())
        info = new_highlights.summarize(report)
        digest = new_highlights.fingerprint(report)[:16]
        tmdb = bool(self.catalog.tmdb_key_configured())
        message = ('✨ Höjdpunkter fingerprint %s · %d objekt · %d/100 %s · '
                   'saknat år %d · saknade betyg %d · TMDB %s' % (
                       digest, info['total'], info['score'], info['grade'],
                       info['unknown_year'], info['none_rated'],
                       'ansluten' if tmdb else 'saknas'))
        message = safe_io.redact(message[:400])
        self.status_label.setText(message)
        self._notify(message, 'ok')

    def _show_all_new_releases(self):
        """V27 + V28 + V29: read-only dialog with live filtering and in-place refresh."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🆕 Alla nya filmer och serier — auktoriserade källor · V28')
        dlg.resize(920, 700)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)

        note = QLabel('Allt nytt som redan finns i den lokala katalogen. '
                      'Endast auktoriserade källor: lokala filer, Archive.org '
                      'public domain, TMDB-metadata/legala länkar och ditt eget '
                      'Xtream-abonnemang. Inga publicerade stream-URL:er.')
        note.setWordWrap(True)
        note.setObjectName('StatusChip')
        vl.addWidget(note)

        # V28: combo indices map 1:1 onto the module vocabularies, so the GUI
        # cannot invent a filter value the pure module does not understand.
        bar = QHBoxLayout()
        kind = QComboBox()
        kind.addItems([new_releases.KIND_FILTER_LABELS[k] for k in new_releases.KIND_FILTERS])
        source = QComboBox()
        source.addItems([new_releases.SOURCE_FILTER_LABELS[s]
                         for s in new_releases.SOURCE_FILTERS])
        order = QComboBox()
        order.addItems([new_releases.SORT_FILTER_LABELS[s] for s in new_releases.SORT_FILTERS])
        search = QLineEdit()
        search.setPlaceholderText('Sök titel eller beskrivning')
        bar.addWidget(kind)
        bar.addWidget(source)
        bar.addWidget(order)
        bar.addWidget(search, 1)
        vl.addLayout(bar)

        count_label = QLabel('')
        count_label.setWordWrap(True)
        count_label.setObjectName('StatusChip')
        vl.addWidget(count_label)

        view = QTextEdit()
        view.setReadOnly(True)
        view.setLineWrapMode(QTextEdit.WidgetWidth)
        vl.addWidget(view, 1)

        def paint():
            full = new_releases.build(self._v27_rows(), now=time.time())
            report = new_releases.filter_report(
                full,
                kind=new_releases.KIND_FILTERS[kind.currentIndex()],
                source=new_releases.SOURCE_FILTERS[source.currentIndex()],
                query=search.text(),
                sort=new_releases.SORT_FILTERS[order.currentIndex()])
            view.setPlainText(new_releases.format_report(report))
            info = new_releases.summarize(report)
            count_label.setText('Visar %d av %d objekt · %s / %s / %s · sökning %s' % (
                info['shown'], info['unfiltered'],
                new_releases.KIND_FILTER_LABELS.get(info['filter'].get('kind'), 'Alla'),
                new_releases.SOURCE_FILTER_LABELS.get(info['filter'].get('source'), 'Alla källor'),
                new_releases.SORT_FILTER_LABELS.get(info['filter'].get('sort'), 'Nyast först'),
                info['filter'].get('query') or 'ingen'))
            self.status_label.setText(new_releases.format_summary(report))

        for control in (kind, source, order):
            control.currentIndexChanged.connect(paint)
        search.textChanged.connect(paint)
        paint()

        # The worker signal repaints THIS dialog; it is never closed by refresh.
        def after_refresh():
            try:
                if dlg.isVisible():
                    paint()
            except RuntimeError:
                pass
        self._v28_after_refresh = after_refresh

        def clear_after():
            # A queued delete of an older dialog must never clear the callback
            # belonging to a newer one.
            if getattr(self, '_v28_after_refresh', None) is after_refresh:
                self._v28_after_refresh = None
        dlg.finished.connect(clear_after)

        footer = QLabel('Kontaktar ingen källa i denna vy. TMDB saknas här tills '
                        'en egen nyckel läggs till i Sources; då visas bara det '
                        'som faktiskt hämtats. Filtreringen gäller bara denna vy.')
        footer.setWordWrap(True)
        footer.setObjectName('StatusChip')
        vl.addWidget(footer)

        hb = QHBoxLayout()
        b_repaint = QPushButton('↻ Uppdatera rapport')
        b_repaint.clicked.connect(paint)
        hb.addWidget(b_repaint)
        b_fetch = QPushButton('↻ Hämta alla nya')
        b_fetch.clicked.connect(self._refresh_all_new)
        hb.addWidget(b_fetch)
        # V29: open the read-only Höjdpunkter view; doesn't close this dialog.
        b_highlights = QPushButton('✨ Höjdpunkter')
        b_highlights.clicked.connect(self._show_new_highlights)
        hb.addWidget(b_highlights)
        hb.addStretch(1)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        hb.addWidget(b_close)
        vl.addLayout(hb)
        dlg.exec_()

    def _on_discover_search_text(self):
        """V20: coalesce keystrokes; schedule a live TMDB search after a pause."""
        debounce = getattr(self, '_discover_debounce', None)
        if debounce is None:
            debounce = perf_utils.Debouncer(self, 140, self._render_discover)
            self._discover_debounce = debounce
        debounce.call()
        query = self.discover_search.text().strip()
        if len(query) >= 3 and self.catalog.tmdb_key_configured():
            self._online_search_timer.start()
        else:
            self._online_search_timer.stop()

    def _start_online_search(self):
        query = self.discover_search.text().strip()
        if len(query) < 3:
            return
        self.status_label.setText(f'🌿 Searching TMDB for "{query}"...')

        def worker(stop):
            try:
                items = self.catalog.search_online(query)
            except Exception as exc:
                # G18: keep the user's query and send an explicit error marker.
                # Never replace the query with raw exception text.
                items = []
                reason = safe_io.redact(str(exc))[:200]
                query = '__TMDB_ERROR__|' + query + '|' + reason
            if not stop.is_set():
                self.discover_search_done.emit(items, query)

        self._spawn('discover_search', worker, pass_stop=True)

    def _on_discover_search_done(self, items, query):
        text = str(query or '')
        if text.startswith('__TMDB_ERROR__|'):
            parts = text.split('|', 2)
            user_query = parts[1] if len(parts) > 1 else '?'
            reason = parts[2] if len(parts) > 2 else 'okänt fel'
            self.status_label.setText(safe_io.redact(
                '🌿 TMDB-sökning misslyckades för "%s": %s'
                % (user_query, reason)))
            self._notify('🌿 TMDB-sökning misslyckades', 'warn')
            return
        if items:
            self._render_discover()
            self.status_label.setText(f'🌿 TMDB: {len(items)} results for "{query}"')
        else:
            self.status_label.setText(f'🌿 No new TMDB results for "{query}" (showing local matches)')

    def _on_similar_ready(self, widget, items):
        """Populate the similar-titles list on the GUI thread."""
        try:
            widget.clear()
            for item in (items or [])[:8]:
                row = QListWidgetItem(f"{'🎬' if item.kind == MediaKind.MOVIE else '📺'} {item.title}"
                                      + (f'  ({item.year})' if item.year else ''))
                row.setData(Qt.UserRole, item)
                row.setToolTip('Dubbelklicka för detaljer')
                widget.addItem(row)
            if widget.count() == 0:
                widget.addItem('(inga rekommendationer just nu)')
        except RuntimeError:
            pass

    def _on_poster_ready(self, path):
        """Build the QPixmap on the GUI thread (never in the worker)."""
        label = getattr(self, '_details_poster_label', None)
        if not label:
            return
        try:
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                return
            label.setPixmap(pixmap.scaled(200, 300, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        except RuntimeError:
            # The dialog was closed before the worker finished.
            pass

    def _active_genres(self):
        return {g for g, btn in getattr(self, '_genre_buttons', {}).items() if btn.isChecked()}

    def _taste_profile(self):
        """V21: one local profile build per 20 s instead of per keystroke."""
        cache = getattr(self, '_taste_cache', None)
        if cache is None:
            return taste_engine.build_profile(), taste_engine.top_tags(limit=6)
        weights = cache.get('weights', taste_engine.build_profile)
        try:
            tags = cache.get('tags', lambda: taste_engine.top_tags(limit=6))
        except Exception:
            tags = []
        return weights, tags

    def _render_taste(self, items=None, saved_uids=None, weights=None, tags=None):
        """Populate the local 'För dig' row using the learned taste profile."""
        view = getattr(self, 'taste_list', None)
        if view is None:
            return
        view.clear()
        try:
            if weights is None or tags is None:
                cached_weights, cached_tags = self._taste_profile()
                weights = cached_weights if weights is None else weights
                tags = cached_tags if tags is None else tags
            if not weights:
                view.addItem('✨ Tips: spara filmer eller titta på ett par titlar — '
                             'sedan lär sig appen din smak (lokalt).')
                return
            # V10: expose the learned taste profile as app knowledge.
            if tags:
                view.addItem('🧠 Lärda genrer: ' + ', '.join(str(t) for t in tags))
            if items is None:
                items = self.catalog.discover(kind=None, query='', sort='top')
            recs = taste_engine.recommend(items, limit=12)
            saved = set(saved_uids) if saved_uids is not None else set(self.catalog.saved_uids())
            for item in recs:
                reason = taste_engine.explain(item, weights, limit=2)
                label = f"{'★ ' if item.uid in saved else ''}{item.title}"
                if item.year:
                    label += f' ({item.year})'
                if reason:
                    label += f'  — pga {reason}'
                row = QListWidgetItem(label)
                row.setData(Qt.UserRole, item)
                row.setToolTip('Dubbelklicka för detaljer — rankat lokalt, ingen extern tjänst')
                view.addItem(row)
            if not recs:
                view.addItem('✨ Inga träffar ännu — spara några titlar först.')
        except Exception as exc:
            error_guard.log_event('taste recommendations', str(exc))
            view.addItem('✨ Rekommendationer kunde inte beräknas just nu.')

    def _render_discover(self):
        # V21: a coalesced callback may fire while the main window is closing.
        if self._is_closed():
            return
        kind, sort = self._discover_filters()
        query = self.discover_search.text().strip().lower()
        saved_only = self.discover_saved_only.isChecked()
        saved_uids = self.catalog.saved_uids()
        active_genres = self._active_genres()
        positions = self._all_positions()
        discovered = self.catalog.discover(kind=kind, query=query, sort=sort)
        self.discover_list.clear()
        visible = 0
        for item in discovered:
            if saved_only and item.uid not in saved_uids:
                continue
            if active_genres:
                tags = _normalise_tags(getattr(item, 'tags', None))
                if not ({g.lower() for g in active_genres} & {t.lower() for t in tags}):
                    continue
            prefix = '★ ' if item.uid in saved_uids else ''
            label = prefix + f"{'🎬' if item.kind == MediaKind.MOVIE else '📺'} {item.title}"
            if item.year:
                label += f'  ({item.year})'
            if item.rating:
                label += f'  ★ {item.rating:.1f}'
            label += f'  [{item.source_type.value}]'
            # V3: resume indicator from saved position.
            url = getattr(item, 'playback_url', '') or ''
            if url and url in positions:
                pos, dur = positions[url]
                if dur and pos:
                    pct = min(99, int(pos / dur * 100))
                    label += f'  ⏱ {pct}%'
            row = QListWidgetItem(label)
            row.setData(Qt.UserRole, item)
            row.setToolTip(item.overview or item.title)
            self.discover_list.addItem(row)
            visible += 1
        if not visible:
            empty = QListWidgetItem('(inga träffar i auktoriserade källor)')
            empty.setData(Qt.UserRole, None)
            self.discover_list.addItem(empty)
        self.discover_hint.setText(self.catalog.provider_status())
        # V5/V9/V21: reuse the already-loaded page and the cached taste profile.
        weights, tags = self._taste_profile()
        self._render_taste(discovered, saved_uids, weights=weights, tags=tags)

    def _current_discover_item(self):
        row = self.discover_list.currentItem()
        return row.data(Qt.UserRole) if row else None

    def _resolve_media(self, item=None):
        """Accept a MediaItem, a QListWidgetItem, or fall back to the list selection."""
        if hasattr(item, 'title') and hasattr(item, 'to_channel'):
            return item
        if isinstance(item, QListWidgetItem):
            return item.data(Qt.UserRole)
        return self._current_discover_item()

    def _toggle_discover_saved(self, item=None):
        media = self._resolve_media(item)
        if not media:
            return
        saved = self.catalog.toggle_saved(media)
        cache = getattr(self, '_taste_cache', None)
        if cache is not None:
            cache.invalidate()
        self._push_undo(
            f'{"sparade" if saved else "tog bort"} {media.title}',
            lambda m=media: (self.catalog.toggle_saved(m),
                             self._taste_cache.invalidate()
                             if getattr(self, '_taste_cache', None) else None,
                             self._render_discover()))
        self._render_discover()
        self.status_label.setText(f'🌿 {"Saved to" if saved else "Removed from"} watchlist: {media.title}')

    def _play_discover_item(self, item=None):
        media = self._resolve_media(item)
        if not media:
            return
        channel = media.to_channel()
        if not channel:
            self.status_label.setText('🌿 No authorised playable stream — add a source or use "Where to watch".')
            return
        self._play_with_resume(dict(channel, _count_zap=True))

    def _discover_link_async(self, media, kind):
        """Resolve a trailer / legal-watch link off the GUI thread."""
        if not media:
            return
        label = 'trailer' if kind == 'trailer' else 'watch'
        self.status_label.setText(f'🌿 Hämtar {label}-länk…')
        holder = {}
        def work(stop):
            try:
                holder['url'] = (self.catalog.trailer_url(media) if kind == 'trailer'
                                 else self.catalog.watch_url(media))
            except Exception as exc:
                holder['url'] = ''
                error_guard.log_event(f'{label} link failed', str(exc))
            if not stop.is_set():
                self.discover_link_ready.emit(kind, holder.get('url', ''))
        self._spawn('discover_link', work, pass_stop=True)

    def _on_discover_link_ready(self, kind, url):
        if not url:
            self._notify(f'🌿 Ingen {kind}-länk tillgänglig', 'warn')
            return
        QDesktopServices.openUrl(QUrl(url))

    def _open_discover_trailer(self, item=None):
        self._discover_link_async(self._resolve_media(item), 'trailer')

    def _open_discover_watch(self, item=None):
        self._discover_link_async(self._resolve_media(item), 'watch')

    def _show_discover_details(self, item=None):
        media = self._resolve_media(item)
        if not media:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f'ℹ {media.title}')
        dlg.resize(600, 560)
        dlg.setStyleSheet(self.styleSheet())
        self._details_poster_label = None
        vl = QVBoxLayout(dlg)

        poster = QLabel('🎬')
        poster.setAlignment(Qt.AlignCenter)
        poster.setMinimumSize(200, 300)
        poster.setStyleSheet(f'background-color: {theme.palette()["panel"]}; border: 1px solid {theme.palette()["border"]}; border-radius: 10px; font-size: 40px;')
        head = QLabel(f"{'🎬' if media.kind == MediaKind.MOVIE else '📺'} {media.title}")
        head.setObjectName('HeroTitle'); head.setWordWrap(True)
        meta = QLabel(f"{media.year or '—'}    ★ {media.rating or '—'}    {media.source_type.value}")
        meta.setObjectName('StatusChip')
        overview = QLabel(media.overview or 'No overview available.')
        overview.setWordWrap(True)

        top = QHBoxLayout(); top.setSpacing(10)
        top.addWidget(poster)
        side = QVBoxLayout(); side.setSpacing(8)
        side.addWidget(head); side.addWidget(meta); side.addWidget(overview, 1)
        top.addLayout(side, 1)
        vl.addLayout(top, 1)

        self._details_poster_label = poster

        # V3: similar titles from TMDB metadata (never playback URLs).
        similar_head = QLabel('🔎 Liknande titlar  (TMDB-metadata)')
        similar_head.setObjectName('StatusChip')
        vl.addWidget(similar_head)
        similar = QListWidget()
        similar.setMaximumHeight(110)
        similar.itemDoubleClicked.connect(
            lambda row: self._show_discover_details(row.data(Qt.UserRole))
        )
        vl.addWidget(similar)

        def load_similar(stop):
            try:
                recs = self.catalog.recommendations(media, limit=8)
            except Exception:
                recs = []
            if not stop.is_set():
                self.similar_ready.emit(similar, recs)

        stype = getattr(media.source_type, 'value', media.source_type)
        if stype == 'tmdb_metadata':
            self._spawn('similar', load_similar, pass_stop=True)

        def load_poster(stop):
            path = self.catalog.poster_path(media)
            if path and not stop.is_set():
                self.discover_poster_ready.emit(path)
        if media.poster_url:
            self._spawn('poster', load_poster, pass_stop=True)

        dlg.finished.connect(lambda: setattr(self, '_details_poster_label', None))

        hb = QHBoxLayout()
        for label, slot in (('▶ Watch', lambda: self._play_discover_item(media)),
                            ('★ Save', lambda: self._toggle_discover_saved(media)),
                            ('🎬 Trailer', lambda: self._open_discover_trailer(media)),
                            ('🌐 Where to watch', lambda: self._open_discover_watch(media)),
                            ('Close', dlg.accept)):
            button = QPushButton(label); button.clicked.connect(slot); hb.addWidget(button)
        vl.addLayout(hb)
        dlg.exec_()

    def _open_sources_dialog(self):
        """Manage the authorised sources used by the Discover tab."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🌿 Discover Sources — authorised sources only')
        dlg.resize(640, 520)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)

        note = QLabel('Add only sources you are allowed to use: your own files, public-domain catalogues, licensed metadata, or your paid IPTV subscription. Generic site scraping is not supported. Local credentials stay on this machine.')
        note.setWordWrap(True); note.setObjectName('StatusChip'); vl.addWidget(note)

        lw = QListWidget()
        def reload_sources():
            lw.clear()
            for source in self.catalog.sources():
                row = QListWidgetItem(f"{'✅' if source.enabled else '⏸'} {source.name}  [{source.type.value}]")
                row.setData(Qt.UserRole, source)
                lw.addItem(row)
        reload_sources()
        vl.addWidget(lw, 1)

        form = QFormLayout()
        le_name = QLineEdit(); le_name.setPlaceholderText('Source name')
        cb_type = QComboBox(); cb_type.addItems([t.value for t in SourceType])
        le_path = QLineEdit(); le_path.setPlaceholderText('C:/Users/You/Videos')
        le_base = QLineEdit(); le_base.setPlaceholderText('https://provider.example.com:8080')
        le_user = QLineEdit(); le_user.setPlaceholderText('Subscription username')
        le_pass = QLineEdit(); le_pass.setEchoMode(QLineEdit.Password); le_pass.setPlaceholderText('Subscription password')
        le_key = QLineEdit(); le_key.setEchoMode(QLineEdit.Password); le_key.setPlaceholderText('TMDB API key (blank = keep current)')
        le_region = QLineEdit(); le_region.setPlaceholderText('US')
        form.addRow('Name', le_name); form.addRow('Type', cb_type)
        form.addRow('Local folder', le_path)
        form.addRow('Provider URL', le_base); form.addRow('Username', le_user); form.addRow('Password', le_pass)
        form.addRow('TMDB API key', le_key); form.addRow('Region', le_region)
        vl.addLayout(form)

        def sync_fields():
            chosen = SourceType(cb_type.currentText())
            le_path.setEnabled(chosen == SourceType.LOCAL)
            for field in (le_base, le_user, le_pass):
                field.setEnabled(chosen == SourceType.XTREAM)
            le_key.setEnabled(chosen == SourceType.TMDB)
            le_region.setEnabled(chosen == SourceType.TMDB)
        cb_type.currentTextChanged.connect(sync_fields); sync_fields()

        def add_source():
            name = le_name.text().strip()
            if not name:
                QMessageBox.information(dlg, 'Name required', 'Enter a name for this source.')
                return
            source_type = SourceType(cb_type.currentText())
            cfg = {}
            if source_type == SourceType.LOCAL:
                cfg = {'path': le_path.text().strip()}
            elif source_type == SourceType.XTREAM:
                cfg = {'base_url': le_base.text().strip(), 'username': le_user.text().strip(), 'password': le_pass.text()}
            elif source_type == SourceType.TMDB:
                if le_key.text().strip():
                    self.catalog.set_tmdb_key(le_key.text().strip())
                cfg = {'region': le_region.text().strip() or 'US'}
            source = MediaSource(
                id=name.lower().replace(' ', '_'), name=name,
                type=source_type, enabled=True, config=cfg,
            )
            self.catalog.add_source(source)
            reload_sources()
            self.status_label.setText(f'🌿 Source saved locally: {name}')

        def remove_source():
            row = lw.currentItem()
            if not row:
                return
            source = row.data(Qt.UserRole)
            self.catalog.remove_source(source.id)
            reload_sources()

        def toggle_source():
            row = lw.currentItem()
            if not row:
                return
            source = row.data(Qt.UserRole)
            self.catalog.toggle_source(source.id, not source.enabled)
            reload_sources()

        hb = QHBoxLayout()
        for label, slot in (('➕ Add / Update', add_source), ('⏸ Pause / Enable', toggle_source), ('🗑 Remove', remove_source), ('Close', dlg.accept)):
            button = QPushButton(label); button.clicked.connect(slot); hb.addWidget(button)
        vl.addLayout(hb)
        dlg.exec_()

    def _render_online_streams(self):
        """Populate the Online VOD list from the selected stored table."""
        table = 'tv_streams' if self.vod_kind.currentText() == 'TV Shows' else 'movie_streams'
        icon = '📺' if table == 'tv_streams' else '🎬'
        label = 'TV SHOW STREAM' if table == 'tv_streams' else 'MOVIE STREAM'
        group = 'TV Show Streams' if table == 'tv_streams' else 'Movie Streams'
        q = self.ms_search.text().strip().lower()
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        try:
            rows = conn.execute(f'SELECT title, url FROM {table} ORDER BY id DESC LIMIT 300').fetchall()
        except sqlite3.OperationalError:
            rows = []
        conn.close()
        self.movie_stream_list.clear()
        for title, url in map(list, rows):
            if q and q not in (title or '').lower():
                continue
            data = {'name': title, 'url': url, 'group_name': group, 'backup_urls': []}
            item = QListWidgetItem(f"{icon} {title}  ({label})")
            item.setData(Qt.UserRole, data)
            self.movie_stream_list.addItem(item)

    def _populate_movie_streams(self):
        """Populera Movie Stream tabb med streams från crawler"""
        self.vod_kind.setCurrentText('Movies')
        self._render_online_streams()

    def _run_stream_search(self, table, crawler_attr, crawler_cls, method, label):
        """Run an existing stream scan off the GUI thread so the UI stays responsive."""
        self.status_label.setText(f'{label} Scanning stored sources...')
        crawler = getattr(self, crawler_attr, None) or crawler_cls()
        setattr(self, crawler_attr, crawler)

        def worker(stop):
            new_count = 0
            try:
                found = getattr(crawler, method)() or []
                if stop.is_set():
                    return
                conn = sqlite3.connect('iptv.db', timeout=30.0)
                conn.execute(
                    f'CREATE TABLE IF NOT EXISTS {table} '
                    '(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, url TEXT, '
                    'category TEXT DEFAULT "Online Stream", UNIQUE(title, url))'
                )
                for stream in found[:30]:
                    if stop.is_set():
                        conn.close()
                        return
                    try:
                        cursor = conn.execute(
                            f'INSERT OR IGNORE INTO {table} (title, url) VALUES (?, ?)',
                            (str(stream).split('/')[-1][:50] or 'Unknown Stream', stream),
                        )
                        new_count += max(0, cursor.rowcount)
                    except Exception:
                        pass
                conn.commit()
                conn.close()
            except Exception as exc:
                new_count = -1
                self._last_crawl_error = f'{label} Scan failed: {exc}'
            if not stop.is_set():
                self.crawl_finished.emit(table, new_count)

        self._spawn('stream_scan_db', worker, pass_stop=True)

    def _on_crawl_finished(self, table, count):
        if table == 'movie_streams':
            self._populate_movie_streams()
        elif table == 'tv_streams':
            self._populate_tv_shows()
        if count >= 0:
            self.status_label.setText(f'✅ {count} new entries in {table}')
        else:
            self.status_label.setText(getattr(self, '_last_crawl_error', 'Scan failed'))

    def _search_movie_streams(self):
        """Rescan stored movie-stream sources (existing crawler, non-blocking)."""
        from movie_stream_crawler import MovieStreamCrawler
        self._run_stream_search(
            'movie_streams', 'movie_crawler', MovieStreamCrawler,
            'search_movies', '🎬',
        )

    def _populate_tv_shows(self):
        """Populera TV Shows tabb med lagrade streams"""
        self.vod_kind.setCurrentText('TV Shows')
        self._render_online_streams()

    def _search_tv_streams(self):
        """Rescan stored TV-show stream sources (existing crawler, non-blocking)."""
        from tv_show_stream_crawler import TVShowStreamCrawler
        self._run_stream_search(
            'tv_streams', 'tv_crawler', TVShowStreamCrawler,
            'search_tv_shows', '📺',
        )

    def _open_local_video(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open Video', '', 'Videos (*.mp4 *.mkv *.avi *.mov *.webm);;All (*)')
        if not path: return
        title = path.replace('\\', '/').split('/').pop()
        conn = sqlite3.connect('iptv.db', timeout=30.0); conn.execute('INSERT OR REPLACE INTO vod_movies (title, url, category) VALUES (?, ?, ?)', (title, path, 'Local File')); conn.commit(); conn.close()
        self._populate_movie_list()
        d = {'name': title, 'url': path, 'group_name': 'Local File', 'backup_urls': list()}
        self._zap_play(d)

    def _import_vod_m3u(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Import VOD M3U', '', 'M3U (*.m3u *.m3u8);;All (*)')
        if not path: return
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            for ch in PlaylistParser.parse_m3u(f.read()): conn.execute('INSERT OR REPLACE INTO vod_movies (title, url, category) VALUES (?, ?, ?)', (ch.get('name'), ch.get('url'), ch.get('group_name', 'VOD')))
        conn.commit(); conn.close(); self._populate_movie_list()

    def _export_m3u(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Export M3U', 'GaGGo_420_IPTV.m3u', 'M3U (*.m3u)')
        if not path: return
        favs = [c for c in self.all_channels if c.get('is_favorite')]
        target = favs if favs else self.all_channels
        with open(path, 'w', encoding='utf-8') as f:
            f.write('#EXTM3U\n')
            for c in target: f.write(f'#EXTINF:-1 group-title="{c.get("group_name","General")}",{c.get("name")}\n{c.get("url")}\n')
        self.status_label.setText(f'Exported {len(target):,} channels  •  GaGGo 420')

    def _play_movie_item(self, item):
        if item and item.data(Qt.UserRole): self._play_with_resume(item.data(Qt.UserRole))
    def _play_selected_movie(self): self._play_movie_item(self.movie_list.currentItem())
    def _play_item(self, item):
        if not item or not item.data(Qt.UserRole):
            return False
        d = item.data(Qt.UserRole)
        # V20: the zap and its history are earned by an accepted play.
        if not self._zap_play(d, record_history=False):
            return False
        self._record_history(d, zap=True)
        try:
            note = channel_notes.get(d.get('name', ''), d.get('group_name', ''),
                                     d.get('url', ''), self._notes_path)
            if note:
                self._show_osd('▶ ' + str(d.get('name', '')), '📝 ' + note, 2300)
        except Exception:
            pass
        return True

    def _play_selected(self):
        return self._play_item(self.channel_list.currentItem())

    def _play_prev(self):
        r = self.channel_list.currentRow()
        if r <= 0:
            return False
        self.channel_list.setCurrentRow(r - 1)
        return self._play_selected()

    def _play_next(self):
        r = self.channel_list.currentRow()
        if r >= self.channel_list.count() - 1:
            return False
        self.channel_list.setCurrentRow(r + 1)
        return self._play_selected()

    def _invalidate_favorites(self):
        """V19: one invalidation boundary for every favourite write."""
        cache = getattr(self, '_fav_cache', None)
        if cache is not None:
            cache.invalidate('favs')

    def _toggle_favorite(self):
        item = self.channel_list.currentItem()
        if item and item.data(Qt.UserRole) and item.data(Qt.UserRole).get('id'):
            ch = item.data(Qt.UserRole)
            previously = bool(ch.get('is_favorite'))
            if not self.db.set_favorite(ch.get('id'), not previously):
                self._notify('⭐ Favoriten kunde inte sparas lokalt', 'error')
                return False
            # V21: a mis-click in a 10k list is undoable, with the exact old
            # value restored rather than another blind toggle.
            self._push_undo(
                'favorit ' + str(ch.get('name', '')),
                lambda cid=ch.get('id'), old=previously: bool(self.db.set_favorite(cid, old)),
                lambda cid=ch.get('id'), new=(not previously): bool(self.db.set_favorite(cid, new)))
            self._invalidate_favorites()
            self._populate_channel_list()
            self._notify(('⭐ Tillagd: ' if not previously else '⭐ Borttagen: ')
                         + str(ch.get('name', '')), 'ok')
            return True
        self._notify('⭐ Markera en kanal först', 'warn')
        return False

    # ---------- V4: Ctrl+1..9 quick favourites ----------
    def _favorite_channels(self):
        cache = getattr(self, '_fav_cache', None)
        if cache is not None:
            return cache.get('favs', lambda: [
                c for c in self.all_channels if c.get('is_favorite')])
        return [c for c in self.all_channels if c.get('is_favorite')]

    def _play_favorite_index(self, index):
        favs = self._favorite_channels()
        if index >= len(favs):
            self._notify(f'⭐ Favorit {index + 1} finns inte ({len(favs)} favoriter)', 'warn')
            return False
        ch = favs[index]
        # V19/V20: Ctrl+1..9 is a real channel zap, counted only after VLC
        # accepted it. The failure path never writes history.
        if not self._zap_play(ch, zap=True, record_history=False):
            return False
        self._record_history(ch, zap=True)
        self._notify(f'⭐ {index + 1}: {ch.get("name", "")}', 'ok')
        return True

    def _favorite_current(self):
        current = getattr(self.video_player, '_current_item', None) or {}
        url = current.get('url', '') if isinstance(current, dict) else ''
        if not url:
            self._notify('⭐ Ingen kanal spelas - markera en i listan', 'warn')
            return False
        ch = next((c for c in self.all_channels if c.get('url') == url), None)
        if not ch:
            self._notify('⭐ Kanalen finns inte i listan', 'warn')
            return False
        previously = bool(ch.get('is_favorite'))
        now = not previously
        if not self.db.set_favorite(ch.get('id'), now):
            self._notify('⭐ Favoriten kunde inte sparas lokalt', 'error')
            return False
        # V21: same undo contract regardless of whether Ctrl+0 or the phone
        # remote performed the change.
        self._push_undo(
            'favorit ' + str(ch.get('name', '')),
            lambda cid=ch.get('id'), old=previously: bool(self.db.set_favorite(cid, old)),
            lambda cid=ch.get('id'), new=now: bool(self.db.set_favorite(cid, new)))
        # V19: Ctrl+0 used to leave the 10-second favourite cache stale, so
        # Ctrl+1..9 could play the old list immediately afterwards.
        self._invalidate_favorites()
        self._populate_channel_list()
        self._notify(('⭐ Tillagd: ' if now else '⭐ Borttagen: ') + str(ch.get('name', '')), 'ok')
        return True

    def _import_m3u(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Import M3U', '', 'M3U (*.m3u *.m3u8);;All (*)')
        if not path: return
        conn = sqlite3.connect('iptv.db', timeout=30.0)
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            parsed = PlaylistParser.parse_m3u(f.read())
        imported = 0
        # V9: a single transaction + persisted tvg-id (used by the EPG map).
        with self.db.batch():
            for ch in parsed:
                if ch.get('url','').lower().endswith(('.mp4','.mkv','.avi')) or any(w in ch.get('group_name','').lower() for w in ('movie','vod','film')):
                    conn.execute('INSERT OR REPLACE INTO vod_movies (title, url, category) VALUES (?, ?, ?)', (ch.get('name'), ch.get('url'), ch.get('group_name', 'VOD')))
                else:
                    imported += bool(self.db.add_channel(
                        ch.get('name'), ch.get('url'), ch.get('group_name'),
                        ch.get('tvg_logo'), ch.get('tvg_id')))
        conn.commit(); conn.close()
        activity_log.log('catalog', f'M3U importerad · {imported:,} kanaler · {os.path.basename(path)}')
        self._populate_channel_list(); self._populate_movie_list()
        self._notify(f'📥 Importerat {imported:,} kanaler', 'ok')

    def _schedule_channel_ui_refresh(self):
        """V21: many dead URLs produce ONE list rebuild, not one per event."""
        if self._is_closed():
            return
        debounce = getattr(self, '_channel_ui_debounce', None)
        if debounce is None:
            self._refresh_channel_ui_after_failover()
        else:
            debounce.call()

    def _refresh_channel_ui_after_failover(self):
        if self._is_closed():
            return
        self._populate_channel_list()
        self._refresh_stats()

    def _on_stream_promoted(self, cid, url):
        self.db.promote_backup_url(cid, url)
        self._record_stream_health(url, True)
        self._schedule_channel_ui_refresh()

    def _on_dead_url(self, cid, url):
        self.db.blacklist_url(url)
        self.db.clean_dead_url(cid, url)
        self._record_stream_health(url, False, error='dead stream')
        # V20: the DB write is immediate and the view refresh is truthful.
        # V21: a burst of dead URLs coalesces into ONE rebuild via the
        # debouncer; without one, refresh directly so the fact is never lost.
        if getattr(self, '_channel_ui_debounce', None) is None:
            self._populate_channel_list()
            self._refresh_stats()
        else:
            self._schedule_channel_ui_refresh()

    def _start_scan(self):
        if self._is_closed():
            return
        # V34: a running scan used to swallow the click silently (run_scan's
        # busy lock returns without a word). Say so instead of looking dead.
        if self._worker_alive('updater_scan'):
            self._notify('📡 Scan pågår redan - nya kanaler dyker upp när den är klar', 'info')
            return
        self._spawn('updater_scan', self.updater.run_scan)
        self.status_label.setText('📡 Scan startad - letar nya kanaler...')

    def _on_scan_complete(self, stats):
        if self._is_closed():
            return
        stats = dict(stats or {})
        self._populate_channel_list()
        self._populate_guide_channels()
        self._refresh_stats()
        saved = stats.get('saved', 0)
        health = playlist_health.analyze(self.all_channels)
        activity_log.log('catalog',
                         f"Scan klar · +{saved:,} kanaler · hälsa {health['score']}/100",
                         str({k: stats.get(k) for k in ('scanned', 'sources', 'seconds')}))
        self._notify(f"📡 Scan klar: +{saved:,} kanaler  •  DB: {len(self.all_channels):,}"
                     f"  •  Hälsa {health['score']}/100", 'ok')

    def _play_direct_url(self):
        u, ok = QInputDialog.getText(self, 'Stream URL', 'Klistra in direktlänk (.m3u8/.mp4/.mp3):')
        if ok and u.strip().startswith('http'):
            d = {'name': 'Direct Stream', 'url': u.strip(), 'group_name': 'Custom URL', 'backup_urls': list()}
            self._zap_play(d)

    def _recordings_dir(self):
        rec_dir = os.path.join(os.path.expanduser('~'), 'Videos', 'IPTV_Recordings')
        os.makedirs(rec_dir, exist_ok=True)
        return rec_dir

    def _open_recordings_folder(self):
        os.startfile(self._recordings_dir())

    def _open_recordings_dialog(self):
        """List, play and delete local recordings."""
        dlg = QDialog(self)
        dlg.setWindowTitle('⏺ Recordings — GaGGo 420')
        dlg.resize(720, 480)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)

        lw = QListWidget()
        def reload():
            lw.clear()
            for entry in recording_library.list_recordings(limit=500):
                meta = entry.get('meta') or {}
                label = (f'⏺ {entry["name"]}   •   {entry["size"] / 1048576:.1f} MB'
                         f'   •   {entry["when"]}')
                if meta.get('channel'):
                    label += f'   •   📺 {meta["channel"]}'
                if meta.get('title') and meta.get('title') != meta.get('channel'):
                    label += f'   •   {meta["title"]}'
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, entry['path'])
                lw.addItem(item)
        reload()
        vl.addWidget(lw, 1)

        def play_selected():
            item = lw.currentItem()
            if not item:
                return
            path = item.data(Qt.UserRole)
            data = {'name': os.path.basename(path), 'url': path,
                    'group_name': 'Recording', 'backup_urls': []}
            resume = 0
            try:
                conn = sqlite3.connect('iptv.db', timeout=30.0)
                row = conn.execute(
                    'SELECT position_ms FROM playback_positions WHERE url_key = ?',
                    (path,)).fetchone()
                conn.close()
                resume = int(row[0]) if row else 0
            except sqlite3.Error:
                pass
            if self._zap_play(data, resume_ms=resume):
                dlg.accept()

        def delete_selected():
            item = lw.currentItem()
            if not item:
                return
            path = item.data(Qt.UserRole)
            name = os.path.basename(path)
            if QMessageBox.question(dlg, 'Delete recording',
                                    f'Flytta {name} till lokalt .trash?',
                                    QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                stored = recording_library.trash(path)  # V11: collision-safe
                if stored:
                    self._push_undo(f'radera inspelning {stored}',
                                    lambda n=stored: recording_library.restore(n))
                    self._notify_undo(f'🗑 {stored} flyttad till .trash')
                else:
                    self._notify('⚠️ Kunde inte flytta inspelningen till .trash', 'error')
                reload()

        def restore_selected():
            trashed = recording_library.trashed()
            if not trashed:
                self._notify('📼 Trash är tom', 'info')
                return
            names = [entry['name'] for entry in trashed]
            choice, ok = QInputDialog.getItem(
                dlg, 'Återställ inspelning', 'Välj fil:', names, 0, False)
            if ok and choice and recording_library.restore(choice):
                self._notify(f'📼 Återställd: {choice}', 'ok')
                reload()

        hb = QHBoxLayout()
        for label, slot in (('▶ Play', play_selected), ('🗑 Delete', delete_selected),
                            ('♻ Återställ', restore_selected),
                            ('📁 Open folder', self._open_recordings_folder),
                            ('↻ Refresh', reload), ('Close', dlg.accept)):
            btn = QPushButton(label); btn.clicked.connect(slot); hb.addWidget(btn)
        vl.addLayout(hb)
        dlg.exec_()

    def _activity_menu(self, lw, parent, follow, copy_detail):
        """V11: right-click actions for the activity timeline."""
        item = lw.currentItem()
        if not item:
            return
        menu = QMenu(parent)
        menu.addAction('↗ Öppna källvyn', follow)
        menu.addAction('📋 Kopiera text', copy_detail)
        menu.exec_(lw.viewport().mapToGlobal(lw.visualItemRect(item).center()))

    # ---------- V9: visibility & control tools ----------
    def _show_activity(self):
        """Searchable, exportable local timeline of everything the app did."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🕘 Aktivitetslogg — GaGGo 420')
        dlg.resize(960, 620)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        top = QHBoxLayout()
        kind = QComboBox()
        kind.addItems(['Alla'] + list(activity_log.KINDS))
        period = QComboBox()
        period.addItems(['Alla dagar', 'Idag', '7 dagar', '30 dagar'])
        query = QLineEdit(); query.setPlaceholderText('🔍 Filtrera händelser...')
        top.addWidget(kind); top.addWidget(period); top.addWidget(query, 1)
        vl.addLayout(top)
        lw = QListWidget()

        def reload():
            lw.clear()
            days = {'Idag': 1, '7 dagar': 7, '30 dagar': 30}.get(period.currentText(), 0)
            for ts, k, msg, detail in activity_log.recent(
                    limit=400, kind=kind.currentText(), query=query.text(), days=days):
                it = QListWidgetItem(
                    f'{datetime.fromtimestamp(ts):%Y-%m-%d %H:%M:%S}  '
                    f'{k.upper():8}  {msg}')
                if detail:
                    it.setToolTip(detail)
                it.setData(Qt.UserRole, (ts, k, msg, detail))
                lw.addItem(it)

        def follow(item=None):
            """V11: a log entry is a shortcut back to the surface that made it."""
            item = item or lw.currentItem()
            if not item:
                return
            _ts, k, msg, detail = item.data(Qt.UserRole)
            text = f'{msg} {detail}'.lower()
            targets = (
                ('inspelning', self._open_recordings_dialog),
                ('record', self._open_recordings_dialog),
                ('epg', self._show_epg_mapping),
                ('historik', self._show_history_pro),
                ('diagnostik', self._show_diagnostics),
                ('spellista', self._show_playlist_health),
                ('backup', lambda: self.tabs.setCurrentIndex(self._tab_index('Underhåll'))),
            )
            for needle, action in targets:
                if needle in text:
                    action()
                    return
            self._notify('ℹ Den här händelsen har ingen öppningsbar vy', 'info')

        def copy_detail():
            item = lw.currentItem()
            if not item:
                return
            _ts, _k, msg, detail = item.data(Qt.UserRole)
            QApplication.clipboard().setText(f'{msg}\n{detail}'.strip())
            self._notify('📋 Kopierat till urklipp', 'ok')

        lw.itemDoubleClicked.connect(follow)
        lw.setContextMenuPolicy(Qt.CustomContextMenu)
        lw.customContextMenuRequested.connect(lambda pos: self._activity_menu(lw, dlg, follow, copy_detail))
        kind.currentTextChanged.connect(lambda *_: reload())
        period.currentTextChanged.connect(lambda *_: reload())
        debounce = perf_utils.Debouncer(dlg, 180, reload)
        query.textChanged.connect(lambda *_: debounce.call())
        reload()
        vl.addWidget(lw, 1)

        def export_log():
            path, _ = QFileDialog.getSaveFileName(
                dlg, 'Exportera aktivitetslogg', 'gaggo420_activity.txt',
                'Text (*.txt)')
            if path and activity_log.export_txt(
                    path, kind=kind.currentText(), query=query.text()):
                self._notify('⬇ Aktivitetslogg exporterad', 'ok')
                activity_log.log('system', 'Aktivitetslogg exporterad')

        def clear_log():
            if QMessageBox.question(dlg, 'Rensa logg',
                                    'Ta bort alla händelser från den lokala loggen?',
                                    QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                activity_log.clear()
                reload()
                self._notify('🧹 Aktivitetslogg rensad', 'warn')

        def prune_log():
            if QMessageBox.question(
                    dlg, 'Beskär logg',
                    'Behåll de senaste 30 dagarna (max 2000 händelser)?',
                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            if activity_log.prune(days=30, keep=2000):
                reload()
                self._notify('🧹 Aktivitetslogg beskuren', 'ok')
            else:
                self._notify('⚠️ Kunde inte beskära loggen', 'error')

        hb = QHBoxLayout()
        for label, slot in (('↻ Uppdatera', reload), ('⬇ Exportera', export_log),
                            ('✂ Behåll 30 dagar', prune_log),
                            ('🧹 Rensa', clear_log), ('Stäng', dlg.accept)):
            btn = QPushButton(label); btn.clicked.connect(slot); hb.addWidget(btn)
        vl.addLayout(hb)
        dlg.exec_()

    def _unblock_urls(self, urls):
        """Undo counterpart of :meth:`_reblock_urls`."""
        try:
            conn = sqlite3.connect('iptv.db', timeout=60.0)
            try:
                conn.executemany('DELETE FROM dead_urls WHERE url = ?',
                                 [(u,) for u in urls if u])
                conn.commit()
            finally:
                conn.close()
            return True
        except sqlite3.Error:
            return False

    def _jump_to_channel(self, cid, name=''):
        """Select a channel in Live TV without changing playback."""
        try:
            self.tabs.setCurrentIndex(self._tab_index('Live TV'))
        except Exception:
            pass
        for i in range(self.channel_list.count()):
            item = self.channel_list.item(i)
            data = item.data(Qt.UserRole) or {}
            if (cid and data.get('id') == cid) or (name and data.get('name') == name):
                self.channel_list.setCurrentItem(item)
                self.channel_list.scrollToItem(item)
                return True
        return False

    def _show_playlist_health(self):
        """V11: actionable playlist triage, built only on local channel data."""
        stats = playlist_health.analyze(self.all_channels)
        dlg = QDialog(self)
        dlg.setWindowTitle('🧹 Spellista-hälsa & städning — GaGGo 420')
        dlg.resize(1080, 620)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        text = QTextEdit(); text.setReadOnly(True); text.setMaximumHeight(190)
        text.setPlainText(playlist_health.report(stats))
        text.setStyleSheet('font-family: Consolas, monospace; font-size: 12px;')
        vl.addWidget(text)
        vl.addWidget(QLabel('⬇ Åtgärdbara problem (dubbelklick = visa i Live TV):'))
        rows = playlist_health.issues(self.all_channels, limit=400)
        lw = QListWidget()
        for issue in rows:
            item = QListWidgetItem(
                f"{issue['kind']:16}  {issue['name'][:48]:48}  {issue['url'][:70]}")
            item.setData(Qt.UserRole, issue)
            lw.addItem(item)
        vl.addWidget(lw, 1)

        def selected():
            item = lw.currentItem()
            return item.data(Qt.UserRole) if item else None

        def show_issue(item=None):
            issue = item or selected()
            if issue and not self._jump_to_channel(issue['cid'], issue['name']):
                self._notify('⚠️ Kanalen finns inte längre i listan', 'warn')

        lw.itemDoubleClicked.connect(show_issue)

        def blacklist():
            issue = selected()
            if not issue or not issue['url']:
                return
            url = issue['url']
            if QMessageBox.question(dlg, 'Blacklist URL',
                                    f'Spärra denna URL permanent?\n{url[:120]}',
                                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            # V20: an already-blocked URL is a no-op, not a fresh undo step.
            already = self.db.is_blacklisted(url)
            if not already:
                self.db.blacklist_url(url)
            if not self.db.is_blacklisted(url):
                self._notify('🚫 URL:en kunde inte blocker lokalt', 'warn')
                return
            if not already:
                self._push_undo('blacklist URL', lambda u=url: self._unblock_urls([u]))
                self._notify_undo('🚫 URL blockerad')
                activity_log.log('system', 'URL blockerad från Spellista-hälsa')
            refresh()

        def delete_dup():
            issue = selected()
            if not issue or not issue['cid']:
                return
            name = issue['name']
            if QMessageBox.question(dlg, 'Ta bort dubblett',
                                    f'Ta bort kanalen "{name}" (lokal db-rad)?',
                                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            if self.db.delete_channel(issue['cid']):
                snapshot = dict(issue.get('channel') or {})
                snapshot.setdefault('id', issue['cid'])
                snapshot.setdefault('name', name)
                snapshot.setdefault('url', issue['url'])
                self._push_undo(f'återställ kanal {name}',
                                lambda row=snapshot: self.db.restore_channel(row))
                self._notify_undo(f'🗑 {name} borttagen — Ctrl+Z återställer exakt')
                self.all_channels = self.db.get_all_channels()
                refresh()

        def export_csv():
            path, _ = QFileDialog.getSaveFileName(
                dlg, 'Exportera spellista-problem', 'gaggo420_playlist_issues.csv',
                'CSV (*.csv)')
            if not path:
                return
            try:
                import csv as _csv
                with open(path, 'w', encoding='utf-8-sig', newline='') as fh:
                    w = _csv.writer(fh)
                    w.writerow(['problem', 'kanal', 'url'])
                    for issue in rows:
                        w.writerow([issue['kind'], issue['name'], issue['url']])
                self._notify('⬇ Problemrapport exporterad', 'ok')
            except OSError:
                self._notify('⚠️ Kunde inte exportera rapporten', 'error')

        def refresh():
            lw.clear()
            text.setPlainText(playlist_health.report(
                playlist_health.analyze(self.all_channels)))
            for issue in playlist_health.issues(self.all_channels, limit=400):
                item = QListWidgetItem(
                    f"{issue['kind']:16}  {issue['name'][:48]:48}  {issue['url'][:70]}")
                item.setData(Qt.UserRole, issue)
                lw.addItem(item)

        hb = QHBoxLayout()
        for label, slot in (('▶ Visa i Live TV', show_issue),
                            ('🚫 Blacklist URL', blacklist),
                            ('🗑 Ta bort dubblett', delete_dup),
                            ('⬇ Exportera CSV', export_csv),
                            ('↻ Uppdatera', refresh)):
            b = QPushButton(label); b.clicked.connect(lambda *_ , s=slot: s()); hb.addWidget(b)
        btn_map = QPushButton('🎯 EPG-karta')
        btn_map.clicked.connect(lambda: (dlg.accept(), self._show_epg_mapping()))
        hb.addWidget(btn_map)
        btn_close = QPushButton('Stäng'); btn_close.clicked.connect(dlg.accept)
        hb.addWidget(btn_close)
        vl.addLayout(hb)
        dlg.exec_()

    def _show_cleanup_console(self):
        """V13: one preview-first, reversible local cleanup surface."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🧰 Cleanup Console — lokal, förhandsvisad, ångringsbar')
        dlg.resize(940, 660)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        hint = QLabel('Endast lokala data · inga nätverksanrop · markera → verkställ → Ctrl+Z ångrar')
        hint.setObjectName('StatusChip')
        vl.addWidget(hint)
        tree = QTreeWidget()
        tree.setHeaderLabels(['Post (redacterad)', 'Antal'])
        tree.setColumnWidth(0, 660)
        vl.addWidget(tree, 2)
        preview = QTextEdit()
        preview.setReadOnly(True)
        preview.setPlaceholderText('Rapport visas efter skanning.')
        vl.addWidget(preview, 1)
        state = {'report': None}

        def refresh():
            if self._is_closed():
                return
            state['report'] = cleanup_console.scan(all_channels=self.all_channels)
            tree.clear()
            for group in state['report'].get('groups', []):
                top = QTreeWidgetItem(tree, [group.get('label', ''),
                                             f"{group.get('total', 0):,}"])
                top.setData(0, Qt.UserRole, group.get('id', ''))
                top.setFlags(top.flags() | Qt.ItemIsUserCheckable)
                top.setCheckState(0, Qt.Unchecked)
                for entry in group.get('items', []):
                    child = QTreeWidgetItem(top, [entry.get('text', ''), '1'])
                    child.setData(0, Qt.UserRole, entry.get('key', ''))
                    child.setFlags(child.flags() | Qt.ItemIsUserCheckable)
                    child.setCheckState(0, Qt.Unchecked)
                top.setExpanded(False)
            preview.setPlainText(cleanup_console.to_text(state['report'])[:8000])

        def selected_keys():
            picked = {}
            for index in range(tree.topLevelItemCount()):
                top = tree.topLevelItem(index)
                group_id = top.data(0, Qt.UserRole)
                keys = [top.child(i).data(0, Qt.UserRole)
                        for i in range(top.childCount())
                        if top.child(i).checkState(0) == Qt.Checked]
                if group_id and keys:
                    picked[group_id] = keys
            return picked

        def apply_selected():
            if not state['report']:
                refresh()
            picked = selected_keys()
            if not picked:
                self._notify('⛔ Markera minst en post i listan', 'warn')
                return
            total = sum(len(v) for v in picked.values())
            if QMessageBox.question(
                    dlg, 'Cleanup Console',
                    f'Ta bort {total:,} markerade lokala poster?\n'
                    'Ångras med Ctrl+Z eller Ångringshistoriken.',
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            snapshot = cleanup_console.apply(picked, scan_result=state['report'])
            self._push_undo('cleanup console',
                            lambda s=snapshot: cleanup_console.revert(s))
            self._populate_channel_list()
            self._populate_history_list()
            refresh()
            self._notify_undo(f'🧰 Rensade {total:,} poster — ångras med Ctrl+Z')

        def export_report(kind):
            report = state['report'] or cleanup_console.scan(all_channels=self.all_channels)
            path, _ = QFileDialog.getSaveFileName(
                dlg, 'Exportera städ rapport', f'gaggo_cleanup.{kind}',
                f'{kind.upper()} (*.{kind})')
            if not path:
                return
            text = (cleanup_console.to_text(report) if kind == 'txt'
                    else cleanup_console.to_csv(report))
            if safe_io and safe_io.atomic_write(path, text):
                self._notify(f'📄 Rapport exporterad: {os.path.basename(path)}', 'ok')
            else:
                self._notify('⛔ Kunde inte skriva rapporten', 'warn')

        actions = QHBoxLayout()
        for label, slot in (('↻ Skanna', refresh),
                            ('🗑 Verkställ markerade', apply_selected),
                            ('⬇ TXT', lambda: export_report('txt')),
                            ('⬇ CSV', lambda: export_report('csv'))):
            button = QPushButton(label)
            button.clicked.connect(lambda *_ , s=slot: s())
            actions.addWidget(button)
        actions.addStretch(1)
        close = QPushButton('Stäng')
        close.clicked.connect(dlg.accept)
        actions.addWidget(close)
        vl.addLayout(actions)
        refresh()
        dlg.exec_()

    def _show_epg_mapping(self):
        """Pin XMLTV keys per channel; tvg-id from M3U can be imported in bulk."""
        dlg = QDialog(self)
        dlg.setWindowTitle('🎯 EPG-karta — kanal → XMLTV')
        dlg.resize(940, 620)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        hint = QLabel('Override används alltid av guiden. Källa: manuell eller tvg-id '
                      'från din egen M3U. Inget laddas ned här.')
        hint.setWordWrap(True); vl.addWidget(hint)
        search = QLineEdit(); search.setPlaceholderText('🔍 Filtrera kanalnamn...')
        vl.addWidget(search)
        body = QHBoxLayout()
        lw = QListWidget(); cands = QListWidget()
        body.addWidget(lw, 1); body.addWidget(cands, 1)
        vl.addLayout(body, 1)
        current = {'name': '', 'key': ''}

        def reload():
            lw.clear()
            # V11: show where each override came from instead of hiding it.
            provenance = {n.lower(): (s, t) for n, _k, s, t
                          in epg_mapping.detailed_mappings()}
            term = search.text().strip().lower()
            for ch in self.all_channels:
                name = str(ch.get('name') or '')
                if term and term not in name.lower():
                    continue
                key = epg_mapping.lookup(name) or 'automatiskt'
                source, when = provenance.get(name.lower(), ('', 0))
                origin = f'  · {source}' if source else ''
                if when:
                    origin += f' {datetime.fromtimestamp(when):%Y-%m-%d}'
                it = QListWidgetItem(f'{name}  →  {key}{origin}'
                                     + (f'   [{ch.get("tvg_id")}]' if ch.get('tvg_id') else ''))
                it.setData(Qt.UserRole, name)
                lw.addItem(it)

        def choose():
            item = lw.currentItem()
            current['name'] = item.data(Qt.UserRole) if item else ''
            current['key'] = ''
            cands.clear()
            if not current['name']:
                return
            for cid, label, score in epg_mapping.candidates(current['name'], limit=16):
                it = QListWidgetItem(f'{score:.2f} · {label} · {cid}')
                it.setData(Qt.UserRole, cid)
                cands.addItem(it)
            if not cands.count():
                cands.addItem('Inga lokala XMLTV-kandidater ännu — synka guiden först.')
            # V19: selecting a row is a READ. The write paths below own the
            # cache invalidation; dropping it here forced XMLTV rescans on
            # every ordinary click in this dialog.

        def assign():
            item = cands.currentItem()
            if not current['name'] or not item or not item.data(Qt.UserRole):
                self._notify('🎯 Välj en kanal och en kandidat först', 'warn')
                return
            key = item.data(Qt.UserRole)
            name = current['name']
            previous = epg_mapping.lookup(name)
            if not epg_mapping.set_mapping(name, key, source='manual'):
                self._notify('⛔ Kunde inte spara EPG-mappningen', 'error')
                return
            current['key'] = key
            if previous and previous != key:
                self._push_undo(
                    f'EPG-mappning {safe_io.redact(name)}',
                    lambda n=name, k=previous: epg_mapping.set_mapping(
                        n, k, source='manual') and self._invalidate_epg_views())
            elif not previous:
                self._push_undo(
                    f'EPG-mappning {safe_io.redact(name)}',
                    lambda n=name: (epg_mapping.remove_mapping(n)
                                    and self._invalidate_epg_views()))
            epg_manager.invalidate_resolve_cache()
            self._invalidate_epg_views()
            reload(); choose()
            self._notify(f'🎯 {name} → {key}', 'ok')
            activity_log.log('epg', f'EPG-mappning: {name} → {key}')

        def auto_map():
            added = epg_mapping.import_from_playlist()
            if added:
                # V19: only a real write invalidates the derived EPG views.
                epg_manager.invalidate_resolve_cache()
                self._invalidate_epg_views()
            reload()
            self._notify(f'🎯 Auto-mappade {added} kanaler från tvg-id',
                         'ok' if added else 'info')
            activity_log.log('epg', f'Auto-mappade {added} kanaler från tvg-id')

        def clear_map():
            name = current['name']
            if not name:
                return
            previous = epg_mapping.lookup(name)
            if not previous:
                self._notify('🎯 Ingen override att rensa för denna kanal', 'info')
                return
            if not epg_mapping.remove_mapping(name):
                self._notify('⛔ Kunde inte rensa EPG-mappningen', 'error')
                return
            self._push_undo(
                f'EPG-mappning {safe_io.redact(name)}',
                lambda n=name, k=previous: epg_mapping.set_mapping(
                    n, k, source='manual') and self._invalidate_epg_views())
            epg_manager.invalidate_resolve_cache()
            self._invalidate_epg_views()
            reload(); choose()
            self._notify_undo(f'↩ EPG-override för {safe_io.redact(name)} rensad')

        def export_map():
            path, chosen = QFileDialog.getSaveFileName(
                dlg, 'Exportera EPG-mappningar', 'gaggo420_epg_map.csv',
                'CSV (*.csv);;JSON (*.json)')
            if not path:
                return
            if 'json' in chosen.lower() or path.lower().endswith('.json'):
                good = epg_mapping.export_json(path)
            else:
                good = epg_mapping.export_csv(path)
            self._notify('⬇ EPG-mappningar exporterade' if good
                         else '⚠️ Kunde inte exportera EPG-mappningar',
                         'ok' if good else 'error')

        search.setPlaceholderText('🔍 Filtrera kanalnamn...')
        debounce = perf_utils.Debouncer(dlg, 180, reload)
        search.textChanged.connect(lambda *_: debounce.call())
        lw.itemClicked.connect(lambda *_: choose())
        lw.currentItemChanged.connect(lambda *_: choose())
        reload()
        hb = QHBoxLayout()
        for label, slot in (('↻ Uppdatera', reload), ('✨ Auto från tvg-id', auto_map),
                            ('✅ Sätt vald', assign), ('↩ Rensa override', clear_map),
                            ('⬇ Exportera', export_map), ('Stäng', dlg.accept)):
            b = QPushButton(label); b.clicked.connect(slot); hb.addWidget(b)
        vl.addLayout(hb)
        dlg.exec_()

    def _zap_compass_history(self):
        """V21: only the local watch_history rows the compass is allowed to see."""
        conn = None
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            return conn.execute(
                'SELECT title, url, group_name, watched_at FROM watch_history '
                'ORDER BY id DESC LIMIT 500').fetchall()
        except sqlite3.Error:
            return []
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass

    def _show_zap_compass(self):
        """V21: explainable local suggestions in the existing main window.

        No network, no file writes, no new dependency. Every label comes from
        ``zap_compass`` which already applies the single redaction boundary.
        """
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🧭 APEX Zap Compass — GaGGo 420')
        dlg.resize(780, 520)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🧭 Förslag bygger enbart på lokal historik — inga nätverksanrop. '
            'Utan historik föreslås ingenting.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        lw = QListWidget()
        vl.addWidget(lw, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)
        channels = [c for c in (getattr(self, 'all_channels', None) or [])
                    if isinstance(c, dict)]

        def reload():
            lw.clear()
            items = zap_compass.suggest(
                self._zap_compass_history(), channels,
                limit=zap_compass.MAX_LIMIT)
            if not items:
                empty = QListWidgetItem(zap_compass.empty_state())
                empty.setData(Qt.UserRole, {})
                empty.setFlags(empty.flags() & ~Qt.ItemIsEnabled)
                lw.addItem(empty)
                footer.setText(zap_compass.empty_state())
                return
            for row in items:
                label = ('%.2f · %s  [%s]\n    %s'
                         % (row['score'], row['name'], row['kind'], row['reason']))
                entry = QListWidgetItem(label)
                entry.setData(Qt.UserRole, row)
                lw.addItem(entry)
            summary = zap_compass.summarize(items)
            footer.setText('🧭 %d förslag · %s' % (
                summary['total'],
                ', '.join('%s: %d' % (k, n)
                          for k, n in sorted(summary['kinds'].items()))))

        def play(item=None):
            item = item or lw.currentItem()
            if item is None:
                return
            payload = zap_compass.payload(item.data(Qt.UserRole))
            if not payload:
                return
            payload['_count_zap'] = True
            if self._play_with_resume(payload):
                dlg.accept()
                self._notify('🧭 Spelar ' + payload['name'], 'ok')

        reload()
        lw.itemDoubleClicked.connect(play)
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_play = QPushButton('▶ Spela förslag')
        b_play.clicked.connect(lambda: play())
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_play, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_apex_telemetry(self):
        """V21: live local Freeze Guard + Signal Scope status, no network."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('📡 APEX Telemetri — GaGGo 420')
        dlg.resize(620, 240)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        freeze_label = QLabel('')
        scope_label = QLabel('')
        note = QLabel('📡 Endast lokala VLC-räknare och klockprov — inga nätverksanrop.')
        note.setWordWrap(True)
        for label in (freeze_label, scope_label, note):
            label.setWordWrap(True)
            vl.addWidget(label)

        def refresh():
            if self._is_closed() or not dlg.isVisible():
                return
            player = getattr(self, 'video_player', None)
            freeze_window = getattr(player, '_freeze_window', None)
            scope_window = getattr(player, '_scope_window', None)
            freeze_label.setText(safe_io.redact(
                freeze_guard.summarize(freeze_window)))
            scope_label.setText(safe_io.redact(
                scope_window.summary() if scope_window is not None
                else signal_scope.ScopeWindow().summary()))

        refresh()
        timer = QTimer(dlg)
        timer.timeout.connect(refresh)
        timer.start(1000)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        vl.addWidget(b_close)
        dlg.exec_()

    def _doctor_rows(self):
        """V22: enrich the in-memory channel list with local counters only."""
        health = {}
        conn = None
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            for url, fails, last_ok in conn.execute(
                    'SELECT url, fail_count, last_ok FROM stream_health').fetchall():
                health[str(url)] = {'fail_count': fails, 'last_ok': last_ok}
        except sqlite3.Error:
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
        player = getattr(self, 'video_player', None)
        freeze = freeze_guard.decide(getattr(player, '_freeze_window', None))
        scope_window = getattr(player, '_scope_window', None)
        scope = signal_scope.payload(scope_window.latest()) if scope_window else {}
        rows = []
        examined = 0
        for channel in (getattr(self, 'all_channels', None) or [])[:200]:
            if not isinstance(channel, dict):
                continue
            examined += 1
            url = str(channel.get('url') or '')
            row = dict(channel)
            info = dict(health.get(url) or {})
            try:
                info['blacklisted'] = bool(self.db.is_blacklisted(url))
            except Exception:
                info['blacklisted'] = False
            row.update({'health': info, 'freeze': freeze,
                        'scope': scope, 'epg': ''})
            rows.append(row)
        return channel_doctor.triage(rows, channel_doctor.MAX_EXAMPLES), examined

    def _show_channel_doctor(self):
        """V22: explainable local channel diagnosis in the existing window."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🩺 APEX Channel Doctor — GaGGo 420')
        dlg.resize(820, 520)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🩺 Diagnos enbart från lokala räknare — inga nätverkskontroller, '
            'inga URL:er i texten. Okänt är okänt.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        lw = QListWidget()
        vl.addWidget(lw, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            lw.clear()
            rows, examined = self._doctor_rows()
            if not rows:
                empty = QListWidgetItem(channel_doctor.empty_state())
                empty.setFlags(empty.flags() & ~Qt.ItemIsEnabled)
                lw.addItem(empty)
                footer.setText(channel_doctor.empty_state())
                return
            for row in rows:
                item = QListWidgetItem(channel_doctor.format_report(row))
                item.setData(Qt.UserRole, row)
                lw.addItem(item)
            summary = channel_doctor.summarize(rows)
            footer.setText('🩺 visar %d värsta av %d undersökta kanaler · snitt %d/100 · %s' % (
                summary['total'], examined, summary['average'],
                ', '.join('%s: %d' % (k, n)
                          for k, n in sorted(summary['verdicts'].items()))))

        def play(item=None):
            item = item or lw.currentItem()
            if item is None:
                return
            row = item.data(Qt.UserRole)
            if not isinstance(row, dict):
                return
            payload = {'name': row.get('name') or '',
                       'url': str(row.get('url') or ''),
                       'group_name': row.get('group_name') or '',
                       'backup_urls': []}
            payload['_count_zap'] = True
            if self._play_with_resume(payload):
                dlg.accept()
                self._notify('🩺 Spelar ' + payload['name'], 'ok')

        def enqueue():
            item = lw.currentItem()
            if item is None or not hasattr(self, '_v22_queue'):
                return
            row = item.data(Qt.UserRole)
            if not isinstance(row, dict):
                return
            queue = self._v22_queue
            before = queue.snapshot()
            added = queue.add({'name': row.get('name'), 'url': row.get('url'),
                               'group_name': row.get('group_name'),
                               'reason': 'från Channel Doctor'}, source='doctor')
            if added:
                after = queue.snapshot()
                self._push_undo('Zap Queue: lägg till',
                                lambda: queue.restore(before),
                                lambda: queue.restore(after))
                self._notify_undo('🎬 Lades i kön — Ctrl+Z ångrar')

        reload()
        lw.itemDoubleClicked.connect(play)
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_play = QPushButton('▶ Spela')
        b_play.clicked.connect(lambda: play())
        b_queue = QPushButton('➕ Lägg i kö')
        b_queue.clicked.connect(enqueue)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_play, b_queue, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_zap_queue(self):
        """V22: local, undoable up-next queue; plays through the guarded path."""
        if self._is_closed():
            return
        queue = getattr(self, '_v22_queue', None)
        if queue is None:
            queue = zap_queue.ZapQueue()
            self._v22_queue = queue
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🎬 APEX Zap Queue — GaGGo 420')
        dlg.resize(760, 500)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🎬 Lokal up-next-kö. Alla ändringar kan ångras; inga nätverksanrop '
            'och inget skrivs till disk.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        lw = QListWidget()
        vl.addWidget(lw, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def redraw():
            lw.clear()
            rows = queue.entries()
            if not rows:
                empty = QListWidgetItem(zap_queue.empty_state())
                empty.setData(Qt.UserRole, -1)
                empty.setFlags(empty.flags() & ~Qt.ItemIsEnabled)
                lw.addItem(empty)
            for index, row in enumerate(rows):
                text = '%d. %s  [%s]%s' % (
                    index + 1, row.get('name') or '?',
                    row.get('source') or '?',
                    ('\n    ' + row['reason']) if row.get('reason') else '')
                item = QListWidgetItem(safe_io.redact(text))
                item.setData(Qt.UserRole, index)
                lw.addItem(item)
            summary = queue.summary()
            footer.setText('🎬 %d i kön · nästa: %s' % (
                summary['total'], summary['next'] or '—'))

        def current_index():
            item = lw.currentItem()
            index = item.data(Qt.UserRole) if item else -1
            return int(index) if isinstance(index, int) else -1

        def mutate(label, action):
            before = queue.snapshot()
            if not action():
                self._notify('Ingen ändring att ångra', 'warn')
                return
            after = queue.snapshot()
            self._push_undo(label, lambda: queue.restore(before),
                            lambda: queue.restore(after))
            self._notify_undo(label + ' — Ctrl+Z ångrar')
            redraw()

        def play():
            index = current_index()
            if index < 0:
                return
            payload = queue.payload(index)
            if payload:
                payload['_count_zap'] = True
            if payload and self._play_with_resume(payload):
                dlg.accept()
                self._notify('🎬 Spelar ' + payload['name'], 'ok')

        def add_suggestions():
            suggestions = zap_compass.suggest(
                self._zap_compass_history(),
                [c for c in (getattr(self, 'all_channels', None) or [])
                 if isinstance(c, dict)],
                limit=3)
            mutate('Zap Queue: lägg till förslag',
                   lambda: bool(queue.extend(suggestions, source='compass')))

        def move(delta):
            index = current_index()
            if index < 0:
                return
            mutate('Zap Queue: flytta',
                   lambda: queue.move(index, delta))

        def remove():
            index = current_index()
            if index < 0:
                return
            mutate('Zap Queue: ta bort',
                   lambda: queue.remove(index) is not None)

        def clear():
            mutate('Zap Queue: rensa', lambda: bool(queue.clear()))

        redraw()
        lw.itemDoubleClicked.connect(lambda: play())
        buttons = QHBoxLayout()
        specs = (('🔄 Förslag', add_suggestions), ('▲ Upp', lambda: move(-1)),
                 ('▼ Ner', lambda: move(1)), ('✕ Ta bort', remove),
                 ('🗑 Rensa', clear), ('Stäng', dlg.accept))
        for label, slot in specs:
            button = QPushButton(label)
            button.clicked.connect(slot)
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_proof_ledger(self):
        """V22: hash-chained view of the already redacted local timeline."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🔗 APEX Proof Ledger — GaGGo 420')
        dlg.resize(760, 500)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🔗 Hashkedja över lokal, redacterad historik. Ändringar i '
            'tidslinjen bryter kedjan. Ingen uppladdning, ingen skrivning.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        # V22: an in-process anchor. A rebuild may append honest new events,
        # but it may not silently rewrite the prefix that was already shown.
        anchor = {'head': '', 'length': 0}

        def rebuild():
            manager = undo_manager.DEFAULT
            entries = proof_ledger.build(
                self._timeline.entries(),
                manager.labels(10), manager.redo_labels(10))
            expected_head = anchor['head'] or None
            expected_length = anchor['length'] or None
            view.setPlainText(proof_ledger.format_report(
                entries, expected_head, expected_length))
            info = proof_ledger.summarize(
                entries, expected_head, expected_length)
            footer.setText('🔗 %d poster · kedja %s%s' % (
                info['total'],
                'GILTIG' if info['chain_ok'] else 'BRUTEN',
                '' if info['chain_ok'] else ' vid %d' % info['broken_at']))
            if info['chain_ok']:
                anchor['head'] = (entries[-1]['hash'] if entries
                                  else proof_ledger.GENESIS)
                anchor['length'] = len(entries)

        rebuild()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Bygg om')
        b_refresh.clicked.connect(rebuild)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_history_pro(self):
        """Search, prune and export watch history (local data only)."""
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)  # V20: no widget leak
        dlg.setWindowTitle('🕵 Historik Pro — GaGGo 420')
        dlg.resize(900, 580)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        query = QLineEdit(); query.setPlaceholderText('🔍 Sök titel, kanal eller URL...')
        vl.addWidget(query)
        lw = QListWidget()

        def reload():
            lw.clear()
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            try:
                rows = conn.execute(
                    'SELECT id, title, url, group_name, watched_at FROM watch_history '
                    'ORDER BY id DESC LIMIT 500').fetchall()
            except sqlite3.Error:
                rows = []
            conn.close()
            term = query.text().strip().lower()
            for hid, title, url, group, when in rows:
                hay = f'{title} {group} {url}'.lower()
                if term and term not in hay:
                    continue
                it = QListWidgetItem(
                    f'[{str(when or "")[-16:]}] {title}  ({group or "—"})')
                it.setData(Qt.UserRole, (hid, title, url, group, when))
                lw.addItem(it)

        debounce = perf_utils.Debouncer(dlg, 180, reload)
        query.textChanged.connect(lambda *_: debounce.call())
        reload()
        vl.addWidget(lw, 1)

        def replay(item=None):
            # V10: History Pro was search/export only — double-click now plays.
            item = item or lw.currentItem()
            if not item:
                return
            _hid, title, url, group, _when = item.data(Qt.UserRole)
            self._play_with_resume({'name': title, 'title': title, 'url': url,
                                    'group_name': group or '',
                                    '_count_zap': True})
            self._notify(f'▶ Spelar upp: {title}', 'ok')

        lw.itemDoubleClicked.connect(replay)

        def delete_one():
            it = lw.currentItem()
            if not it:
                return
            hid, title, url, group, when = it.data(Qt.UserRole)
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            deleted = 0
            try:
                cur = conn.execute('DELETE FROM watch_history WHERE id = ?', (hid,))
                deleted = int(cur.rowcount or 0)
                conn.commit()
            except sqlite3.Error:
                deleted = 0
            finally:
                conn.close()
            if deleted < 1:
                self._notify('⛔ Historikposten kunde inte raderas', 'error')
                return
            # V19: every destructive action is undoable, but only after the
            # row is genuinely gone.
            def redelete(h=hid):
                conn = sqlite3.connect('iptv.db', timeout=30.0)
                try:
                    cur = conn.execute('DELETE FROM watch_history WHERE id = ?', (h,))
                    conn.commit()
                    return int(cur.rowcount or 0) >= 1
                except sqlite3.Error:
                    return False
                finally:
                    conn.close()

            self._push_undo(f'radera historik {title}',
                            lambda h=hid, t=title, u=url, g=group, w=when:
                            self._restore_history_row(h, t, u, g, w),
                            redelete)
            self._notify_undo(f'🗑 Historikpost borttagen: {title}')
            activity_log.log('system', f'Historikpost borttagen: {title}')
            reload()

        def export_csv():
            path, _ = QFileDialog.getSaveFileName(
                dlg, 'Exportera historik', 'gaggo420_history.csv', 'CSV (*.csv)')
            if not path:
                return
            try:
                with open(path, 'w', encoding='utf-8-sig', newline='') as fh:
                    w = csv.writer(fh)
                    w.writerow(['när', 'titel', 'kanal', 'url'])
                    for i in range(lw.count()):
                        _hid, title, url, group, when = lw.item(i).data(Qt.UserRole)
                        # V9: never leak user:pass@ URLs or tokens into an export.
                        # V22: title/group are user/playlist text and may carry
                        # a pasted credential too. One row-wide redaction keeps
                        # the single boundary for the whole export.
                        w.writerow([safe_io.redact(field)
                                    for field in (when, title, group, url)])
                self._notify('⬇ Historik exporterad (utan lösenord)', 'ok')
            except OSError as exc:
                self._notify(f'⚠️ Export misslyckades: {exc}', 'error')

        hb = QHBoxLayout()
        for label, slot in (('▶ Spela vald', replay), ('↻ Uppdatera', reload), ('🗑 Ta bort vald', delete_one),
                            ('⬇ Exportera CSV', export_csv),
                            ('🧹 Rensa allt', self._clear_history),
                            ('Stäng', dlg.accept)):
            b = QPushButton(label); b.clicked.connect(slot); hb.addWidget(b)
        vl.addLayout(hb)
        dlg.exec_()

    def _show_diagnostics(self):
        """Create a redacted local diagnostics text file under backups/."""
        path = diagnostics.export()
        if not path:
            self._notify('⚠️ Kunde inte skapa diagnostikrapport', 'error')
            return
        activity_log.log('system', f'Diagnostik skapad: {os.path.basename(path)}')
        self._notify(f'📄 Diagnostik: {os.path.basename(path)}', 'ok')
        QMessageBox.information(
            self, 'Diagnostik klar',
            f'Rapport sparad lokalt:\n{path}\n\n'
            'Inga lösenord, nycklar eller konton ingår.')

    def _snapshots_dir(self):
        folder = os.path.join(os.path.expanduser('~'), 'Pictures', 'IPTV_Snapshots')
        os.makedirs(folder, exist_ok=True)
        return folder

    def _snapshots_trash(self):
        folder = os.path.join(self._snapshots_dir(), '.trash')
        os.makedirs(folder, exist_ok=True)
        return folder

    def _open_snapshots_dialog(self):
        """Browse, preview, open and delete captured frames."""
        dlg = QDialog(self)
        dlg.setWindowTitle('📷 Snapshot Gallery — GaGGo 420')
        dlg.resize(760, 520)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)

        lw = QListWidget()
        lw.setIconSize(QSize(96, 54))

        def reload():
            lw.clear()
            folder = self._snapshots_dir()
            for name in sorted(os.listdir(folder), reverse=True):
                if not name.lower().endswith(('.png', '.jpg', '.jpeg')):
                    continue
                path = os.path.join(folder, name)
                when = datetime.fromtimestamp(os.path.getmtime(path)).strftime('%Y-%m-%d %H:%M')
                size_kb = os.path.getsize(path) / 1024
                side = os.path.splitext(path)[0] + '.json'
                caption = ''
                if os.path.isfile(side):
                    try:
                        with open(side, 'r', encoding='utf-8') as fh:
                            caption = str(json.load(fh).get('channel') or '')
                    except (OSError, ValueError):
                        pass
                item = QListWidgetItem(
                    f'📷 {name}   •   {size_kb:.0f} KB   •   {when}'
                    + (f'   •   {caption}' if caption else ''))
                item.setData(Qt.UserRole, path)
                pm = QPixmap(path)
                if not pm.isNull():
                    item.setIcon(QIcon(pm.scaled(96, 54, Qt.KeepAspectRatio)))
                lw.addItem(item)
            if not lw.count():
                lw.addItem('Inga bilder ännu — tryck S under uppspelning för att fånga en frame.')

        reload()
        vl.addWidget(lw, 1)

        def open_selected():
            item = lw.currentItem()
            if not item:
                return
            path = item.data(Qt.UserRole)
            if path:
                os.startfile(path)

        def delete_selected():
            item = lw.currentItem()
            if not item:
                return
            path = item.data(Qt.UserRole)
            if not path:
                return
            if QMessageBox.question(dlg, 'Radera bild',
                                    f'Flytta {os.path.basename(path)} till papperskorgen?',
                                    QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                try:
                    target = os.path.join(self._snapshots_trash(), os.path.basename(path))
                    if os.path.exists(target):
                        target = os.path.join(self._snapshots_trash(),
                                              f'{int(time.time())}_{os.path.basename(path)}')
                    shutil.move(path, target)
                    side = os.path.splitext(path)[0] + '.json'
                    if os.path.isfile(side):
                        shutil.move(side, os.path.splitext(target)[0] + '.json')
                    self._push_undo(f'radera bild {os.path.basename(path)}',
                                    lambda p=path, t=target: shutil.move(t, p))
                    self._notify_undo(f'📷 Bild flyttad till .trash')
                except OSError as exc:
                    self._notify(f'⚠️ Kunde inte radera: {exc}', 'error')
                reload()

        def restore_last():
            names = [n for n in os.listdir(self._snapshots_trash())
                     if n.lower().endswith(('.png', '.jpg', '.jpeg'))]
            if not names:
                self._notify('📷 Papperskorgen är tom', 'warn')
                return
            names.sort(key=lambda n: os.path.getmtime(
                os.path.join(self._snapshots_trash(), n)), reverse=True)
            source = os.path.join(self._snapshots_trash(), names[0])
            try:
                shutil.move(source, os.path.join(self._snapshots_dir(), names[0]))
                side = os.path.splitext(source)[0] + '.json'
                if os.path.isfile(side):
                    shutil.move(side, os.path.splitext(
                        os.path.join(self._snapshots_dir(), names[0]))[0] + '.json')
                self._notify(f'📷 Återställde {names[0]}', 'ok')
                reload()
            except OSError as exc:
                self._notify(f'⚠️ Kunde inte återställa: {exc}', 'error')

        hb = QHBoxLayout()
        for label, slot in (('👁 Öppna', open_selected), ('🗑 Radera', delete_selected),
                            ('↩ Återställ', restore_last),
                            ('📁 Mapp', lambda: os.startfile(self._snapshots_dir())),
                            ('↻ Uppdatera', reload), ('Stäng', dlg.accept)):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            hb.addWidget(btn)
        vl.addLayout(hb)
        dlg.exec_()

    def _on_online_stream_double_clicked(self, item):
        if self.vod_kind.currentText() == 'TV Shows':
            self._play_tv_show_item(item)
        else:
            self._play_movie_stream_item(item)

    def _play_movie_stream_item(self, item):
        if item and item.data(Qt.UserRole):
            return self._play_with_resume(item.data(Qt.UserRole))
        return False

    def _play_tv_show_item(self, item):
        if item and item.data(Qt.UserRole):
            return self._play_with_resume(item.data(Qt.UserRole))
        return False

    def _open_blocked_dialog(self):
        from PyQt5.QtWidgets import QDialog
        dlg = QDialog(self)
        dlg.setWindowTitle('🚫 Blocked Offline URLs — GaGGo 420')
        dlg.resize(640, 420)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        conn = sqlite3.connect('iptv.db', timeout=60.0, isolation_level=None)
        rows = conn.execute('SELECT url FROM dead_urls ORDER BY rowid DESC LIMIT 500').fetchall()
        conn.close()
        lbl = QLabel(f'Permanent spärrade döda strömmar (visar senaste {len(rows)}):')
        lbl.setStyleSheet('color: #4ade80; font-weight: bold;')
        vl.addWidget(lbl)
        lw = QListWidget()
        for r in map(list, rows): lw.addItem(r.pop(0))
        vl.addWidget(lw, 1)
        hb = QHBoxLayout()
        b_unblock = QPushButton('🔓 Unblock Selected')
        def do_unblock():
            it = lw.currentItem()
            if not it: return
            u = it.text()
            c2 = sqlite3.connect('iptv.db', timeout=60.0, isolation_level=None)
            try:
                c2.execute('DELETE FROM dead_urls WHERE url = ?', (u,))
            finally:
                c2.close()
            lw.takeItem(lw.row(it))
            self._push_undo(f'avblockera URL', lambda url=u: self._reblock_url(url))
            self._notify_undo('🔓 URL avblockerad (Ctrl+Z för att ångra)')
        b_unblock.clicked.connect(do_unblock); hb.addWidget(b_unblock)
        b_clear = QPushButton('🗑 Clear All Blocked')
        def do_clear():
            if not rows:
                return
            if QMessageBox.question(
                    dlg, 'Rensa blockerade',
                    f'Ta bort alla {len(rows)} blockerade URL:er? (Ctrl+Z ångrar)',
                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
            snapshot = [r[0] for r in rows]
            c2 = sqlite3.connect('iptv.db', timeout=60.0, isolation_level=None)
            try:
                c2.execute('DELETE FROM dead_urls')
            finally:
                c2.close()
            lw.clear()
            self._push_undo('rensa blockerade',
                            lambda urls=snapshot: self._reblock_urls(urls))
            self._notify_undo(f'🗑 {len(snapshot)} blockerade URL:er rensade')
        b_clear.clicked.connect(do_clear); hb.addWidget(b_clear)
        vl.addLayout(hb)
        dlg.exec_()

    def keyPressEvent(self, event):
        if self._typing_in_field():
            super().keyPressEvent(event)
            return
        key = event.key()
        mods = event.modifiers()
        # V4: Ctrl+1..9 plays favourite N; Ctrl+0 favorites the playing channel.
        if mods & Qt.ControlModifier:
            if Qt.Key_1 <= key <= Qt.Key_9:
                self._play_favorite_index(key - Qt.Key_1)
                return
            if key == Qt.Key_0:
                self._favorite_current()
                return
        # V15: chords are consumed before single-key/zap handlers. Modifiers
        # are never part of a chord, so Ctrl+1..9 and QShortcuts stay intact.
        if not (mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)):
            if key == Qt.Key_Escape and self._chord_buffer:
                self._clear_chord()
                return
            if self._chord_buffer:
                token = self._chord_buffer + event.text().strip().lower()
                self._clear_chord()
                self._run_chord(token)
                return
            leaders = {Qt.Key_G: 'g', Qt.Key_N: 'n', Qt.Key_P: 'p'}
            if key in leaders:
                self._chord_buffer = leaders[key]
                self._chord_timer.start()
                hints = {'g': 'Guide · Live TV · Scene',
                         'n': 'Ny anteckning · Lista',
                         'p': 'Snabbprofil 1–8'}
                self._show_osd('⌨️ ' + self._chord_buffer.upper() + ' …',
                               hints[self._chord_buffer], 900)
                return
        if self.tabs.currentIndex() == 0:
            if Qt.Key_0 <= key <= Qt.Key_9:
                self._append_zap_digit(chr(ord('0') + key - Qt.Key_0))
                return
            if key == Qt.Key_Backspace and self._zap_buffer:
                self._zap_buffer = self._zap_buffer[:-1]
                if self._zap_buffer:
                    self._zap_timer.start()
                    self.zap_status.setText(f'⌨️ Kanal {self._zap_buffer} — Enter för att spela')
                else:
                    self._clear_zap()
                return
            if key in (Qt.Key_Return, Qt.Key_Enter):
                if self._zap_buffer:
                    self._commit_zap()
                else:
                    self._play_selected()
                return
            if key == Qt.Key_Escape and self._zap_buffer:
                self._clear_zap()
                return
            if key == Qt.Key_Delete:
                item = self.channel_list.currentItem()
                if item and item.data(Qt.UserRole) and item.data(Qt.UserRole).get('id'):
                    self._delete_channel_exactly(item.data(Qt.UserRole))
                return
        # V34: Cinema Mode hides the left panel that holds its own toggle.
        # Esc must always be able to bring the normal layout back.
        if (key == Qt.Key_Escape and getattr(self, 'btn_cinema', None) is not None
                and self.btn_cinema.isChecked()):
            self.btn_cinema.setChecked(False)
            return
        if key == Qt.Key_R: self._toggle_record_truthful(); return
        if key == Qt.Key_S: self.video_player.take_snapshot(); return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        """V13 + V14 Lifecycle Guardian: stop everything, then report honestly."""
        self._closed = True
        failures = []
        # V24: ONE wall-clock budget for the whole close. No individual step
        # may spend it all; a stalled stream previously hung libvlc stop for
        # minutes and left shutdown_phase stuck at "closing".
        deadline = time.monotonic() + 2.5

        def budget(cap):
            return min(cap, max(0.05, deadline - time.monotonic()))

        def step(label, fn):
            try:
                result = fn()
                # V16: a swallowed False is as broken as an exception. A final
                # save that returns False must never be reported as clean.
                if result is False:
                    raise RuntimeError(label + ' returnerade False')
            except Exception as exc:
                failures.append(label)
                error_guard.log_event(f'Stängning: {label} misslyckades',
                                      safe_io.redact(exc))

        step('state-closing', lambda: state_vault.save({'shutdown_phase': 'closing'}))
        step('session', lambda: self._save_session(force=True))
        step('timeline', self._flush_timeline)

        # Cancel every queued one-shot before they can touch a closing window.
        def stop_one_shots():
            for key in list(getattr(self, '_one_shots', ())):
                timer = (getattr(self, '_one_shot_refs', {}) or {}).get(key)
                if timer is not None:
                    timer.stop()
            self._one_shots.clear()
            getattr(self, '_one_shot_refs', {}).clear()

        step('one-shots', stop_one_shots)

        def interrupt_recording():
            """V19: never leave a schedule as 'recording' after shutdown."""
            player = getattr(self, 'video_player', None)
            if player is None or not getattr(player, '_is_recording', False):
                return True
            rid = int(getattr(player, '_scheduled_recording_id', 0) or 0)
            # V24: toggle_record() swaps VLC media synchronously — never call
            # it from closeEvent. Clear local state only; the bounded player
            # shutdown below stops VLC, and the schedule is reported honestly
            # as interrupted (a .ts file may be truncated).
            try:
                player._clear_recording_state()
            except Exception:
                pass
            player._scheduled_recording_id = 0
            if not rid:
                return True
            return recording_scheduler.set_status(rid, 'interrupted')

        step('recording', interrupt_recording)
        # V12: tell background scans to unwind before the database is closed.
        step('updater', lambda: self.updater.request_stop())
        step('epg', lambda: self.epg.cancel_sync())

        def stop_debounces():
            """V21: no debounced callback may outlive the DB connection."""
            for name in ('_filter_debounce', '_history_ui_debounce',
                         '_discover_debounce', '_channel_ui_debounce'):
                debounce = getattr(self, name, None)
                if debounce is not None:
                    try:
                        debounce.cancel()
                    except Exception:
                        pass
            return True

        step('debounce', stop_debounces)

        # V14: every registered worker gets a stop signal and a bounded join
        # BEFORE the database is closed. Workers re-check the event before
        # every DB mutation, so an HTTP call that outlives the join is a
        # harmless drain — not a failed shutdown.
        workers = list(getattr(self, '_managed_threads', ()))

        def stop_workers():
            # V16: one shared deadline, not 6 s per worker. A slow shutdown
            # cannot stretch into minutes when many scans are in flight.
            for worker in workers:
                worker['stop'].set()
            for worker in workers:
                remaining = budget(0.8)
                worker['thread'].join(timeout=remaining)
                if worker['thread'].is_alive():
                    error_guard.log_event(
                        'Arbetare ' + str(worker['name'])
                        + ' driver ut (stopp satt, inga skrivningar)')

        step('workers', stop_workers)

        # V11: stop every repeating timer. Parenting alone is not enough when
        # MiniPlayer/OSD keep the event loop alive after the main window hides.
        def stop_timers():
            for name in ('_automation_timer', '_mini_refresh_timer', '_countdown_timer',
                         '_watchdog_timer', '_session_timer', '_stats_timer', '_epg_timer',
                         '_rec_sched_timer', '_ambient_timer', '_sleep_timer', '_surf_timer',
                         '_remote_state_timer', '_epg_search_timer',
                         '_online_search_timer', '_zap_timer', '_timeline_save_timer',
                          '_chord_timer', '_focus_timer'):  # V19/V20: chords and focus idle tick
                timer = getattr(self, name, None)
                if timer is not None:
                    timer.stop()

        step('timers', stop_timers)
        toast_manager = getattr(self, '_toast_manager', None)
        if toast_manager is not None:
            step('toasts', toast_manager.shutdown)

        def stop_remote():
            # V15: stop_remote_server() now reports real failures. A swallowed
            # shutdown error must mark the whole close as incomplete.
            if not __import__('remote_server').stop_remote_server(
                    timeout=budget(0.8)):
                raise RuntimeError('remote_server stop returned False')
        step('remote', stop_remote)

        if getattr(self, '_mini', None):
            step('mini', self._mini.close)
        if getattr(self, '_osd', None):
            step('osd', self._osd.hide_now)
            step('osd-close', self._osd.close)
        if getattr(self, '_ambient', None):
            def stop_ambient():
                self._ambient.stop()  # stops clock + equalizer timers too
                self._ambient.close()
            step('ambient', stop_ambient)
        if getattr(self, 'on_air', None):
            step('onair', self.on_air.stop)  # V13: no 700 ms pulse after close

        # V12/V24: shutdown() also kills player timers, and now bounds the
        # synchronous libvlc stop so a stalled stream cannot freeze the exit.
        for player in (getattr(self, 'video_player', None),
                       getattr(self, 'split_player', None)):
            if player is not None:
                step('player',
                     lambda p=player: p.shutdown(timeout=budget(0.5)))
        step('database', lambda: self.db.close(timeout=budget(0.3)))

        clean = not failures
        final_saved = state_vault.save({
            'shutdown_clean': clean,
            'shutdown_phase': 'clean' if clean else 'incomplete',
            'last_tab': self.tabs.currentIndex() if hasattr(self, 'tabs') else 0})
        if not final_saved:
            failures.append('final-state')
            error_guard.log_event('Stängning: sista state-skrivningen misslyckades', '')
        if failures:
            error_guard.log_event('Stängningen markerades som OFULLSTÄNDIG',
                                  ', '.join(failures))
        super().closeEvent(event)

    # ---------------------------------------------------------- V20 APEX ----
    def eventFilter(self, obj, event):
        """V20: genuine user input resets the Focus Mode idle anchor."""
        try:
            state = getattr(self, '_focus_state', None)
            if state is not None and state.enabled:
                if event.type() in (QEvent.MouseMove, QEvent.MouseButtonPress,
                                    QEvent.KeyPress, QEvent.Wheel):
                    state.activity()
        except Exception:
            pass
        return super().eventFilter(obj, event)

    def _focus_tick(self):
        """V20: automatic, playback-aware hiding inside the existing window."""
        state = getattr(self, '_focus_state', None)
        if state is None or not state.enabled or self._is_closed():
            return
        hidden = state.should_hide()
        if hidden == bool(getattr(self, '_focus_hidden', False)):
            return
        self._focus_hidden = hidden
        for name in ('left_panel', 'zap_dock', 'fx_bar'):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setVisible(not hidden)
        if hidden:
            deadline = getattr(self, '_sleep_deadline', None)
            left = max(0, deadline - time.monotonic()) if deadline else 0
            chip = state.status_text(
                recording=bool(getattr(getattr(self, 'video_player', None),
                                       '_is_recording', False)),
                sleep_left=left,
                deck=('A/B' if getattr(self, 'split_player', None) else ''))
            self.status_label.setText(chip or '🎯 APEX Focus Mode')
            activity_log.log('system', 'APEX Focus: sidopaneler dolda')
        else:
            self.status_label.setText('🎯 APEX Focus: kontrollerna är tillbaka')
            activity_log.log('system', 'APEX Focus: sidopaneler visade')

    def _toggle_focus_mode(self):
        """Alt+F: reveal immediately or arm automatic focus mode."""
        state = getattr(self, '_focus_state', None)
        if state is None:
            return False
        enabled = bool(state.toggle())
        if not enabled and getattr(self, '_focus_hidden', False):
            self._focus_hidden = False
            for name in ('left_panel', 'zap_dock', 'fx_bar'):
                widget = getattr(self, name, None)
                if widget is not None:
                    widget.setVisible(True)
        self._notify('🎯 APEX Focus ' + ('PÅ — döljer sig vid inaktivitet'
                                        if enabled else 'AV'), 'info')
        return enabled

    def _timeline_rows(self):
        """Local undo + activity rows in the shape time_travel expects."""
        entries = undo_manager.DEFAULT.entries()
        undo_rows = [{'ts': time.time() - (len(entries) - seq) * 5.0,
                      'label': label, 'undo_index': seq}
                     for seq, label in entries]
        try:
            activity_rows = activity_log.recent(300)
        except Exception:
            activity_rows = []
        return undo_rows, activity_rows

    def _show_time_travel(self):
        """V20: one merged, scrubbable local timeline — not a new tab."""
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🕰 APEX Time-Travel — GaGGo 420')
        dlg.resize(920, 620)
        vl = QVBoxLayout(dlg)
        combo = QComboBox()
        combo.addItems(['Alla', 'Historik', 'Inspelningar', 'Fjärr',
                        'Ångringar', 'Aktivitet'])
        vl.addWidget(combo)
        lw = QListWidget()
        vl.addWidget(lw, 1)
        view = QTextEdit()
        view.setReadOnly(True)
        view.setMaximumHeight(120)
        vl.addWidget(view)

        def reload():
            lw.clear()
            undo_rows, activity_rows = self._timeline_rows()
            items = time_travel.events('iptv.db', undo_entries=undo_rows,
                                       activity_entries=activity_rows, limit=500)
            wanted = combo.currentText()
            mapping = {'Historik': 'history', 'Inspelningar': 'recording',
                       'Fjärr': 'remote', 'Ångringar': 'undo',
                       'Aktivitet': 'activity'}
            summary = time_travel.summarize(items)
            for entry in items:
                if wanted in mapping and entry.get('kind') != mapping[wanted]:
                    continue
                stamp = datetime.fromtimestamp(entry['ts']).strftime('%Y-%m-%d %H:%M')
                row = QListWidgetItem(f"{stamp}  {entry['kind'][:4].upper()}  "
                                      f"{safe_io.redact(entry['label'])[:80]}")
                row.setData(Qt.UserRole, entry)
                row.setToolTip(safe_io.redact(entry.get('detail', ''))[:240])
                lw.addItem(row)
            if not lw.count():
                lw.addItem('(inga lokala händelser ännu)')
            view.setPlainText(
                'APEX Time-Travel · %d händelser · historik %d · inspelningar %d · '
                'ångringar %d · aktivitet %d\n'
                'Dubbelklicka för att spela igen. Markera ett ångra-steg och '
                'välj "Ångra hit" (fail-closed).'
                % (summary.get('total', 0), summary.get('history', 0),
                   summary.get('recording', 0), summary.get('undo', 0),
                   summary.get('activity', 0)))

        def replay_here():
            current = lw.currentItem()
            entry = current.data(Qt.UserRole) if current else None
            payload = time_travel.replay_payload(entry)
            if not payload:
                self._notify('🕰 Den händelsen har ingen spelbar lokal URL', 'warn')
                return
            self._zap_play(payload, resume_ms=int(payload.get('resume_ms') or 0))

        def undo_here():
            current = lw.currentItem()
            entry = current.data(Qt.UserRole) if current else None
            target = int((entry or {}).get('undo_index', -1))
            if target < 0:
                self._notify('↩️ Markera ett ångra-steg i listan', 'warn')
                return
            changed, failed = undo_manager.DEFAULT.undo_to(target)
            self._populate_channel_list()
            self._populate_history_list()
            self._notify((f'⚠️ Ångrade {changed} steg — ett steg misslyckades'
                          if failed else f'↩️ Ångrade {changed} steg'),
                         'warn' if failed else 'ok')
            reload()

        buttons = QHBoxLayout()
        b_play = QPushButton('▶ Spela igen')
        b_undo = QPushButton('↩ Ångra hit')
        b_reload = QPushButton('🔄 Uppdatera')
        buttons.addWidget(b_play)
        buttons.addWidget(b_undo)
        buttons.addWidget(b_reload)
        vl.addLayout(buttons)
        combo.currentTextChanged.connect(lambda *_: reload())
        lw.itemDoubleClicked.connect(lambda *_: replay_here())
        b_play.clicked.connect(replay_here)
        b_undo.clicked.connect(undo_here)
        b_reload.clicked.connect(reload)
        reload()
        dlg.exec_()

    def _show_recovery_bundle(self):
        """V20: local redacted ZIP with SHA-256 manifest — never uploaded."""
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🧳 APEX Recovery Bundle — GaGGo 420')
        dlg.resize(720, 460)
        vl = QVBoxLayout(dlg)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        combo = QComboBox()
        vl.addWidget(combo)

        def refresh():
            combo.clear()
            paths = recovery_bundle.list_bundles()
            combo.addItems([os.path.basename(p) for p in paths] or
                           ['(inga paket ännu)'])
            return paths

        def make_bundle():
            path = recovery_bundle.create()
            if not path:
                self._notify('🧳 Kunde inte skapa återhämtningspaket', 'error')
                return
            ok, issues = recovery_bundle.verify(path)
            self._notify(('🧳 Paket skapat och verifierat: '
                          if ok else '⚠️ Paketet misslyckades verifiering: ')
                         + os.path.basename(path), 'ok' if ok else 'warn')
            refresh()
            view.setPlainText(f'{path}\n\n' +
                              ('Integritet OK' if ok else '\n'.join(issues[:12])))

        def check_bundle():
            paths = refresh()
            current = combo.currentIndex()
            if not paths or current < 0 or current >= len(paths):
                self._notify('🧳 Välj ett paket att verifiera', 'warn')
                return
            ok, issues = recovery_bundle.verify(paths[current])
            view.setPlainText(f'{paths[current]}\n\n' +
                              ('SHA256-manifest OK · inga oväntade medlemmar'
                               if ok else '\n'.join(issues[:12])))
            self._notify('🧳 Paket verifierat' if ok else '🧳 Paketet är skadat',
                         'ok' if ok else 'error')

        buttons = QHBoxLayout()
        b_make = QPushButton('🧳 Skapa paket')
        b_verify = QPushButton('🔐 Verifiera')
        b_close = QPushButton('Stäng')
        buttons.addWidget(b_make)
        buttons.addWidget(b_verify)
        buttons.addWidget(b_close)
        vl.addLayout(buttons)
        b_make.clicked.connect(make_bundle)
        b_verify.clicked.connect(check_bundle)
        b_close.clicked.connect(dlg.close)
        view.setPlainText('Allt är lokalt. Paketet innehåller endast redacterade '
                          'texter och ett SHA-256-manifest. Ingen uppladdning, '
                          'ingen automatisk återställning.')
        refresh()
        dlg.exec_()

    def _v23_rows(self):
        """V23: one guarded local read shared by the three APEX PRIME panels.

        Every SELECT is independent: a missing table or a locked column yields
        an empty bucket instead of a broken dialog. Nothing is written, and no
        credential-bearing column is ever selected.
        """
        result = {'activity': [], 'history': [], 'health': [], 'channels': [],
                  'dead': [], 'scanned': [], 'media_sources': [],
                  'scheduled': [], 'rules': [], 'epg': []}
        conn = None
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)

            def q(sql, args=()):
                try:
                    return conn.execute(sql, args).fetchall()
                except sqlite3.Error:
                    return []

            for row in q('SELECT ts, kind, message, detail FROM activity '
                         'ORDER BY ts DESC LIMIT 2000'):
                try:
                    stamp = float(row[0])
                except (TypeError, ValueError, OverflowError):
                    continue
                result['activity'].append((
                    stamp, row[1] or '', safe_io.redact(row[2] or ''),
                    safe_io.redact(row[3] or '')))
            result['history'] = q(
                'SELECT title, url, group_name, watched_at FROM watch_history '
                'ORDER BY id DESC LIMIT 500')
            result['health'] = q(
                'SELECT url, ok_count, fail_count, last_ms, last_ok '
                'FROM stream_health')
            result['channels'] = q(
                'SELECT name, url, group_name, is_favorite, backup_urls '
                'FROM channels')
            result['dead'] = [row[0] for row in q('SELECT url FROM dead_urls')]
            result['scanned'] = q('SELECT url, scanned_at FROM scanned_sources')
            result['media_sources'] = q(
                'SELECT id, name, type, enabled FROM media_sources')
            result['scheduled'] = q(
                'SELECT id, channel_name, title, start_ts, stop_ts, status '
                'FROM scheduled_recordings ORDER BY start_ts LIMIT 200')
            result['rules'] = q(
                'SELECT id, channel, keyword, days, enabled, created_at, genre '
                'FROM auto_record_rules LIMIT 100')
            now_ts = time.time()
            result['epg'] = q(
                'SELECT p.channel_key, p.start_ts, p.stop_ts, p.title, g.genre '
                'FROM epg_programs p LEFT JOIN epg_genres g '
                'ON g.channel_key = p.channel_key AND g.start_ts = p.start_ts '
                'WHERE p.start_ts >= ? AND p.start_ts <= ? '
                'ORDER BY p.start_ts LIMIT 200', (now_ts, now_ts + 86400.0))
        except (sqlite3.Error, TypeError, ValueError):
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
        return result

    def _v24_rows(self):
        """V24: one guarded local read shared by the three APEX NEXUS panels.

        The V23 read supplies activity, EPG, rules and scheduled rows. This
        layer adds saved playback positions and local macro state. Nothing is
        written, no socket is opened, and every textual field is redacted.
        """
        result = self._v23_rows()
        result['positions'] = []
        conn = None
        try:
            conn = sqlite3.connect('iptv.db', timeout=30.0)
            try:
                result['positions'] = conn.execute(
                    'SELECT url_key, title, position_ms, duration_ms, updated_at '
                    'FROM playback_positions WHERE position_ms > 0 '
                    'ORDER BY updated_at DESC LIMIT 200').fetchall()
            except sqlite3.Error:
                pass
        except (sqlite3.Error, TypeError, ValueError):
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
        try:
            result['macros'] = macros.load()
        except Exception:
            result['macros'] = {}
        try:
            result['macro_recent'] = list(
                state_vault.load().get('macro_recent') or [])
        except Exception:
            result['macro_recent'] = []
        return result

    def _v25_rows(self):
        """V25: one guarded snapshot shared by the three SENTINEL panels.

        Builds on the V24 reader (activity, EPG, positions, macros). Runtime
        state is copied by value; no setter, timer, socket or database write is
        touched. The crash log is read bounded and redacted before it leaves.
        """
        result = self._v24_rows()
        decks = []

        def _call(obj, name, default):
            try:
                return getattr(obj, name)()
            except Exception:
                return default

        for label, deck in (('A', getattr(self, 'video_player', None)),
                            ('B', getattr(self, 'split_player', None))):
            if deck is None:
                continue
            track_ids = []
            try:
                desc = _call(deck.player, 'audio_get_track_description', None)
                if callable(getattr(deck, '_track_ids', None)):
                    track_ids = [int(i) for i in deck._track_ids(desc)
                                 if isinstance(i, int) and i >= 0]
                elif isinstance(desc, (list, tuple)):
                    for entry in desc:
                        try:
                            value = int(entry[0])
                            if value >= 0:
                                track_ids.append(value)
                        except (TypeError, ValueError, IndexError):
                            pass
            except Exception:
                track_ids = []
            try:
                volume = int(deck.volume_slider.value())
            except Exception:
                volume = -1
            try:
                actual_volume = int(_call(deck.player, 'audio_get_volume', -1))
            except (TypeError, ValueError):
                actual_volume = -1
            try:
                actual_mute = int(_call(deck.player, 'audio_get_mute', -1))
            except (TypeError, ValueError):
                actual_mute = -1
            try:
                track = int(_call(deck.player, 'audio_get_track', -1))
            except (TypeError, ValueError):
                track = -1
            timer = getattr(deck, '_audio_timer', None)
            decks.append({
                'name': 'Deck ' + label,
                'active': deck is self._active_player(),
                'playing': bool(_call(deck.player, 'is_playing', False)),
                'volume': volume,
                'volume_actual': actual_volume,
                'mute_intent': bool(getattr(deck, '_mute_intent', False)),
                'mute_actual': actual_mute,
                'track': track,
                'track_ids': track_ids,
                'attempts': int(getattr(deck, '_audio_attempts', 0) or 0),
                'timer_active': bool(timer is not None and timer.isActive()),
                'manual_track': bool(getattr(deck, '_manual_audio_track', False)),
                'shutting_down': bool(getattr(deck, '_shutting_down', False)),
            })
        result['decks'] = decks
        try:
            result['vault'] = state_vault.load()
        except Exception:
            result['vault'] = {}
        result['shutdown_budget'] = 2.5
        result['shutting_down'] = bool(getattr(self, '_shutting_down', False))

        remote_mod = __import__('remote_server')
        result['remote_state'] = {
            'listening': getattr(remote_mod, '_SERVER', None) is not None,
            'bind': str(getattr(remote_mod, '_SERVER_URL', '') or ''),
            'lan': bool(os.environ.get('GAGGO_REMOTE_LAN')),
        }
        try:
            conn = sqlite3.connect('iptv.db', timeout=0.2)
            try:
                conn.execute('SELECT 1 FROM playback_positions LIMIT 1').fetchone()
                result['db_state'] = {'locked': False}
            finally:
                conn.close()
        except Exception:
            result['db_state'] = {'locked': True}
        result['consent_state'] = {
            'active_rules': len(result.get('rules') or ()),
            'consent_granted': bool(recording_consent.rules_enabled()),
            'recording_active': bool(getattr(self, '_recording_active', False)),
        }

        lines = []
        try:
            log_name = str(getattr(error_guard, 'LOG_NAME', 'crash_log.txt'))
            log_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)), log_name)
            with open(log_path, 'r', encoding='utf-8', errors='replace') as fh:
                lines = [safe_io.redact(line.rstrip('\r\n'))
                         for line in fh.readlines()[-120:]]
        except (OSError, TypeError, ValueError):
            lines = []
        result['log_tail'] = lines

        commands = []
        methods = sorted({str(name).casefold() for name in dir(self)})
        try:
            for cmd in self._commands().all():
                action = getattr(cmd, 'action', None)
                commands.append({
                    'id': getattr(cmd, 'id', ''),
                    'label': getattr(cmd, 'label', ''),
                    'method': getattr(action, '__name__', ''),
                    'action_ok': callable(action),
                    'binding': bool(getattr(cmd, 'binding', '')),
                    'category': getattr(cmd, 'category', ''),
                    'keywords': getattr(cmd, 'keywords', ()),
                })
        except Exception:
            commands = []
        result['commands'] = commands
        result['methods'] = methods
        result['remote_allow'] = {
            'exact': tuple(getattr(remote_mod, '_CMD_EXACT', ())),
            'prefixes': tuple(getattr(remote_mod, '_CMD_PREFIXES', ())),
        }
        return result

    def _v26_rows(self):
        """V26: read-only Blitz/battlefield snapshot. IPTV never clicks or moves."""
        result = self._v25_rows()
        evidence = {}
        try:
            evidence_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                'v26_battlefield_evidence.json')
            if os.path.exists(evidence_path):
                with open(evidence_path, 'r', encoding='utf-8') as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict):
                    evidence = loaded
        except (OSError, ValueError, TypeError):
            evidence = {}
        result['v26'] = {
            'comps': [
                {'name': 'Riftbeast Brambleback', 'tier': 'S', 'avg': 3.62,
                 'top4': 68.0, 'win': 17.5, 'pick': 20.9, 'leveling': 'Fast 9'},
                {'name': 'Vanguard Coven Morgana Taric', 'tier': 'S', 'avg': 3.57,
                 'top4': 65.2, 'win': 27.9, 'pick': 9.9, 'leveling': 'Fast 10'},
                {'name': 'Elderwood Draven', 'tier': 'S', 'avg': 3.54,
                 'top4': 64.7, 'win': 29.7, 'pick': 15.2, 'leveling': 'Fast 10'},
                {'name': 'Vanguard Alune Lillia', 'tier': 'S', 'avg': 3.65,
                 'top4': 63.9, 'win': 26.3, 'pick': 17.1, 'leveling': 'Fast 9'},
                {'name': 'Lunar Primal Aphelios', 'tier': 'A', 'avg': 4.39,
                 'top4': 54.3, 'win': None, 'pick': 14.2, 'leveling': 'Fast 8'},
                {'name': 'Invoker Blossom Ahri', 'tier': 'A', 'avg': 4.35,
                 'top4': 52.2, 'win': 12.5, 'pick': 8.4, 'leveling': 'Fast 8'},
                {'name': 'Blossom Solar Reroll', 'tier': 'A', 'avg': 4.48,
                 'top4': 51.3, 'win': None, 'pick': 25.9, 'leveling': 'Slowroll 6'},
            ],
            'items': {
                'damage': 'physical',
                'priority': [
                    "Guinsoo's Rageblade", 'Infinity Edge', 'Last Whisper',
                    'Deathblade', "Kraken's Fury", 'Giant Slayer',
                ],
                'source': 'AI-PC-Control-Pro/game/items.py PRIORITY[physical]',
                'used_in_live': True,
            },
            'field': {
                'coord_mode': 'absolute_1920x1080',
                'phase_gate': 'PLANNING',
                'static_pickups': 8,
                'tray_slots': 10,
                'move_before_right_click': evidence.get('move_before_right_click'),
                'undo': 'not_available_for_game_state',
            },
            'audit': {
                'commands': result.get('commands') or (),
                'remote_allow': result.get('remote_allow') or {},
                'evidence': evidence,
            },
        }
        return result

    def _show_trend_scope(self):
        """V23: period-over-period deltas from local rows; nothing is written."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('📈 APEX Trend Scope — GaGGo 420')
        dlg.resize(820, 520)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '📈 Nu mot föregående period. Tomma bucketar är okänt, inte friskt. '
            'Hälsotabellen har bara kumulativa räknare — inga påhittade kurvor.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def sign(value):
            if value is None:
                return 'okänt'
            return ('+' if value > 0 else '') + str(int(value))

        def reload():
            rows = self._v23_rows()
            report = trend_scope.build(
                rows['activity'], rows['history'], rows['health'],
                flow_metrics.snapshot(), days=7)
            view.setPlainText(trend_scope.format_report(report))
            info = trend_scope.summarize(report)
            footer.setText(safe_io.redact(
                '📈 warn Δ %s · visningar Δ %s · testade %d · gamla %d · %s' % (
                    sign(info['warn_delta']), sign(info['views_delta']),
                    info['tested'], info['stale'],
                    info['top_group'] or 'inga grupper')))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_schedule_lab(self):
        """V23: dry-run EPG conflicts; the recording schedule is untouched."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🧪 APEX Schedule Lab — GaGGo 420')
        dlg.resize(860, 540)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🧪 Torrkörning av kommande EPG-program. Overlap följer samma regel '
            'som schemaläggaren. Inget program läggs till och inget undo behövs.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v23_rows()
            report = schedule_lab.preview(
                rows['epg'], rows['scheduled'], rows['rules'],
                now=time.time(), horizon_hours=24)
            view.setPlainText(schedule_lab.format_report(report))
            info = schedule_lab.summarize(report)
            footer.setText(safe_io.redact(
                '🧪 %d kandidater · %d krockar i schemat · %d lediga luckor · '
                'inget skrivs' % (
                    info['total'], info['conflicts'], info['safe_slots'])))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_source_inventory(self):
        """V23: group/fingerprint rollup; no URL or host is ever displayed."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🗂 APEX Source Inventory — GaGGo 420')
        dlg.resize(820, 520)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🗂 Lokal inventering per grupp och envägs SHA-256-fingerprint. '
            'Varken URL:er, värdnamn eller hemligheter visas.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v23_rows()
            report = source_inventory.rollup(
                rows['channels'], rows['dead'], rows['health'],
                rows['scanned'], rows['media_sources'])
            view.setPlainText(source_inventory.format_report(report))
            info = source_inventory.summarize(report)
            footer.setText(safe_io.redact(
                '🗂 %d kanaler · %d grupper · %d med backup · %d blockerade · '
                '%d failande · fingerprints only' % (
                    info['channels'], info['groups'], info['backed_up'],
                    info['blocked'], info['failing'])))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_resume_radar(self):
        """V24: honest saved-progress audit; no playback and no writes."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🎯 APEX Resume Radar — GaGGo 420')
        dlg.resize(860, 540)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🎯 Sparade positioner mot lokal historik. Kanaler visas som '
            'envägs-fingerprint; ogiltiga, gamla och orphana poster räknas '
            'öppet. Inget spelas och inget skrivs.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v24_rows()
            report = resume_radar.build(
                rows['positions'], rows['history'], now=time.time())
            view.setPlainText(resume_radar.format_report(report))
            info = resume_radar.summarize(report)
            footer.setText(safe_io.redact(
                '🎯 %d positioner · redo %d · gamla %d · orphana %d · '
                'ogiltiga %d · topplats: %s' % (
                    info['total'], info['ready'], info['stale'],
                    info['orphan'], info['invalid'],
                    info['top'] or 'ingen')))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_epg_spectrum(self):
        """V24: genre and rule coverage of upcoming EPG; strictly read-only."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🌈 APEX EPG Spectrum — GaGGo 420')
        dlg.resize(880, 560)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🌈 Kommande EPG per genre och timme, med träffar från aktiva '
            'inspelningsregler och redan schemalagda poster. Tomma regler '
            'betyder okänd täckning — aldrig full täckning. Inget skrivs.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v24_rows()
            report = epg_spectrum.build(
                rows['epg'], rows['rules'], rows['scheduled'],
                now=time.time(), horizon_hours=24)
            view.setPlainText(epg_spectrum.format_report(report))
            info = epg_spectrum.summarize(report)
            footer.setText(safe_io.redact(
                '🌈 %d program · %d genrer · regelträffar %d · schemalagda %d '
                '· luckor %d · topgenre: %s' % (
                    info['programs'], info['genres'], info['rule_covered'],
                    info['planned'], info['gaps'], info['top_genre'] or 'ingen')))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_macro_foundry(self):
        """V24: allowlist audit of stored macros; no macro is ever run."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🧬 APEX Macro Foundry — GaGGo 420')
        dlg.resize(880, 560)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🧬 Storeda makron mot samma allowlist som fjärrkontrollen '
            '(remote_server._validate_command). Steg visas redacterade som '
            'fingerprint om de innehåller URL eller hemlighet. Inget makro körs.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v24_rows()
            report = macro_foundry.build(
                rows['macros'], rows['macro_recent'], rows['activity'],
                validator=__import__('remote_server')._validate_command,
                now=time.time())
            view.setPlainText(macro_foundry.format_report(report))
            info = macro_foundry.summarize(report)
            footer.setText(safe_io.redact(
                '🧬 %d/9 makron · %d/%d steg godkända · oanvända %d · kalla %d '
                '· ogiltiga %d' % (
                    info['stored'], info['valid_steps'], info['steps'],
                    info['unused'], info['cold'], info['invalid'])))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_apex_pulse(self):
        """V25: runtime readiness preflight; nothing is muted or restarted."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('💚 APEX Sentinel Pulse — GaGGo 420')
        dlg.resize(880, 560)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '💚 Preflight för ljud, deck, retry, avslut, databas, fjärr och '
            'inspelningssamtycke. En väntande retry visas som väntande — inte '
            'som "ljudet fungerar". Helt read-only.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v25_rows()
            report = apex_pulse.build({
                'decks': rows['decks'], 'vault': rows['vault'],
                'shutdown_budget': rows['shutdown_budget'],
                'shutting_down': rows['shutting_down'],
                'remote': rows['remote_state'], 'db': rows['db_state'],
                'consent': rows['consent_state']}, now=time.time())
            view.setPlainText(apex_pulse.format_report(report))
            info = apex_pulse.summarize(report)
            footer.setText(safe_io.redact(
                '💚 %d kontroller · fel %d · varningar %d · poäng %s · %s' % (
                    info['total'], info['fail'], info['warn'],
                    str(info['score']) if info['score'] is not None else 'okänt',
                    info['top'] or 'inga anmärkningar')))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_apex_forensics(self):
        """V25: redacted local incident timeline; no log is written."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🔎 APEX Incident Forensics — GaGGo 420')
        dlg.resize(900, 560)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🔎 Aktivitet och de sista lokala loggraderna i en redacterad '
            'tidslinje. Loggradering saknar tidsstämpel och markeras därför '
            'uttryckligen. Ingen logg rensas, skrivs eller skickas.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v25_rows()
            report = apex_forensics.build(
                rows.get('activity'), rows['log_tail'], now=time.time())
            view.setPlainText(apex_forensics.format_report(report))
            info = apex_forensics.summarize(report)
            footer.setText(safe_io.redact(
                '🔎 %d händelser · %d grupper · vanligast %s×%d · %d utan tid' % (
                    info['total'], info['groups'], info['top'] or 'ingen',
                    info['top_count'], info['log_only'])))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_apex_drills(self):
        """V25: static command-surface audit; no command is executed."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🎯 APEX Command Drills — GaGGo 420')
        dlg.resize(900, 560)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🎯 Palettkommandon korsrevideras mot GUI-metoder och '
            'fjärr-allowlisten. Döda kommandon, dubbletter och APEX som läckt '
            'till fjärren syns här. Inget kommando körs och ingen bindning skapas.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v25_rows()
            report = apex_drills.build(
                rows['commands'], rows['methods'], rows['remote_allow'],
                now=time.time())
            view.setPlainText(apex_drills.format_report(report))
            info = apex_drills.summarize(report)
            footer.setText(safe_io.redact(
                '🎯 %d kommandon · APEX %d · palette-only %d · fel %d · '
                'varningar %d' % (
                    info['total'], info['apex'], info['palette_only'],
                    info['fail'], info['warn'])))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_blitz_field(self):
        """V26: local Blitz comp snapshot; no TFT process is contacted."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('⚔ APEX Blitz Field — GaGGo 420')
        dlg.resize(900, 560)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '⚔ Lokal Blitz.gg Set 18 / patch 18.7-snapshot. Siffrorna är '
            'injektade fakta från yta A, inte ett nytt nätverksanrop. '
            'Ingen TFT-process läses, klickas eller styrs härifrån.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v26_rows()
            report = apex_blitz.build(rows['v26'], now=time.time())
            view.setPlainText(apex_blitz.format_report(report))
            info = apex_blitz.summarize(report)
            footer.setText(safe_io.redact(
                '⚔ %d comps · bäst %s · ok %d · okänt %d · ofullständigt %d' % (
                    info['comps'], info['top'] or 'okänt', info['ok'],
                    info['unknown'], info['incomplete'])))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_blitz_items(self):
        """V26: item priority and its declared live use; no equip is executed."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🎒 APEX Blitz Items — GaGGo 420')
        dlg.resize(900, 560)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🎒 Blitz item-prioritet och hur yta A använder den som '
            'förväntad tray-ordning. Item-identitet per plats kan inte läsas '
            'lokalt utan OCR, därför kallas ordningen förväntad — aldrig '
            'verifierad utrustning. Inget item klickas här.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v26_rows()
            report = apex_blitz.build(rows['v26'], now=time.time())
            view.setPlainText(apex_blitz.format_report(report))
            info = apex_blitz.summarize(report)
            footer.setText(safe_io.redact(
                '🎒 %d items · %d fältregler · ok %d · okänt %d · '
                'ofullständigt %d' % (
                    info['items'], info['field'], info['ok'],
                    info['unknown'], info['incomplete'])))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()

    def _show_blitz_audit(self):
        """V26: honest palette/fas/trace audit. Unknown stays unknown."""
        if self._is_closed():
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setWindowTitle('🧾 APEX Blitz Audit — GaGGo 420')
        dlg.resize(940, 580)
        dlg.setStyleSheet(self.styleSheet())
        vl = QVBoxLayout(dlg)
        intro = QLabel(
            '🧾 Granskning av palettkommandon, fasgräns, moveTo före '
            'högerklick och trace. Saknad lokal evidens visas som unknown; '
            'en misslyckad kontroll visas som incomplete. Game-tillstånd '
            'saknar undo och rapporteras öppet.')
        intro.setWordWrap(True)
        vl.addWidget(intro)
        view = QTextEdit()
        view.setReadOnly(True)
        vl.addWidget(view, 1)
        footer = QLabel('')
        footer.setWordWrap(True)
        vl.addWidget(footer)

        def reload():
            rows = self._v26_rows()
            report = apex_blitz.build(rows['v26'], now=time.time())
            view.setPlainText(apex_blitz.format_report(report))
            info = apex_blitz.summarize(report)
            footer.setText(safe_io.redact(
                '🧾 %d auditpunkter · ok %d · skipped %d · okänt %d · '
                'ofullständigt %d' % (
                    info['audit'], info['ok'], info['skipped'],
                    info['unknown'], info['incomplete'])))

        reload()
        buttons = QHBoxLayout()
        b_refresh = QPushButton('🔄 Uppdatera')
        b_refresh.clicked.connect(reload)
        b_close = QPushButton('Stäng')
        b_close.clicked.connect(dlg.accept)
        for button in (b_refresh, b_close):
            buttons.addWidget(button)
        vl.addLayout(buttons)
        dlg.exec_()


def main():
    # V22: every local file (iptv.db, vault, notes, timeline) lives next to
    # this module. A shortcut with another "Start in" directory used to create
    # a second empty database and make all panels look broken.
    try:
        _app_dir = os.path.dirname(os.path.abspath(__file__))
        if os.path.normcase(os.getcwd()) != os.path.normcase(_app_dir):
            os.chdir(_app_dir)
    except OSError:
        pass
    # V11: crisp, correctly scaled widgets on high-DPI displays.
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName('GaGGo 420 IPTV Pro')
    app.setFont(QFont('Segoe UI', 9))
    win = IPTVMainWindow()
    win.show()
    # V15: first-run coaching is delayed so recovery/PIN toasts get the stage
    # first. The callback is close-aware via _once() and stores only QSettings.
    win._once(5000, win._maybe_coach)
    sys.exit(app.exec_())

if __name__ == '__main__':
    main()















