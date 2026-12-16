import json, os, sys, threading, time, vlc
from datetime import datetime
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QComboBox, QPushButton, QSlider
from PyQt5.QtCore import QTimer, Qt, QSettings, pyqtSignal
import theme
import stream_health
import recording_library
import freeze_guard
import signal_scope
import safe_io
import error_guard

class EmbeddedVideoPlayer(QWidget):
    stream_promoted = pyqtSignal(int, str)
    dead_url = pyqtSignal(int, str)
    prev_requested = pyqtSignal()
    next_requested = pyqtSignal()
    status_msg = pyqtSignal(str)
    position_saved = pyqtSignal(str, int, int)  # url, position_ms, duration_ms
    pip_toggled = pyqtSignal(bool)
    fullscreen_toggled = pyqtSignal(bool)
    # P13/P14: the visible STOP and a failed sout start must finalise an
    # active recording through the shared GUI bookkeeping, not raw VLC calls.
    recording_stop_requested = pyqtSignal()
    recording_failed = pyqtSignal()
    # V24: libvlc callbacks run on a VLC thread. They only emit an int; all
    # libvlc calls stay on the Qt thread (python-vlc forbids cross-thread use).
    _vlc_audio_event = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_channel_id = None
        self._current_name = 'stream'
        self._current_item = {}
        self._current_url = ''
        self._candidates = list()
        self._candidate_idx = 0
        self._is_fullscreen = False
        self._is_recording = False; self._is_pip = False
        self._normal_parent = None
        self._normal_index = -1
        self._audio_devices = []
        self._resume_ms = 0
        self._last_saved_ms = 0
        self._play_generation = 0       # bumped on every media change
        self._health_generation = 0     # generation captured when the timer was armed
        self._health_retries = 0
        self._health_seen_playing = False
        # V21: local, bounded evidence for adaptive stall detection and VLC HUD.
        self._freeze_window = freeze_guard.ClockWindow()
        self._scope_window = signal_scope.ScopeWindow()
        self._settings = QSettings('GaGGo', 'IPTVPro')

        cache_ms = int(self._settings.value('vlc_cache_ms', 1500) or 1500)
        # V24: no --quiet. libvlc diagnostics (no aout, bad track, device) must
        # be visible instead of silently masquerading as a working audio path.
        self.vlc_instance = vlc.Instance('--avcodec-hw=any', f'--network-caching={cache_ms}', '--no-video-title-show', '--http-reconnect', '--http-user-agent=Mozilla/5.0')
        self.player = self.vlc_instance.media_player_new()
        # V24: one source of truth for mute intent; aout/ES state is asynchronous.
        self._mute_intent = False
        self._manual_audio_track = False
        self._audio_generation = -1
        self._audio_attempts = 0
        self._audio_timer = QTimer(self)
        self._audio_timer.setSingleShot(True)
        self._audio_timer.timeout.connect(self._apply_audio_state)
        self._vlc_audio_event.connect(self._on_vlc_audio_event)
        try:
            manager = self.player.event_manager()
            for event in (vlc.EventType.MediaPlayerPlaying,
                          vlc.EventType.MediaPlayerESSelected,
                          vlc.EventType.MediaPlayerAudioVolume,
                          vlc.EventType.MediaPlayerAudioDevice,
                          vlc.EventType.MediaPlayerMuted,
                          vlc.EventType.MediaPlayerUnmuted):
                manager.event_attach(event, self._on_vlc_event)
        except Exception as exc:
            error_guard.log_event('VLC audio event attach', safe_io.redact(exc))
        self._health_timer = QTimer(self); self._health_timer.setSingleShot(True); self._health_timer.timeout.connect(self._check_stream_health)
        self._metrics_timer = QTimer(self); self._metrics_timer.timeout.connect(self._update_metrics); self._metrics_timer.start(1500)
        # V13: resume is cancellable on exit — a singleShot could fire after
        # shutdown and touch a dead VLC instance / closed database.
        self._resume_timer = QTimer(self)
        self._resume_timer.setSingleShot(True)
        self._resume_timer.timeout.connect(self._resume_fired)
        # P14: the recording-start verification belongs to this widget so it
        # can be cancelled on stop/shutdown instead of firing into dead state.
        self._verify_timer = QTimer(self)
        self._verify_timer.setSingleShot(True)
        self._verify_timer.timeout.connect(self._verify_recording_start)
        # V22: continuous ownership check. A one-shot start check cannot see a
        # recording that VLC aborts two minutes later, and a sticky REC badge
        # would keep claiming an active recording forever.
        self._rec_watch_timer = QTimer(self)
        self._rec_watch_timer.setInterval(1200)
        self._rec_watch_timer.timeout.connect(self._verify_recording_active)
        self._recording_started = 0.0
        self._setup_ui()
        self._restore_settings()

    # ------------------------------------------------------------------
    # Settings helpers (QSettings: GaGGo / IPTVPro)
    # ------------------------------------------------------------------
    def _save_setting(self, key, value):
        try:
            self._settings.setValue(key, value)
            self._settings.sync()
        except Exception:
            pass

    def _load_setting(self, key, default=None):
        try:
            value = self._settings.value(key, default)
            return default if value is None else value
        except Exception:
            return default

    @staticmethod
    def _as_bool(value, default=False):
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        return str(value).strip().lower() in ('1', 'true', 'yes', 'on')

    @staticmethod
    def _device_key(device):
        """Stable string id for a VLC audio device (ctypes pointer / bytes / str)."""
        if device is None:
            return ''
        if isinstance(device, bytes):
            return device.decode('utf-8', 'ignore')
        if isinstance(device, str):
            return device
        value = getattr(device, 'value', None)
        if isinstance(value, bytes):
            return value.decode('utf-8', 'ignore')
        if isinstance(value, str):
            return value
        try:
            return bytes(device).decode('utf-8', 'ignore')
        except Exception:
            return str(device)

    @staticmethod
    def _device_arg(raw):
        if raw is None or raw == '':
            return None
        return raw if isinstance(raw, bytes) else str(raw).encode('utf-8', 'ignore')

    def _restore_settings(self):
        """Apply persisted player settings after the widgets exist."""
        try:
            volume = int(self._load_setting('volume', 80) or 0)
        except (TypeError, ValueError):
            volume = 80
        volume = max(0, min(100, volume))
        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(volume)
        self.volume_slider.blockSignals(False)
        try:
            self.player.audio_set_volume(volume)
        except Exception:
            pass

        speed = str(self._load_setting('speed', '1×') or '1×')
        self.speed_combo.blockSignals(True)
        idx = self.speed_combo.findText(speed)
        if idx >= 0:
            self.speed_combo.setCurrentIndex(idx)
        self.speed_combo.blockSignals(False)
        try:
            self.player.set_rate(float(speed.replace('×', '').strip()) or 1.0)
        except Exception:
            pass

        aspect = str(self._load_setting('aspect', 'Fit') or 'Fit')
        self.aspect_combo.blockSignals(True)
        idx = self.aspect_combo.findText(aspect)
        if idx >= 0:
            self.aspect_combo.setCurrentIndex(idx)
        self.aspect_combo.blockSignals(False)
        try:
            self.player.video_set_aspect_ratio(None if aspect == 'Fit' else aspect.encode('utf-8'))
        except Exception:
            pass

        eq = str(self._load_setting('eq_preset', 'Off') or 'Off')
        eq_combo = getattr(self, 'eq_combo', None)
        if eq_combo is not None:
            eq_combo.blockSignals(True)
            idx = eq_combo.findText(eq)
            if idx >= 0:
                eq_combo.setCurrentIndex(idx)
            eq_combo.blockSignals(False)
        try:
            self.set_eq_preset(eq)
        except Exception:
            pass

        muted = self._as_bool(self._load_setting('muted', False), False)
        # V24: libvlc mute is asynchronous and -1 while no aout exists. Keep a
        # single local intent and let the retry loop apply it once VLC is ready.
        self._mute_intent = muted
        self.btn_mute.setText('UNMUTE' if muted else 'MUTE')

    def _setup_ui(self):
        c = theme.palette()
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(0)
        self.video_frame = QFrame(self); self.video_frame.setAttribute(Qt.WA_NativeWindow, True); self.video_frame.setMinimumHeight(460)
        self.video_frame.setStyleSheet('background-color: #000000;')
        self.video_frame.mouseDoubleClickEvent = lambda e: self.toggle_fullscreen()
        layout.addWidget(self.video_frame, 1)

        bar = QFrame(self); bar.setFixedHeight(58)
        self.control_bar = bar
        bar.setStyleSheet(f'''
            QFrame {{ background-color: {c['panel']}; border-top: 1px solid {c['border']}; }}
            QPushButton {{ background-color: {c['panel_alt']}; color: {c['text']}; border: 1px solid {c['border']}; border-radius: 7px; padding: 6px 9px; font-size: 12px; font-weight: bold; }}
            QPushButton:hover {{ background-color: {c['primary_dark']}; color: {c['bg']}; border-color: {c['light']}; }}
            QComboBox {{ background-color: {c['panel_alt']}; color: {c['text']}; border: 1px solid {c['border']}; border-radius: 7px; padding: 4px 6px; font-size: 11px; }}
        ''')
        row = QHBoxLayout(bar); row.setContentsMargins(8, 6, 8, 6); row.setSpacing(5)
        self.btn_prev = QPushButton('|<'); self.btn_prev.clicked.connect(self.prev_requested.emit); row.addWidget(self.btn_prev)
        self.btn_play_pause = QPushButton('>'); self.btn_play_pause.setStyleSheet(f'background-color: {c["primary_dark"]}; color: {c["text"]}; border-radius: 7px;'); self.btn_play_pause.clicked.connect(self.toggle_play_pause); row.addWidget(self.btn_play_pause)
        self.btn_stop = QPushButton('[]'); self.btn_stop.setStyleSheet('background-color: #b71c1c; color: white;'); self.btn_stop.clicked.connect(self.stop); row.addWidget(self.btn_stop)
        self.btn_next = QPushButton('>|'); self.btn_next.clicked.connect(self.next_requested.emit); row.addWidget(self.btn_next)

        self.live_badge = QLabel('IDLE'); self.live_badge.setStyleSheet(f'background-color: {c["panel_alt"]}; color: {c["dim"]}; font-weight: bold; padding: 4px 10px; border-radius: 8px; font-size: 11px; border: 1px solid {c["primary"]};'); row.addWidget(self.live_badge)
        self.channel_title_label = QLabel('🦎 GaGGo 420 Studio • Ready'); self.channel_title_label.setMinimumWidth(60); self.channel_title_label.setStyleSheet(f'color: {c["text"]}; font-size: 13px; font-weight: bold;'); row.addWidget(self.channel_title_label, 1)
        self.source_badge = QLabel('⚡ READY'); self.source_badge.setStyleSheet(f'background-color: {c["panel_alt"]}; color: {c["light"]}; font-size: 11px; padding: 4px 7px; border-radius: 6px; font-weight: bold; border: 1px solid {c["border"]};'); row.addWidget(self.source_badge)
        self.resolution_badge = QLabel('HD / 4K'); self.resolution_badge.setStyleSheet(f'color: {c["light"]}; font-size: 11px; padding: 0 5px;'); row.addWidget(self.resolution_badge)
        # V21: Signal Scope lives in the existing player bar — no new tab,
        # no new window. Unknown metrics stay unknown instead of showing zero.
        self.signal_badge = QLabel('📡 —'); self.signal_badge.setToolTip(
            '📡 Signal Scope · lokala VLC-räknare, inga nätverksanrop')
        self.signal_badge.setStyleSheet(
            f'color: {c["dim"]}; font-size: 11px; padding: 0 5px;')
        row.addWidget(self.signal_badge)

        self.btn_rec = QPushButton('REC'); self.btn_rec.clicked.connect(self.toggle_record); row.addWidget(self.btn_rec)
        self.btn_snap = QPushButton('SNAP'); self.btn_snap.clicked.connect(self.take_snapshot); row.addWidget(self.btn_snap)
        self.btn_audio = QPushButton('AUD'); self.btn_audio.clicked.connect(self.cycle_audio_track); row.addWidget(self.btn_audio)
        self.btn_sub = QPushButton('SUB'); self.btn_sub.clicked.connect(self.cycle_subtitle); row.addWidget(self.btn_sub)
        self.aspect_combo = QComboBox(); self.aspect_combo.addItems(list(('Fit', '16:9', '4:3', '21:9'))); self.aspect_combo.currentTextChanged.connect(self._set_aspect_ratio); row.addWidget(self.aspect_combo)
        self.btn_mute = QPushButton('MUTE'); self.btn_mute.clicked.connect(self.toggle_mute); row.addWidget(self.btn_mute)
        self.volume_slider = QSlider(Qt.Horizontal); self.volume_slider.setRange(0, 100); self.volume_slider.setValue(80); self.volume_slider.setFixedWidth(80); self.volume_slider.valueChanged.connect(self.set_volume); row.addWidget(self.volume_slider)
        self.btn_pip = QPushButton('PiP'); self.btn_pip.clicked.connect(lambda: (setattr(self, '_is_pip', not self._is_pip), self.pip_toggled.emit(self._is_pip))); row.addWidget(self.btn_pip); self.btn_fullscreen = QPushButton('FS'); self.btn_fullscreen.clicked.connect(self.toggle_fullscreen); row.addWidget(self.btn_fullscreen)
        seek_bar = QFrame(self); seek_bar.setFixedHeight(26)
        self.seek_bar_widget = seek_bar
        seek_bar.setStyleSheet(f'background-color: {c["bg_soft"]}; border-top: 1px solid {c["border"]};')
        srow = QHBoxLayout(seek_bar); srow.setContentsMargins(8, 2, 8, 2); srow.setSpacing(6)
        self.lbl_time = QLabel('00:00 / LIVE'); self.lbl_time.setStyleSheet(f'color: {c["dim"]}; font-size: 11px; font-weight: bold;')
        srow.addWidget(self.lbl_time)
        b_rew = QPushButton('-30s'); b_rew.setFixedSize(46, 22); b_rew.setStyleSheet('padding: 0px; font-size: 10px;'); b_rew.clicked.connect(lambda: self.seek_relative(-30000)); srow.addWidget(b_rew)
        self.seek_slider = QSlider(Qt.Horizontal); self.seek_slider.setRange(0, 1000); self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        srow.addWidget(self.seek_slider, 1)
        b_fwd = QPushButton('+30s'); b_fwd.setFixedSize(46, 22); b_fwd.setStyleSheet('padding: 0px; font-size: 10px;'); b_fwd.clicked.connect(lambda: self.seek_relative(30000)); srow.addWidget(b_fwd)
        pro_bar = QFrame(self)
        pro_bar.setFixedHeight(30)
        pro_bar.setObjectName('ProBar')
        pro = QHBoxLayout(pro_bar)
        pro.setContentsMargins(8, 2, 8, 2)
        pro.setSpacing(5)
        pro.addWidget(QLabel('⚙ PRO'))
        self.speed_combo = QComboBox()
        self.speed_combo.addItems(('0.25×', '0.5×', '0.75×', '1×', '1.25×', '1.5×', '2×', '3×'))
        self.speed_combo.setCurrentText('1×')
        self.speed_combo.setFixedWidth(72)
        self.speed_combo.setToolTip('Uppspelningshastighet (VOD/lokala filmer)')
        self.speed_combo.currentTextChanged.connect(self._set_speed)
        pro.addWidget(self.speed_combo)
        self.eq_combo = QComboBox()
        self.eq_combo.addItems(('Off', 'Cinema', 'Bass 420', 'Voice'))
        self.eq_combo.setFixedWidth(100)
        self.eq_combo.setToolTip('Ljudequalizer')
        self.eq_combo.currentTextChanged.connect(self.set_eq_preset)
        pro.addWidget(self.eq_combo)
        self.audio_device_combo = QComboBox()
        self.audio_device_combo.setFixedWidth(180)
        self.audio_device_combo.setToolTip('Ljudenhet')
        self.audio_device_combo.currentIndexChanged.connect(self._set_audio_device)
        pro.addWidget(self.audio_device_combo)
        b_devices = QPushButton('↻')
        b_devices.setFixedWidth(28)
        b_devices.setToolTip('Sök ljudenheter på nytt')
        b_devices.clicked.connect(self.refresh_audio_devices)
        pro.addWidget(b_devices)
        pro.addStretch(1)
        self.pro_bar = pro_bar

        layout.addWidget(pro_bar)
        layout.addWidget(seek_bar)
        layout.addWidget(bar)
        self.refresh_audio_devices()
        self.retheme()

    def retheme(self):
        """Refresh inline-styled controls after a palette change."""
        c = theme.palette()
        self.control_bar.setStyleSheet(f'''
            QFrame {{ background-color: {c['panel']}; border-top: 1px solid {c['border']}; }}
            QPushButton {{ background-color: {c['panel_alt']}; color: {c['text']}; border: 1px solid {c['border']}; border-radius: 7px; padding: 6px 9px; font-size: 12px; font-weight: bold; }}
            QPushButton:hover {{ background-color: {c['primary_dark']}; color: {c['bg']}; border-color: {c['light']}; }}
            QComboBox {{ background-color: {c['panel_alt']}; color: {c['text']}; border: 1px solid {c['border']}; border-radius: 7px; padding: 4px 6px; font-size: 11px; }}
        ''')
        self.seek_bar_widget.setStyleSheet(
            f'background-color: {c["bg_soft"]}; border-top: 1px solid {c["border"]};'
        )
        if hasattr(self, 'pro_bar'):
            self.pro_bar.setStyleSheet(
                f'QFrame#ProBar {{ background-color: {c["bg_soft"]}; '
                f'border-top: 1px solid {c["border_soft"]}; }}'
                f'QLabel {{ color: {c["dim"]}; font-size: 10px; font-weight: 800; '
                f'background: transparent; }}'
            )
        self.btn_play_pause.setStyleSheet(
            f'background-color: {c["primary_dark"]}; color: {c["text"]}; border-radius: 7px;'
        )
        self.channel_title_label.setStyleSheet(
            f'color: {c["text"]}; font-size: 13px; font-weight: bold;'
        )
        self.source_badge.setStyleSheet(
            f'background-color: {c["panel_alt"]}; color: {c["light"]}; font-size: 11px; '
            f'padding: 4px 7px; border-radius: 6px; font-weight: bold; border: 1px solid {c["border"]};'
        )
        self.resolution_badge.setStyleSheet(
            f'color: {c["light"]}; font-size: 11px; padding: 0 5px;'
        )
        signal_badge = getattr(self, 'signal_badge', None)
        if signal_badge is not None:
            signal_badge.setStyleSheet(
                f'color: {c["light"]}; font-size: 11px; padding: 0 5px;'
            )
        self.lbl_time.setStyleSheet(f'color: {c["dim"]}; font-size: 11px; font-weight: bold;')

    def _bind_hwnd(self):
        win_id = int(self.video_frame.winId())
        if sys.platform.startswith('win'): self.player.set_hwnd(win_id)
        elif sys.platform.startswith('linux'): self.player.set_xwindow(win_id)

    @staticmethod
    def _media_url(raw):
        """VLC needs file:// URIs for local files on Windows."""
        url = (raw or '').strip()
        if not url or '://' in url:
            return url
        try:
            from pathlib import Path
            return Path(url).expanduser().resolve().as_uri()
        except Exception:
            return url

    @staticmethod
    def _is_local_media(url):
        return str(url or '').lower().startswith('file://')

    @staticmethod
    def _valid_media_url(url):
        """V21: reject structurally broken URLs before VLC ever sees them."""
        text = str(url or '').strip()
        if not text:
            return False
        try:
            from urllib.parse import urlsplit
            parts = urlsplit(text)
        except (TypeError, ValueError):
            return False
        scheme = parts.scheme.lower()
        if scheme == 'file':
            return bool(parts.path)
        if scheme in ('http', 'https', 'rtmp', 'rtmps', 'udp', 'rtsp'):
            if not parts.netloc:
                return False
            if scheme == 'udp' and not parts.port:
                return False
            return True
        # A bare Windows/Unix path has already been converted by _media_url.
        return False

    def _reset_stream_evidence(self):
        """Clear all per-stream evidence when VLC changes candidate (V22)."""
        self._freeze_window.clear()
        self._scope_window.clear()
        badge = getattr(self, 'signal_badge', None)
        if badge is not None:
            badge.setText('📡 —')
            badge.setToolTip('📡 Signal Scope: okänd — VLC publicerar inga räknare')
        self.resolution_badge.setText('--')

    def play(self, channel_dict, resume_ms=0):
        """Start media in the EXISTING VLC instance; return a real bool.

        V20: the old implicit ``None`` made every caller report success, even
        for an empty URL. An active recording owns this single VLC instance,
        so V20 refuses a zap instead of truncating its ``.ts`` file.
        """
        if getattr(self, '_is_recording', False):
            self.status_msg.emit('⏺ Inspelning pågår — kanalbyte blockerat')
            return False
        self._play_generation += 1
        # A pending resume belongs to the previous media; never apply it late.
        try:
            self._resume_timer.stop()
        except Exception:
            pass
        self._pending_resume_ms = 0
        self._health_retries = 0
        self._health_seen_playing = False
        primary = self._media_url(channel_dict.get('url'))
        if not primary or not self._valid_media_url(primary):
            # V21: a malformed URL must not be recorded as a zap or blacklisted
            # as a "dead stream" later.
            self.status_msg.emit('⚠️ Ogiltig URL — inget spelades')
            return False
        self._resume_ms = max(0, int(resume_ms or 0))
        self._last_saved_ms = 0
        # V20: never stop a recording here. The caller is told "False" instead,
        # and closeEvent/sleep use the shared interruption helper explicitly.
        self._current_channel_id = channel_dict.get('id'); self._is_radio_mode = bool(channel_dict.get('is_radio'))
        self._current_item = dict(channel_dict)
        self._current_name = channel_dict.get('name', 'Unknown')
        backups = channel_dict.get('backup_urls') or list()
        if isinstance(backups, str):
            try:
                import json
                backups = json.loads(backups)
            except (ValueError, TypeError):
                backups = []
        normalized_backups = [self._media_url(u) for u in backups[:5]]
        normalized_backups = [u for u in normalized_backups
                              if u and u != primary and self._valid_media_url(u)]
        # V5: try historically faster/more reliable backups first.
        try:
            normalized_backups = stream_health.rank(normalized_backups)
        except Exception:
            pass
        self._candidates = list((primary,)) + normalized_backups
        self._candidate_idx = 0
        # V11: A–B Compare Deck badge survives channel changes.
        badge = getattr(self, '_deck_badge', '')
        self.channel_title_label.setText(
            f"{badge}{self._current_name}  [{channel_dict.get('group_name', 'General')}]")
        # V21/P17: every accepted zap starts with fresh local evidence and no
        # badge inherited from the previous stream.
        self._reset_stream_evidence()
        # V20/V21: keep the explicit bool contract — a VLC refusal must return
        # False, never a truthy None that would be counted as a successful zap.
        if self._play_index(0) is False:
            return False
        return True

    def ranked_candidates(self):
        """V20: the health-ranked candidate list is the single failover truth."""
        return list(getattr(self, '_candidates', ()) or ())

    def _play_index(self, idx):
        self._play_generation += 1
        self._health_retries = 0
        self._health_seen_playing = False
        # V22: a backup failover is a new stream, not a continuation of the one
        # that just froze. Same-index health retries keep their evidence.
        try:
            changed = int(idx) != int(getattr(self, '_candidate_idx', -1) or -1)
        except (TypeError, ValueError):
            changed = True
        if changed:
            self._reset_stream_evidence()
        if idx >= len(self._candidates):
            _c = theme.palette(); self.live_badge.setText('OFFLINE'); self.live_badge.setStyleSheet(f'background-color: {_c["panel_alt"]}; color: #ff6b6b; font-weight: bold; padding: 4px 10px; border-radius: 8px; font-size: 11px; border: 1px solid {_c["border"]};')
            self.source_badge.setText('All streams failed'); return False
        self._candidate_idx = idx
        url = next(iter(self._candidates[idx:idx+1]), '')
        self._current_url = url
        self.source_badge.setText('Primary' if idx == 0 else f'Backup #{idx}')
        _c = theme.palette(); self.live_badge.setText('CONNECTING'); self.live_badge.setStyleSheet(f'background-color: {_c["panel_alt"]}; color: {_c["amber"]}; font-weight: bold; padding: 4px 10px; border-radius: 8px; font-size: 11px; border: 1px solid {_c["border"]};')
        self._bind_hwnd()
        self.player.set_media(self.vlc_instance.media_new(url))
        # V21/G2: libvlc returns 0 on success and -1 on refusal. A refusal must
        # not become a counted zap or a green "playing" state.
        rc = self.player.play()
        if isinstance(rc, int) and rc != 0:
            self.status_msg.emit('⚠️ VLC kunde inte starta strömmen')
            self.live_badge.setText('OFFLINE')
            return False
        self.btn_play_pause.setText('||')
        # V24: play() only starts the input thread. aout/audio ES appear later,
        # so arm a retry loop driven by VLC events and a short QTimer instead
        # of applying state once against an uninitialised audio path.
        self._arm_audio_apply(0)
        # libvlc resets input-level settings when the media changes.
        try:
            speed = getattr(getattr(self, 'speed_combo', None), 'currentText', lambda: '1×')()
            self.player.set_rate(float(str(speed).replace('×', '').strip()) or 1.0)
            aspect = getattr(getattr(self, 'aspect_combo', None), 'currentText', lambda: 'Fit')()
            self.player.video_set_aspect_ratio(None if aspect == 'Fit' else str(aspect).encode('utf-8'))
        except Exception:
            pass
        if self._resume_ms > 0:
            self._pending_resume_ms = self._resume_ms
            self._resume_ms = 0
            self._resume_timer.start(700)
        if not getattr(self, '_is_radio_mode', False) and not self._is_local_media(url):
            # Capture the generation at schedule time; a later play()/backup swap
            # invalidates the pending check.
            self._health_generation = self._play_generation
            self._health_retries = 0
            self._health_seen_playing = False
            self._health_timer.start(4500)
        return True

    def _resume_fired(self):
        """V13: apply a resume only while the player is still alive."""
        ms = int(getattr(self, '_pending_resume_ms', 0) or 0)
        self._pending_resume_ms = 0
        if ms > 0:
            self._apply_resume(ms)

    def _apply_resume(self, ms):
        try:
            if self.player.is_seekable() and self.player.get_time() < ms:
                self.player.set_time(ms)
                self.status_msg.emit(f'⏱ Återupptog från {ms // 1000 // 60:02d}:{ms // 1000 % 60:02d}')
        except Exception:
            pass

    def _check_stream_health(self):
        # A newer play()/backup swap (or a recording media swap) supersedes this
        # check -- never blacklist a URL that is no longer loaded.
        if getattr(self, '_is_recording', False):
            return
        if getattr(self, '_health_generation', 0) != getattr(self, '_play_generation', 0):
            return

        state = self.player.get_state()
        # V21: every check adds one local clock sample. Freeze Guard only asks
        # for failover after repeated, evidence-backed stalls; missing clock
        # data is "unknown", never a claim that the stream is healthy.
        try:
            position_ms = self.player.get_time()
            position_ms = None if position_ms is None else max(0, int(position_ms))
        except Exception:
            position_ms = None
        # P11: decide on the existing rhythm BEFORE adding the fresh sample.
        # Pushing first makes idle ~0 and hides real stalls from failover.
        decision = freeze_guard.decide(self._freeze_window)
        self._freeze_window.push(position_ms=position_ms)
        try:
            if self.player.is_playing():
                self._health_seen_playing = True
        except Exception:
            pass
        if position_ms and position_ms > 0:
            self._health_seen_playing = True

        # V21/G10: NothingSpecial is NOT proof of life. A stream that never
        # delivered a frame must not be promoted as LIVE.
        alive_states = tuple(
            s for s in (
                getattr(vlc.State, 'Opening', None),
                getattr(vlc.State, 'Buffering', None),
                getattr(vlc.State, 'Playing', None),
            ) if s is not None
        )
        alive = state in alive_states or self._health_seen_playing
        if alive and decision['action'] != 'failover':
            _c = theme.palette(); self.live_badge.setText('LIVE'); self.live_badge.setStyleSheet(f'background-color: {_c["primary_dark"]}; color: {_c["text"]}; font-weight: bold; padding: 4px 10px; border-radius: 8px; font-size: 11px; border: 1px solid {_c["light"]};')
            if self._candidate_idx > 0 and self._current_channel_id: self.stream_promoted.emit(self._current_channel_id, self._current_url)
            self._health_retries = 0
            self._health_seen_playing = False
            return

        # One grace retry: VLC can briefly report Error/Stopped while reconnecting.
        if self._health_retries < 1 and decision['action'] != 'failover':
            self._health_retries += 1
            self._health_generation = self._play_generation
            self._health_timer.start(4500)
            return

        # Repeated dead checks OR repeated real stalls -> blacklist this
        # candidate and try the next one. The reason is surfaced truthfully.
        self.status_msg.emit(safe_io.redact(decision['reason']))
        if self._current_channel_id and self._current_url:
            self.dead_url.emit(self._current_channel_id, self._current_url)
        self._play_index(self._candidate_idx + 1)

    def seek_relative(self, ms):
        if self.player.is_seekable():
            self.player.set_time(max(0, self.player.get_time() + ms))

    def _on_seek_moved(self, pos):
        if self.player.is_seekable():
            self.player.set_position(pos / 1000.0)

    def _vlc_stats(self):
        """V21: read the real VLC MediaStats object; never invent counters."""
        try:
            media = self.player.get_media()
            if media is None:
                return None
            stats = vlc.MediaStats()
            if not media.get_stats(stats):
                return None
            return stats
        except Exception:
            return None

    def _update_metrics(self):
        try:
            playing = bool(self.player.is_playing())
        except Exception:
            playing = False
        if not playing:
            # V22: a stopped VLC must not leave a stale "REC · ..." suffix.
            current = str(self.live_badge.text() or '')
            if current.startswith('REC') and not getattr(self, '_is_recording', False):
                self.live_badge.setText(current.replace('REC · ', '', 1) or '—')
            return
        w, h, fps = self.player.video_get_width(), self.player.video_get_height(), self.player.get_fps()
        # V21/P9: get_fps() is deprecated and returns 0 for live streams, so
        # only show it when VLC actually reported a value. No fake "HW" claim.
        if w > 0 and h > 0:
            self.resolution_badge.setText(
                f"{w}x{h}{f' @ {fps:.0f}fps' if fps and fps > 0 else ''}")
        # V21: read MediaStats from the active Media (MediaPlayer has none).
        row = self._scope_window.push(self._vlc_stats())
        badge = getattr(self, 'signal_badge', None)
        if badge is not None:
            badge.setText('📡 ' + signal_scope.sparkline(
                self._scope_window.series('bitrate_kbps'),
                width=signal_scope.SPARK_WIDTH))
            details = signal_scope.payload(row)
            badge.setToolTip(safe_io.redact(str(details)) if details
                             else '📡 Signal Scope: okänd — VLC publicerar inga räknare')
        # P16: health check owns LIVE. Metrics may only add a REC suffix;
        # CONNECTING/OFFLINE from the health path must never be overwritten.
        current = str(self.live_badge.text() or '')
        if self._is_recording and not current.startswith('REC'):
            self.live_badge.setText('REC · ' + (current or '—'))
        elif not self._is_recording and current.startswith('REC'):
            self.live_badge.setText(current.replace('REC · ', '', 1))
        length = self.player.get_length()
        cur = self.player.get_time()
        if length > 0 and cur >= 0:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(int((cur / length) * 1000))
            self.seek_slider.blockSignals(False)
            cm, cs = divmod(cur // 1000, 60); lm, ls = divmod(length // 1000, 60)
            self.lbl_time.setText(f'{cm:02d}:{cs:02d} / {lm:02d}:{ls:02d}')
            # Persist progress for seekable media (local files / VOD), every ~15 s.
            if self.player.is_seekable() and cur > 3000 and abs(cur - self._last_saved_ms) > 15000:
                self._last_saved_ms = cur
                self.position_saved.emit(self._current_url, int(cur), int(length))
        else:
            self.lbl_time.setText('LIVE STREAM')

    def toggle_record(self):
        """Return True only when a recording really started or was saved."""
        # V24: stop() emits recording_stop_requested. During close that signal
        # must never re-enter VLC through toggle_record() on the GUI thread.
        if getattr(self, '_shutting_down', False):
            self._clear_recording_state()
            return False
        if not self._current_url: return False
        # Recording swaps the media underneath VLC; a pending health check would
        # otherwise blacklist the URL we just replaced.
        self._health_timer.stop()
        self._play_generation += 1
        if not self._is_recording:
            out_dir = os.path.join(os.path.expanduser('~'), 'Videos', 'IPTV_Recordings')
            os.makedirs(out_dir, exist_ok=True)
            safe = ''.join(c for c in self._current_name if c.isalnum() or c in (' ', '-', '_')).strip() or 'recording'
            started = datetime.now()
            out_path = os.path.join(out_dir, f"{safe}_{started.strftime('%Y%m%d_%H%M%S')}.ts")
            # V7: local sidecar so the library can show channel/title/start.
            try:
                recording_library.write_metadata(
                    out_path, channel=self._current_name,
                    title=str((self._current_item or {}).get('name') or ''),
                    start=started.timestamp())
            except Exception:
                pass
            media = self.vlc_instance.media_new(self._current_url)
            media.add_option(f":sout=#duplicate{{dst=display,dst=std{{access=file,mux=ts,dst='{out_path}'}}}}")
            media.add_option(':sout-keep')
            self._bind_hwnd(); self.player.set_media(media)
            rc = self.player.play()
            if isinstance(rc, int) and rc != 0:
                # V21/G3: VLC refused the sout chain — never claim a recording.
                self.status_msg.emit('⛔ Inspelningen kunde inte startas')
                return False
            self._is_recording = True
            self._recording_out = out_path
            self._recording_started = time.monotonic()
            self.btn_rec.setStyleSheet('background-color: #d32f2f; color: white;')
            self.status_msg.emit(f'Recording to {safe_io.redact(out_path)}')
            # V21/P14: verify after the first second that VLC really entered
            # Playing; a silent sout failure must not look like success.
            self._verify_timer.start(1200)
            # V22: keep checking ownership while the recording is active.
            self._rec_watch_timer.start()
            return True
        out_path = str(getattr(self, '_recording_out', '') or '')
        # V22: do not clear REC or claim success until VLC has accepted the
        # media switch and the file is verified. A refused stop is a failure,
        # never a silently completed recording.
        self._bind_hwnd(); self.player.set_media(self.vlc_instance.media_new(self._current_url))
        rc = self.player.play()
        saved = bool(out_path and os.path.exists(out_path)
                     and os.path.getsize(out_path) > 0)
        if isinstance(rc, int) and rc != 0:
            self.status_msg.emit('⛔ Inspelningen kunde inte avslutas')
            self._clear_recording_state()
            return False
        self._clear_recording_state()
        self.status_msg.emit('Recording saved.' if saved else
                             '⛔ Inspelningen skapade ingen fil')
        return saved

    def _clear_recording_state(self):
        """Single owner for the local REC flag, style, badge and timers."""
        self._verify_timer.stop()
        self._rec_watch_timer.stop()
        self._is_recording = False
        self._recording_out = ''
        self._recording_started = 0.0
        self.btn_rec.setStyleSheet('')
        current = str(self.live_badge.text() or '')
        if current.startswith('REC'):
            self.live_badge.setText(current.replace('REC · ', '', 1) or '—')

    def _verify_recording_start(self):
        """V21/P14: clear REC state when VLC never entered Playing."""
        if not getattr(self, '_is_recording', False):
            return True
        try:
            bad = (vlc.State.Error, vlc.State.Stopped,
                   getattr(vlc.State, 'Ended', vlc.State.Stopped))
            if self.player.get_state() in bad:
                # P14: a failed start must not keep the REC badge/cache alive.
                self._clear_recording_state()
                self.status_msg.emit('⛔ Inspelningen avbröts av VLC')
                self.recording_failed.emit()
                return False
        except Exception:
            pass
        return True

    def _verify_recording_active(self):
        """V22: notice a recording that VLC aborts after a successful start."""
        if not getattr(self, '_is_recording', False):
            self._rec_watch_timer.stop()
            return True
        try:
            bad = (vlc.State.Error, vlc.State.Stopped,
                   getattr(vlc.State, 'Ended', vlc.State.Stopped))
            if self.player.get_state() in bad:
                self._clear_recording_state()
                self.status_msg.emit('⛔ Inspelningen avbröts av VLC')
                self.recording_failed.emit()
                return False
            path = str(getattr(self, '_recording_out', '') or '')
            started = float(getattr(self, '_recording_started', 0.0) or 0.0)
            if (path and started and time.monotonic() - started > 3.0
                    and os.path.exists(path) and os.path.getsize(path) <= 0):
                self._clear_recording_state()
                self.status_msg.emit('⛔ Inspelningen skapade ingen fil')
                self.recording_failed.emit()
                return False
        except Exception:
            return True
        return True

    def take_snapshot(self):
        if not self.player.is_playing(): return False
        pic_dir = os.path.join(os.path.expanduser('~'), 'Pictures', 'IPTV_Snapshots')
        os.makedirs(pic_dir, exist_ok=True)
        out_file = os.path.join(pic_dir, f"snap_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
        try:
            result = self.player.video_take_snapshot(0, out_file, 0, 0)
        except Exception as exc:
            result = -1
        if result == 0:
            # V8: tiny local sidecar so the gallery can show what was playing.
            try:
                with open(os.path.splitext(out_file)[0] + '.json', 'w',
                          encoding='utf-8') as fh:
                    # V22: a credentialed stream may be playing right now; the
                    # sidecar must never become a plaintext URL leak.
                    json.dump({
                        'channel': safe_io.redact(str(getattr(self, '_current_name', '') or ''))[:160],
                        'url': safe_io.redact(str(getattr(self, '_current_url', '') or ''))[:400],
                        'saved_at': time.time(),
                    }, fh, ensure_ascii=False, indent=2)
            except OSError:
                pass
        self.status_msg.emit(f'📸 Sparad: {out_file}' if result == 0 else f'⚠️ Skärmdump misslyckades ({result})')
        return result == 0

    @staticmethod
    def _track_ids(descriptions):
        """python-vlc returns (id, name) tuples; older builds return objects."""
        ids = []
        for item in (descriptions or []):
            try:
                if isinstance(item, (tuple, list)):
                    value = item[0]
                else:
                    value = getattr(item, 'id', None)
                if isinstance(value, int):
                    ids.append(value)
            except Exception:
                continue
        return ids

    def cycle_audio_track(self):
        ids = self._track_ids(self.player.audio_get_track_description())
        if len(ids) < 2:
            self.status_msg.emit('🔊 Bara ett ljudspår')
            return
        cur = self.player.audio_get_track()
        nxt = ids[(ids.index(cur) + 1) % len(ids)] if cur in ids else ids[0]
        self._manual_audio_track = True  # V24: never auto-override this choice
        rc = self.player.audio_set_track(nxt)
        error_guard.log_event('audio.track', f'request={nxt} rc={rc}')
        if rc == 0:
            self.status_msg.emit(f'🔊 Ljudspår: {nxt}')

    def cycle_subtitle(self):
        ids = self._track_ids(self.player.video_get_spu_description())
        if not ids:
            self.status_msg.emit('💬 Inga undertexter')
            return
        cur = self.player.video_get_spu()
        nxt = ids[(ids.index(cur) + 1) % len(ids)] if cur in ids else ids[0]
        if self.player.video_set_spu(nxt) == 0:
            self.status_msg.emit(f'💬 Undertext: {nxt}')

    def shutdown(self, timeout=0.6):
        """V24: stop playback *and* timers, with a hard bound on libvlc.

        ``libvlc_media_player_stop()`` joins the input/demux/decoder threads
        synchronously. With a stalled ``--http-reconnect`` stream that call
        never returns on the GUI thread — the app looked frozen on exit. The
        stop now runs in a daemon thread and the GUI waits at most ``timeout``
        seconds. A timed-out stop is reported as False, never as success.
        """
        self._shutting_down = True
        for name in ('_health_timer', '_metrics_timer', '_resume_timer',
                     '_verify_timer', '_rec_watch_timer', '_audio_timer'):
            try:
                getattr(self, name).stop()
            except Exception:
                pass
        try:
            self._pending_resume_ms = 0
        except Exception:
            pass
        self._clear_recording_state()
        self._play_generation += 1
        self._health_retries = 0
        self._health_seen_playing = False
        self._is_pip = False

        done = threading.Event()
        outcome = {'ok': False}

        def _stop_vlc():
            try:
                self.player.stop()
                outcome['ok'] = True
            except Exception:
                outcome['ok'] = False
            finally:
                done.set()

        worker = threading.Thread(target=_stop_vlc,
                                  name='gaggo-vlc-shutdown', daemon=True)
        worker.start()
        finished = done.wait(max(0.0, float(timeout)))

        # UI-only cleanup below: no libvlc call on the GUI thread.
        self._current_url = ''; self._current_item = {}; self._current_name = 'stream'
        self._current_channel_id = None; self._candidates = []; self._candidate_idx = 0
        self.seek_slider.setValue(0); self.lbl_time.setText('--:--')
        self.source_badge.setText('—')
        _c = theme.palette(); self.live_badge.setText('IDLE')
        self.live_badge.setStyleSheet(f'background-color: {_c["panel_alt"]}; color: {_c["dim"]}; padding: 4px 10px; border-radius: 8px; font-size: 11px;')
        self.btn_play_pause.setText('>'); self.resolution_badge.setText('--')
        badge = getattr(self, 'signal_badge', None)
        if badge is not None:
            badge.setText('📡 —')
            badge.setToolTip('📡 Signal Scope: okänd — VLC publicerar inga räknare')
        self._scope_window.clear()
        return bool(finished and outcome['ok'])

    def toggle_play_pause(self):
        if self.player.is_playing():
            self.player.pause(); self.btn_play_pause.setText('>')
        elif self._current_url:
            self.player.play(); self.btn_play_pause.setText('||')

    def stop(self):
        # P13: finalise an active recording before raw VLC stops truncate the
        # .ts file. The GUI owns the schedule bookkeeping via this signal.
        if getattr(self, '_is_recording', False):
            try:
                self.recording_stop_requested.emit()
            except Exception:
                pass
        self._clear_recording_state()
        self._audio_timer.stop()
        self._play_generation += 1
        self._health_retries = 0
        self._health_seen_playing = False
        was_pip = self._is_pip
        self._is_pip = False
        self._health_timer.stop(); self.player.stop()
        self._current_url = ''; self._current_item = {}; self._current_name = 'stream'
        self._current_channel_id = None; self._candidates = []; self._candidate_idx = 0
        self.seek_slider.setValue(0); self.lbl_time.setText('--:--')
        self.source_badge.setText('—')
        _c = theme.palette(); self.live_badge.setText('IDLE')
        self.live_badge.setStyleSheet(f'background-color: {_c["panel_alt"]}; color: {_c["dim"]}; padding: 4px 10px; border-radius: 8px; font-size: 11px;')
        self.btn_play_pause.setText('>'); self.resolution_badge.setText('--')
        # P17: clear the stale signal badge too; no stream is loaded any more.
        badge = getattr(self, 'signal_badge', None)
        if badge is not None:
            badge.setText('📡 —')
            badge.setToolTip('📡 Signal Scope: okänd — VLC publicerar inga räknare')
        self._scope_window.clear()
        if was_pip:
            self.pip_toggled.emit(False)

    # ------------------------------------------------------------------
    # V24 audio state: asynchronous, retrying, and truthfully logged.
    # libvlc callbacks stay on the VLC thread and only emit an int; every
    # libvlc call below happens on the Qt thread.
    # ------------------------------------------------------------------
    def _on_vlc_event(self, event, *_args):
        try:
            self._vlc_audio_event.emit(int(getattr(event, 'type', 0)))
        except Exception:
            pass

    def _on_vlc_audio_event(self, event_type):
        if int(event_type) in (260, 278, 281, 282, 283, 284):
            if not self._audio_timer.isActive():
                self._audio_generation = self._play_generation
                self._audio_timer.start(120)

    def _arm_audio_apply(self, delay_ms=0):
        self._audio_generation = self._play_generation
        self._audio_attempts = 0
        self._audio_timer.start(max(0, int(delay_ms)))

    def set_mute_intent(self, muted, persist=True):
        """Single source of truth for mute, shared by both decks.

        Only the audible deck persists its intent: an idle split-screen deck
        silenced by arbitration must not leave the next launch muted.
        """
        self._mute_intent = bool(muted)
        self.btn_mute.setText('UNMUTE' if self._mute_intent else 'MUTE')
        if persist:
            self._save_setting('muted', self._mute_intent)
        self._arm_audio_apply(0)
        return self._mute_intent

    def _apply_audio_state(self):
        """Apply and verify volume/mute/track once VLC really has them."""
        if self._audio_generation != self._play_generation:
            return  # a newer zap superseded this attempt
        # V34: an idle deck has no audio output of its own. Writing mute or
        # volume into libvlc from it used to fight the audible deck every
        # 250 ms (audio.apply logged crossed get_mute/want_mute values), which
        # chopped the sound right after a zap. Do not touch VLC until this
        # deck actually has media.
        try:
            if self.player.get_state() in (
                    vlc.State.NothingSpecial, vlc.State.Stopped,
                    vlc.State.Ended, vlc.State.Error):
                return
        except Exception:
            pass
        try:
            volume = max(0, min(100, int(self.volume_slider.value())))
        except (TypeError, ValueError):
            volume = 80
        try:
            rc_volume = self.player.audio_set_volume(volume)
        except Exception as exc:
            rc_volume = 'exc:' + str(exc)
        try:
            self.player.audio_set_mute(1 if self._mute_intent else 0)
            mute_rc = 'void'
        except Exception as exc:
            mute_rc = 'exc:' + str(exc)
        try:
            actual_volume = self.player.audio_get_volume()
            actual_mute = self.player.audio_get_mute()
            state = str(self.player.get_state())
            track = self.player.audio_get_track()
            ids = [i for i in self._track_ids(
                self.player.audio_get_track_description()) if i >= 0]
        except Exception as exc:
            actual_volume, actual_mute, state, track, ids = -1, -1, 'error', -1, []
            error_guard.log_event('audio.read', safe_io.redact(exc))

        rc_track = None
        # V24: never override VLC's choice on a multi-track IPTV stream. Only
        # help when exactly one real track exists and the user did not choose.
        if (isinstance(track, int) and track < 0 and len(ids) == 1
                and not getattr(self, '_manual_audio_track', False)):
            try:
                rc_track = self.player.audio_set_track(ids[0])
                if rc_track == 0:
                    track = ids[0]
            except Exception as exc:
                rc_track = 'exc:' + str(exc)

        want_mute = 1 if self._mute_intent else 0
        ready = bool(
            rc_volume == 0
            and isinstance(actual_volume, int)
            and abs(actual_volume - volume) <= 3
            and isinstance(actual_mute, int)
            and int(actual_mute) == want_mute
            and state.endswith('Playing')
            and ids and isinstance(track, int) and track in ids)
        error_guard.log_event('audio.apply', str({
            'attempt': self._audio_attempts,
            'request': volume,
            'set_volume_rc': rc_volume,
            'get_volume': actual_volume,
            'set_mute_rc': mute_rc,
            'get_mute': actual_mute,
            'want_mute': want_mute,
            'track': track,
            'track_ids': ids,
            'set_track_rc': rc_track,
            'state': state,
            'ready': ready,
        }))
        if not ready and self._audio_attempts < 20:
            self._audio_attempts += 1
            self._audio_timer.start(250)

    def toggle_mute(self):
        self.set_mute_intent(not getattr(self, '_mute_intent', False))

    def set_volume(self, value):
        try:
            volume = max(0, min(100, int(value)))
        except (TypeError, ValueError):
            volume = 80
        self._mute_intent = False
        self.btn_mute.setText('MUTE')
        self._save_setting('muted', False)
        self._save_setting('volume', volume)
        # set_volume() is also called from the phone remote, not only from the
        # slider signal. Keep the visible slider in sync so the retry loop
        # cannot restore the old value on the next tick.
        slider = getattr(self, 'volume_slider', None)
        if slider is not None and int(slider.value()) != volume:
            slider.blockSignals(True)
            slider.setValue(volume)
            slider.blockSignals(False)
        try:
            rc = self.player.audio_set_volume(volume)
        except Exception as exc:
            rc = 'exc:' + str(exc)
        error_guard.log_event('audio.volume', f'request={volume} rc={rc}')
        self._arm_audio_apply(0)

    def _set_speed(self, text):
        self._save_setting('speed', str(text))
        try:
            rate = float(str(text).replace('×', '').strip())
        except ValueError:
            rate = 1.0
        try:
            self.player.set_rate(rate)
            self.status_msg.emit(f'⚡ Hastighet: {text}')
        except Exception:
            pass

    def refresh_audio_devices(self):
        """Enumerate VLC audio outputs; keep ctypes pointers in Python state."""
        combo = getattr(self, 'audio_device_combo', None)
        if combo is None:
            return
        combo.blockSignals(True)
        combo.clear()
        combo.addItem('🔊 System standard')
        self._audio_devices = []
        head = None
        try:
            head = self.player.audio_output_device_enum()
            node = head
            while node:
                obj = node.contents
                desc = obj.description
                name = desc.decode('utf-8', 'ignore') if isinstance(desc, bytes) else str(desc)
                self._audio_devices.append((name, obj.device))
                combo.addItem(name[:58], len(self._audio_devices) - 1)
                node = obj.next
        except Exception:
            pass
        finally:
            if head is not None:
                try:
                    vlc.libvlc_audio_output_device_list_release(head)
                except Exception:
                    pass
        combo.blockSignals(False)
        # V24: enumeration returns NULL until an audio output exists, and a
        # persisted raw id can point at a headset that is no longer the system
        # output — that silently kills all sound. Never pin a device from disk:
        # every launch starts on the system default. A device chosen by the
        # user in THIS session is kept in memory across refreshes only.
        target = getattr(self, '_chosen_device_index', None)
        if target is None or not (0 <= int(target) < combo.count()):
            target = 0
            self._save_setting('audio_device', 0)
            self._save_setting('audio_device_raw', '')
        combo.setCurrentIndex(int(target))
        if int(target) > 0:
            self._set_audio_device(int(target))

    def _set_audio_device(self, index):
        combo = getattr(self, 'audio_device_combo', None)
        if combo is None:
            return
        idx = combo.itemData(index)
        device = None
        if idx is not None and 0 <= idx < len(self._audio_devices):
            device = self._audio_devices[idx][1]
        raw = self._device_key(device)
        self._chosen_device_index = int(index) if device is not None else None
        self._save_setting('audio_device', int(index))
        self._save_setting('audio_device_raw', raw)
        try:
            if device is None:
                # libvlc ignores a NULL devid; keeping the system default means
                # doing nothing, which is exactly what we want here.
                pass
            else:
                try:
                    self.player.audio_output_device_set(None, device)
                except Exception:
                    self.player.audio_output_device_set(None, self._device_arg(raw))
                self.status_msg.emit(f'🔊 Ljudenhet: {self._audio_devices[idx][0][:40]}')
        except Exception:
            pass
        error_guard.log_event(
            'audio.device', f'request={safe_io.redact(raw)!r}; set=void')
        if getattr(self, '_current_url', ''):
            self._arm_audio_apply(0)

    def _set_aspect_ratio(self, ratio):
        self._save_setting('aspect', str(ratio))
        self.player.video_set_aspect_ratio(None if ratio == 'Fit' else str(ratio).encode('utf-8'))

    def toggle_fullscreen(self):
        if not self._is_fullscreen:
            self._normal_parent = self.parentWidget()
            if self._normal_parent and self._normal_parent.layout(): self._normal_index = self._normal_parent.layout().indexOf(self)
            self.setParent(None); self.showFullScreen(); self._is_fullscreen = True; self._bind_hwnd(); self.fullscreen_toggled.emit(True)
        else:
            self.showNormal()
            if self._normal_parent and self._normal_parent.layout(): self._normal_parent.layout().insertWidget(self._normal_index, self)
            self._is_fullscreen = False; self._bind_hwnd(); self.fullscreen_toggled.emit(False)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self._is_fullscreen: self.toggle_fullscreen()
        elif event.key() == Qt.Key_Space: self.toggle_play_pause()
        else: super().keyPressEvent(event)



    def set_video_fx(self, brightness=1.0, contrast=1.0, saturation=1.0):
        self.player.video_set_adjust_int(vlc.VideoAdjustOption.Enable, 1)
        self.player.video_set_adjust_float(vlc.VideoAdjustOption.Brightness, float(brightness))
        self.player.video_set_adjust_float(vlc.VideoAdjustOption.Contrast, float(contrast))
        self.player.video_set_adjust_float(vlc.VideoAdjustOption.Saturation, float(saturation))

    def apply_video_fx(self, brightness, contrast, saturation):
        """Public wrapper so the GUI can apply FX to both embedded players."""
        return self.set_video_fx(brightness, contrast, saturation)

    def set_eq_preset(self, mode):
        self._save_setting('eq_preset', str(mode))
        old_eq = getattr(self, '_eq', None)
        if str(mode) == 'Off':
            # A zeroed filter is still a filter; disable it completely so the
            # unmodified audio path reaches the output.
            try:
                self.player.set_equalizer(None)
            except Exception:
                pass
            self._eq = None
            if old_eq is not None:
                try:
                    old_eq.release()
                except Exception:
                    pass
            return
        eq = vlc.AudioEqualizer()
        if mode == 'Bass 420':
            vals = (8.0, 6.5, 4.0, 1.0, 0.0, 0.0, 1.5, 2.5, 3.0, 3.5)
        elif mode == 'Cinema':
            vals = (5.0, 3.5, 1.0, -1.0, -1.5, 0.0, 2.0, 3.5, 4.5, 5.0)
        elif mode == 'Voice':
            vals = (-2.0, -1.0, 1.0, 3.5, 5.0, 4.5, 2.0, 0.0, -1.0, -2.0)
        else:
            vals = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        for i, v in enumerate(vals[:10]):
            try:
                eq.set_amp_at_index(float(v), i)
            except Exception:
                break
        self.player.set_equalizer(eq)
        # set_equalizer does not retain the object — we must own it, and free
        # the previous one to avoid a native leak on every preset change.
        self._eq = eq
        if old_eq is not None:
            try:
                old_eq.release()
            except Exception:
                pass

def _v6_marker(): pass


