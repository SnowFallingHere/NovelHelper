"""
NovelHelper 主窗口类
基于 qfluentwidgets.FluentWindow —— 侧边栏导航 + 无边框窗口
"""
import logging
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QMessageBox
)
from PyQt5.QtCore import Qt, QTimer, QSettings, QPoint, QRect
from PyQt5.QtGui import QColor

from qfluentwidgets import (
    FluentWindow, FluentTitleBar, NavigationItemPosition,
    FluentIcon as FIF, Theme, setTheme, setThemeColor
)

from .core.config_manager import ConfigManager
from .core.language_manager import language_manager
from .core.file_manager import file_manager
from .core.theme_manager import theme_manager

from .tabs.base_tab import BaseTab, initialize_tab_if_needed
from .tabs.create_tab import CreateTab
from .tabs.summary_tab import SummaryTab
from .tabs.monitor_tab import MonitorTab
from .tabs.keyword_tab import KeywordTab
from .tabs.faction_tab import FactionTab
from .tabs.frequency_tab import FrequencyTab
from .tabs.config_tab import ConfigTab
from .tabs.help_tab import HelpTab
from .tabs.stats_tab import StatsTab

from .core.animation_manager import HoverBounceEffect
from .ui.style_theme import apply_global_stylesheet
from .ui.style_theme import _is_dark as theme_is_dark

logger = logging.getLogger(__name__)


class NovelHelper(FluentWindow):
    """NovelHelper 主窗口 — FluentWindow 提供侧边栏导航 + 无边框"""

    def __init__(self):
        self.settings = QSettings("NovelHelper", "NovelHelper")
        self.load_config_values()
        self._geometry_restored = False

        theme_name = ConfigManager.get('UI', 'theme', fallback='fluent')
        theme_manager.set_theme(theme_name)

        super().__init__()

        self.setMinimumSize(self.min_width, self.min_height)

        self._geom_save_timer = QTimer(self)
        self._geom_save_timer.setSingleShot(True)
        self._geom_save_timer.setInterval(300)
        self._geom_save_timer.timeout.connect(self._save_window_geometry_now)

        self._tab_instances = {}
        self._init_queue = []
        # routeKey -> (nav_widget, lang_key)，语言切换时更新文字
        self._nav_item_texts = {}
        self._nav_header_texts = []

        self.setTitleBar(FluentTitleBar(self))
        self.titleBar.setTitle(language_manager.tr("app_title"))
        self.titleBar.minBtn.clicked.disconnect()
        self.titleBar.minBtn.clicked.connect(self.showMinimized)
        self.titleBar.closeBtn.clicked.disconnect()
        self.titleBar.closeBtn.clicked.connect(self.close)

        self._build_content()
        self._sync_qfluent_theme()

        self.stackedWidget.currentChanged.connect(self._on_page_changed)

        first_page = self._tab_instances.get('summary')
        if isinstance(first_page, BaseTab):
            first_page.initialize()

        self.load_settings()
        if not self._geometry_restored:
            self.apply_adaptive()

        apply_global_stylesheet()

        QTimer.singleShot(100, self._lazy_init_pages)

        logger.info(f"{language_manager.tr('app_title')} started")

    def load_config_values(self):
        self.base_font_size = ConfigManager.get_int('UI', 'base_font_size', fallback=14)
        self.base_title_size = ConfigManager.get_int('UI', 'base_title_size', fallback=16)
        self.initial_width = ConfigManager.get_int('UI', 'initial_width', fallback=1100)
        self.initial_height = ConfigManager.get_int('UI', 'initial_height', fallback=700)
        self.min_width = ConfigManager.get_int('UI', 'min_width', fallback=800)
        self.min_height = ConfigManager.get_int('UI', 'min_height', fallback=550)

    # ---------- 页面与导航 ----------

    def _create_pages(self):
        """预先创建所有页面控件（重活延迟到 initialize()）"""
        specs = [
            ('summary', SummaryTab),
            ('create', CreateTab),
            ('monitor', MonitorTab),
            ('keyword', KeywordTab),
            ('faction', FactionTab),
            ('frequency', FrequencyTab),
            ('stats', StatsTab),
            ('config', ConfigTab),
            ('help', HelpTab),
        ]
        for name, cls in specs:
            tab = cls(self)
            tab.setObjectName(name)
            self._tab_instances[name] = tab

    def _connect_page_signals(self):
        monitor = self._tab_instances.get('monitor')
        if monitor is not None and hasattr(monitor, 'new_chapter_detected'):
            monitor.new_chapter_detected.connect(self._on_monitor_new_chapter)

        config = self._tab_instances.get('config')
        if config is not None:
            config.config_saved.connect(self._on_config_saved)
            config.config_applied.connect(self._on_config_applied)
            config.overlay_pos_changed.connect(self._on_overlay_pos_changed)
            config.legend_config_changed.connect(self._on_legend_config_changed)
            config.glow_config_changed.connect(self._on_glow_config_changed)
            config.size_sort_config_changed.connect(self._on_size_sort_config_changed)
            config.brightness_sort_config_changed.connect(
                self._on_brightness_sort_config_changed)

        # ---- 跨页数据变更联动 ----
        keyword = self._tab_instances.get('keyword')
        faction = self._tab_instances.get('faction')
        frequency = self._tab_instances.get('frequency')

        if keyword is not None:
            # 设定页点击势力类型 → 跳转势力页并打开对应卡片
            if faction is not None and hasattr(faction, '_show_faction_card'):
                def _goto_faction(name):
                    self.switchTo(faction)
                    faction._show_faction_card(name)
                keyword.open_faction_requested.connect(_goto_faction)
            # 势力页点击人物 → 跳回设定页打开人物卡
            if faction is not None and hasattr(faction, 'open_character_requested'):
                def _goto_character(name):
                    self.switchTo(keyword)
                    keyword.show_card_for(name)
                faction.open_character_requested.connect(_goto_character)
            # 数据变更联动刷新
            if faction is not None and hasattr(faction, 'keywords_changed'):
                faction.keywords_changed.connect(keyword.on_external_data_changed)
            if frequency is not None and hasattr(frequency, 'keywords_changed'):
                frequency.keywords_changed.connect(keyword.on_external_data_changed)
            if hasattr(keyword, 'keywords_changed'):
                if faction is not None:
                    keyword.keywords_changed.connect(faction.on_external_data_changed)
                if frequency is not None:
                    keyword.keywords_changed.connect(frequency.on_external_data_changed)

    def _build_content(self):
        self._create_pages()
        self._connect_page_signals()

        pos_top = NavigationItemPosition.TOP
        pos_bottom = NavigationItemPosition.BOTTOM

        # ====== 创作 ======
        self._add_nav_header('nav_group_create', pos_top)
        self._add_nav_page('summary', FIF.LIBRARY, "summary_merge_tool", pos_top)
        self._add_nav_page('create', FIF.FOLDER_ADD, "init_and_create_tab", pos_top)
        self._add_nav_page('monitor', FIF.SYNC, "monitor_management", pos_top)

        # ====== 设定 ======
        self._add_nav_header('nav_group_setting', pos_top)
        self._add_nav_page('keyword', FIF.TAG, "keyword_manager", pos_top)
        self._add_nav_page('faction', FIF.FLAG, "tab_faction", pos_top)

        # ====== 分析 ======
        self._add_nav_header('nav_group_analysis', pos_top)
        self._add_nav_page('frequency', FIF.SEARCH, "tab_frequency", pos_top)
        self._add_nav_page('stats', FIF.PIE_SINGLE, "stats_analysis", pos_top)

        # ====== 设置 ======
        self._add_nav_header('nav_group_config', pos_bottom)
        self._add_nav_page('config', FIF.SETTING, "parameter_config", pos_bottom)
        self._add_nav_page('help', FIF.INFO, "user_guide", pos_bottom)

        # ====== 底部保存并退出栏 ======
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(44)
        bottom_bar.setObjectName('bottomBar')

        bottom_layout = QHBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(16, 4, 16, 4)
        bottom_layout.addStretch()

        self._save_exit_btn = QPushButton(language_manager.tr("save_and_exit_btn"))
        self._save_exit_btn.setFixedHeight(34)
        self._save_exit_btn.setMinimumWidth(120)
        self._save_exit_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme_manager.get('accent_color', '#0078D4')};
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 6px 20px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {theme_manager.get('accent_color', '#0078D4')}CC;
            }}
        """)
        HoverBounceEffect.apply(self._save_exit_btn)
        self._save_exit_btn.clicked.connect(self._save_and_exit)
        bottom_layout.addWidget(self._save_exit_btn)

        self.hBoxLayout.addWidget(bottom_bar)

        # 底栏样式跟随主题（主题切换时重新应用）
        self._apply_bottom_bar_style()

    def _add_nav_header(self, lang_key, position):
        text = language_manager.tr(lang_key)
        header = self.navigationInterface.addItemHeader(text, position)
        self._nav_header_texts.append((header, lang_key))

    def _add_nav_page(self, route_key, icon, lang_key, position):
        page = self._tab_instances.get(route_key)
        if page is None:
            logger.warning(f"导航页面缺失: {route_key}")
            return
        nav_widget = self.addSubInterface(page, icon,
                                          language_manager.tr(lang_key), position)
        self._nav_item_texts[route_key] = (nav_widget, lang_key)

    def _apply_bottom_bar_style(self):
        bottom_bar = self.findChild(QWidget, 'bottomBar')
        if bottom_bar is not None:
            bottom_bar.setStyleSheet(f"""
                #bottomBar {{
                    background-color: {theme_manager.get('card_bg', '#F8F9FA')};
                    border-top: 1px solid {theme_manager.get('border_color', '#DEE2E6')};
                }}
            """)
        if hasattr(self, '_save_exit_btn'):
            self._save_exit_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {theme_manager.get('accent_color', '#0078D4')};
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    padding: 6px 20px;
                    font-size: 13px;
                    font-weight: bold;
                }}
                QPushButton:hover {{
                    background-color: {theme_manager.get('accent_color', '#0078D4')}CC;
                }}
            """)

    def _sync_qfluent_theme(self):
        """把 theme_manager 的主题同步给 qfluentwidgets（导航/窗口底色跟随）"""
        try:
            setTheme(Theme.DARK if theme_is_dark() else Theme.LIGHT)
            setThemeColor(theme_manager.get('accent_color', '#0078D4'))
            bg = theme_manager.get('bg_color', '#F8F9FA')
            self.stackedWidget.setStyleSheet(f"QStackedWidget {{ background: {bg}; }}")
            if hasattr(self, 'setBackgroundColor'):
                self.setBackgroundColor(QColor(bg))
            self._apply_bottom_bar_style()
        except Exception:
            logger.exception("同步 qfluentwidgets 主题失败")

    def _lazy_init_pages(self):
        init_queue = ['summary', 'monitor', 'keyword', 'faction', 'frequency',
                      'stats', 'config', 'help']
        self._init_queue = list(init_queue)
        self._process_init_queue()

    def _process_init_queue(self):
        if not self._init_queue:
            logger.info("所有页面已延迟加载完成")
            return
        page_name = self._init_queue.pop(0)
        tab = self._tab_instances.get(page_name)
        if isinstance(tab, BaseTab):
            initialize_tab_if_needed(tab)
        if self._init_queue:
            QTimer.singleShot(50, self._process_init_queue)

    def _on_page_changed(self, index):
        tab = self.stackedWidget.widget(index)
        if isinstance(tab, BaseTab):
            initialize_tab_if_needed(tab)

    def _switch_to_page(self, route_key):
        """程序化切换到指定页面（供跨页跳转）"""
        page = self._tab_instances.get(route_key)
        if page is not None:
            self.switchTo(page)

    # ---------- 跨标签页信号 ----------

    def _on_monitor_new_chapter(self):
        """监控检测到新章节时刷新统计页"""
        if 'stats' in self._tab_instances:
            try:
                self._tab_instances['stats'].refresh()
            except Exception:
                pass

    def _on_config_saved(self):
        file_manager._load_custom_formats()
        self.update_ui_language()
        if 'config' in self._tab_instances:
            self._tab_instances['config'].reload_config()

    def _on_config_applied(self):
        theme_name = ConfigManager.get('UI', 'theme', fallback='fluent')
        theme_manager.set_theme(theme_name)
        self._sync_qfluent_theme()
        self.load_config_values()
        apply_global_stylesheet()
        self.update_ui_language()
        # 跨标签页刷新
        if 'create' in self._tab_instances:
            self._tab_instances['create']._load_data()
        if 'keyword' in self._tab_instances:
            self._tab_instances['keyword'].update_config()
        if 'faction' in self._tab_instances:
            self._tab_instances['faction'].update_config()
        if 'frequency' in self._tab_instances:
            self._tab_instances['frequency'].update_config()
        if 'config' in self._tab_instances:
            self._tab_instances['config'].reload_config()
        if 'keyword' in self._tab_instances:
            view = getattr(self._tab_instances['keyword'], 'network_graph_view', None)
            if view:
                follow = ConfigManager.get_bool('Theme', 'graph_bg_follow_theme', fallback=True)
                if follow:
                    bg = theme_manager.get('graph_bg', '#F8F9FA')
                else:
                    bg = ConfigManager.get('Theme', 'graph_bg_color', fallback='#F8F9FA')
                view.update_graph_background(bg_color=bg)
        if 'summary' in self._tab_instances:
            try:
                self._tab_instances['summary']._load_data()
            except Exception:
                pass
        if 'monitor' in self._tab_instances:
            try:
                self._tab_instances['monitor'].load_data()
            except Exception:
                pass
        if 'stats' in self._tab_instances:
            try:
                self._tab_instances['stats'].reload_data()
            except Exception:
                pass

    def _on_overlay_pos_changed(self, pos):
        if 'keyword' in self._tab_instances:
            self._tab_instances['keyword'].set_overlay_position(pos)

    def _on_legend_config_changed(self, visible, font_name, font_size):
        if 'keyword' in self._tab_instances:
            self._tab_instances['keyword'].update_legend_config(visible, font_name, font_size)

    def _on_glow_config_changed(self, enabled):
        if 'keyword' in self._tab_instances:
            self._tab_instances['keyword'].update_glow_config(enabled)

    def _on_size_sort_config_changed(self, enabled):
        if 'keyword' in self._tab_instances:
            self._tab_instances['keyword'].update_size_sort_config(enabled)

    def _on_brightness_sort_config_changed(self, enabled):
        if 'keyword' in self._tab_instances:
            self._tab_instances['keyword'].update_brightness_sort_config(enabled)

    def update_ui_language(self):
        if hasattr(self, 'titleBar'):
            self.titleBar.setTitle(language_manager.tr("app_title"))
        for route_key, (nav_widget, lang_key) in self._nav_item_texts.items():
            try:
                nav_widget.setText(language_manager.tr(lang_key))
            except Exception:
                pass
        for header, lang_key in self._nav_header_texts:
            try:
                header.setText(language_manager.tr(lang_key))
            except Exception:
                pass
        if hasattr(self, '_save_exit_btn'):
            self._save_exit_btn.setText(language_manager.tr("save_and_exit_btn"))
        if 'help' in self._tab_instances:
            self._tab_instances['help'].refresh_help()
        for tab_name, tab_instance in self._tab_instances.items():
            if hasattr(tab_instance, 'retranslate_ui'):
                tab_instance.retranslate_ui()

    def apply_adaptive(self):
        """首次启动时自适应窗口尺寸，不覆盖用户已保存的几何设置"""
        screen = QApplication.primaryScreen()
        if screen:
            ag = screen.availableGeometry()

            if self.initial_width > int(ag.width() * 0.8):
                self.initial_width = int(ag.width() * 0.8)
            if self.initial_height > int(ag.height() * 0.8):
                self.initial_height = int(ag.height() * 0.8)

            if self.initial_width < self.min_width:
                self.initial_width = self.min_width
            if self.initial_height < self.min_height:
                self.initial_height = self.min_height

            x = (ag.width() - self.initial_width) // 2
            y = (ag.height() - self.initial_height) // 2
            self.setGeometry(x, y, self.initial_width, self.initial_height)

    # ---------- 窗口几何持久化 ----------

    def _saved_int(self, key):
        try:
            value = self.settings.value(f"window/{key}")
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def load_settings(self):
        """恢复窗口尺寸、位置与最大化状态。"""
        width = self._saved_int('width')
        height = self._saved_int('height')
        if width and height:
            x = self._saved_int('x')
            y = self._saved_int('y')
            if x is None or y is None:
                x, y = self._default_center(width, height)
            x, y, width, height = self._sanitize_geometry(x, y, width, height)
            self.setGeometry(x, y, width, height)
            if self.settings.value('window/maximized') in (True, 'true', '1', 1):
                self.setWindowState(self.windowState() | Qt.WindowMaximized)
            self._geometry_restored = True

    def _default_center(self, width, height):
        screen = QApplication.primaryScreen()
        if not screen:
            return 0, 0
        ag = screen.availableGeometry()
        return (ag.x() + max(0, (ag.width() - width) // 2),
                ag.y() + max(0, (ag.height() - height) // 2))

    def _sanitize_geometry(self, x, y, width, height):
        """把恢复的几何限制在当前屏幕内，避免分辨率变化后窗口跑到屏幕外。"""
        screens = QApplication.screens()
        if not screens:
            return x, y, max(self.min_width, width), max(self.min_height, height)

        primary = QApplication.primaryScreen() or screens[0]
        target = QApplication.screenAt(QPoint(x + width // 2, y + height // 2))
        if target is None:
            rect = QRect(x, y, width, height)
            intersecting = [s for s in screens if rect.intersects(s.availableGeometry())]
            if not intersecting:
                x, y = self._default_center(width, height)
                target = primary
            else:
                target = max(
                    intersecting,
                    key=lambda s: rect.intersected(s.availableGeometry()).width()
                    * rect.intersected(s.availableGeometry()).height())

        ag = target.availableGeometry()
        width = max(self.min_width, min(width, ag.width()))
        height = max(self.min_height, min(height, ag.height()))
        x = min(max(x, ag.x()), ag.right() - 79)
        y = min(max(y, ag.y()), ag.bottom() - 79)
        return x, y, width, height

    def _schedule_geometry_save(self):
        if self.isVisible() and not self.isMinimized():
            self._geom_save_timer.start()

    def _save_window_geometry_now(self):
        if not self.isVisible() or self.isMinimized():
            return
        rect = self.normalGeometry() if self.isMaximized() else self.geometry()
        self.settings.setValue("window/width", rect.width())
        self.settings.setValue("window/height", rect.height())
        self.settings.setValue("window/x", rect.x())
        self.settings.setValue("window/y", rect.y())
        self.settings.setValue("window/maximized", self.isMaximized())
        self.settings.sync()

    def _flush_geometry_save(self):
        self._geom_save_timer.stop()
        self._save_window_geometry_now()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.isVisible():
            self._schedule_geometry_save()
            self._enforce_window_visible()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._schedule_geometry_save()

    def _enforce_window_visible(self):
        """确保窗口至少标题栏区域始终可见"""
        screen = QApplication.primaryScreen()
        if not screen:
            return
        ag = screen.availableGeometry()
        x, y = self.x(), self.y()
        w, h = self.width(), self.height()
        title_bar_h = self.titleBar.height() if hasattr(self, 'titleBar') else 30

        clamped = False
        if x + w < ag.x() + 80:
            x = ag.x() + 20
            clamped = True
        if y + h < ag.y() + title_bar_h + 10:
            y = ag.y() + 20
            clamped = True
        if x > ag.right() - 80:
            x = ag.right() - 80
            clamped = True

        if clamped:
            self.move(x, y)

    def _save_and_exit(self):
        reply = QMessageBox.question(
            self, language_manager.tr("confirm_exit"),
            language_manager.tr("exit_confirm_message"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self._flush_geometry_save()
            self._cleanup_resources()
            QApplication.quit()

    def _cleanup_resources(self):
        for tab_name, tab_instance in self._tab_instances.items():
            if hasattr(tab_instance, 'cleanup'):
                try:
                    tab_instance.cleanup()
                except Exception as e:
                    logger.warning(f"清理页面 [{tab_name}] 时出错: {e}")

    def closeEvent(self, event):
        self._flush_geometry_save()
        self._cleanup_resources()
        event.accept()
