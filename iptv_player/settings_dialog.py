"""Pro Settings, Health and Backup/Restore dialog for GaGGo 420 IPTV Pro.

All values are stored locally via QSettings (org "GaGGo", app "IPTVPro"),
and the media catalog config file.  Credentials never leave the machine.
"""
import os
import shutil
import sqlite3
import zipfile
from datetime import datetime

from PyQt5.QtCore import Qt, QSettings
from PyQt5.QtWidgets import (QDialog, QTabWidget, QWidget, QVBoxLayout, QHBoxLayout,
                             QFormLayout, QLabel, QLineEdit, QPushButton, QComboBox,
                             QSpinBox, QCheckBox, QPlainTextEdit, QFileDialog,
                             QMessageBox, QScrollArea, QFrame, QListWidget)

import error_guard
import theme
import maintenance
import alerts
import remote_security
import credential_vault
try:
    import safe_io
except Exception:  # pragma: no cover - standalone/test use
    safe_io = None
from media_catalog import settings as catalog_settings
from media_catalog import service as catalog_service

ORG, APP = 'GaGGo', 'IPTVPro'
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'iptv.db')
BASE_DIR = os.path.dirname(DB_PATH)
MAX_ZIP_ENTRY = 200 * 1024 * 1024
SQLITE_MAGIC = b'SQLite format 3\x00'
DEFAULT_EPG = 'https://epgshare01.online/epgshare01/epg_ripper_ALL_SOURCES1.xml.gz'
DEFAULTS = dict(catalog_settings.DEFAULTS, tmdb_api_key='', cache_ttl_hours=24, enabled=True)


def _settings():
    return QSettings(ORG, APP)


def _dir_size(path):
    total = 0
    if not os.path.isdir(path):
        return 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def _human(num):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if num < 1024:
            return f'{num:.0f} {unit}'
        num /= 1024.0
    return f'{num:.1f} TB'


class SettingsDialog(QDialog):
    """Tabbed settings with live health metrics and local backup/restore."""

    def __init__(self, main_window):
        super().__init__(main_window)
        self.main = main_window
        self.setWindowTitle('⚙️ GaGGo 420 Pro — Inställningar & Underhåll')
        self.resize(720, 620)
        self.setStyleSheet(main_window.styleSheet())
        self._build_ui()
        self._load_values()

    def focus_restore(self):
        """V16: open the full local backup restore, not the profile import.

        Health Center and the command palette use this single entry point so
        "restore" always means Settings → Underhåll → Återställ backup.
        """
        for index in range(self.tabs.count()):
            if 'Underhåll' in self.tabs.tabText(index):
                self.tabs.setCurrentIndex(index)
                break
        self._restore()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._appearance_tab(), '🎨 Utseende')
        self.tabs.addTab(self._epg_tab(), '📅 EPG')
        self.tabs.addTab(self._catalog_tab(), '🌿 Discover')
        self.tabs.addTab(self._playback_tab(), '▶️ Uppspelning')
        self.tabs.addTab(self._remote_tab(), '📱 Fjärrkontroll')
        self.tabs.addTab(self._alerts_tab(), '🔔 Notiser')
        self.tabs.addTab(self._maintenance_tab(), '🧰 Underhåll')
        root.addWidget(self.tabs, 1)

        bar = QHBoxLayout()
        b_defaults = QPushButton('↺ Återställ standard')
        b_defaults.clicked.connect(self._restore_defaults)
        b_cancel = QPushButton('Avbryt')
        b_cancel.clicked.connect(self.reject)
        b_save = QPushButton('💾 Spara')
        b_save.setObjectName('AmberBtn')
        b_save.clicked.connect(self._save)
        bar.addWidget(b_defaults)
        bar.addStretch(1)
        bar.addWidget(b_cancel)
        bar.addWidget(b_save)
        root.addLayout(bar)

    def _panel(self, title, subtitle=''):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)
        head = QLabel(title)
        head.setObjectName('HeroTitle')
        lay.addWidget(head)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName('SectionTitle')
            sub.setWordWrap(True)
            lay.addWidget(sub)
        return w, lay

    def _appearance_tab(self):
        w, lay = self._panel('🎨 Utseende',
                             'Välj ett färgtema. Ändringen tillämpas direkt när du sparar.')
        form = QFormLayout()
        self.cmb_palette = QComboBox()
        self.cmb_palette.addItems(list(theme.PALETTES.keys()))
        form.addRow('Färgtema:', self.cmb_palette)
        self.chk_translucent = QCheckBox('Använd mjuka skuggor och glaspaneler')
        self.chk_translucent.setChecked(True)
        form.addRow('Effekter:', self.chk_translucent)
        # V8: accessibility controls (same setters used by the ⌘-palette dialog).
        self.spin_font = QSpinBox(); self.spin_font.setRange(80, 150); self.spin_font.setSuffix(' %')
        self.spin_font.setValue(theme.font_scale())
        self.chk_contrast = QCheckBox('Hög kontrast (vit text på svart)')
        self.chk_contrast.setChecked(theme.high_contrast())
        self.chk_motion = QCheckBox('Reducerad rörelse (stäng av animeringar)')
        self.chk_motion.setChecked(theme.reduced_motion())
        form.addRow('Textstorlek:', self.spin_font)
        form.addRow('Läsbarhet:', self.chk_contrast)
        form.addRow('Rörelse:', self.chk_motion)
        lay.addLayout(form)
        hint = QLabel('Tips: tryck Ctrl+T i huvudfönstret för att bläddra bland teman snabbt. '
                      'Ctrl+Shift+K söker överallt.')
        hint.setObjectName('StatusChip')
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addStretch(1)
        return w

    def _epg_tab(self):
        w, lay = self._panel('📅 Elektronisk programguide',
                             'Ange en eller flera publiga XMLTV-källor (kommaseparerade). '
                             'Endast öppna guider används — inga privata strömmar.')
        self.ed_epg = QPlainTextEdit()
        self.ed_epg.setMinimumHeight(90)
        self.ed_epg.setPlaceholderText(DEFAULT_EPG)
        lay.addWidget(QLabel('XMLTV-källor (en per rad eller kommaseparerat):'))
        lay.addWidget(self.ed_epg)
        row = QHBoxLayout()
        b_refresh = QPushButton('↻ Hämta nu')
        b_refresh.clicked.connect(self._refresh_epg)
        row.addWidget(b_refresh)
        row.addStretch(1)
        lay.addLayout(row)
        note = QLabel('Källor sparas lokalt. Miljövariabeln EPG_SOURCES kan också användas.')
        note.setObjectName('StatusChip')
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _catalog_tab(self):
        w, lay = self._panel('🌿 Discover-katalog',
                             'TMDB används ENDAST för metadata, trailers och lagliga '
                             '"var att se"-länkar — aldrig för stream-URL:er.')
        form = QFormLayout()
        self.ed_tmdb = QLineEdit()
        self.ed_tmdb.setEchoMode(QLineEdit.Password)
        self.ed_tmdb.setPlaceholderText('Lämna tomt för att använda TMDB_API_KEY')
        form.addRow('TMDB API-nyckel:', self.ed_tmdb)
        self.ed_region = QLineEdit('SE')
        self.ed_region.setMaximumWidth(80)
        form.addRow('Region (watch providers):', self.ed_region)
        self.spin_ttl = QSpinBox()
        self.spin_ttl.setRange(1, 168)
        self.spin_ttl.setSuffix(' timmar')
        form.addRow('Cache-livslängd:', self.spin_ttl)
        lay.addLayout(form)
        chk = QCheckBox('Aktivera lokal katalog (egna filmer/serier)')
        self.chk_catalog = chk
        form.addRow('Lokal katalog:', chk)
        row = QHBoxLayout()
        b_sources = QPushButton('📂 Öppna Sources…')
        b_sources.clicked.connect(self._open_sources)
        row.addWidget(b_sources)
        row.addStretch(1)
        lay.addLayout(row)
        note = QLabel('Nyckeln sparas i media_catalog.json bredvid appen och skickas aldrig någon annanstans.')
        note.setObjectName('StatusChip')
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _playback_tab(self):
        w, lay = self._panel('▶️ Uppspelning',
                             'VLC-cache och auto-surf. Cacheändringar tillämpas vid nästa start.')
        form = QFormLayout()
        self.spin_cache = QSpinBox()
        self.spin_cache.setRange(0, 10000)
        self.spin_cache.setSingleStep(100)
        self.spin_cache.setSuffix(' ms')
        form.addRow('Nätverkscache (VLC):', self.spin_cache)
        self.chk_surf = QCheckBox('Auto-Surf (rotera kanaler automatiskt)')
        form.addRow('Auto-Surf:', self.chk_surf)
        self.chk_fx = QCheckBox('Aktivera videoeffekter (ljus/kontrast/mättnad)')
        form.addRow('Videoeffekter:', self.chk_fx)
        self.chk_insecure_tls = QCheckBox(
            'Tillåt osäker TLS för äldre boxar (ej rekommenderat)')
        self.chk_insecure_tls.setToolTip(
            'Som standard avvisas strömmar med ogiltigt certifikat. '
            'Aktivera bara för en egen box med självsignerat certifikat.')
        form.addRow('TLS-fallback:', self.chk_insecure_tls)
        lay.addLayout(form)
        lay.addStretch(1)
        return w

    def _remote_tab(self):
        w, lay = self._panel('📱 Fjärrkontroll',
                             'Styr appen från mobilen på samma nätverk.')
        form = QFormLayout()
        self.ed_port = QLineEdit('8420')
        self.ed_port.setMaximumWidth(80)
        self.ed_port.setReadOnly(True)
        form.addRow('Port (fast):', self.ed_port)
        self.ed_remote_url = QLineEdit()
        self.ed_remote_url.setReadOnly(True)
        form.addRow('Adress:', self.ed_remote_url)
        self.le_pin = QLineEdit()
        self.le_pin.setEchoMode(QLineEdit.Password)
        self.le_pin.setPlaceholderText('Valfri PIN för fjärråtkomst')
        form.addRow('PIN:', self.le_pin)
        self.chk_lan = QCheckBox('Tillåt LAN (annars endast localhost)')
        form.addRow('Nätverk:', self.chk_lan)
        lay.addLayout(form)
        row = QHBoxLayout()
        b_api = QPushButton('📖 Öppna API-dokumentation')
        b_api.clicked.connect(self._open_api)
        row.addWidget(b_api)
        row.addStretch(1)
        lay.addLayout(row)
        note = QLabel(
            'V10: servern lyssnar bara på localhost tills "Tillåt LAN" aktiveras '
            '(krävs för mobil på samma nätverk). PIN:en sparas lokalt i QSettings '
            '(GaGGo/IPTVPro) och skyddar nu alla endpoints. Skicka den gärna i '
            'headern X-Gaggo-PIN i stället för i URL:en. Inga externa tjänster används.'
        )
        note.setObjectName('StatusChip')
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _alerts_tab(self):
        w, lay = self._panel('🔔 Smarta notiser',
                             'Lokala regler — inga molntjänster, inga externa anrop.')
        rules = alerts.AlertEngine().rules()
        self.chk_fav_alert = QCheckBox('⭐ Notis när en favoritkanal börjar spela')
        self.chk_fav_alert.setChecked(bool(rules.get('favorite_channels')))
        self.chk_rec_alert = QCheckBox('⏺ Notis när en inspelning är klar')
        self.chk_rec_alert.setChecked(bool(rules.get('recording_done')))
        lay.addWidget(self.chk_fav_alert)
        lay.addWidget(self.chk_rec_alert)
        form = QFormLayout()
        self.spin_cooldown = QSpinBox()
        self.spin_cooldown.setRange(0, 3600)
        self.spin_cooldown.setSuffix(' s')
        self.spin_cooldown.setValue(int(rules.get('cooldown_seconds', 120) or 0))
        form.addRow('Paus mellan lika notiser:', self.spin_cooldown)
        # V6: how early a scheduled recording fires its reminder toast.
        self.spin_reminder = QSpinBox()
        self.spin_reminder.setRange(1, 240)
        self.spin_reminder.setSuffix(' min')
        try:
            self.spin_reminder.setValue(int(_settings().value('reminder_window', 600) or 600) // 60)
        except Exception:
            self.spin_reminder.setValue(10)
        form.addRow('Påminnelse före inspelning:', self.spin_reminder)
        # V7: recording quota + custom accent colour.
        self.spin_rec_quota = QSpinBox()
        self.spin_rec_quota.setRange(1, 500)
        self.spin_rec_quota.setSuffix(' GB')
        try:
            self.spin_rec_quota.setValue(int(float(_settings().value(
                'recording_quota_gb', 20) or 20)))
        except Exception:
            self.spin_rec_quota.setValue(20)
        form.addRow('Inspelningskvot:', self.spin_rec_quota)
        lay.addLayout(form)
        v7row = QHBoxLayout()
        b_accent = QPushButton('🎨 Välj egen accentfärg')
        b_accent.clicked.connect(lambda: self.main._choose_accent()
                                 if hasattr(self.main, '_choose_accent') else None)
        v7row.addWidget(b_accent)
        b_macros = QPushButton('⏺ Makropanel')
        b_macros.clicked.connect(lambda: self.main._manage_macros()
                                 if hasattr(self.main, '_manage_macros') else None)
        v7row.addWidget(b_macros)
        lay.addLayout(v7row)
        if hasattr(self.main, '_manage_auto_rules'):
            b_rules = QPushButton('🤖 Öppna auto-record-regler')
            b_rules.clicked.connect(self.main._manage_auto_rules)
            lay.addWidget(b_rules)

        lay.addWidget(QLabel('🔔 EPG-nyckelord (notis när programtiteln matchar):'))
        kw = QHBoxLayout()
        self.le_keyword = QLineEdit()
        self.le_keyword.setPlaceholderText('t.ex. sport, nyheter, film')
        b_add_kw = QPushButton('+ Lägg till')
        self.lw_keywords = QListWidget()
        self.lw_keywords.setMaximumHeight(130)
        for word in (rules.get('keywords') or []):
            self.lw_keywords.addItem(str(word))

        def add_kw():
            word = self.le_keyword.text().strip().lower()
            if word and not self.lw_keywords.findItems(word, Qt.MatchExactly):
                self.lw_keywords.addItem(word)
            self.le_keyword.clear()

        def del_kw():
            for item in self.lw_keywords.selectedItems():
                self.lw_keywords.takeItem(self.lw_keywords.row(item))

        b_del_kw = QPushButton('🗑 Ta bort')
        b_add_kw.clicked.connect(add_kw)
        self.le_keyword.returnPressed.connect(add_kw)
        b_del_kw.clicked.connect(del_kw)
        kw.addWidget(self.le_keyword, 1)
        kw.addWidget(b_add_kw)
        kw.addWidget(b_del_kw)
        lay.addLayout(kw)
        lay.addWidget(self.lw_keywords)
        note = QLabel('Notiser visas som diskreta toasts i appen. Favoritnotiser '
                      'kräver att kanalen är ⭐-markerad (Ctrl+0).')
        note.setObjectName('StatusChip')
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _maintenance_tab(self):
        w, lay = self._panel('🧰 Underhåll & Hälsa',
                             'Se lokal datastorlek, kontrollera databasen och ta backups.')
        self.lbl_health = QLabel('')
        self.lbl_health.setWordWrap(True)
        self.lbl_health.setObjectName('SectionTitle')
        lay.addWidget(self.lbl_health)
        self.lbl_score = QLabel('')
        self.lbl_score.setObjectName('StatusChip')
        self._refresh_health_score()
        lay.addWidget(self.lbl_score)

        hb = QHBoxLayout()
        b_scan = QPushButton('↻ Uppdatera siffror')
        b_scan.clicked.connect(self._refresh_health)
        b_integrity = QPushButton('🔍 DB-integritet')
        b_integrity.clicked.connect(self._check_integrity)
        hb.addWidget(b_scan)
        hb.addWidget(b_integrity)
        hb.addStretch(1)
        lay.addLayout(hb)

        hb2 = QHBoxLayout()
        b_dedup = QPushButton('🧹 Ta bort dubbletter')
        b_dedup.clicked.connect(self._dedup_channels)
        b_crash = QPushButton('🐞 Visa crash-logg')
        b_crash.clicked.connect(self._show_crash_log)
        b_diag = QPushButton('📄 Diagnostik (redigerad)')
        b_diag.clicked.connect(self._export_diagnostics)
        hb2.addWidget(b_dedup)
        hb2.addWidget(b_crash)
        hb2.addWidget(b_diag)
        hb2.addStretch(1)
        lay.addLayout(hb2)

        hb3 = QHBoxLayout()
        b_vacuum = QPushButton('🧹 VACUUM + rotation')
        b_vacuum.clicked.connect(self._run_maintenance)
        b_profile_out = QPushButton('📦 Exportera profil')
        b_profile_out.clicked.connect(self._export_profile)
        b_profile_in = QPushButton('📥 Importera profilpaket (favoriter/historik)')
        b_profile_in.clicked.connect(self._import_profile)
        hb3.addWidget(b_vacuum); hb3.addWidget(b_profile_out); hb3.addWidget(b_profile_in)
        hb3.addStretch(1)
        lay.addLayout(hb3)

        # V13: two more local-first surfaces, reachable from Settings as well
        # as from the command palette / keyboard shortcuts.
        hb4 = QHBoxLayout()
        for label, name in (('🧰 Cleanup Console', '_show_cleanup_console'),
                            ('🎬 Scene Studio', '_manage_scenes'),
                            ('🕘 Session Timeline', '_show_undo_history'),
                            ('🔎 Playlist Lens', '_show_playlist_lens')):
            button = QPushButton(label)
            button.clicked.connect(
                lambda *_ , n=name: getattr(self.main, n, lambda: None)())
            hb4.addWidget(button)
        hb4.addStretch(1)
        lay.addLayout(hb4)

        clean = QLabel('Rensa lokala data:')
        clean.setObjectName('SectionTitle')
        lay.addWidget(clean)
        cb = QHBoxLayout()
        for label, slot in (('🖼 Poster-cache', self._clear_posters),
                            ('🚫 Blockerade URL:er', self._clear_blocked),
                            ('👁 Historik', self._clear_history)):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            cb.addWidget(btn)
        lay.addLayout(cb)

        backup = QLabel('Backup & Restore:')
        backup.setObjectName('SectionTitle')
        lay.addWidget(backup)
        bb = QHBoxLayout()
        b_backup = QPushButton('📦 Skapa backup…')
        b_backup.setObjectName('AmberBtn')
        b_backup.clicked.connect(self._backup)
        b_restore = QPushButton('📥 Återställ backup…')
        b_restore.clicked.connect(self._restore)
        bb.addWidget(b_backup)
        bb.addWidget(b_restore)
        bb.addStretch(1)
        lay.addLayout(bb)
        note = QLabel('Backup innehåller iptv.db och lokal config (media_catalog.json). '
                      'Inga lösenord eller nycklar skickas någonstans.')
        note.setObjectName('StatusChip')
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    # --------------------------------------------------------------- secrets
    def _default_keys(self):
        return ('palette', 'soft_effects', 'epg_sources', 'watch_region',
                'vlc_cache_ms', 'auto_surf', 'video_fx', 'catalog_enabled',
                'remote_pin', 'remote_allow_lan', 'reminder_window',
                'ui_font_scale', 'high_contrast', 'reduced_motion',
                'custom_accent')

    def _settings_snapshot(self):
        """V16: capture QSettings + vault PIN for an undoable defaults reset.

        The PIN is kept only in this in-process closure and is restored via
        the encrypted vault — never written to QSettings or logged.
        """
        settings = _settings()
        snapshot = {'keys': {}, 'pin': ''}
        # V22: remote_pin has its own encrypted snapshot field. Copying it into
        # the generic QSettings map could write it back in cleartext if the
        # vault restore later fails.
        for key in self._default_keys():
            if key == 'remote_pin':
                continue
            if settings.contains(key):
                snapshot['keys'][key] = settings.value(key)
        try:
            snapshot['pin'] = self._load_pin()
        except Exception:
            snapshot['pin'] = ''
        return snapshot

    def _restore_settings_snapshot(self, snapshot):
        """Undo a defaults reset, including the encrypted PIN."""
        data = dict(snapshot or {})
        settings = _settings()
        for key, value in dict(data.get('keys') or {}).items():
            if key == 'remote_pin':
                continue
            settings.setValue(key, value)
        settings.sync()
        # B20: an undo is a write. Report failure when any part of it fails
        # instead of letting UndoManager pop a half-restored snapshot.
        if settings.status() != QSettings.NoError:
            self._load_values()
            return False
        try:
            pin = str(data.get('pin') or '')
            vpath = credential_vault.vault_path()
            if pin:
                restored = bool(credential_vault.write_secret(
                    vpath, 'remote_pin', pin, 'remote_pin'))
            else:
                restored = bool(credential_vault.delete_secret(
                    vpath, 'remote_pin', 'remote_pin'))
            if not restored:
                return False
            import remote_server
            remote_server.reset_pin_vault_failure()
        except Exception:
            return False
        self._load_values()
        return True

    def _load_pin(self):
        """V16: vault-only PIN read. Never display or reuse a plaintext PIN."""
        try:
            value, state = credential_vault.read_secret_state(
                credential_vault.vault_path(), 'remote_pin', 'remote_pin')
            if state in ('ok', 'migrated'):
                return value
            if state == 'failed':
                return ''
        except Exception:
            pass
        # Legacy plaintext is migrated only into the encrypted vault. When
        # that is impossible the field stays empty and the server stays
        # fail-closed until the user sets a fresh PIN locally.
        legacy = str(_settings().value('remote_pin', '') or '')
        if legacy and credential_vault.available():
            try:
                if credential_vault.write_secret(
                        credential_vault.vault_path(), 'remote_pin', legacy,
                        'remote_pin'):
                    _settings().remove('remote_pin')
                    return legacy
            except Exception:
                pass
        return ''

    def _save_pin(self, pin):
        """V16: vault-only PIN write. Returns truthfully, never plaintext."""
        # A previously corrupt vault must not keep the remote server in its
        # fail-closed state after the user sets a fresh PIN in this session.
        try:
            import remote_server
            remote_server.reset_pin_vault_failure()
        except Exception:
            pass
        pin = str(pin or '').strip()
        try:
            vpath = credential_vault.vault_path()
            if not pin:
                # Clearing a PIN is allowed even without DPAPI: removing a
                # token needs no encryption and intentionally means no-auth.
                ok = credential_vault.delete_secret(
                    vpath, 'remote_pin', 'remote_pin')
                _settings().remove('remote_pin')
                return bool(ok)
            if credential_vault.write_secret(
                    vpath, 'remote_pin', pin, 'remote_pin'):
                _settings().remove('remote_pin')
                return True
        except Exception:
            pass
        return False

    # --------------------------------------------------------------- values
    def _load_values(self):
        s = _settings()
        palette = str(s.value('palette', '') or theme.active_palette_name())
        idx = self.cmb_palette.findText(palette)
        if idx >= 0:
            self.cmb_palette.setCurrentIndex(idx)
        self.chk_translucent.setChecked(bool(s.value('soft_effects', True)))

        sources = str(s.value('epg_sources', '') or '').strip()
        self.ed_epg.setPlainText(sources or DEFAULT_EPG)

        cfg = catalog_settings.load()
        self.ed_tmdb.setText(str(catalog_settings.tmdb_api_key(cfg) or ''))
        self.ed_region.setText(str(s.value('watch_region', 'SE') or 'SE'))
        self.spin_ttl.setValue(int(cfg.get('cache_ttl_hours', 6) or 6))
        self.chk_catalog.setChecked(bool(cfg.get('enabled', False) or s.value('catalog_enabled', False)))

        self.spin_cache.setValue(int(s.value('vlc_cache_ms', 1500) or 1500))
        self.chk_surf.setChecked(bool(s.value('auto_surf', False)))
        self.chk_fx.setChecked(bool(s.value('video_fx', True)))
        self.chk_insecure_tls.setChecked(bool(s.value('allow_insecure_tls', False)))

        try:
            url = getattr(self.main, 'remote_url', '') or 'http://<denna-dator>:8420'
        except Exception:
            url = 'http://<denna-dator>:8420'
        self.ed_remote_url.setText(str(url))
        self._old_pin = self._load_pin()
        self.le_pin.setText(self._old_pin)
        self.chk_lan.setChecked(bool(s.value('remote_allow_lan', False)))
        self.spin_font.setValue(theme.font_scale())
        self.chk_contrast.setChecked(theme.high_contrast())
        self.chk_motion.setChecked(theme.reduced_motion())
        self._refresh_health()

    def _persist_epg_sources(self):
        """V12 A6: 'Hämta nu' must use what the user actually edited."""
        sources = ','.join(
            part.strip() for part in self.ed_epg.toPlainText().replace('\n', ',').split(',')
            if part.strip()
        )
        _settings().setValue('epg_sources', sources)
        _settings().sync()
        return sources

    def _save(self):
        s = _settings()
        s.setValue('palette', self.cmb_palette.currentText())
        s.setValue('soft_effects', self.chk_translucent.isChecked())
        sources = self._persist_epg_sources()
        # Providers read watch_region from QSettings; the main window reads auto_surf at startup.
        s.setValue('watch_region', self.ed_region.text().strip() or 'SE')
        s.setValue('vlc_cache_ms', self.spin_cache.value())
        s.setValue('auto_surf', self.chk_surf.isChecked())
        s.setValue('video_fx', self.chk_fx.isChecked())
        s.setValue('allow_insecure_tls', self.chk_insecure_tls.isChecked())
        new_pin = self.le_pin.text().strip()
        # V8: changing the PIN clears any stale failed-attempt lockout so a
        # legitimate user is never locked out by an old attempt ledger.
        if new_pin != getattr(self, '_old_pin', ''):
            try:
                remote_security.reset()
            except Exception:
                pass
        pin_saved = self._save_pin(new_pin)
        s.setValue('remote_allow_lan', self.chk_lan.isChecked())
        s.setValue('reminder_window', int(self.spin_reminder.value()) * 60)
        s.setValue('recording_quota_gb', int(self.spin_rec_quota.value()))
        theme.set_font_scale(self.spin_font.value())
        theme.set_high_contrast(self.chk_contrast.isChecked())
        theme.set_reduced_motion(self.chk_motion.isChecked())

        cfg = catalog_settings.load()
        cfg['cache_ttl_hours'] = self.spin_ttl.value()
        cfg['enabled'] = self.chk_catalog.isChecked()
        catalog_settings.save(cfg)
        # V11: the key goes to the local encrypted vault, never to this JSON.
        catalog_settings.set_tmdb_key(self.ed_tmdb.text().strip())

        # V4: persist smart-alert rules and refresh the live engine.
        engine = getattr(self.main, 'alerts', None) or alerts.AlertEngine()
        engine.set_rule('favorite_channels', self.chk_fav_alert.isChecked())
        engine.set_rule('recording_done', self.chk_rec_alert.isChecked())
        engine.set_rule('cooldown_seconds', int(self.spin_cooldown.value()))
        engine.set_rule('keywords', [
            self.lw_keywords.item(i).text() for i in range(self.lw_keywords.count())
        ])
        if getattr(self.main, 'alerts', None) is not None:
            self.main.alerts.set_favorites([
                c.get('name', '') for c in self.main._favorite_channels()
            ])

        # Apply palette live without restarting.
        theme.set_palette(self.cmb_palette.currentText())
        if hasattr(self.main, '_apply_theme'):
            self.main._apply_theme(self.cmb_palette.currentText())
        if hasattr(self.main, 'surf_check'):
            self.main.surf_check.setChecked(self.chk_surf.isChecked())
        if hasattr(self.main, '_notify'):
            if pin_saved:
                self.main._notify('Inställningar sparade · tema uppdaterat', 'ok')
            else:
                self.main._notify(
                    'Inställningar sparade, men PIN:en kunde inte krypteras lokalt. '
                    'Fjärrkontrollen förblir spärrad tills en ny PIN sparas.', 'warn')
        s.sync()
        self.accept()

    def _restore_defaults(self):
        if QMessageBox.question(self, 'Återställ', 'Återställ alla inställningar till standard?',
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        snapshot = self._settings_snapshot()
        s = _settings()
        for key in self._default_keys():
            s.remove(key)
        s.sync()
        # V16: the PIN lived in the encrypted vault, not only in QSettings.
        # Clearing the UI without deleting the secret left the remote guarded
        # by a PIN the user believed was gone.
        try:
            credential_vault.delete_secret(
                credential_vault.vault_path(), 'remote_pin', 'remote_pin')
        except Exception:
            pass
        try:
            import remote_server
            remote_server.reset_pin_vault_failure()
        except Exception:
            pass
        try:
            self.main._push_undo(
                'återställ inställningar',
                lambda data=snapshot: self._restore_settings_snapshot(data))
        except Exception:
            pass
        # V9: reset the live theme too — otherwise _save() writes the old
        # accessibility values straight back on the next save.
        theme.set_font_scale(100)
        theme.set_high_contrast(False)
        theme.set_reduced_motion(False)
        try:
            theme.set_custom_accent('')
        except Exception:
            pass

        self.cmb_palette.setCurrentIndex(0)
        self.chk_translucent.setChecked(True)
        self.ed_epg.setPlainText(DEFAULT_EPG)
        self.ed_tmdb.setText(DEFAULTS['tmdb_api_key'])
        self.ed_region.setText('SE')
        self.spin_ttl.setValue(DEFAULTS['cache_ttl_hours'])
        self.chk_catalog.setChecked(DEFAULTS['enabled'])
        self.spin_cache.setValue(1500)
        self.chk_surf.setChecked(False)
        self.chk_fx.setChecked(True)
        self.le_pin.setText('')
        self.chk_lan.setChecked(False)
        self.chk_fav_alert.setChecked(True)
        self.chk_rec_alert.setChecked(True)
        self.spin_cooldown.setValue(120)
        self.spin_reminder.setValue(10)
        self.spin_rec_quota.setValue(20)
        self.spin_font.setValue(100)
        self.chk_contrast.setChecked(False)
        self.chk_motion.setChecked(False)
        self.lw_keywords.clear()

        catalog_settings.save(DEFAULTS)
        if hasattr(self.main, '_notify'):
            self.main._notify('Standardinställningar laddade', 'info')
        QMessageBox.information(
            self, 'Återställ',
            'Standardinställningar är laddade i dialogrutan. '
            'Klicka 💾 Spara för att spara dem.'
        )

    # --------------------------------------------------------------- actions
    def _refresh_epg(self):
        # V12 A6: persist the edited source list *before* starting the sync,
        # without closing the settings dialog.
        try:
            self._persist_epg_sources()
        except Exception:
            pass
        if hasattr(self.main, '_refresh_epg_manual'):
            self.main._refresh_epg_manual()
            if hasattr(self.main, '_notify'):
                self.main._notify('EPG-uppdatering startad i bakgrunden', 'info')

    def _open_sources(self):
        if hasattr(self.main, '_open_sources_dialog'):
            self.main._open_sources_dialog()

    def _open_api(self):
        from PyQt5.QtGui import QDesktopServices
        from PyQt5.QtCore import QUrl
        url = getattr(self.main, 'remote_url', '') or 'http://127.0.0.1:8420'
        QDesktopServices.openUrl(QUrl(f'{url}/api'))

    def _refresh_health(self):
        poster_dir = os.path.join(BASE_DIR, 'media_cache', 'posters')
        rec_dir = os.path.join(os.path.expanduser('~'), 'Videos', 'IPTV_Recordings')
        snap_dir = os.path.join(os.path.expanduser('~'), 'Pictures', 'IPTV_Snapshots')
        db_size = os.path.getsize(DB_PATH) if os.path.isfile(DB_PATH) else 0
        blocks = 0
        conn = None
        try:
            conn = sqlite3.connect(DB_PATH, timeout=30.0)
            blocks = conn.execute('SELECT COUNT(*) FROM dead_urls').fetchone()[0]
        except sqlite3.Error:
            pass
        finally:
            if conn is not None:
                conn.close()
        self.lbl_health.setText(
            f'📊 Databas: {_human(db_size)}   •   🖼 Poster-cache: {_human(_dir_size(poster_dir))}\n'
            f'🎥 Inspelningar: {_human(_dir_size(rec_dir))}   •   📷 Bilder: {_human(_dir_size(snap_dir))}\n'
            f'🚫 Blockerade URL:er: {blocks}'
        )
        self._refresh_health_score()

    def _refresh_health_score(self):
        score, issues = maintenance.health_score(DB_PATH)
        bar = '🟩' * (score // 10) + '⬛' * (10 - score // 10)
        text = f'🩺 Hälsopoäng: {score}/100 {bar}'
        if issues:
            text += '\n' + '   •   '.join(f'{a}: {b}' for a, b, _ in issues[:3])
        self.lbl_score.setText(text)

    def _run_maintenance(self):
        if maintenance.vacuum(DB_PATH):
            removed = maintenance.rotate_backups()
            QMessageBox.information(
                self, 'Underhåll',
                f'✅ VACUUM klart. {len(removed)} gamla backupar rensade.')
            self._refresh_health()
        else:
            QMessageBox.warning(self, 'Underhåll', 'VACUUM misslyckades.')

    def _export_profile(self):
        path, _ = QFileDialog.getSaveFileName(
            self, 'Exportera profilpaket', 'gaggo420_profile.zip', 'ZIP (*.zip)')
        if not path:
            return
        written = maintenance.export_profile(path, DB_PATH)
        QMessageBox.information(self, 'Profilpaket',
                                f'📦 Exporterat: {len(written)} filer.' if written
                                else '⚠️ Kunde inte skapa profilpaketet.')

    def _import_profile(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Importera profilpaket', '', 'ZIP (*.zip)')
        if not path:
            return
        ok = QMessageBox.question(self, 'Importera profilpaket',
                                  'Slå samman favoriter och historik?',
                                  QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ok != QMessageBox.Yes:
            return
        snapshot = maintenance.snapshot_profile_state(DB_PATH)
        counts = maintenance.import_profile(path, DB_PATH)
        if snapshot and hasattr(self.main, '_push_undo'):
            self.main._push_undo(
                'importera profilpaket',
                lambda s=snapshot: maintenance.restore_profile_snapshot(s, DB_PATH))
        QMessageBox.information(
            self, 'Profilpaket',
            f'📦 Importerat: {counts["favorites"]} favoriter, '
            f'{counts["history"]} historikposter'
            + (' — Ctrl+Z ångrar.' if snapshot else '.'))

    def _check_integrity(self):
        conn = None
        try:
            conn = sqlite3.connect(DB_PATH, timeout=30.0)
            result = conn.execute('PRAGMA integrity_check').fetchone()[0]
            ok = str(result).lower() == 'ok'
        except sqlite3.Error as exc:
            QMessageBox.warning(self, 'DB-integritet',
                                f'Kunde inte kontrollera: {safe_io.redact(exc) if safe_io else str(exc)}')
            return
        finally:
            if conn is not None:
                conn.close()
        QMessageBox.information(self, 'DB-integritet',
                                '✅ Databasen är frisk.' if ok else f'⚠️ {result}',
                                QMessageBox.Ok)

    def _dedup_channels(self):
        if QMessageBox.question(
            self, 'Ta bort dubbletter',
            'Ta bort kanaler med identiskt namn (versalskänsligt) och URL?\n'
            'Kanalen med lägst id behålls.',
            QMessageBox.Yes | QMessageBox.No
        ) != QMessageBox.Yes:
            return
        duplicate_sql = '''
            SELECT dupe.id FROM channels dupe
            JOIN channels keep
              ON keep.id < dupe.id
             AND lower(keep.name) = lower(dupe.name)
             AND keep.url = dupe.url
        '''
        conn = None
        removed_rows, columns = [], []
        try:
            conn = sqlite3.connect(DB_PATH, timeout=30.0)
            conn.row_factory = sqlite3.Row
            removed_rows = [dict(row) for row in conn.execute(
                'SELECT * FROM channels WHERE id IN (' + duplicate_sql + ')')]
            columns = list(removed_rows[0].keys()) if removed_rows else []
            cur = conn.execute('DELETE FROM channels WHERE id IN (' + duplicate_sql + ')')
            removed = cur.rowcount
            conn.commit()
        except sqlite3.Error as exc:
            QMessageBox.warning(self, 'Dubbletter',
                                f'Kunde inte ta bort dubbletter: {safe_io.redact(exc) if safe_io else str(exc)}')
            return
        finally:
            if conn is not None:
                conn.close()
        if removed_rows and hasattr(self.main, '_push_undo'):
            marks = ', '.join('?' for _ in columns)
            sql = f'INSERT INTO channels ({", ".join(columns)}) VALUES ({marks})'

            def restore(rows=removed_rows, cols=columns, statement=sql):
                conn2 = sqlite3.connect(DB_PATH, timeout=30.0)
                try:
                    conn2.executemany(
                        statement, [tuple(row.get(key) for key in cols) for row in rows])
                    conn2.commit()
                finally:
                    conn2.close()
                self._refresh_health()

            self.main._push_undo(f'radera {len(removed_rows)} dubbletter', restore)
        QMessageBox.information(
            self, 'Dubbletter',
            f'{removed} dubblettkanal(er) togs bort.'
            + (' Ctrl+Z ångrar.' if removed_rows else ''))
        self._refresh_health()

    def _show_crash_log(self):
        text = error_guard.recent(80).strip()
        if not text:
            QMessageBox.information(self, 'Crash-logg', 'Inga crash-loggar — allt är grönt!')
            return
        box = QMessageBox(self)
        box.setWindowTitle('🐞 Crash-logg (lokalt)')
        box.setText('Senaste 80 raderna av crash-loggen (skickas ingenstans):')
        box.setDetailedText(text)
        box.exec_()

    def _export_diagnostics(self):
        """V9: one read-only, redacted report in the local backups folder."""
        try:
            import diagnostics
            path = diagnostics.export()
        except Exception as exc:
            QMessageBox.warning(self, 'Diagnostik',
                                f'Kunde inte skapa rapport: {safe_io.redact(exc) if safe_io else str(exc)}')
            return
        if not path:
            QMessageBox.warning(self, 'Diagnostik', 'Kunde inte skriva rapportfilen.')
            return
        QMessageBox.information(
            self, '📄 Diagnostik klar',
            f'Rapport sparad lokalt:\n{path}\n\n'
            'Lösenord, API-nycklar och konton ingår aldrig.')

    def _clear_posters(self):
        poster_dir = os.path.join(BASE_DIR, 'media_cache', 'posters')
        if not os.path.isdir(poster_dir):
            if hasattr(self.main, '_notify'):
                self.main._notify('Ingen poster-cache att rensa', 'info')
            return
        if QMessageBox.question(self, 'Rensa', 'Radera alla cachade affischer?',
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        trash_dir = poster_dir + '.trash_' + datetime.now().strftime('%Y%m%d_%H%M%S')
        try:
            os.rename(poster_dir, trash_dir)
            os.makedirs(poster_dir, exist_ok=True)
        except OSError as exc:
            if hasattr(self.main, '_notify'):
                self.main._notify(
                    f'Kunde inte rensa poster-cachen: {safe_io.redact(exc) if safe_io else str(exc)}',
                    'warn')
            return
        if hasattr(self.main, '_push_undo'):
            def restore(trashed=trash_dir, live=poster_dir):
                shutil.rmtree(live, ignore_errors=True)
                os.rename(trashed, live)
                self._refresh_health()
            self.main._push_undo('rensa poster-cache', restore)
        self._refresh_health()
        if hasattr(self.main, '_notify'):
            self.main._notify('Poster-cache rensad — Ctrl+Z ångrar', 'ok')

    def _clear_blocked(self):
        if QMessageBox.question(self, 'Rensa', 'Rensa listan över blockerade URL:er?',
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        conn = None
        blocked = []
        try:
            conn = sqlite3.connect(DB_PATH, timeout=30.0)
            blocked = [row[0] for row in conn.execute('SELECT url FROM dead_urls')]
            conn.execute('DELETE FROM dead_urls')
            conn.commit()
            if hasattr(self.main, '_notify'):
                self.main._notify(f'{len(blocked)} blockerade URL:er rensade', 'ok')
        except sqlite3.Error as exc:
            if hasattr(self.main, '_notify'):
                self.main._notify(
                    f'Kunde inte rensa: {safe_io.redact(exc) if safe_io else str(exc)}',
                    'error')
        finally:
            if conn is not None:
                conn.close()
        if blocked and hasattr(self.main, '_push_undo'):
            def restore(urls=blocked):
                conn2 = sqlite3.connect(DB_PATH, timeout=30.0)
                try:
                    conn2.executemany('INSERT OR IGNORE INTO dead_urls (url) VALUES (?)',
                                      [(url,) for url in urls])
                    conn2.commit()
                finally:
                    conn2.close()
                self._refresh_health()
            self.main._push_undo('rensa blockerade URL:er', restore)
        self._refresh_health()

    def _clear_history(self):
        if QMessageBox.question(self, 'Rensa', 'Radera all tittarhistorik?',
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        if hasattr(self.main, '_clear_history'):
            self.main._clear_history()
        self._refresh_health()

    def _backup_paths(self):
        return [
            DB_PATH,
            os.path.join(BASE_DIR, 'media_catalog.json'),
        ]

    def _backup(self):
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        dest, _ = QFileDialog.getSaveFileName(
            self, 'Spara backup', f'gaggo420_backup_{stamp}.zip', 'Zip-filer (*.zip)')
        if not dest:
            return
        import tempfile
        src_db = dst_db = None
        tmp_zip = dest + '.tmp'
        try:
            # V10: never zip a live WAL file. SQLite's online backup API gives
            # a consistent snapshot even while the app and remote server read.
            if os.path.isfile(DB_PATH):
                src_db = sqlite3.connect(DB_PATH, timeout=30.0)
                dst_db = sqlite3.connect(':memory:')
                src_db.backup(dst_db)
                check = dst_db.execute('PRAGMA quick_check').fetchone()
                if not check or str(check[0]).lower() != 'ok':
                    raise sqlite3.DatabaseError('quick_check misslyckades')
                snapshot = os.path.join(os.path.dirname(dest), '.gaggo_snapshot.db')
                with sqlite3.connect(snapshot) as out:
                    dst_db.backup(out)
            else:
                snapshot = ''
            with zipfile.ZipFile(tmp_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
                if snapshot and os.path.isfile(snapshot):
                    zf.write(snapshot, arcname=os.path.basename(DB_PATH))
                for path in self._backup_paths():
                    if path != DB_PATH and os.path.isfile(path):
                        zf.write(path, arcname=os.path.basename(path))
            # Verify the archive before publishing it.
            with zipfile.ZipFile(tmp_zip) as check_zip:
                if check_zip.testzip() is not None:
                    raise zipfile.BadZipFile('ZIP-filen är skadad')
            os.replace(tmp_zip, dest)
            if hasattr(self.main, '_notify'):
                self.main._notify(f'Backup verifierad: {os.path.basename(dest)}', 'ok')
        except (sqlite3.Error, OSError, zipfile.BadZipFile) as exc:
            QMessageBox.warning(self, 'Backup',
                                f'Kunde inte skapa backup: {safe_io.redact(exc) if safe_io else str(exc)}')
        finally:
            for conn in (src_db, dst_db):
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
            for leftover in (tmp_zip, os.path.join(os.path.dirname(dest), '.gaggo_snapshot.db')):
                try:
                    if os.path.exists(leftover):
                        os.remove(leftover)
                except OSError:
                    pass

    def _restore(self):
        src, _ = QFileDialog.getOpenFileName(self, 'Välj backup', '', 'Zip-filer (*.zip)')
        if not src:
            return
        if QMessageBox.question(
            self, 'Återställ',
            'Återställ databas och config från denna backup?\n'
            'Nuvarande data ersätts. Starta om appen efteråt.',
            QMessageBox.Yes | QMessageBox.No
        ) != QMessageBox.Yes:
            return
        import tempfile
        db_name = os.path.basename(DB_PATH)
        expected = {os.path.basename(p) for p in self._backup_paths()}
        staging = tempfile.mkdtemp(prefix='gaggo_restore_', dir=BASE_DIR)
        installed = []            # destination paths actually replaced
        rollback_copies = {}      # destination path -> byte-preserving copy
        keep_staging = False      # True only if a rollback could not finish
        rollback_ok = True        # V16: never claim a rollback we did not finish
        db = None
        try:
            # V10: unpack and validate EVERYTHING before replacing a single
            # live file. The old loop could install the DB, then fail on config.
            if safe_io:
                names = set(safe_io.safe_member_names(src))
                extracted = safe_io.safe_extract(src, staging, members=expected,
                                                 max_bytes=MAX_ZIP_ENTRY * 2)
            else:
                with zipfile.ZipFile(src) as zf:
                    names = set(zf.namelist())
                    extracted = []
                    for name in expected & names:
                        with zf.open(name) as fh:
                            data = fh.read(MAX_ZIP_ENTRY + 1)
                        if len(data) > MAX_ZIP_ENTRY:
                            raise OSError(f'{name} är för stor')
                        with open(os.path.join(staging, name), 'wb') as out:
                            out.write(data)
                        extracted.append(name)
            if db_name not in names or db_name not in extracted:
                raise OSError('Backupen saknar iptv.db — ingenting ändrades')
            staged_db = os.path.join(staging, db_name)
            with open(staged_db, 'rb') as fh:
                if not fh.read(16).startswith(SQLITE_MAGIC):
                    raise OSError('Felaktig SQLite-databas i backupen')
            check = sqlite3.connect(staged_db)
            try:
                row = check.execute('PRAGMA quick_check').fetchone()
                if not row or str(row[0]).lower() != 'ok':
                    raise OSError('Databasen i backupen är skadad')
            finally:
                check.close()
            # V15: only the install phase is transactional. Everything above
            # is validation, so a bad ZIP can never touch a live file.
            try:
                import database
                # Capture the shared instance BEFORE close(); close() drops it
                # from the registry and reopen() must be called on this object.
                db = database.get_database(DB_PATH)
                # Close the app's shared connection so no writer can replay WAL
                # frames over the file we are about to install. Closing also
                # checkpoints the WAL, so the copies below are consistent.
                db.close()
                # Snapshot every existing destination into staging/rollback
                # before the first replace (byte-preserving copy2).
                rollback = os.path.join(staging, 'rollback')
                os.makedirs(rollback, exist_ok=True)
                for path in self._backup_paths():
                    if os.path.isfile(path):
                        copy = os.path.join(rollback, os.path.basename(path))
                        shutil.copy2(path, copy)
                        rollback_copies[path] = copy
                for path in self._backup_paths():
                    name = os.path.basename(path)
                    if name in extracted:
                        os.replace(os.path.join(staging, name), path)
                        installed.append(path)
                for suffix in ('-wal', '-shm'):
                    stale = DB_PATH + suffix
                    if os.path.exists(stale):
                        os.remove(stale)
                # Post-check: the app's connection must work against the
                # restored DB, otherwise treat the whole install as failed.
                db.reopen()
            except Exception as exc:
                # Undo every destination that was actually replaced. If there
                # was no original file, remove the file we just installed.
                rollback_ok = True
                for dest in installed:
                    copy = rollback_copies.get(dest)
                    if copy and os.path.isfile(copy):
                        try:
                            os.replace(copy, dest)
                        except OSError:
                            rollback_ok = False
                    else:
                        try:
                            if os.path.exists(dest):
                                os.remove(dest)
                        except OSError:
                            rollback_ok = False
                # Drop the restored DB's WAL/SHM; reopen() recreates them.
                for suffix in ('-wal', '-shm'):
                    stale = DB_PATH + suffix
                    try:
                        if os.path.exists(stale):
                            os.remove(stale)
                    except OSError:
                        rollback_ok = False
                if db is not None:
                    try:
                        db.reopen()
                    except Exception:
                        rollback_ok = False
                keep_staging = not rollback_ok
                reason = safe_io.redact(exc) if safe_io else str(exc)
                message = (
                    'Kunde inte återställa — ändringarna rullades tillbaka: '
                    + reason if rollback_ok else
                    'Kunde inte återställa OCH rollbacken kunde inte slutföras. '
                    'Originalen finns kvar för manuell återställning i: '
                    + safe_io.redact(staging) + '\nFel: ' + reason)
                QMessageBox.warning(self, 'Återställ', message)
                return
            if hasattr(self.main, '_notify'):
                self.main._notify(
                    'Backup verifierad och återställd — '
                    'starta om appen för att ladda om all state', 'ok')
            self._refresh_health()
        except (sqlite3.Error, OSError, zipfile.BadZipFile) as exc:
            QMessageBox.warning(
                self, 'Återställ',
                f'Kunde inte återställa: {safe_io.redact(exc) if safe_io else str(exc)}')
        finally:
            # Keep staging/rollback only when a rollback did not complete, so
            # the user can still recover the originals manually.
            if not keep_staging:
                shutil.rmtree(staging, ignore_errors=True)
