"""
关键词管理标签页
提供关键词列表、卡片视图、神经网络图、词频分析等功能
"""

import os
import json
import hashlib
import logging
from math import log1p
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTextBrowser, QComboBox, QCheckBox, QMenu,
    QDialog, QFormLayout, QDialogButtonBox, QInputDialog,
    QMessageBox, QProgressDialog, QApplication, QFileDialog,
    QScrollArea, QToolButton, QPlainTextEdit, QFrame
)
from PyQt5.QtCore import Qt, pyqtSignal, QTimer, QUrl, QEvent
from PyQt5.QtGui import QColor, QFont, QFontMetrics

from .base_tab import BaseTab
from ..core.config_manager import ConfigManager
from ..core.language_manager import language_manager
from ..core.file_manager import get_novel_dir, get_novel_config_dir, get_base_dir
from ..core.theme_manager import theme_manager
from ..core.graph_store import ConfigGraphStore
from ..models.keyword_manager import keyword_manager
from ..ui.network_graph import NetworkGraphView, NodeIndexOverlay

logger = logging.getLogger(__name__)


class ViewMode:
    """视图模式枚举"""
    LIST = 'list'
    CHARACTER_CARD = 'character_card'
    NETWORK_GRAPH = 'network_graph'
    FREQUENCY_DASHBOARD = 'frequency_dashboard'
    FACTION_CARD = 'faction_card'
    FAMILY_TREE = 'family_tree'


class KeywordListCard(QFrame):
    """关键词列表卡片：类型色条 + 徽标 + 名称 + 单条操作按钮 + 描述，hover 高亮"""

    def __init__(self, tab, kw, index, total):
        super().__init__()
        self._tab = tab
        self._kw = kw
        self._kw_name = kw.get('name', '')
        self._dbl_children = []
        self.setObjectName('KeywordListCard')

        name = kw.get('name', '?')
        kw_type = kw.get('type', 'custom')
        tc = tab._list_type_colors().get(kw_type, tab._t('text_secondary', '#6C757D'))
        tl = tab._list_type_labels().get(kw_type, kw_type)
        border = tab._t('border_color', '#DEE2E6')
        card_bg = tab._t('card_bg', '#FFFFFF')
        accent = tab._t('accent_color', '#0078D4')
        hover_bg = tab._hex_rgba(accent, 0.08)
        fs = tab._get_body_size()
        fs_small = max(10, int(fs * 0.82))
        ff = tab.kwlist_font_family
        body_color = tab._get_body_color()
        secondary = tab._t('text_secondary', '#6C757D')

        self._normal_qss = (
            f"KeywordListCard {{ background-color: {card_bg}; "
            f"border: 1px solid {border}; border-radius: 8px; }}"
        )
        self._hover_qss = (
            f"KeywordListCard {{ background-color: {hover_bg}; "
            f"border: 1px solid {accent}; border-radius: 8px; }}"
        )
        self.setStyleSheet(self._normal_qss)

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(10)

        # 左侧类型色条
        bar = QFrame()
        bar.setFixedWidth(4)
        bar.setStyleSheet(f"background-color: {tc}; border: none; border-radius: 2px;")
        row.addWidget(bar)

        body = QVBoxLayout()
        body.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)

        # 类型徽标（文字标签，色盲友好）
        badge = QLabel(tl)
        badge.setStyleSheet(
            f"background-color: {tc}; color: #FFFFFF; padding: 2px 10px; "
            f"border-radius: 9px; font-size: {fs_small}px; font-weight: bold; "
            f"font-family: {ff};"
        )
        top.addWidget(badge)

        # 名称（粗体，可点击 → 打开对应卡片视图）
        name_label = QLabel(
            f"<a href='card:{name}' style=\"color:{accent};text-decoration:none;"
            f"font-weight:bold;font-size:{fs}px;font-family:{ff};\">{name}</a>"
        )
        name_label.setTextFormat(Qt.RichText)
        # QLabel 默认 NoTextInteraction，链接单击不会触发 linkActivated，必须显式开启
        name_label.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        name_label.setCursor(Qt.PointingHandCursor)
        name_label.linkActivated.connect(
            lambda _url, n=name: tab._on_keyword_clicked(QUrl(f'card:{n}')))
        top.addWidget(name_label)

        remind = kw.get('reminder') or {}
        if remind.get('active'):
            remind_badge = QLabel(language_manager.tr('kw_reminder_inactive'))
            remind_badge.setStyleSheet(
                f"background-color:{tab._t('warning_color', '#FFC107')}; color:#212529;"
                f" padding:2px 8px; border-radius:9px; font-size:{fs_small}px;"
                f" font-weight:bold; font-family:{ff};")
            remind_badge.setToolTip(
                language_manager.tr('kw_reminder_tooltip').format(
                    chapter=remind.get('last_seen_chapter', '?'),
                    gap=remind.get('gap', '?')))
            top.addWidget(remind_badge)

        top.addStretch()

        # 单条操作按钮（扁平小按钮）
        btn_qss = (
            "QToolButton { background: transparent; color: %s; border: none; "
            "padding: 2px 6px; font-size: %spx; border-radius: 4px; } "
            "QToolButton:hover { background-color: %s; } "
            "QToolButton:disabled { color: %s; }"
        ) % (secondary, fs_small, hover_bg, border)
        up_btn = QToolButton(); up_btn.setText(language_manager.tr('kw_move_up'))
        down_btn = QToolButton(); down_btn.setText(language_manager.tr('kw_move_down'))
        edit_btn = QToolButton(); edit_btn.setText(language_manager.tr('kw_edit'))
        del_btn = QToolButton(); del_btn.setText(language_manager.tr('kw_delete'))
        for b in (up_btn, down_btn, edit_btn, del_btn):
            b.setStyleSheet(btn_qss)
            b.setCursor(Qt.PointingHandCursor)
            top.addWidget(b)
        up_btn.setEnabled(index > 0)
        down_btn.setEnabled(index < total - 1)
        up_btn.clicked.connect(lambda _, n=name: tab._on_kw_move(n, -1))
        down_btn.clicked.connect(lambda _, n=name: tab._on_kw_move(n, +1))
        edit_btn.clicked.connect(lambda _, n=name: tab._on_kw_edit(n))
        del_btn.clicked.connect(lambda _, n=name: tab._on_kw_delete(n))

        body.addLayout(top)

        # 描述独立一行（浅色小字，自动换行）
        desc = kw.get('description', '')
        desc_label = None
        if desc:
            desc_label = QLabel(desc)
            desc_label.setWordWrap(True)
            desc_label.setStyleSheet(
                f"color: {secondary}; font-size: {fs_small}px; font-family: {ff};"
            )
            body.addWidget(desc_label)

        row.addLayout(body, 1)
        self.setToolTip(f"{tl} · {name}" + (f"\n{desc}" if desc else ""))

        # 卡片内非交互子控件也响应双击：安装事件过滤器
        self._dbl_children = [bar, badge, name_label]
        if desc_label is not None:
            self._dbl_children.append(desc_label)
        for w in self._dbl_children:
            w.installEventFilter(self)

    def _open_detail(self):
        """打开该关键词对应的详情卡"""
        self._tab._on_keyword_clicked(QUrl(f'card:{self._kw_name}'))

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._open_detail()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):
        """整卡单击跳转（操作按钮会自行消费事件，不会误触发）"""
        if event.button() == Qt.LeftButton:
            self._open_detail()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def eventFilter(self, obj, event):
        if obj in self._dbl_children and event.type() == QEvent.MouseButtonDblClick:
            self._open_detail()
            return True
        return super().eventFilter(obj, event)

    def enterEvent(self, event):
        self.setStyleSheet(self._hover_qss)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setStyleSheet(self._normal_qss)
        super().leaveEvent(event)


class KeywordTab(BaseTab):
    """关键词管理标签页"""
    
    # 信号定义
    keyword_selected = pyqtSignal(str)  # 选中关键词时发出
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.tab_name = "关键词管理"
        
        # 配置属性（从 ConfigManager 加载）
        self._load_config()
        
        # 状态变量
        self._keyword_tab_initialized = False
        self._neural_graph_built = False
        self._neural_graph_hash = None
        self._card_selected_name = None
        self._freq_page = 'overview'
        self._freq_data = None
        self._selected_rejected_words = set()
        self._selected_freq_words = set()
        self._rejected_confirm_disabled = ConfigManager.get('Frequency', 'reject_confirm_disabled', fallback='0') == '1'

        # 视图管理（组织卡&族谱图）
        self._current_view_mode = ViewMode.LIST
        self._detail_origin_view = ViewMode.CHARACTER_CARD
        self._current_faction_name = None
        self._family_tree_widget = None

        logger.info(f"[{self.tab_name}] 创建实例")
    
    def _load_config(self):
        """加载配置参数"""
        # 字体配置
        self.base_font_size = int(ConfigManager.get('UI', 'base_font_size', fallback='14'))
        self.base_title_size = int(ConfigManager.get('UI', 'base_title_size', fallback='18'))
        
        # ---- 关键词字体配置 ----
        # 注意：以下 kw_* 值存储在 INI 的 [UI] 节下（如 kw_body_size），
        # 所以从 ConfigManager 读取时必须是 ('UI', 'kw_body_size') 而非 ('Keywords', 'body_size')
        self.kwlist_font_family = ConfigManager.get('UI', 'kwlist_font_family', fallback='Microsoft YaHei')
        self.kw_h1_size = int(ConfigManager.get('UI', 'kw_h1_size', fallback='20'))
        self.kw_h2_size = int(ConfigManager.get('UI', 'kw_h2_size', fallback='16'))
        self.kw_body_size = int(ConfigManager.get('UI', 'kw_body_size', fallback='14'))
        self.kw_link_size = int(ConfigManager.get('UI', 'kw_link_size', fallback='14'))
        self.kw_link_color = ConfigManager.get('UI', 'kw_link_color', fallback='#0078D4')
        self.kw_h1_color = ConfigManager.get('UI', 'kw_h1_color', fallback='#212529')
        self.kw_h2_color = ConfigManager.get('UI', 'kw_h2_color', fallback='#6C757D')
        self.kw_body_color = ConfigManager.get('UI', 'kw_body_color', fallback='#212529')
        
        # 链接样式
        self.link_bold = ConfigManager.get('UI', 'link_bold', fallback='0') == '1'
        self.link_italic = ConfigManager.get('UI', 'link_italic', fallback='1') == '1'
        
        # 图标字体
        self.graph_font_size = int(ConfigManager.get('UI', 'graph_font_size', fallback='14'))

        # 行高
        self.line_height = float(ConfigManager.get('UI', 'line_height', fallback='1.25'))
    
    def _build_ui(self):
        """构建UI界面"""
        from ..ui.widget_factory import (create_button, create_input,
                                         create_label, create_combo)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 10, 15, 10)

        # ====== 标题 ======
        self._title_label = QLabel(language_manager.tr("keyword_tab_title"))
        self._title_label.setStyleSheet(f"font-size: {self._s(self.base_title_size)}px; font-weight: bold;")
        main_layout.addWidget(self._title_label)

        # ====== 工具栏 ======
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.keyword_view_combo = create_combo([
            language_manager.tr("view_list"),
            language_manager.tr("view_card"),
            language_manager.tr("view_neural"),
            language_manager.tr("view_frequency"),
            language_manager.tr("kw_view_faction_card"),
            language_manager.tr("kw_view_family_tree"),
        ])
        self.keyword_view_combo.setMinimumWidth(150)
        # 为每个条目设置 data 值（与原有逻辑兼容）
        combo_data = ["list", "card", "neural", "frequency", "faction_card", "family_tree"]
        for i, data in enumerate(combo_data):
            self.keyword_view_combo.setItemData(i, data)
        self.keyword_view_combo.currentIndexChanged.connect(self.refresh_keywords)
        toolbar.addWidget(self.keyword_view_combo)

        self._refresh_btn = create_button(
            language_manager.tr("refresh_btn"),
            kind='secondary', min_height=32, min_width=80,
            on_click=self.refresh_keywords
        )
        toolbar.addWidget(self._refresh_btn)

        self._layout_save_btn = create_button(
            language_manager.tr("save_layout_btn"),
            kind='secondary', min_height=32, min_width=90,
            on_click=self._save_graph_layout
        )
        self._layout_save_btn.setVisible(False)
        toolbar.addWidget(self._layout_save_btn)

        self._layout_reset_btn = create_button(
            language_manager.tr("reset_layout_btn"),
            kind='secondary', min_height=32, min_width=90,
            on_click=self._reset_graph_layout
        )
        self._layout_reset_btn.setVisible(False)
        toolbar.addWidget(self._layout_reset_btn)

        self._isolated_btn = create_button(
            language_manager.tr("detect_isolated_btn"),
            kind='secondary', min_height=32, min_width=100,
            on_click=self._detect_isolated_nodes
        )
        self._isolated_btn.setVisible(False)
        toolbar.addWidget(self._isolated_btn)

        self._export_png_btn = create_button(
            language_manager.tr("export_png_btn"),
            kind='secondary', min_height=32, min_width=90,
            on_click=self._export_graph_png
        )
        self._export_png_btn.setVisible(False)
        toolbar.addWidget(self._export_png_btn)

        main_layout.addLayout(toolbar)
        
        # ====== 列表类型筛选下拉框 ======
        self._list_type_filter = QComboBox()
        self._list_type_filter.setMinimumWidth(120)
        self._list_type_filter.addItem(language_manager.tr('kw_type_all'), "all")
        self._list_type_filter.addItem(language_manager.tr('filter_character'), "character")
        self._list_type_filter.addItem(language_manager.tr('kw_type_skill'), "skill")
        self._list_type_filter.addItem(language_manager.tr('filter_location'), "location")
        self._list_type_filter.addItem(language_manager.tr('filter_item'), "item")
        self._list_type_filter.addItem(language_manager.tr('filter_foreshadowing'), "foreshadowing")
        self._list_type_filter.addItem(language_manager.tr('filter_adventure'), "adventure")
        self._list_type_filter.addItem(language_manager.tr('kw_type_faction'), "faction")
        self._list_type_filter.addItem(language_manager.tr('filter_time_point'), "time_point")
        self._list_type_filter.addItem(language_manager.tr('filter_relationship'), "relationship")
        self._list_type_filter.addItem(language_manager.tr('keyword_type_custom'), "custom")
        self._list_type_filter.currentIndexChanged.connect(self.refresh_keywords)
        self._list_type_filter.setVisible(False)
        toolbar.addWidget(self._list_type_filter)
        
        # ====== 搜索栏 ======
        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText(language_manager.tr("search_placeholder"))
        self.search_bar.returnPressed.connect(self._on_graph_search)
        self.search_bar.setVisible(False)
        main_layout.addWidget(self.search_bar)
        
        # ====== 过滤面板 ======
        self._filter_panel = QWidget()
        self._filter_panel.setVisible(False)
        filter_layout = QHBoxLayout(self._filter_panel)
        filter_layout.setContentsMargins(0, 4, 0, 4)
        filter_layout.setSpacing(6)
        self._filter_checkboxes = {}
        node_types = [
            ('character', language_manager.tr('filter_character')),
            ('skill', language_manager.tr('filter_skill')),
            ('location', language_manager.tr('filter_location')),
            ('item', language_manager.tr('filter_item')),
            ('foreshadowing', language_manager.tr('filter_foreshadowing')),
            ('adventure', language_manager.tr('filter_adventure')),
            ('faction', language_manager.tr('filter_faction')),
            ('time_point', language_manager.tr('filter_time_point')),
            ('relationship', language_manager.tr('filter_relationship')),
        ]
        fg = theme_manager.get('fg_color', '#212529')
        accent = theme_manager.get('accent_color', '#0078D4')
        font_family = theme_manager.get('font_family', "'Segoe UI', 'Microsoft YaHei UI', sans-serif")
        for key, label in node_types:
            cb = QCheckBox(label)
            cb.setChecked(True)
            cb.setMinimumWidth(70)
            cb.setStyleSheet(f"""
                QCheckBox {{
                    color: {fg};
                    font-size: 13px;
                    font-weight: bold;
                    font-family: {font_family};
                    spacing: 6px;
                    padding: 2px 4px;
                }}
                QCheckBox::indicator {{
                    width: 18px; height: 18px;
                    border: 1px solid {theme_manager.get('border_color', '#DEE2E6')};
                    border-radius: 4px;
                    background-color: {theme_manager.get('card_bg', '#FFFFFF')};
                }}
                QCheckBox::indicator:checked {{
                    background-color: {accent};
                    border-color: {accent};
                }}
            """)
            cb.stateChanged.connect(lambda s, k=key: self._on_filter_changed(k, s))
            filter_layout.addWidget(cb)
            self._filter_checkboxes[key] = cb
        filter_layout.addStretch()
        main_layout.addWidget(self._filter_panel)
        
        # ====== 内容区域（QStackedWidget管理多视图） ======
        from PyQt5.QtWidgets import QStackedWidget
        self.stacked_widget = QStackedWidget()
        main_layout.addWidget(self.stacked_widget)

        # 页面0: 列表/卡片/词频视图容器
        self._list_card_container = QWidget()
        list_card_layout = QVBoxLayout(self._list_card_container)
        list_card_layout.setContentsMargins(0, 0, 0, 0)

        self.keyword_list_text = QTextBrowser()
        self.keyword_list_text.setOpenLinks(False)
        self.keyword_list_text.anchorClicked.connect(self._on_keyword_clicked)
        self._sync_keyword_browser_font()

        self._freq_tab_bar = QWidget()
        self._freq_tab_bar.setVisible(False)
        freq_tab_layout = QHBoxLayout(self._freq_tab_bar)
        freq_tab_layout.setContentsMargins(0, 0, 0, 8)
        freq_tab_layout.setSpacing(6)

        self._freq_tab_title = QLabel(language_manager.tr("view_frequency"))
        self._freq_tab_title.setStyleSheet(
            f"font-size: {self._get_h1_size()}px; font-weight: bold; "
            f"color: {self._t('accent_color', '#0078D4')};"
        )
        freq_tab_layout.addWidget(self._freq_tab_title)
        freq_tab_layout.addSpacing(16)

        from ..ui.widget_factory import create_button
        accent_btn = lambda t, c: create_button(t, kind='primary', min_height=32)
        sec_btn = lambda t, c: create_button(t, kind='secondary', min_height=32)
        self._freq_btn_overview = QPushButton(language_manager.tr('kw_freq_overview_btn'))
        self._freq_btn_replace = QPushButton(language_manager.tr('kw_freq_replace_btn'))
        self._freq_btn_recycle = QPushButton(language_manager.tr('kw_freq_recycle_btn'))
        self._freq_btn_scan = QPushButton(language_manager.tr('kw_freq_scan_btn'))
        self._freq_btn_clear = QPushButton(language_manager.tr('kw_freq_clear_btn'))
        for b in (self._freq_btn_overview, self._freq_btn_replace, self._freq_btn_recycle):
            b.setMinimumHeight(32)
            b.setCursor(Qt.PointingHandCursor)
        for b in (self._freq_btn_scan, self._freq_btn_clear):
            b.setMinimumHeight(32)
            b.setCursor(Qt.PointingHandCursor)

        freq_tab_layout.addWidget(self._freq_btn_overview)
        freq_tab_layout.addWidget(self._freq_btn_replace)
        freq_tab_layout.addWidget(self._freq_btn_recycle)
        freq_tab_layout.addSpacing(8)
        freq_tab_layout.addWidget(self._freq_btn_scan)
        freq_tab_layout.addWidget(self._freq_btn_clear)
        freq_tab_layout.addStretch()

        self._freq_btn_overview.clicked.connect(lambda: self._switch_freq_page('overview'))
        self._freq_btn_replace.clicked.connect(lambda: self._switch_freq_page('replace'))
        self._freq_btn_recycle.clicked.connect(lambda: self._switch_freq_page('recycle_bin'))
        self._freq_btn_scan.clicked.connect(self._start_frequency_scan)
        self._freq_btn_clear.clicked.connect(self._handle_freq_clear_records)

        list_card_layout.addWidget(self._freq_tab_bar)
        list_card_layout.addWidget(self.keyword_list_text)

        # ====== 列表视图的卡片容器（真 widget 卡片：hover 高亮 + 单条操作） ======
        self._list_cards_scroll = QScrollArea()
        self._list_cards_scroll.setWidgetResizable(True)
        self._list_cards_scroll.setFrameShape(QScrollArea.NoFrame)
        self._list_cards_scroll.setVisible(False)
        self._list_cards_inner = QWidget()
        self._list_cards_layout = QVBoxLayout(self._list_cards_inner)
        self._list_cards_layout.setContentsMargins(0, 4, 12, 12)
        self._list_cards_layout.setSpacing(6)
        self._list_cards_layout.addStretch()
        self._list_cards_scroll.setWidget(self._list_cards_inner)
        list_card_layout.addWidget(self._list_cards_scroll)

        self.stacked_widget.addWidget(self._list_card_container)  # 索引 0

        # 页面1: 网络图谱视图（侧边栏 + 图谱）
        self.network_graph_view = NetworkGraphView(
            data_source=keyword_manager,
            store=ConfigGraphStore(),
        )
        self.network_graph_view.set_custom_rules(self._load_graph_rules())
        self.network_graph_view.set_faction_detail_callback(self._export_faction_structure)
        follow = ConfigManager.get('Theme', 'graph_bg_follow_theme', fallback='1') == '1'
        if follow:
            bg = theme_manager.get('graph_bg', '#F8F9FA')
        else:
            bg = ConfigManager.get('Theme', 'graph_bg_color', fallback='')
        if bg:
            self.network_graph_view.update_graph_background(bg_color=bg)

        graph_container = QWidget()
        graph_layout = QHBoxLayout(graph_container)
        graph_layout.setContentsMargins(0, 0, 0, 0)
        graph_layout.setSpacing(0)

        self._node_index_sidebar = NodeIndexOverlay(self.network_graph_view, graph_container)
        self.network_graph_view.set_index_overlay(self._node_index_sidebar)
        graph_layout.addWidget(self._node_index_sidebar)
        graph_layout.addWidget(self.network_graph_view, 1)

        self.stacked_widget.addWidget(graph_container)  # 索引 1

        # 页面2: 组织卡视图（标题卡 + 架构图预览 + 架构详情）
        self._faction_card_container = QWidget()
        faction_card_layout = QVBoxLayout(self._faction_card_container)
        faction_card_layout.setContentsMargins(0, 0, 0, 0)
        faction_card_layout.setSpacing(6)

        # 标题卡：势力名 + 描述 + 返回链接（自适应高度，无滚动条）
        self._faction_header_browser = QTextBrowser()
        self._faction_header_browser.setOpenLinks(False)
        self._faction_header_browser.setFrameShape(QFrame.NoFrame)
        self._faction_header_browser.setStyleSheet(
            "QTextBrowser { background: transparent; border: none; }")
        self._faction_header_browser.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._faction_header_browser.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._faction_header_browser.setFixedHeight(120)
        self._faction_header_browser.anchorClicked.connect(self._on_keyword_clicked)
        self._faction_header_browser.document().documentLayout().documentSizeChanged.connect(
            self._on_faction_header_doc_resized)
        faction_card_layout.addWidget(self._faction_header_browser, 0)

        # 架构图预览：滚轮缩放 / 左键拖动 / 双击进入架构编辑器
        from ..widgets.faction_canvas import FactionCanvas
        self._faction_canvas_preview = FactionCanvas()
        self._faction_canvas_preview.set_edit_mode(False)
        self._faction_canvas_preview.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._faction_canvas_preview.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._faction_canvas_preview.setMinimumHeight(300)
        self._faction_canvas_preview.setToolTip(language_manager.tr('kw_faction_preview_tooltip'))
        _graph_bg = theme_manager.get_current_theme().get('graph_bg', '#F8F9FA')
        self._faction_canvas_preview.setStyleSheet(
            f"QGraphicsView {{ background-color: {_graph_bg}; "
            f"border: 1px solid {self._t('border_color', '#DEE2E6')}; border-radius: 8px; }}")
        self._faction_canvas_preview.viewport().installEventFilter(self)
        self._faction_canvas_preview.installEventFilter(self)
        self._faction_canvas_view_dirty = False
        faction_card_layout.addWidget(self._faction_canvas_preview, 3)

        # 架构详情（纯文本浏览，可滚动）
        self.faction_card_browser = QTextBrowser()
        self.faction_card_browser.setOpenLinks(False)
        self.faction_card_browser.anchorClicked.connect(self._on_keyword_clicked)
        self._sync_faction_card_font()
        faction_card_layout.addWidget(self.faction_card_browser, 3)

        # 操作按钮栏
        self._faction_action_bar = QHBoxLayout()
        self._faction_action_bar.setSpacing(10)
        
        self._btn_edit_faction = QPushButton(language_manager.tr('kw_edit_faction'))
        self._btn_edit_faction.setFixedSize(120, 36)
        self._btn_edit_faction.clicked.connect(self._on_edit_faction_clicked)
        
        self._btn_export_faction = QPushButton(language_manager.tr('kw_export_faction_structure'))
        self._btn_export_faction.setFixedSize(120, 36)
        self._btn_export_faction.clicked.connect(self._on_export_faction_clicked)
        
        self._faction_action_bar.addStretch()
        self._faction_action_bar.addWidget(self._btn_edit_faction)
        self._faction_action_bar.addWidget(self._btn_export_faction)
        faction_card_layout.addLayout(self._faction_action_bar)
        
        self.stacked_widget.addWidget(self._faction_card_container)  # 索引 2

        # 页面3: 族谱图视图（完整功能）
        self._family_tree_container = QWidget()
        family_tree_layout = QVBoxLayout(self._family_tree_container)
        family_tree_layout.setContentsMargins(0, 0, 0, 0)
        family_tree_layout.setSpacing(5)

        # 族谱工具栏
        tree_toolbar = QHBoxLayout()
        tree_toolbar.setSpacing(8)

        self._root_label = QLabel(language_manager.tr('kw_root_node_label'))
        self._root_label.setStyleSheet(f"color: {self._t('fg_color', '#212529')}; font-size: 13px;")
        tree_toolbar.addWidget(self._root_label)

        self.family_root_combo = create_combo([])
        self.family_root_combo.setMinimumWidth(200)
        self.family_root_combo.currentTextChanged.connect(self._on_family_root_changed)
        tree_toolbar.addWidget(self.family_root_combo)

        self._tree_refresh_btn = create_button(
            language_manager.tr('kw_refresh'), kind='primary', min_height=30, min_width=70,
            on_click=self._refresh_family_tree
        )
        tree_toolbar.addWidget(self._tree_refresh_btn)

        self._tree_export_btn = create_button(
            language_manager.tr('export_png_btn'), kind='secondary', min_height=30, min_width=80,
            on_click=self._export_family_tree_png
        )
        tree_toolbar.addWidget(self._tree_export_btn)

        tree_toolbar.addStretch()
        family_tree_layout.addLayout(tree_toolbar)

        # 族谱视图容器（延迟初始化）
        self._family_tree_placeholder = QLabel(language_manager.tr('kw_family_tree_placeholder'))
        self._family_tree_placeholder.setAlignment(Qt.AlignCenter)
        family_tree_layout.addWidget(self._family_tree_placeholder, 1)

        self.stacked_widget.addWidget(self._family_tree_container)  # 索引 3

        logger.debug(f"[{self.tab_name}] UI构建完成")
    
    def retranslate_ui(self):
        lm = language_manager.tr
        if hasattr(self, '_title_label'):
            self._title_label.setText(lm("keyword_tab_title"))
        if hasattr(self, '_refresh_btn'):
            self._refresh_btn.setText(lm("refresh_btn"))
        if hasattr(self, '_layout_save_btn'):
            self._layout_save_btn.setText(lm("save_layout_btn"))
        if hasattr(self, '_layout_reset_btn'):
            self._layout_reset_btn.setText(lm("reset_layout_btn"))
        if hasattr(self, '_isolated_btn'):
            self._isolated_btn.setText(lm("detect_isolated_btn"))
        if hasattr(self, '_export_png_btn'):
            self._export_png_btn.setText(lm("export_png_btn"))
        if hasattr(self, 'search_bar'):
            self.search_bar.setPlaceholderText(lm("search_placeholder"))
        if hasattr(self, 'keyword_view_combo'):
            self.keyword_view_combo.setItemText(0, lm("view_list"))
            self.keyword_view_combo.setItemText(1, lm("view_card"))
            self.keyword_view_combo.setItemText(2, lm("view_neural"))
            self.keyword_view_combo.setItemText(3, lm("view_frequency"))
            self.keyword_view_combo.setItemText(4, lm("kw_view_faction_card"))
            self.keyword_view_combo.setItemText(5, lm("kw_view_family_tree"))
        if hasattr(self, '_filter_checkboxes'):
            filter_labels = [
                ('character', 'filter_character'),
                ('skill', 'filter_skill'),
                ('location', 'filter_location'),
                ('item', 'filter_item'),
                ('foreshadowing', 'filter_foreshadowing'),
                ('adventure', 'filter_adventure'),
                ('faction', 'filter_faction'),
                ('time_point', 'filter_time_point'),
                ('relationship', 'filter_relationship'),
            ]
            for key, tr_key in filter_labels:
                if key in self._filter_checkboxes:
                    self._filter_checkboxes[key].setText(lm(tr_key))
        if hasattr(self, '_list_type_filter'):
            self._list_type_filter.setItemText(0, lm('kw_type_all'))
            self._list_type_filter.setItemText(1, lm('filter_character'))
            self._list_type_filter.setItemText(2, lm('kw_type_skill'))
            self._list_type_filter.setItemText(3, lm('filter_location'))
            self._list_type_filter.setItemText(4, lm('filter_item'))
            self._list_type_filter.setItemText(5, lm('filter_foreshadowing'))
            self._list_type_filter.setItemText(6, lm('filter_adventure'))
            self._list_type_filter.setItemText(7, lm('kw_type_faction'))
            self._list_type_filter.setItemText(8, lm('filter_time_point'))
            self._list_type_filter.setItemText(9, lm('filter_relationship'))
            self._list_type_filter.setItemText(10, lm('keyword_type_custom'))
        if hasattr(self, '_freq_tab_title'):
            self._freq_tab_title.setText(lm("view_frequency"))
        if hasattr(self, '_freq_btn_overview'):
            self._freq_btn_overview.setText(lm('kw_freq_overview_btn'))
        if hasattr(self, '_freq_btn_replace'):
            self._freq_btn_replace.setText(lm('kw_freq_replace_btn'))
        if hasattr(self, '_freq_btn_recycle'):
            self._freq_btn_recycle.setText(lm('kw_freq_recycle_btn'))
        if hasattr(self, '_freq_btn_scan'):
            self._freq_btn_scan.setText(lm('kw_freq_scan_btn'))
        if hasattr(self, '_freq_btn_clear'):
            self._freq_btn_clear.setText(lm('kw_freq_clear_btn'))
        if hasattr(self, '_btn_edit_faction'):
            self._btn_edit_faction.setText(lm('kw_edit_faction'))
        if hasattr(self, '_btn_export_faction'):
            self._btn_export_faction.setText(lm('kw_export_faction_structure'))
        if hasattr(self, '_root_label'):
            self._root_label.setText(lm('kw_root_node_label'))
        if hasattr(self, '_family_tree_placeholder'):
            self._family_tree_placeholder.setText(lm('kw_family_tree_placeholder'))
        if hasattr(self, '_tree_refresh_btn'):
            self._tree_refresh_btn.setText(lm('kw_refresh'))
        if hasattr(self, '_tree_export_btn'):
            self._tree_export_btn.setText(lm('export_png_btn'))
    
    def _load_data(self):
        """加载数据 - 首次打开标签页时自动刷新一次"""
        self.refresh_keywords()
    
    def _s(self, size):
        """缩放尺寸（保留接口）"""
        return size

    def _t(self, key, fallback=''):
        """获取当前主题颜色"""
        return theme_manager.get(key, fallback)

    def _is_dark(self):
        """判断当前是否为暗色主题"""
        bg = self._t('bg_color', '#F8F9FA')
        if bg.startswith('#') and len(bg) >= 7:
            r, g, b = int(bg[1:3], 16), int(bg[3:5], 16), int(bg[5:7], 16)
            return (r + g + b) < 384
        return False

    def _theme_colors(self):
        """返回当前主题的 HTML 颜色变量字典"""
        t = theme_manager.get
        return {
            'bg': t('bg_color', '#F8F9FA'),
            'fg': t('fg_color', '#212529'),
            'accent': t('accent_color', '#0078D4'),
            'border': t('border_color', '#D0D4D9'),
            'card_bg': t('card_bg', '#FFFFFF'),
            'hover_bg': t('hover_bg', '#E8E8E8'),
            'text_secondary': t('text_secondary', '#6C757D'),
            'input_bg': t('input_bg', '#FFFFFF'),
            'success': t('success_color', '#28A745'),
            'warning': t('warning_color', '#FFC107'),
            'error': t('error_color', '#DC3545'),
            'graph_accent': t('graph_accent', '#0078D4'),
        }
    
    def _set_faction_browser_html(self, html):
        """安全设置组织卡浏览器HTML，确保链接点击始终可用"""
        if not hasattr(self, 'faction_card_browser'):
            return
        self.faction_card_browser.setOpenLinks(False)
        try:
            self.faction_card_browser.anchorClicked.disconnect()
        except Exception:
            pass
        self.faction_card_browser.anchorClicked.connect(self._on_keyword_clicked)
        self.faction_card_browser.setHtml(html)

    # ====== 组织卡：标题卡 + 架构图预览 ======

    def _set_faction_header_html(self, html):
        """设置标题卡内容并自适应高度"""
        if not hasattr(self, '_faction_header_browser'):
            return
        self._faction_header_browser.setOpenLinks(False)
        try:
            self._faction_header_browser.anchorClicked.disconnect()
        except Exception:
            pass
        self._faction_header_browser.anchorClicked.connect(self._on_keyword_clicked)
        self._faction_header_browser.setHtml(html)
        QTimer.singleShot(0, self._resize_faction_header)

    def _resize_faction_header(self):
        """按文档实际高度调整标题卡高度，避免留白或裁切"""
        if not hasattr(self, '_faction_header_browser'):
            return
        br = self._faction_header_browser
        h = int(br.document().size().height()) + 10
        h = max(60, min(h, 400))
        if abs(br.height() - h) > 2:
            br.setFixedHeight(h)

    def _on_faction_header_doc_resized(self, size):
        self._resize_faction_header()

    def _load_faction_preview(self, faction_name, structure):
        """把势力架构数据载入内嵌预览画布"""
        if not hasattr(self, '_faction_canvas_preview'):
            return
        try:
            from ..ui.faction_canvas_window import load_or_create_tree
            data = load_or_create_tree(faction_name, structure)
            self._faction_canvas_view_dirty = False
            self._faction_canvas_preview.load_faction_tree_data(data)
            QTimer.singleShot(0, self._fit_faction_preview)
        except Exception as e:
            logger.error(f"加载架构预览失败 [{faction_name}]: {e}")

    def _fit_faction_preview(self):
        """自动适配画布视野（用户未手动缩放/拖动时）。

        自行计算缩放比并限制在 [0.2, 1.0]，避免超大树状图被
        fitInView 的兜底逻辑重置成 1.0 后只看到一角。
        """
        canvas = getattr(self, '_faction_canvas_preview', None)
        if canvas is None:
            return
        rect = canvas.scene().itemsBoundingRect().adjusted(-30, -30, 30, 30)
        if rect.isEmpty():
            return
        vw = max(1, canvas.viewport().width())
        vh = max(1, canvas.viewport().height())
        scale = min(vw / max(1.0, rect.width()), vh / max(1.0, rect.height()), 1.0)
        scale = max(0.2, scale)
        canvas.resetTransform()
        canvas.scale(scale, scale)
        canvas.centerOn(rect.center())

    def eventFilter(self, obj, event):
        """内嵌架构图：双击进入编辑器；缩放/拖动后不再自动适配视野"""
        canvas = getattr(self, '_faction_canvas_preview', None)
        if canvas is not None and (obj is canvas or obj is canvas.viewport()):
            et = event.type()
            if et == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton:
                if self._current_faction_name:
                    self._edit_faction_structure(self._current_faction_name)
                return True
            if et in (QEvent.Wheel, QEvent.MouseButtonPress):
                self._faction_canvas_view_dirty = True
            elif et == QEvent.Resize and obj is canvas:
                if not getattr(self, '_faction_canvas_view_dirty', False):
                    QTimer.singleShot(0, self._fit_faction_preview)
        return super().eventFilter(obj, event)
    
    def _on_edit_faction_clicked(self):
        """编辑架构按钮点击"""
        if self._current_faction_name:
            logger.info(f"编辑架构: {self._current_faction_name}")
            self._edit_faction_structure(self._current_faction_name)
    
    def _on_export_faction_clicked(self):
        """导出架构图按钮点击"""
        if self._current_faction_name:
            logger.info(f"导出架构图: {self._current_faction_name}")
            self._export_faction_structure(self._current_faction_name)
    
    def _set_faction_action_buttons_visible(self, visible):
        """设置组织卡操作按钮的可见性
        
        Args:
            visible: 是否显示按钮栏（仅在详情页显示）
        """
        if not hasattr(self, '_faction_action_bar'):
            return
        for i in range(self._faction_action_bar.count()):
            widget = self._faction_action_bar.itemAt(i).widget()
            if widget:
                widget.setVisible(visible)
        
        if hasattr(self, '_btn_edit_faction') and hasattr(self, '_btn_export_faction'):
            btn_style = f"""
                QPushButton {{
                    background-color: {self._t('accent_color', '#0078D4')};
                    border: none;
                    color: #FFFFFF;
                    font-weight: bold;
                    padding: 6px 18px; border-radius: 6px; font-size: 13px;
                }}
                QPushButton:hover {{ background-color: {self._t('btn_hover_color', '#106EBE')}; }}
            """
            self._btn_edit_faction.setText(language_manager.tr('kw_edit_faction'))
            self._btn_export_faction.setText(language_manager.tr('kw_export_faction_structure'))
            self._btn_edit_faction.setStyleSheet(btn_style)
            self._btn_export_faction.setStyleSheet(btn_style)
    
    def _doc_font(self):
        """QTextDocument 默认字体：用像素字号，与 HTML 内的 font-size:Npx 保持一致。

        若用 QFont(family, N)（点号），N 会被当成点数（25pt≈33px），
        与 HTML 的 25px 混用会导致行高与层级失真。
        """
        font = QFont(self.kwlist_font_family)
        font.setPixelSize(max(8, int(self.kw_body_size)))
        return font

    def _sync_keyword_browser_font(self):
        if not hasattr(self, 'keyword_list_text'):
            return
        self.keyword_list_text.document().setDefaultFont(self._doc_font())
        if hasattr(self, 'network_graph_view'):
            self.network_graph_view.set_graph_font_size(self._s(self.graph_font_size))

    def _sync_faction_card_font(self):
        if not hasattr(self, 'faction_card_browser'):
            return
        self.faction_card_browser.document().setDefaultFont(self._doc_font())
        if hasattr(self, '_faction_header_browser'):
            self._faction_header_browser.document().setDefaultFont(self._doc_font())
    
    def refresh_keywords(self):
        """刷新关键词显示"""
        if not self._keyword_tab_initialized:
            self._keyword_tab_initialized = True
            logger.info("首次加载关键词数据...")

        view_mode = self.keyword_view_combo.currentData()

        if view_mode == "list":
            self._switch_to_view(ViewMode.LIST)
            self.render_list_view()
        elif view_mode == "card":
            self._switch_to_view(ViewMode.CHARACTER_CARD)
            self.render_card_view()
        elif view_mode == "neural":
            self._switch_to_view(ViewMode.NETWORK_GRAPH)
            self._render_neural_view_lazy()
        elif view_mode == "frequency":
            self._switch_to_view(ViewMode.FREQUENCY_DASHBOARD)
            self.render_frequency_view()
        elif view_mode == "faction_card":
            if self._current_faction_name:
                self._show_faction_card(self._current_faction_name)
            else:
                self._show_faction_list()
        elif view_mode == "family_tree":
            self._switch_to_view(ViewMode.FAMILY_TREE)
            self._render_family_tree_view()

        self._animate_view_fade()
    
    def _animate_view_fade(self):
        pass
    
    # ====== 列表视图 ======
    
    def render_list_view(self):
        """渲染列表视图（卡片式：图例 + 分行卡片 + 单条操作 + hover 高亮）"""
        self.search_bar.setVisible(False)
        self._filter_panel.setVisible(False)
        self._layout_save_btn.setVisible(False)
        self._layout_reset_btn.setVisible(False)
        self._isolated_btn.setVisible(False)
        self._export_png_btn.setVisible(False)
        self._freq_tab_bar.setVisible(False)
        self._list_type_filter.setVisible(True)

        self.keyword_list_text.setVisible(False)
        self._list_cards_scroll.setVisible(True)
        self._clear_list_cards()

        keywords = keyword_manager.load_keywords()
        if not keywords:
            guide = language_manager.tr('kw_list_empty_guide')
            self._list_cards_layout.addWidget(self._make_list_placeholder(guide))
            self._list_cards_layout.addStretch()
            return

        # 顶部图例：所有类型色点 + 名称
        self._list_cards_layout.addWidget(self._build_list_legend())

        # 获取选中的类型筛选
        selected_type = self._list_type_filter.currentData()
        if selected_type and selected_type != 'all':
            keywords = [kw for kw in keywords if kw.get('type') == selected_type]

        if not keywords:
            self._list_cards_layout.addWidget(
                self._make_list_placeholder(language_manager.tr('kw_no_matching_keywords')))
            self._list_cards_layout.addStretch()
            return

        for i, kw in enumerate(keywords):
            self._list_cards_layout.addWidget(KeywordListCard(self, kw, i, len(keywords)))
        self._list_cards_layout.addStretch()

    # ====== 列表卡片辅助 ======

    @staticmethod
    def _list_type_colors():
        from .keyword_tab import KeywordTab  # 避开循环导入
        base = KeywordTab._KW_TYPE_COLORS.copy()
        # theme_manager 主题覆盖
        token_map = {
            'character': 'accent_color',
            'skill': 'skill_color', 'technique': 'skill_color',
            'location': 'location_color',
            'item': 'item_color', 'weapon': 'item_color',
            'foreshadowing': 'foreshadowing_color',
            'adventure': 'adventure_color',
            'time_point': 'time_point_color',
            'relationship': 'relationship_color',
            'faction': 'faction_color',
            'custom': 'text_secondary',
        }
        for t, token in token_map.items():
            v = theme_manager.get(token)
            if v:
                base[t] = v
        return base

    @staticmethod
    def _list_type_labels():
        lm = language_manager.tr
        return {
            'character': lm('kw_type_role'), 'skill': lm('kw_type_skill'),
            'location': lm('filter_location'), 'item': lm('filter_item'),
            'foreshadowing': lm('filter_foreshadowing'),
            'adventure': lm('filter_adventure'),
            'faction': lm('kw_type_faction'),
            'time_point': lm('filter_time_point'),
            'relationship': lm('filter_relationship'),
            'custom': lm('keyword_type_custom'),
        }

    def _hex_rgba(self, hex_color, alpha):
        h = (hex_color or '').lstrip('#')
        if len(h) == 6:
            try:
                r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
                return f"rgba({r},{g},{b},{alpha})"
            except ValueError:
                pass
        return hex_color

    def _clear_list_cards(self):
        while self._list_cards_layout.count():
            item = self._list_cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _make_list_placeholder(self, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(
            f"color: {self._t('text_secondary', '#6C757D')}; "
            f"font-size: {self._s(max(10, int(self._get_body_size() * 0.85)))}px; "
            f"font-family: {self.kwlist_font_family}; padding: 24px 16px;"
        )
        return label

    def _build_list_legend(self):
        """图例行：所有类型的色点 + 名称"""
        bar = QWidget()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 6, 10, 2)
        layout.setSpacing(6)
        colors = self._list_type_colors()
        title = QLabel(language_manager.tr('kw_legend'))
        title.setStyleSheet(
            f"color: {self._t('text_secondary', '#6C757D')}; "
            f"font-size: {self._s(self._get_body_size())}px;"
        )
        layout.addWidget(title)
        fs_small = max(10, int(self._get_body_size() * 0.82))
        for t, label in self._list_type_labels().items():
            dot = QLabel()
            dot.setFixedSize(12, 12)
            dot.setStyleSheet(f"background-color: {colors[t]}; border-radius: 6px;")
            text = QLabel(label)
            text.setStyleSheet(
                f"color: {self._get_body_color()}; font-size: {fs_small}px;"
            )
            layout.addWidget(dot)
            layout.addWidget(text)
            layout.addSpacing(6)
        layout.addStretch()
        return bar

    def _on_kw_move(self, name, delta):
        """上移/下移关键词（在完整列表中交换位置）"""
        keywords = keyword_manager.load_keywords()
        idx = next((i for i, k in enumerate(keywords) if k.get('name') == name), -1)
        new_idx = idx + delta
        if idx < 0 or not (0 <= new_idx < len(keywords)):
            return
        keywords[idx], keywords[new_idx] = keywords[new_idx], keywords[idx]
        keyword_manager.save_keywords(keywords)
        self.refresh_keywords()

    def _on_kw_delete(self, name):
        """删除单个关键词（确认后立即保存）"""
        answer = QMessageBox.question(
            self, language_manager.tr('kw_delete_keyword_title'),
            language_manager.tr('kw_delete_keyword_message').format(name=name),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer != QMessageBox.Yes:
            return
        keywords = keyword_manager.load_keywords()
        keywords = [k for k in keywords if k.get('name') != name]
        keyword_manager.save_keywords(keywords)
        self.refresh_keywords()

    def _on_kw_edit(self, name):
        """编辑单个关键词（名称/类型/描述）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        kw = next((k for k in keywords if k.get('name') == name), None)
        if kw is None:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(lm('kw_edit_keyword_title').format(name=name))
        dlg.setMinimumWidth(420)
        form = QFormLayout(dlg)

        name_edit = QLineEdit(kw.get('name', ''))
        type_combo = QComboBox()
        labels = self._list_type_labels()
        type_keys = list(labels.keys())
        for t, label in labels.items():
            type_combo.addItem(label, t)
        current_type = kw.get('type', 'custom')
        type_combo.setCurrentIndex(
            type_keys.index(current_type) if current_type in type_keys else len(type_keys) - 1)
        desc_edit = QPlainTextEdit(kw.get('description', ''))
        desc_edit.setFixedHeight(90)

        form.addRow(lm('kw_name_label'), name_edit)
        form.addRow(lm('keyword_type_label'), type_combo)
        form.addRow(lm('keyword_desc_label'), desc_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)

        if dlg.exec_() != QDialog.Accepted:
            return
        old_name = kw.get('name', '')
        new_name = name_edit.text().strip()
        if not new_name:
            QMessageBox.warning(self, lm('kw_invalid_name'), lm('kw_keyword_name_empty'))
            return
        ktype = type_combo.currentData()
        desc = desc_edit.toPlainText().strip()
        if new_name != old_name:
            if not keyword_manager.rename_keyword(old_name, new_name):
                QMessageBox.warning(self, lm('save_failed'), lm('kw_rename_failed'))
                return
            updated = keyword_manager.load_keywords()
            for item in updated:
                if item.get('name') == new_name:
                    item['type'] = ktype
                    item['description'] = desc
                    break
            keyword_manager.save_keywords(updated)
        else:
            kw['type'] = ktype
            kw['description'] = desc
            keyword_manager.save_keywords(keywords)
        self.refresh_keywords()
        msg = (lm('kw_keyword_updated_renamed').format(old=old_name, new=new_name)
               if new_name != old_name else lm('kw_keyword_updated').format(name=new_name))
        QMessageBox.information(self, lm('kw_saved'), msg)
    
    # ====== 卡片视图 ======
    
    def render_card_view(self):
        """渲染卡片视图"""
        self.search_bar.setVisible(False)
        self._filter_panel.setVisible(False)
        self._layout_save_btn.setVisible(False)
        self._layout_reset_btn.setVisible(False)
        self._isolated_btn.setVisible(False)
        self._export_png_btn.setVisible(False)
        self._freq_tab_bar.setVisible(False)
        self._list_type_filter.setVisible(False)
        self._card_selected_name = None
        self.keyword_list_text.document().setDefaultFont(self._doc_font())
        self._render_character_list()
    
    def _render_character_list(self):
        """渲染人物列表（卡片列表，与统一模板一致）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        if not keywords:
            self.keyword_list_text.setHtml(f"<p>{lm('kw_no_keywords')}</p>")
            return

        characters = [kw for kw in keywords if kw.get('type') == 'character']
        if not characters:
            self.keyword_list_text.setHtml(f"<p>{lm('kw_no_character_keywords')}</p>")
            return

        fs = self._get_body_size()
        fs_small = max(10, int(fs * 0.82))
        body_color = self._get_body_color()
        ff = self.kwlist_font_family
        text_secondary = self._t('text_secondary', '#6C757D')
        border_color = self._t('border_color', '#DEE2E6')
        accent = self._kw_color('character')

        html = (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:10px;'>"
            f"<tr><td align='left' valign='middle'>"
            f"<span style='color:{accent};font-size:{self._kw_h1()}px;"
            f"font-weight:bold;font-family:{ff};'>{lm('kw_character_list_title')}</span></td>"
            f"<td align='right' valign='middle'>"
            f"{self._kw_badge(lm('kw_people_count').format(count=len(characters)), accent, solid=False)}</td>"
            f"</tr></table>"
            f"<p style='color:{text_secondary};font-size:{fs_small}px;font-family:{ff};"
            f"margin:0 0 10px 0;'>{lm('kw_character_list_hint')}</p>"
        )

        rows = ''
        for char in characters:
            name = char.get('name', '?')
            desc = char.get('description', '')
            short_desc = desc[:80] + '...' if len(desc) > 80 else desc
            cell = (
                f"<td style='border-bottom:1px solid {border_color};padding:8px 0;'>"
                f"{self._kw_link(f'card:{name}', name, color=accent, bold=True)}"
            )
            remind = char.get('reminder') or {}
            if remind.get('active'):
                cell += ' ' + self._kw_badge(
                    lm('kw_reminder_inactive'), self._t('warning_color', '#FFC107'), solid=False)
                cell += (
                    f"<br><span style='color:{text_secondary};font-size:{fs_small}px;"
                    f"font-family:{ff};'>&nbsp;&nbsp;&nbsp;"
                    f"{lm('kw_reminder_tooltip').format(chapter=remind.get('last_seen_chapter', '?'), gap=remind.get('gap', '?'))}</span>")
            if short_desc:
                cell += (
                    f"<br><span style='color:{body_color};font-size:{fs_small}px;"
                    f"font-family:{ff};'>&nbsp;&nbsp;&nbsp;{short_desc}</span>"
                )
            cell += "</td>"
            rows += f"<tr>{cell}</tr>"

        html += f"<table width='100%' cellspacing='0' cellpadding='0'>{rows}</table>"
        self.keyword_list_text.setHtml(html)
    
    def _render_character_card(self, char_name):
        """渲染人物卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        if not keywords:
            self.keyword_list_text.setHtml(f"<p>{lm('kw_no_keywords')}</p>")
            return

        char_kw = None
        for kw in keywords:
            if kw.get('type') == 'character' and kw.get('name') == char_name:
                char_kw = kw
                break

        if not char_kw:
            self._render_character_list()
            return

        name = char_kw.get('name', '?')
        desc = char_kw.get('description', '')
        related_names = [rel.get('target') for rel in char_kw.get('relationships', [])]

        # --- 势力归属 ---
        belongings = []
        for rel in char_kw.get('relationships', []):
            if rel.get('type') == 'belongs_to':
                belongings.append({
                    'target': rel.get('target', ''),
                    'role': rel.get('role', ''),
                    'description': rel.get('description', ''),
                })

        # --- 分类关联 ---
        buckets = {
            'skill': [], 'item': [], 'location': [],
            'relationship': [], 'foreshadowing': [],
            'other': [],
        }
        for r_name in related_names:
            for kw in keywords:
                if kw.get('name') == r_name:
                    t = kw.get('type', 'custom')
                    entry = (r_name, kw.get('description', ''))
                    if t in buckets:
                        buckets[t].append(entry)
                    else:
                        buckets['other'].append(entry)
                    break

        # --- 被引用（他人把本人物作为关联目标）---
        referenced_by = []
        for kw in keywords:
            if kw.get('name') == char_name:
                continue
            if kw.get('type') == 'character' and any(
                rel.get('target') == name for rel in kw.get('relationships', [])
            ):
                referenced_by.append(kw.get('name', '?'))

        accent = self._kw_color('character')

        # --- 主卡 ---
        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, edit_link=f'edit_desc:{name}',
        )

        # --- 久未出场提醒 ---
        remind = char_kw.get('reminder') or {}
        if remind.get('active'):
            m = self._kw_metrics()
            warning = self._t('warning_color', '#FFC107')
            border_color = self._t('border_color', '#DEE2E6')
            fs_desc = max(10, int(self._get_body_size() * 0.9))
            html += (
                f"<table width='100%' cellspacing='0' cellpadding='0' "
                f"style='margin-top:{m['gap']}px;'>"
                f"<tr><td style='border:1px solid {border_color};"
                f"border-left:3px solid {warning};"
                f"background-color:{self._kw_soft_bg(warning)};"
                f"padding:{m['pad_v']}px {m['pad_h']}px;'>"
                f"<p style='color:{self._kw_text_color(warning)};margin:0;"
                f"font-weight:bold;font-size:{self._kw_h2()}px;"
                f"font-family:{self.kwlist_font_family};'>{lm('kw_reminder_title')}</p>"
                f"<p style='color:{self._kw_text_color(warning)};"
                f"margin:{max(2, m['item_v'] // 2)}px 0 0 0;font-size:{fs_desc}px;"
                f"font-family:{self.kwlist_font_family};'>"
                f"{lm('kw_reminder_detail').format(chapter=remind.get('last_seen_chapter', '?'), gap=remind.get('gap', '?'))}</p>"
                f"</td></tr></table>"
            )

        # --- 势力归属 ---
        if belongings:
            border_color = self._t('border_color', '#DEE2E6')
            text_sec = self._t('text_secondary', '#6C757D')
            body_size = self._get_body_size()
            m = self._kw_metrics()
            fs_desc = max(10, int(body_size * 0.78))
            warning = self._t('warning_color', '#FFC107')
            success = self._t('success_color', '#28A745')

            rows = ''
            for belong in belongings:
                target = belong.get('target', '')
                role = belong.get('role', '')
                bdesc = belong.get('description', '')
                cell = (
                    f"<td style='border-bottom:1px solid {border_color};"
                    f"padding:{m['item_v']}px 0;'>"
                    f"{self._kw_link(f'faction:{target}', target, color=success, bold=True)}"
                )
                if role:
                    cell += (
                        f"<span style='color:{text_sec};font-size:{fs_desc}px;'>"
                        f"&nbsp;&nbsp;({role})</span>"
                    )
                if bdesc:
                    cell += (
                        f"<br><span style='color:{text_sec};font-size:{fs_desc}px;'>"
                        f"&nbsp;&nbsp;&nbsp;{bdesc}</span>"
                    )
                cell += "</td>"
                rows += f"<tr>{cell}</tr>"

            html += (
                f"<table width='100%' cellspacing='0' cellpadding='0' "
                f"style='margin-top:{m['gap']}px;'>"
                f"<tr><td style='border:1px solid {border_color};border-left:3px solid {warning};"
                f"background-color:{self._kw_soft_bg(warning)};"
                f"padding:{m['pad_v']}px {m['pad_h']}px {m['item_v']}px {m['pad_h']}px;'>"
                f"<p style='color:{self._kw_text_color(warning)};"
                f"margin:0 0 {max(2, m['item_v'] // 2)}px 0;"
                f"font-size:{self._kw_h2()}px;"
                f"font-weight:bold;font-family:{self.kwlist_font_family};'>{lm('kw_section_belonging')}</p>"
                f"<table width='100%' cellspacing='0' cellpadding='0'>{rows}</table>"
                f"</td></tr></table>"
            )

        # --- 各 section ---
        # 顺序和类型标签统一
        section_defs = [
            (lm('kw_section_skill'),     'skill',        '#ffe66d'),
            (lm('kw_section_item'),      'item',         '#dda0dd'),
            (lm('kw_section_location'),  'location',     '#00ccff'),
            (lm('kw_section_relationship'), 'relationship', '#cc66ff'),
            (lm('kw_section_foreshadowing'), 'foreshadowing','#ff8c42'),
            (lm('kw_section_related_characters'),  'other',        accent),
        ]
        for sec_label, bucket, fallback_color in section_defs:
            items = buckets[bucket]
            if not items:
                continue
            color = self._kw_color(bucket, fallback=fallback_color)
            items_html = ''
            for item_name, item_desc in items:
                label = self._kw_link(f'card:{item_name}', item_name, color=color)
                items_html += self._kw_item(label, desc=item_desc)
            html += self._kw_section(sec_label, color, items_html)

        # --- 被以下人物提及 ---
        if referenced_by:
            items_html = ''
            for ref_name in referenced_by:
                label = self._kw_link(f'card:{ref_name}', ref_name)
                items_html += self._kw_item(label)
            html += self._kw_section(lm('kw_section_mentioned_by'), accent, items_html)

        # --- 曾用称谓（词频扫描生成的别名）---
        freq_file = os.path.join(get_novel_config_dir(), '.frequency.json')
        if os.path.exists(freq_file):
            try:
                with open(freq_file, 'r', encoding='utf-8') as f:
                    freq_data = json.load(f)
                is_replace = freq_data.get('is_replace', {})
                aliases = [a for a, t in is_replace.items() if t == char_name]
                if aliases:
                    text_sec = self._t('text_secondary', '#6C757D')
                    items_html = ''
                    for alias in aliases:
                        items_html += self._kw_item(
                            f"<span style='color:{text_sec};'>{alias}</span>",
                            bottom_border=False,
                        )
                    html += self._kw_section(lm('kw_section_aliases'), text_sec, items_html)
            except Exception:
                pass

        self.keyword_list_text.setHtml(html)
    
    def _render_location_card(self, location_name):
        """渲染地点卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        loc_kw = None
        for kw in keywords:
            if kw.get('type') == 'location' and kw.get('name') == location_name:
                loc_kw = kw
                break
        if not loc_kw:
            self._render_character_list()
            return

        name = loc_kw.get('name', '?')
        desc = loc_kw.get('description', '')
        region = loc_kw.get('region', '')
        related = [rel.get('target') for rel in loc_kw.get('relationships', []) if isinstance(rel, dict)]

        related_chars, related_events, related_other = [], [], []
        for kw in keywords:
            r_name = kw.get('name', '')
            if r_name not in related:
                continue
            t = kw.get('type', '')
            if t == 'character':
                related_chars.append(r_name)
            elif t == 'adventure':
                related_events.append(r_name)
            elif t == 'location':
                related_other.append(r_name)

        accent = self._kw_color('location')

        subtitle_html = (
            f"<b>{lm('kw_region_label')}</b> {region}" if region else ''
        )
        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, subtitle_html=subtitle_html,
        )

        # --- 关联人物 ---
        if related_chars:
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{c}', c)) for c in related_chars
            )
            html += self._kw_section(lm('kw_section_related_characters'), self._kw_color('character'), items_html)

        # --- 关联事件 ---
        if related_events:
            items_html = ''.join(
                self._kw_item(f"<span style='color:{self._kw_color('adventure')};'>{e}</span>")
                for e in related_events
            )
            html += self._kw_section(lm('kw_section_related_events'), self._kw_color('adventure'), items_html)

        self.keyword_list_text.setHtml(html)
    
    def _render_timeline_point_card(self, point_name):
        """渲染时间点卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        tp_kw = None
        for kw in keywords:
            if kw.get('type') == 'time_point' and kw.get('name') == point_name:
                tp_kw = kw
                break
        if not tp_kw:
            self._render_character_list()
            return

        name = tp_kw.get('name', '?')
        desc = tp_kw.get('description', '')
        status = tp_kw.get('status', '')
        related = [rel.get('target') for rel in tp_kw.get('relationships', []) if isinstance(rel, dict)]

        related_chars, related_events, related_foreshadowing = [], [], []
        for kw in keywords:
            r_name = kw.get('name', '')
            if r_name not in related:
                continue
            t = kw.get('type', '')
            if t == 'character':
                related_chars.append(r_name)
            elif t == 'adventure':
                related_events.append(r_name)
            elif t == 'foreshadowing':
                related_foreshadowing.append(r_name)

        accent = self._kw_color('time_point')

        subtitle_html = (f"<b>{lm('kw_progress_status_label')}</b> {status}" if status else '')
        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, subtitle_html=subtitle_html,
        )

        if related_chars:
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{c}', c)) for c in related_chars
            )
            html += self._kw_section(lm('kw_section_related_characters'), self._kw_color('character'), items_html)
        if related_events:
            ec = self._kw_color('adventure')
            items_html = ''.join(
                self._kw_item(
                    f"<span style='color:{self._kw_text_color(ec)};'>{e}</span>")
                for e in related_events
            )
            html += self._kw_section(lm('kw_section_related_events'), ec, items_html)
        if related_foreshadowing:
            fc = self._kw_color('foreshadowing')
            items_html = ''.join(
                self._kw_item(
                    f"<span style='color:{self._kw_text_color(fc)};'>{f_}</span>")
                for f_ in related_foreshadowing
            )
            html += self._kw_section(lm('kw_section_related_foreshadowing'), fc, items_html)

        self.keyword_list_text.setHtml(html)
    
    def _render_item_card(self, item_name):
        """渲染物品/武器卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        it_kw = None
        for kw in keywords:
            if kw.get('type') in ('item', 'weapon') and kw.get('name') == item_name:
                it_kw = kw
                break
        if not it_kw:
            self._render_character_list()
            return

        name = it_kw.get('name', '?')
        kw_type = it_kw.get('type', 'item')
        desc = it_kw.get('description', '')
        owner = it_kw.get('owner', '')
        grade = it_kw.get('grade', '')
        related = [rel.get('target') for rel in it_kw.get('relationships', []) if isinstance(rel, dict)]

        related_chars, related_items = [], []
        for kw in keywords:
            r_name = kw.get('name', '')
            if r_name not in related:
                continue
            t = kw.get('type', '')
            if t == 'character':
                related_chars.append(r_name)
            elif t in ('item', 'weapon'):
                related_items.append(r_name)

        accent = self._kw_color(kw_type)
        type_label = lm('kw_weapon_label') if kw_type == 'weapon' else lm('kw_item_label')

        # 类型标签（右侧小徽标）
        badge_html = self._kw_badge(type_label, accent)
        # 副标题信息
        subtitle_parts = []
        if owner:
            subtitle_parts.append(f"<b>{lm('kw_holder_label')}</b> {owner}")
        if grade:
            grade_color = self._kw_text_color(self._kw_color('item'))
            subtitle_parts.append(
                f"<span style='color:{grade_color};'><b>{lm('kw_grade_label')}</b> {grade}</span>"
            )
        subtitle_html = ' &nbsp;|&nbsp; '.join(subtitle_parts) if subtitle_parts else ''

        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, subtitle_html=subtitle_html,
            badge_html=badge_html,
        )

        if related_chars:
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{c}', c)) for c in related_chars
            )
            html += self._kw_section(lm('kw_section_related_characters'), self._kw_color('character'), items_html)
        if related_items:
            ic = self._kw_color('item')
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{i}', i, color=ic))
                for i in related_items
            )
            html += self._kw_section(lm('kw_section_related_items'), ic, items_html)

        self.keyword_list_text.setHtml(html)

    def _render_skill_card(self, skill_name):
        """渲染技能/功法卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        sk_kw = None
        for kw in keywords:
            if kw.get('type') in ('skill', 'technique') and kw.get('name') == skill_name:
                sk_kw = kw
                break
        if not sk_kw:
            self._render_character_list()
            return

        name = sk_kw.get('name', '?')
        kw_type = sk_kw.get('type', 'skill')
        desc = sk_kw.get('description', '')
        grade = sk_kw.get('grade', '')
        element = sk_kw.get('element', '')
        related = [rel.get('target') for rel in sk_kw.get('relationships', []) if isinstance(rel, dict)]

        related_chars = []
        for kw in keywords:
            r_name = kw.get('name', '')
            if r_name in related and kw.get('type') == 'character':
                related_chars.append(r_name)

        accent = self._kw_color(kw_type)
        type_label = lm('kw_technique_label') if kw_type == 'technique' else lm('kw_skill_label')

        badge_html = self._kw_badge(type_label, accent)
        subtitle_parts = []
        if grade:
            subtitle_parts.append(f"<b>{lm('kw_grade_label')}</b> {grade}")
        if element:
            element_color = self._kw_text_color(self._kw_color('element'))
            subtitle_parts.append(
                f"<span style='color:{element_color};'><b>{lm('kw_attribute_label')}</b> {element}</span>"
            )
        subtitle_html = ' &nbsp;|&nbsp; '.join(subtitle_parts) if subtitle_parts else ''

        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, subtitle_html=subtitle_html,
            badge_html=badge_html,
        )

        if related_chars:
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{c}', c)) for c in related_chars
            )
            html += self._kw_section(lm('kw_section_users'), self._kw_color('character'), items_html)

        self.keyword_list_text.setHtml(html)
    
    # ====== 辅助方法 ======
    
    def _get_link_style(self, color=None):
        c = color if color else self.kw_link_color
        s = f"font-size: {self._s(self.kw_link_size)}px; "
        s += f"color: {c}; "
        if self.link_bold:
            s += "font-weight: bold; "
        if self.link_italic:
            s += "font-style: italic; "
        s += "text-decoration: none;"
        return s
    
    def _get_h1_size(self):
        return self._s(self.kw_h1_size)
    
    def _get_h2_size(self):
        return self._s(self.kw_h2_size)
    
    def _get_body_size(self):
        return self._s(self.kw_body_size)
    
    def _get_body_color(self):
        return self.kw_body_color
    
    def _get_h1_color(self):
        return self.kw_h1_color
    
    def _get_h2_color(self):
        return self.kw_h2_color

    # ====== 统一 HTML 卡片模板层 ======
    # 所有卡片渲染必须复用以下方法，禁止直接硬编码 border/padding/radius。

    _KW_TYPE_COLORS = {
        'character':    '#0078D4',
        'skill':        '#ffd700',
        'technique':    '#ff66cc',
        'location':     '#00ccff',
        'item':         '#ffcc00',
        'weapon':       '#ff4466',
        'foreshadowing':'#ff8c42',
        'adventure':    '#ff8c42',
        'time_point':   '#ffd700',
        'relationship': '#cc66ff',
        'faction':      '#88ccff',
        'custom':       '#6C757D',
        'element':      '#66ccff',
    }

    def _kw_color(self, kw_type, fallback=None):
        """按关键词类型返回强调色。优先走主题 token 覆盖，没有再用内置映射。"""
        token_map = {
            'character': 'accent_color',
            'skill': 'skill_color', 'technique': 'skill_color',
            'location': 'location_color',
            'item': 'item_color', 'weapon': 'item_color',
            'foreshadowing': 'foreshadowing_color',
            'adventure': 'adventure_color',
            'time_point': 'time_point_color',
            'relationship': 'relationship_color',
            'faction': 'faction_color',
        }
        token = token_map.get(kw_type)
        if token:
            t = self._t(token)
            if t:
                return t
        return self._KW_TYPE_COLORS.get(kw_type, fallback or '#0078D4')

    def _kw_rgb(self, hex_color):
        """#RRGGBB → (r,g,b)。解析失败回落到主题蓝色。"""
        h = (hex_color or '').lstrip('#')
        if len(h) == 3:
            h = ''.join(c * 2 for c in h)
        if len(h) != 6:
            return (0, 120, 212)
        try:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        except ValueError:
            return (0, 120, 212)

    def _kw_mix(self, hex_color, alpha, base='#FFFFFF'):
        """把 hex_color 按 alpha 混到 base 上，返回实色 #RRGGBB。

        QTextBrowser 的 bgcolor 不支持 rgba，必须先算成实色。
        """
        r, g, b = self._kw_rgb(hex_color)
        br, bg, bb = self._kw_rgb(base)
        mixed = (
            int(r * alpha + br * (1 - alpha)),
            int(g * alpha + bg * (1 - alpha)),
            int(b * alpha + bb * (1 - alpha)),
        )
        return '#%02X%02X%02X' % mixed

    def _kw_soft_bg(self, color):
        """类型色淡背景（5% 混白），用于卡片/section 底。"""
        return self._kw_mix(color, 0.05)

    def _kw_luminance(self, color):
        r, g, b = self._kw_rgb(color)
        return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0

    def _kw_text_color(self, color, min_lum=0.40):
        """彩色文字的安全色：亮色（黄/青等）压暗，避免浅底上看不清。"""
        if not color:
            return '#212529'
        lum = self._kw_luminance(color)
        if lum <= min_lum:
            return color
        k = min_lum / max(lum, 1e-6)
        r, g, b = self._kw_rgb(color)
        return '#%02X%02X%02X' % (int(r * k), int(g * k), int(b * k))

    def _kw_on_color(self, color):
        """实色底上的文字色：深色底用白字，亮色底用深字。"""
        return '#FFFFFF' if self._kw_luminance(color) <= 0.62 else '#1F2328'

    def _kw_soft_line(self, color):
        """类型色淡分隔线（25% 混白）。"""
        return self._kw_mix(color, 0.22)

    def _kw_metrics(self):
        """按正文字号推导的间距，保证大字号下不拥挤、小字号下不松散。"""
        b = self._get_body_size()
        return {
            'pad_v': max(10, int(b * 0.72)),
            'pad_h': max(12, int(b * 0.92)),
            'gap': max(8, int(b * 0.58)),
            'item_v': max(4, int(b * 0.30)),
            'small': max(10, int(b * 0.62)),
        }

    def _kw_h1(self):
        """卡片大标题字号。尊重配置，但保证与正文的层级关系合理。"""
        b = self._get_body_size()
        return max(b + 4, min(self._get_h1_size(), int(b * 1.9)))

    def _kw_h2(self):
        """区块标题字号。必须大于正文，避免配置失序导致层级倒挂。"""
        b = self._get_body_size()
        lo = b + 1
        hi = int(b * 1.4)
        return max(lo, min(self._get_h2_size(), hi))

    def _kw_badge(self, text, color, size=None, solid=True):
        """小徽标。solid=True 实色底；False 淡底深色字。"""
        m = self._kw_metrics()
        fs = size if size else m['small']
        ff = self.kwlist_font_family
        if solid:
            return (
                f"<span style='background-color:{color};color:{self._kw_on_color(color)};"
                f"padding:2px 9px;"
                f"font-size:{fs}px;font-weight:bold;font-family:{ff};'>{text}</span>"
            )
        return (
            f"<span style='background-color:{self._kw_soft_bg(color)};"
            f"color:{self._kw_text_color(color)};"
            f"padding:2px 9px;font-size:{fs}px;font-weight:bold;"
            f"font-family:{ff};'>{text}</span>"
        )

    def _kw_button(self, href, text, color, solid=True, size=None):
        """可点击按钮（内联底色块）。"""
        fs = size if size else self._get_body_size()
        ff = self.kwlist_font_family
        pad_h = max(10, int(fs * 0.7))
        pad_v = max(3, int(fs * 0.28))
        if solid:
            style = (
                f"background-color:{color};color:{self._kw_on_color(color)};"
                f"padding:{pad_v}px {pad_h}px;"
                f"text-decoration:none;font-size:{fs}px;font-weight:bold;"
                f"font-family:{ff};"
            )
        else:
            style = (
                f"background-color:{self._kw_soft_bg(color)};"
                f"color:{self._kw_text_color(color)};"
                f"padding:{pad_v}px {pad_h}px;text-decoration:none;font-size:{fs}px;"
                f"font-family:{ff};"
            )
        return f"<a href='{href}' style='{style}'>{text}</a>"

    def _kw_title_card(self, title, title_color, body_html='',
                       subtitle_html='', badge_html='', edit_link=''):
        """统一的顶层标题卡片：左 4px 类型色竖条 + 细边框 + 淡底。

        QTextBrowser 不支持 div border / border-radius / flex，
        因此全部用 table + td 实现。
        """
        border_color = self._t('border_color', '#DEE2E6')
        text_sec = self._t('text_secondary', '#6C757D')
        h1 = self._kw_h1()
        body_size = self._get_body_size()
        ff = self.kwlist_font_family
        soft_bg = self._kw_soft_bg(title_color)
        title_txt = self._kw_text_color(title_color)
        m = self._kw_metrics()

        html = (
            f"<table width='100%' cellspacing='0' cellpadding='0' "
            f"style='margin-bottom:{m['gap']}px;'>"
            f"<tr><td style='border:1px solid {border_color};"
            f"border-left:4px solid {title_color};background-color:{soft_bg};"
            f"padding:{m['pad_v']}px {m['pad_h']}px;'>"
            f"<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td align='left' valign='middle'>"
            f"<span style='font-size:{h1}px;font-weight:bold;color:{title_txt};"
            f"font-family:{ff};'>{title}</span></td>"
            f"<td align='right' valign='middle'>{badge_html}</td>"
            f"</tr></table>"
        )
        if body_html:
            body_color = self._get_body_color()
            html += (
                f"<p style='color:{body_color};font-size:{body_size}px;"
                f"line-height:{self.line_height};margin:{m['item_v']}px 0 0 0;'>"
                f"{body_html}</p>"
            )
        if subtitle_html:
            html += (
                f"<p style='color:{text_sec};font-size:{body_size}px;"
                f"margin:{m['item_v']}px 0 0 0;'>{subtitle_html}</p>"
            )
        if edit_link:
            fs_desc = max(10, int(body_size * 0.68))
            html += (
                f"<p style='margin:{m['item_v']}px 0 0 0;'>"
                f"<a href='{edit_link}' style='color:{text_sec};font-size:{fs_desc}px;"
                f"text-decoration:none;'>{language_manager.tr('kw_edit_description')}</a></p>"
            )
        html += "</td></tr></table>"
        return html

    def _kw_section(self, section_title, section_color, items_html,
                    badge_html='', subtitle_html=''):
        """统一的 section 块。items_html 应为若干 <tr> 行。"""
        border_color = self._t('border_color', '#DEE2E6')
        text_sec = self._t('text_secondary', '#6C757D')
        h2 = self._kw_h2()
        ff = self.kwlist_font_family
        soft_bg = self._kw_soft_bg(section_color)
        title_txt = self._kw_text_color(section_color)
        m = self._kw_metrics()

        html = (
            f"<table width='100%' cellspacing='0' cellpadding='0' "
            f"style='margin-top:{m['gap']}px;'>"
            f"<tr><td style='border:1px solid {border_color};"
            f"border-left:3px solid {section_color};background-color:{soft_bg};"
            f"padding:{m['pad_v'] - 2}px {m['pad_h']}px {m['item_v']}px {m['pad_h']}px;'>"
            f"<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td align='left' valign='middle'>"
            f"<span style='color:{title_txt};font-size:{h2}px;font-weight:bold;"
            f"font-family:{ff};'>{section_title}</span></td>"
            f"<td align='right' valign='middle'>{badge_html}</td>"
            f"</tr></table>"
        )
        if subtitle_html:
            html += (
                f"<p style='color:{text_sec};font-size:{m['small']}px;"
                f"margin:{max(2, m['item_v'] // 2)}px 0 0 0;'>{subtitle_html}</p>"
            )
        if items_html:
            html += (
                f"<table width='100%' cellspacing='0' cellpadding='0' "
                f"style='margin-top:{max(2, m['item_v'] // 2)}px;'>{items_html}</table>"
            )
        html += "</td></tr></table>"
        return html

    def _kw_item(self, label_html, desc=None, bottom_border=True):
        """section 内一条记录（返回 <tr>）。名称一行，描述缩进第二行。"""
        text_sec = self._t('text_secondary', '#6C757D')
        body_size = self._get_body_size()
        fs_desc = max(10, int(body_size * 0.78))
        border_color = self._t('border_color', '#DEE2E6')
        border = f"border-bottom:1px solid {border_color};" if bottom_border else ""
        m = self._kw_metrics()

        cell = f"<td style='{border}padding:{m['item_v']}px 0;'>{label_html}"
        if desc:
            cell += (
                f"<br><span style='color:{text_sec};font-size:{fs_desc}px;'>"
                f"&nbsp;&nbsp;&nbsp;{desc}</span>"
            )
        cell += "</td>"
        return f"<tr>{cell}</tr>"

    def _kw_kpi_grid(self, items):
        """等宽 KPI 卡片网格。items = [(标签, 数值, 颜色), ...]"""
        if not items:
            return ''
        border_color = self._t('border_color', '#DEE2E6')
        text_sec = self._t('text_secondary', '#6C757D')
        ff = self.kwlist_font_family
        m = self._kw_metrics()
        n = len(items)
        width = int(100 / n)
        cells = ''
        for label, value, color in items:
            cells += (
                f"<td width='{width}%' valign='top' style='border:1px solid {border_color};"
                f"background-color:{self._kw_soft_bg(color)};"
                f"padding:{m['pad_v'] // 2}px {m['pad_h'] // 2}px;'>"
                f"<span style='color:{text_sec};font-size:{m['small']}px;"
                f"font-family:{ff};'>{label}</span><br>"
                f"<span style='color:{self._kw_text_color(color)};"
                f"font-size:{self._kw_h2()}px;font-weight:bold;"
                f"font-family:{ff};'>{value}</span></td>"
            )
        return (
            f"<table width='100%' cellspacing='{max(6, m['gap'] // 2)}' cellpadding='0' "
            f"style='margin-bottom:{m['gap']}px;'><tr>{cells}</tr></table>"
        )

    def _kw_link(self, href, text, color=None, bold=None):
        """统一链接。color=None 用默认 accent_color；亮色自动压暗保证可读。"""
        if bold is None:
            bold = self.link_bold
        c = self._kw_text_color(color if color else self._t('accent_color', '#0078D4'))
        fs = self._get_body_size()
        style = (
            f"font-size:{fs}px;color:{c};"
            f"font-weight:{'bold' if bold else 'normal'};"
            f"font-style:{'italic' if self.link_italic else 'normal'};"
            f"text-decoration:none;"
        )
        return f"<a href='{href}' style='{style}'>{text}</a>"

    def _kw_back_link(self, href='back:list', text=None):
        if text is None:
            text = language_manager.tr('kw_back_to_list')
        return (
            f"<p style='margin:0 0 12px 0;'>"
            f"{self._kw_link(href, text, color=self._t('text_secondary', '#6C757D'))}"
            f"</p>"
        )

    # ====== 词频分析视图 ======

    def _update_freq_tab_styles(self, active_page):
        from ..core.theme_manager import theme_manager
        accent = theme_manager.get('accent_color', '#0078D4')
        bg = theme_manager.get('card_bg', '#FFFFFF')
        bdr = theme_manager.get('border_color', '#DEE2E6')
        btn_r = theme_manager.get('button_radius', '6px')
        tabs = [
            (self._freq_btn_overview, 'overview'),
            (self._freq_btn_replace, 'replace'),
            (self._freq_btn_recycle, 'recycle_bin'),
        ]
        for btn, page in tabs:
            if page == active_page:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {accent};
                        color: #FFFFFF;
                        border: none;
                        border-radius: {btn_r};
                        padding: 6px 18px;
                        font-size: 14px;
                        font-weight: bold;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {bg};
                        color: #333333;
                        border: 1px solid {bdr};
                        border-radius: {btn_r};
                        padding: 6px 18px;
                        font-size: 14px;
                    }}
                    QPushButton:hover {{ background-color: #F0F0F0; }}
                """)

    def _switch_freq_page(self, page):
        self._freq_page = page
        self.render_frequency_view()

    def render_frequency_view(self):
        """渲染词频分析视图"""
        self.search_bar.setVisible(False)
        self._filter_panel.setVisible(False)
        self._layout_save_btn.setVisible(False)
        self._layout_reset_btn.setVisible(False)
        self._isolated_btn.setVisible(True)
        self._export_png_btn.setVisible(False)
        self._freq_tab_bar.setVisible(True)
        self._list_type_filter.setVisible(False)
        
        novel_dir = get_novel_dir()
        if not os.path.exists(novel_dir):
            self.keyword_list_text.setHtml(f"<p style='color:#FFAA00;'>{language_manager.tr('set_novel_dir_first')}</p>")
            return
        
        page = getattr(self, '_freq_page', 'overview')
        self._freq_page = page
        body_size = self._get_body_size()
        self._update_freq_tab_styles(page)
        
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        rejected_count = 0
        if os.path.exists(freq_file):
            try:
                with open(freq_file, 'r', encoding='utf-8') as f:
                    _fdata = json.load(f)
                rejected_count = len(_fdata.get('rejected_words', []))
            except Exception:
                pass
        self._freq_btn_recycle.setText(
            language_manager.tr('kw_recycle_bin_with_count').format(count=rejected_count)
            if rejected_count else language_manager.tr('kw_freq_recycle_btn'))
        
        html = ""
        data = None
        if os.path.exists(freq_file):
            try:
                with open(freq_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if page == 'overview':
                    html += self._render_freq_overview(data)
                elif page == 'recycle_bin':
                    html += self._render_freq_recycle_bin(data)
                else:
                    html += self._render_freq_replace(data)
            except Exception:
                html += f"<p style='color:#FF3333;'>{language_manager.tr('kw_freq_file_corrupted')}</p>"
        else:
            html += f"<p style='color:#666;'>{language_manager.tr('kw_freq_no_data')}</p>"

        self._freq_data = data
        self.keyword_list_text.setHtml(html)
    
    def _freq_heat_color(self, heat_factor):
        """计算热度颜色"""
        r = int(10 + heat_factor * (0 - 10))
        g = int(60 + heat_factor * (255 - 60))
        b = int(40 + heat_factor * (65 - 40))
        return f"#{r:02x}{g:02x}{b:02x}"
    
    def _render_freq_overview(self, data):
        """渲染词频总览"""
        lm = language_manager.tr
        html = ""
        words = data.get('words', {})
        total_chapters = data.get('total_chapters', 0)
        is_replace = data.get('is_replace', {})
        body_size = self._get_body_size()
        body_color = self._get_body_color()
        fs_small = max(10, int(body_size * 0.8))
        
        max_count = 0
        matched = 0
        for w, info in words.items():
            cnt = info.get('total_occurrences', 0)
            if cnt > max_count:
                max_count = cnt
            if info.get('type', '?') != '?':
                matched += 1
        
        if max_count == 0:
            max_count = 1
        log_max = log1p(max_count)
        
        accent_color = self._t('accent_color', '#0078D4')
        text_secondary = self._t('text_secondary', '#6C757D')
        warn_color = self._t('warn_color', '#FF8C00')
        border_color = self._t('border_color', '#DEE2E6')
        body_color = self._get_body_color()
        error_color = self._t('error_color', '#DC3545')

        # --- 顶部 KPI 四卡 ---
        html += self._kw_kpi_grid([
            (lm('kw_kpi_chapters'), total_chapters, accent_color),
            (lm('kw_kpi_words'), len(words), accent_color),
            (lm('kw_kpi_matched'), matched, self._t('success_color', '#28A745')),
            (lm('kw_kpi_unmatched'), len(words) - matched, warn_color),
        ])

        # --- 扫描信息 + TOP5 ---
        top5 = sorted(words.items(), key=lambda x: x[1].get('total_occurrences', 0), reverse=True)[:5]
        top5_str = '&nbsp;&nbsp;'.join(
            f"{self._kw_badge(w, accent_color, solid=False)}"
            f"<span style='color:{text_secondary};font-size:{fs_small}px;'>"
            f"&nbsp;{info.get('total_occurrences', 0)}</span>"
            for w, info in top5
        )
        html += (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:12px;'>"
            f"<tr><td align='left' style='color:{text_secondary};font-size:{fs_small}px;'>"
            f"{lm('kw_last_scan').format(time=data.get('scan_time', '?'))}</td></tr>"
            f"<tr><td align='left' style='padding-top:6px;'>"
            f"<span style='color:{text_secondary};font-size:{fs_small}px;'>{lm('kw_top5_label')}</span>"
            f"{top5_str}</td></tr></table>"
        )

        # --- 明细表 ---
        sorted_words = sorted(words.items(), key=lambda x: x[1].get('total_occurrences', 0), reverse=True)
        rejected_words = set(data.get('rejected_words', []))
        visible_words = [w for w, _ in sorted_words if w not in rejected_words]
        all_checked = all(w in self._selected_freq_words for w in visible_words) if visible_words else False
        master_check = '☑' if all_checked else '☐'

        th_style = (
            f"background-color:{self._kw_soft_bg(accent_color)};"
            f"border-bottom:2px solid {accent_color};padding:8px 6px;"
            f"color:{accent_color};font-weight:bold;"
        )
        header = (
            f"<tr>"
            f"<td width='34' align='center' style='{th_style}'>"
            f"<a href='freq:overview:toggle_all' style='color:{accent_color};"
            f"text-decoration:none;font-size:16px;'>{master_check}</a></td>"
            f"<td align='left' style='{th_style}'>{lm('kw_col_word')}</td>"
            f"<td width='90' align='center' style='{th_style}'>{lm('kw_col_type')}</td>"
            f"<td width='60' align='center' style='{th_style}'>{lm('kw_col_chapters')}</td>"
            f"<td width='60' align='right' style='{th_style}'>{lm('kw_col_count')}</td>"
            f"<td width='150' align='left' style='{th_style}'>{lm('kw_col_heat')}</td>"
            f"<td width='64' align='center' style='{th_style}'>{lm('actions')}</td>"
            f"</tr>"
        )

        rows = ''
        for idx, (word, info) in enumerate(sorted_words):
            if word in rejected_words:
                continue
            wtype = info.get('type', '?')
            ch_count = len(info.get('chapters', {}))
            total = info.get('total_occurrences', 0)
            hf = log1p(total) / log_max
            hc = self._freq_heat_color(hf)
            is_replaced = word in is_replace
            checked = '☑' if word in self._selected_freq_words else '☐'

            if is_replaced:
                target = is_replace[word]
                name_display = (
                    f"<span style='color:{text_secondary};'>{word}</span>"
                    f"<span style='color:{text_secondary};font-size:{fs_small}px;'>"
                    f"&nbsp;→&nbsp;{target}</span>"
                )
            else:
                name_display = (
                    f"<span style='color:{self._kw_text_color(hc)};"
                    f"font-weight:bold;'>{word}</span>"
                )

            if wtype == '?':
                type_cell = f"<span style='color:{warn_color};font-size:{fs_small}px;'>{lm('kw_kpi_unmatched')}</span>"
            else:
                type_cell = self._kw_badge(
                    self._list_type_labels().get(wtype, wtype),
                    self._kw_color(wtype),
                    solid=False,
                )

            bar_px = max(2, int(hf * 96))
            rest_px = 96 - bar_px
            row_bg = (f"bgcolor='{self._kw_mix('#000000', 0.02)}'" if idx % 2 == 0 else '')
            cell_style = f"border-bottom:1px solid {border_color};padding:6px;"

            rows += (
                f"<tr {row_bg}>"
                f"<td align='center' style='{cell_style}'>"
                f"<a href='freq:overview:toggle:{word}' style='color:{accent_color};"
                f"text-decoration:none;font-size:16px;'>{checked}</a></td>"
                f"<td align='left' style='{cell_style}font-size:{body_size}px;'>{name_display}</td>"
                f"<td align='center' style='{cell_style}'>{type_cell}</td>"
                f"<td align='center' style='{cell_style}color:{body_color};"
                f"font-size:{fs_small}px;'>{ch_count}</td>"
                f"<td align='right' style='{cell_style}color:{body_color};"
                f"font-size:{fs_small}px;'>{total}</td>"
                f"<td align='left' style='{cell_style}'>"
                f"<table cellspacing='0' cellpadding='0'><tr>"
                f"<td width='{bar_px}' bgcolor='{hc}'><font size='1'>&nbsp;</font></td>"
                f"<td width='{rest_px}' bgcolor='{self._kw_mix(hc, 0.10)}'><font size='1'>&nbsp;</font></td>"
                f"<td style='color:{text_secondary};font-size:10px;'>&nbsp;{int(hf * 100)}%</td>"
                f"</tr></table></td>"
                f"<td align='center' style='{cell_style}'>"
                f"{self._kw_button(f'freq:reject:{word}', lm('kw_reject_btn'), error_color, solid=False, size=fs_small)}"
                f"</td>"
                f"</tr>"
            )

        html += (
            f"<table width='100%' cellspacing='0' cellpadding='0' "
            f"style='margin-bottom:16px;'>{header}{rows}</table>"
        )

        sel_count = len(self._selected_freq_words)
        if sel_count:
            html += (
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:16px;'>"
                f"<tr><td style='border:1px solid {accent_color};"
                f"background-color:{self._kw_soft_bg(accent_color)};padding:10px 16px;'>"
                f"<span style='color:{body_color};font-size:{body_size}px;'>"
                f"{lm('kw_selected_words').format(count=sel_count)}&nbsp;&nbsp;&nbsp;</span>"
                f"{self._kw_button('freq:overview:batch_reject', lm('kw_batch_reject').format(count=sel_count), error_color)}"
                f"</td></tr></table>"
            )
        return html
    
    def _render_freq_replace(self, data):
        """渲染替换关联页面"""
        lm = language_manager.tr
        html = ""
        words = data.get('words', {})
        total_chapters = data.get('total_chapters', 0)
        is_replace = data.get('is_replace', {})
        split_idx = max(1, total_chapters // 3)
        body_size = self._get_body_size()
        body_color = self._get_body_color()
        fs_small = max(10, int(body_size * 0.8))
        
        keywords_list = keyword_manager.load_keywords()
        kw_names = [kw.get('name', '') for kw in keywords_list if kw.get('type', '?') != '?']
        
        accent_color = self._t('accent_color', '#0078D4')
        text_secondary = self._t('text_secondary', '#6C757D')
        border_color = self._t('border_color', '#DEE2E6')
        error_color = self._t('error_color', '#DC3545')
        warning_color = self._t('warning_color', '#FFC107')
        stale_candidates = [(w, info) for w, info in words.items() if info.get('is_stale', False) or w in is_replace]
        if not stale_candidates:
            html += f"<p style='color:{text_secondary}; font-size:{body_size}px;'>{lm('kw_no_stale_candidates')}</p>"
            return html

        html += f"<p style='color:{body_color}; font-size:{body_size}px; margin-bottom:12px;'>{lm('kw_stale_intro')}</p>"

        th_style = (
            f"background-color:{self._kw_soft_bg(accent_color)};"
            f"border-bottom:2px solid {accent_color};padding:8px 6px;"
            f"color:{accent_color};font-weight:bold;"
        )
        html += "<table width='100%' cellspacing='0' cellpadding='0'>"
        html += (
            f"<tr>"
            f"<td align='left' style='{th_style}'>{lm('kw_col_stale_word')}</td>"
            f"<td align='center' style='{th_style}'>{lm('kw_col_front_period').format(end=split_idx)}</td>"
            f"<td align='center' style='{th_style}'>{lm('kw_col_back_period').format(start=split_idx + 1, end=total_chapters)}</td>"
            f"<td align='center' style='{th_style}'>{lm('kw_col_last_seen')}</td>"
            f"<td align='center' style='{th_style}'>{lm('kw_col_replace_with')}</td>"
            f"<td align='center' style='{th_style}'>{lm('actions')}</td>"
            f"</tr>"
        )

        for idx, (word, info) in enumerate(stale_candidates):
            dist = info.get('chapter_distribution', [])
            front_count = sum(dist[:split_idx]) if dist else 0
            back_count = sum(dist[split_idx:]) if dist else 0

            last_ch = "?"
            chapters_dict = info.get('chapters', {})
            if chapters_dict:
                ch_nums = sorted(int(k) for k in chapters_dict.keys())
                if ch_nums:
                    last_ch = lm('kw_chapter_n').format(n=ch_nums[-1])

            row_bg = (f"bgcolor='{self._kw_mix('#000000', 0.02)}'" if idx % 2 == 0 else '')
            cell = f"border-bottom:1px solid {border_color};padding:6px;"
            num_cell = f"{cell}text-align:center;color:{body_color};font-size:{fs_small}px;"

            if word in is_replace:
                target = is_replace[word]
                html += (
                    f"<tr {row_bg}>"
                    f"<td style='{cell}color:{text_secondary};font-size:{body_size}px;'>{word}</td>"
                    f"<td style='{num_cell}'>{front_count}</td>"
                    f"<td style='{num_cell}'>{back_count}</td>"
                    f"<td style='{num_cell}'>{last_ch}</td>"
                    f"<td align='center' style='{cell}'>"
                    f"{self._kw_badge(target, accent_color, solid=False)}</td>"
                    f"<td align='center' style='{cell}'>"
                    f"{self._kw_button(f'freq:unreplace:{word}', lm('kw_unlink_btn'), error_color, solid=False, size=fs_small)}"
                    f"</td></tr>"
                )
            else:
                html += (
                    f"<tr {row_bg}>"
                    f"<td style='{cell}color:{warning_color};font-size:{body_size}px;"
                    f"font-weight:bold;'>{word}</td>"
                    f"<td style='{num_cell}'>{front_count}</td>"
                    f"<td style='{num_cell}'>{back_count}</td>"
                    f"<td style='{num_cell}'>{last_ch}</td>"
                    f"<td align='center' style='{cell}'>—</td>"
                    f"<td align='center' style='{cell}'>"
                    f"{self._kw_button(f'freq:replace:{word}', lm('kw_select_target_btn'), accent_color, solid=False, size=fs_small)}"
                    f"</td></tr>"
                )
        html += "</table>"
        return html
    
    def _handle_freq_replace(self, stale_word):
        """处理词频替换操作"""
        lm = language_manager.tr
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        keywords_list = keyword_manager.load_keywords()
        kw_names = [kw.get('name', '') for kw in keywords_list if kw.get('type', '?') != '?']
        
        dialog = QDialog(self)
        dialog.setWindowTitle(lm('kw_replace_relation_title').format(word=stale_word))
        layout = QFormLayout(dialog)
        combo = QComboBox()
        combo.addItems(kw_names)
        layout.addRow(lm('kw_replace_relation_prompt').format(word=stale_word), combo)
        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addRow(btn_box)
        
        if dialog.exec_() == QDialog.Accepted:
            target = combo.currentText()
            if target:
                data.setdefault('is_replace', {})[stale_word] = target
                with open(freq_file, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                self.render_frequency_view()
    
    def _handle_freq_unreplace(self, stale_word):
        """取消词频替换"""
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        if 'is_replace' in data and stale_word in data['is_replace']:
            del data['is_replace'][stale_word]
            with open(freq_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        self.render_frequency_view()

    def _handle_freq_reject(self, word):
        """剔除关键词（移至回收桶）"""
        lm = language_manager.tr
        if not self._rejected_confirm_disabled:
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Question)
            msg.setWindowTitle(lm('kw_reject_confirm_title'))
            msg.setText(lm('kw_reject_confirm_message').format(word=word))
            cb = QCheckBox(lm('kw_dont_ask_again'))
            msg.setCheckBox(cb)
            msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            msg.setDefaultButton(QMessageBox.Yes)
            if msg.exec_() != QMessageBox.Yes:
                return
            if cb.isChecked():
                self._rejected_confirm_disabled = True
                ConfigManager.set('Frequency', 'reject_confirm_disabled', '1')

        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return

        try:
            with open(freq_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            data = {}

        rejected = data.setdefault('rejected_words', [])
        if word not in rejected:
            rejected.append(word)
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self.render_frequency_view()

    def _handle_freq_overview_toggle_all(self):
        """全选/取消全选总览页所有词"""
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        words = data.get('words', {})
        rejected_words = set(data.get('rejected_words', []))
        visible_words = [w for w in words if w not in rejected_words]

        all_checked = all(w in self._selected_freq_words for w in visible_words) if visible_words else False
        if all_checked:
            self._selected_freq_words.clear()
        else:
            for w in visible_words:
                self._selected_freq_words.add(w)
        self.render_frequency_view()

    def _handle_freq_overview_batch_reject(self):
        """批量剔除选中的词"""
        if not self._selected_freq_words:
            return
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        rejected = data.setdefault('rejected_words', [])
        for word in list(self._selected_freq_words):
            if word not in rejected:
                rejected.append(word)
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self._selected_freq_words.clear()
        self.render_frequency_view()

    def _handle_freq_recycle_toggle_all(self):
        """全选/取消全选回收桶"""
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        rejected = data.get('rejected_words', [])
        all_checked = all(w in self._selected_rejected_words for w in rejected) if rejected else False
        if all_checked:
            self._selected_rejected_words.clear()
        else:
            for w in rejected:
                self._selected_rejected_words.add(w)
        self.render_frequency_view()

    def _render_freq_recycle_bin(self, data):
        """渲染回收桶"""
        lm = language_manager.tr
        body_size = self._get_body_size()
        body_color = self._get_body_color()
        fs_small = max(10, int(body_size * 0.8))
        accent_color = self._t('accent_color', '#0078D4')
        border_color = self._t('border_color', '#DEE2E6')
        text_secondary = self._t('text_secondary', '#6C757D')

        rejected = data.get('rejected_words', [])
        if not rejected:
            return (
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:16px;'>"
                f"<tr><td align='center' style='border:1px solid {border_color};"
                f"padding:40px;color:{text_secondary};font-size:{body_size}px;'>"
                f"{lm('kw_recycle_empty')}</td></tr></table>"
            )

        html = (
            f"<p style='color:{text_secondary};font-size:{fs_small}px;margin:0 0 12px 0;'>"
            f"{lm('kw_recycle_summary').format(count=len(rejected))}</p>"
        )

        th_style = (
            f"background-color:{self._kw_soft_bg(accent_color)};"
            f"border-bottom:2px solid {accent_color};padding:8px 6px;"
            f"color:{accent_color};font-weight:bold;"
        )
        all_checked_recycle = all(w in self._selected_rejected_words for w in rejected)
        master_check_r = '☑' if all_checked_recycle else '☐'
        html += (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:16px;'>"
            f"<tr>"
            f"<td width='40' align='center' style='{th_style}'>"
            f"<a href='freq:recycle:toggle_all' style='color:{accent_color};"
            f"text-decoration:none;font-size:16px;'>{master_check_r}</a></td>"
            f"<td align='left' style='{th_style}'>{lm('kw_col_word')}</td>"
            f"<td width='200' align='center' style='{th_style}'>{lm('actions')}</td>"
            f"</tr>"
        )

        for idx, word in enumerate(rejected):
            checked = '☑' if word in self._selected_rejected_words else '☐'
            row_bg = (f"bgcolor='{self._kw_mix('#000000', 0.02)}'" if idx % 2 == 0 else '')
            cell = f"border-bottom:1px solid {border_color};padding:6px;"
            html += (
                f"<tr {row_bg}>"
                f"<td align='center' style='{cell}'>"
                f"<a href='freq:recycle:toggle:{word}' style='color:{accent_color};"
                f"text-decoration:none;font-size:16px;'>{checked}</a></td>"
                f"<td align='left' style='{cell}font-size:{body_size}px;color:{body_color};'>"
                f"{word}</td>"
                f"<td align='center' style='{cell}'>"
                f"{self._kw_button(f'freq:recycle:restore:{word}', lm('kw_restore_btn'), accent_color, solid=False, size=fs_small)}"
                f"&nbsp;"
                f"{self._kw_button(f'freq:recycle:add_stopwords:{word}', lm('kw_add_stopwords_btn'), text_secondary, solid=False, size=fs_small)}"
                f"</td></tr>"
            )

        html += "</table>"

        sel_count = len(self._selected_rejected_words)
        html += (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:8px;'>"
            f"<tr><td style='padding:4px 0;'>"
            f"{self._kw_button('freq:recycle:clear', lm('kw_clear_all_btn'), text_secondary, solid=False, size=fs_small)}"
        )
        if sel_count:
            html += (
                f"&nbsp;&nbsp;"
                f"{self._kw_button('freq:recycle:restore_selected', lm('kw_restore_selected').format(count=sel_count), accent_color, size=fs_small)}"
                f"&nbsp;&nbsp;"
                f"{self._kw_button('freq:recycle:add_stopwords_selected', lm('kw_add_stopwords_selected').format(count=sel_count), accent_color, solid=False, size=fs_small)}"
            )
        html += "</td></tr></table>"
        return html

    def _handle_freq_recycle_toggle(self, word):
        if word in self._selected_rejected_words:
            self._selected_rejected_words.discard(word)
        else:
            self._selected_rejected_words.add(word)
        self.render_frequency_view()

    def _handle_freq_recycle_restore(self, words):
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        rejected = data.get('rejected_words', [])
        data['rejected_words'] = [w for w in rejected if w not in words]
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self._selected_rejected_words.difference_update(words)
        self.render_frequency_view()

    def _handle_freq_recycle_clear(self):
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        data['rejected_words'] = []
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self._selected_rejected_words.clear()
        self.render_frequency_view()

    def _handle_freq_recycle_add_stopwords(self, words):
        sw_file = os.path.join(get_novel_config_dir(), "user_stopwords.json")
        # 权威格式与 create_tab 模板一致：{"stopwords": [...], "regex_patterns": [...]}
        # 兼容读取旧版纯 list 格式，写回时统一为 dict
        existing = {"stopwords": [], "regex_patterns": []}
        if os.path.exists(sw_file):
            try:
                with open(sw_file, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    existing["stopwords"] = list(loaded.get("stopwords", []))
                    existing["regex_patterns"] = list(loaded.get("regex_patterns", []))
                elif isinstance(loaded, list):
                    existing["stopwords"] = loaded
            except Exception:
                pass
        changed = False
        for w in words:
            if w not in existing["stopwords"]:
                existing["stopwords"].append(w)
                changed = True
        if changed:
            with open(sw_file, 'w', encoding='utf-8') as f:
                json.dump(existing, f, ensure_ascii=False, indent=2)
        # 从回收桶移除已加入停用词的词
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if os.path.exists(freq_file):
            with open(freq_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            rejected = data.get('rejected_words', [])
            data['rejected_words'] = [w for w in rejected if w not in words]
            with open(freq_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        self._selected_rejected_words.difference_update(words)
        self.render_frequency_view()

    def _handle_freq_clear_records(self):
        reply = QMessageBox.question(
            self, language_manager.tr('kw_clear_records_title'),
            language_manager.tr('kw_clear_records_message'),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        rejected = data.get('rejected_words', [])
        keep = {}
        if rejected:
            keep['rejected_words'] = rejected
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(keep, f, ensure_ascii=False, indent=2)
        self.render_frequency_view()

    # ====== 神经网络图视图 ======
    
    def render_neural_view(self):
        """渲染神经网络图视图"""
        self.search_bar.setVisible(True)
        self._filter_panel.setVisible(True)
        self._layout_save_btn.setVisible(True)
        self._layout_reset_btn.setVisible(True)
        self._isolated_btn.setVisible(True)
        self._export_png_btn.setVisible(True)
        self._freq_tab_bar.setVisible(False)
        self._list_type_filter.setVisible(False)
        
        keywords = keyword_manager.load_keywords()
        self.network_graph_view.set_double_click_callback(self._on_graph_node_double_clicked)
        self.network_graph_view.set_right_click_callback(self._on_graph_node_right_click)
        self.network_graph_view.set_edge_right_click_callback(self._on_graph_edge_right_click)
        
        freq_data = None
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if os.path.exists(freq_file):
            try:
                with open(freq_file, 'r', encoding='utf-8') as f:
                    freq_data = json.load(f)
            except Exception:
                pass
        
        self.network_graph_view.build_graph(keywords, freq_data)
        self.network_graph_view.load_layout(self._get_graph_layout_path())
        logger.info("神经网络图已构建")
    
    def _render_neural_view_lazy(self):
        """延迟渲染神经网络图（带缓存）"""
        self.search_bar.setVisible(True)
        self._filter_panel.setVisible(True)
        self._layout_save_btn.setVisible(True)
        self._layout_reset_btn.setVisible(True)
        self._isolated_btn.setVisible(True)
        self._export_png_btn.setVisible(True)
        
        self.network_graph_view.set_double_click_callback(self._on_graph_node_double_clicked)
        self.network_graph_view.set_right_click_callback(self._on_graph_node_right_click)
        self.network_graph_view.set_edge_right_click_callback(self._on_graph_edge_right_click)
        
        keywords = keyword_manager.load_keywords()
        current_hash = hashlib.md5(str(keywords).encode()).hexdigest()[:16]
        
        if (self._neural_graph_built and 
            self._neural_graph_hash == current_hash and 
            len(self.network_graph_view.node_items) > 0):
            logger.info("使用缓存的网络图，跳过重新构建")
            return
        
        logger.info("数据已变化或首次构建，开始异步构建网络图...")
        self._neural_graph_hash = current_hash
        self._show_graph_loading_hint()
        QTimer.singleShot(50, self._build_graph_async)
    
    def _get_graph_layout_path(self):
        """获取布局文件路径"""
        return os.path.join(get_base_dir(), "graph_layout.json")
    
    def _show_graph_loading_hint(self):
        """显示加载提示"""
        if not hasattr(self, '_loading_label'):
            self._loading_label = QLabel(language_manager.tr('kw_building_graph'))
            self._loading_label.setAlignment(Qt.AlignCenter)
            self._loading_label.setParent(self.network_graph_view.viewport())
        
        self._loading_label.setGeometry(self.network_graph_view.viewport().rect())
        self._loading_label.raise_()
        self._loading_label.setVisible(True)
        QApplication.processEvents()
    
    def _build_graph_async(self):
        """异步构建网络图"""
        try:
            keywords = keyword_manager.load_keywords()
            freq_data = None
            freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
            if os.path.exists(freq_file):
                try:
                    with open(freq_file, 'r', encoding='utf-8') as f:
                        freq_data = json.load(f)
                except Exception:
                    pass

            progress = QProgressDialog(
                language_manager.tr('kw_building_graph'), language_manager.tr('cancel'), 0, 0, self)
            progress.setWindowTitle(language_manager.tr('view_neural'))
            progress.setWindowModality(Qt.WindowModal)
            progress.setMinimumDuration(500)
            progress.show()
            QApplication.processEvents()
            
            self.network_graph_view.build_graph(keywords, freq_data)
            self.network_graph_view.load_layout(self._get_graph_layout_path())
            
            progress.close()
            
            if hasattr(self, '_loading_label'):
                self._loading_label.setVisible(False)
            
            self._neural_graph_built = True
            logger.info("网络图构建完成并已缓存")
        except Exception as e:
            logger.error(f"构建网络图失败: {e}", exc_info=True)
            if hasattr(self, '_loading_label'):
                self._loading_label.setText(
                    language_manager.tr('kw_build_failed').format(error=str(e)))
    
    def _save_graph_layout(self):
        """保存布局"""
        path = self._get_graph_layout_path()
        if self.network_graph_view.save_layout(path):
            logger.info("[OK] 布局已保存")
    
    def _reset_graph_layout(self):
        """重置布局"""
        path = self._get_graph_layout_path()
        if os.path.exists(path):
            os.remove(path)
        self.network_graph_view.clear_saved_positions()
        keywords = keyword_manager.load_keywords()
        self.network_graph_view.build_graph(keywords)
        logger.info("[OK] 布局已重置，重新计算力导向位置")
    
    def _detect_isolated_nodes(self):
        """检测孤立节点"""
        isolated = self.network_graph_view.get_isolated_nodes()
        if not isolated:
            logger.info("[OK] 没有孤立节点，所有节点都有连线")
            return
        
        all_kw = keyword_manager.load_keywords()
        kw_map = {k.get('name', ''): k for k in all_kw} if all_kw else {}
        logger.warning(f"[WARN] 发现 {len(isolated)} 个孤立节点:")
        for name in isolated:
            kw = kw_map.get(name, {})
            desc = kw.get('description', '') if kw else ''
            logger.warning(f"  - {name}: {desc}")
    
    def _export_graph_png(self):
        """导出PNG图片"""
        default_name = os.path.join(get_novel_dir(), "graph_export.png")
        filepath, _ = QFileDialog.getSaveFileName(
            self, language_manager.tr('kw_export_neural_png'), default_name, "PNG (*.png)"
        )
        if filepath:
            if self.network_graph_view.export_to_png(filepath):
                logger.info(f"[OK] 已导出: {filepath}")
            else:
                logger.error("[ERR] 导出失败")
    
    def _on_filter_changed(self, node_type, state):
        """过滤条件改变"""
        visible = state == Qt.Checked
        self.network_graph_view.toggle_node_filter(node_type, visible)
        self.network_graph_view.apply_filter()
    
    def _on_graph_search(self):
        """搜索节点或路径"""
        text = self.search_bar.text().strip()
        if not text:
            self.network_graph_view.clear_path_highlight()
            return
        
        if "->" in text:
            parts = [p.strip() for p in text.split("->")]
            if len(parts) == 2:
                a, b = parts
                path = self.network_graph_view.find_shortest_path(a, b)
                if path:
                    self.network_graph_view.highlight_path(path)
                    logger.info(f"[OK] 路径: {' → '.join(path)}")
                else:
                    logger.warning(f"[WARN] 未找到 {a} 到 {b} 的路径")
            return
        
        self.network_graph_view.focus_on_node(text)
    
    # ====== 节点和边的事件处理 ======
    
    def _on_graph_node_right_click(self, node_name, screen_pos, scene_pos):
        """节点右键菜单"""
        lm = language_manager.tr
        menu = QMenu()
        
        modify_menu = menu.addMenu(lm('kw_menu_modify'))
        rename_action = modify_menu.addAction(lm('kw_menu_rename'))
        modify_menu.addSeparator()
        
        type_submenu = modify_menu.addMenu(lm('kw_menu_category'))
        type_map = {
            'character': lm('filter_character'),
            'skill': lm('filter_skill'),
            'location': lm('filter_location'),
            'item': lm('filter_item'),
            'foreshadowing': lm('filter_foreshadowing'),
            'adventure': lm('filter_adventure'),
            'faction': lm('filter_faction'),
            'time_point': lm('filter_time_point'),
            'relationship': lm('filter_relationship'),
            'custom': lm('keyword_type_custom')
        }
        
        keywords = keyword_manager.load_keywords()
        current_type = 'custom'
        for kw in keywords:
            if kw.get('name') == node_name:
                current_type = kw.get('type', 'custom')
                break
        
        type_actions = {}
        for type_id, type_name in type_map.items():
            action = type_submenu.addAction(type_name)
            action.setData(type_id)
            action.setCheckable(True)
            if type_id == current_type:
                action.setChecked(True)
                font = action.font()
                font.setBold(True)
                action.setFont(font)
            type_actions[type_id] = action
        
        menu.addSeparator()
        delete_action = menu.addAction(lm('kw_delete'))
        
        action = menu.exec_(screen_pos)
        
        if action == rename_action:
            self._rename_graph_node(node_name)
        elif action in type_actions.values():
            new_type = action.data()
            self._change_node_type(node_name, new_type)
        elif action == delete_action:
            self._delete_graph_node(node_name)
    
    def _rename_graph_node(self, node_name):
        """重命名节点"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        target_kw = None
        for kw in keywords:
            if kw.get('name') == node_name:
                target_kw = kw
                break
        if not target_kw:
            return
        
        new_name, ok = QInputDialog.getText(
            self, lm('kw_rename_node_title'),
            lm('kw_rename_node_prompt'),
            text=node_name
        )
        if ok and new_name and new_name != node_name:
            if any(kw.get('name') == new_name for kw in keywords):
                QMessageBox.warning(self, lm('error'), lm('kw_node_exists').format(name=new_name))
                return
            
            keyword_manager.rename_keyword(node_name, new_name)
            self._invalidate_neural_cache()
            
            if node_name in self.network_graph_view.node_items:
                old_item_data = self.network_graph_view.node_items.pop(node_name)
                old_item = old_item_data['item']
                
                target_kw['name'] = new_name
                old_item.node_name = new_name
                
                fm = QFontMetrics(old_item._name_font)
                old_item._text_w = fm.horizontalAdvance(new_name)
                max_w = 160
                if old_item._text_w > max_w:
                    smaller_size = old_item._style.font_size
                    while smaller_size > max(8, old_item._style.font_size - 6):
                        smaller_size -= 1
                        test_font = QFont('Microsoft YaHei', smaller_size, QFont.Bold)
                        test_fm = QFontMetrics(test_font)
                        if test_fm.horizontalAdvance(new_name) <= max_w:
                            old_item._name_font = test_font
                            old_item._text_w = test_fm.horizontalAdvance(new_name)
                            break
                
                self.network_graph_view.node_items[new_name] = {'item': old_item, 'keyword': target_kw}
                old_item.update()
            
            self.refresh_keywords()
            logger.info(f"[OK] 节点已重命名: {node_name} → {new_name}")
    
    def _change_node_type(self, node_name, new_type):
        """更改节点类型"""
        keywords = keyword_manager.load_keywords()
        target_kw = None
        for kw in keywords:
            if kw.get('name') == node_name:
                target_kw = kw
                break
        if not target_kw:
            return
        
        type_colors = KeywordTab._list_type_colors()
        
        old_type = target_kw.get('type', 'custom')
        target_kw['type'] = new_type
        color = type_colors.get(new_type, theme_manager.get('text_secondary', '#6C757D'))
        target_kw['color'] = color
        
        keyword_manager.update_keyword(node_name, new_type, target_kw.get('description', ''), color)
        self._invalidate_neural_cache()
        
        if node_name in self.network_graph_view.node_items:
            item = self.network_graph_view.node_items[node_name]['item']
            item.node_type = new_type
            item.base_color = QColor(color)
            item.update()
        
        logger.info(f"[OK] 节点类型已更改: {node_name} ({old_type} → {new_type})")
    
    def _delete_graph_node(self, node_name):
        """删除节点"""
        reply = QMessageBox.question(
            self, language_manager.tr('confirm_delete'),
            language_manager.tr('kw_delete_node_confirm').format(name=node_name),
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            keyword_manager.delete_keyword(node_name)
            self.network_graph_view.remove_node(node_name)
            self._invalidate_neural_cache()
            logger.info(f"[OK] 节点已删除: {node_name}")
            self.refresh_keywords()
    
    def _invalidate_neural_cache(self):
        """使神经图缓存失效"""
        self._neural_graph_built = False
        self._neural_graph_hash = None
        logger.info("神经图缓存已失效，下次切换将重新构建")
    
    def _on_graph_edge_right_click(self, edge, screen_pos):
        """边右键菜单"""
        menu = QMenu()
        delete_edge = menu.addAction(language_manager.tr('kw_delete_edge'))
        action = menu.exec_(screen_pos)
        
        if action == delete_edge:
            from_name = edge.from_node.node_name
            to_name = edge.to_node.node_name
            rel_type = edge.rel_type
            keyword_manager.remove_relationship(from_name, to_name, rel_type)
            self.network_graph_view.remove_edge(edge)
            self._invalidate_neural_cache()
            logger.info(f"[OK] 连线已删除: {from_name} -- {to_name}")
    
    def _on_graph_node_double_clicked(self, node_name):
        """节点双击事件"""
        keywords = keyword_manager.load_keywords()
        node_type = None
        for kw in keywords:
            if kw.get('name') == node_name:
                node_type = kw.get('type')
                break

        # 同步切换到卡片视图并直达详情卡（不再 300ms 延迟，避免被列表页覆盖）
        for i in range(self.keyword_view_combo.count()):
            if self.keyword_view_combo.itemData(i) == "card":
                self.keyword_view_combo.blockSignals(True)
                self.keyword_view_combo.setCurrentIndex(i)
                self.keyword_view_combo.blockSignals(False)
                break
        self._switch_to_view(ViewMode.CHARACTER_CARD)
        self._card_selected_name = None

        # 根据类型同步渲染对应详情卡
        if node_type == 'faction':
            self._show_faction_card(node_name)
        elif node_type == 'location':
            self._render_location_card(node_name)
        elif node_type == 'time_point':
            self._render_timeline_point_card(node_name)
        elif node_type in ('item', 'weapon'):
            self._render_item_card(node_name)
        elif node_type in ('skill', 'technique'):
            self._render_skill_card(node_name)
        else:
            self._render_character_card(node_name)
    
    def _enter_detail_view(self):
        """进入卡片详情视图：隐藏列表视图专属控件并切到共享 QTextBrowser"""
        for attr in ('search_bar', '_filter_panel', '_layout_save_btn',
                     '_layout_reset_btn', '_isolated_btn', '_export_png_btn',
                     '_freq_tab_bar', '_list_type_filter'):
            if hasattr(self, attr):
                getattr(self, attr).setVisible(False)
        self._switch_to_view(ViewMode.CHARACTER_CARD)

    def _on_keyword_clicked(self, url):
        """关键词链接点击事件

        根据关键词类型切换到对应视图：
        - character → 人物卡（保持原有逻辑）
        - faction   → 组织卡（新增）
        - 其他类型  → 保持原有行为
        """
        url_str = url.toString()

        if url_str.startswith("card:"):
            target_name = url_str[5:]
            keywords = keyword_manager.load_keywords()
            target_type = None
            for kw in keywords:
                if kw.get('name') == target_name:
                    target_type = kw.get('type')
                    break

            if target_type == 'faction':
                self._show_faction_card(target_name)
            else:
                # 记录进入详情的来源视图，供「返回列表」判断
                if self._current_view_mode == ViewMode.LIST:
                    self._detail_origin_view = ViewMode.LIST
                # 关键：列表视图下 keyword_list_text 是隐藏的，
                # 必须先切换到卡片详情视图，否则 HTML 写进去用户看不到
                self._enter_detail_view()
                if target_type == 'location':
                    self._render_location_card(target_name)
                elif target_type == 'time_point':
                    self._render_timeline_point_card(target_name)
                elif target_type in ('item', 'weapon'):
                    self._render_item_card(target_name)
                elif target_type in ('skill', 'technique'):
                    self._render_skill_card(target_name)
                else:
                    self._render_character_card(target_name)
        
        elif url_str.startswith("edit_desc:"):
            target_name = url_str[10:]
            keywords = keyword_manager.load_keywords()
            for kw in keywords:
                if kw.get('name') == target_name:
                    current_desc = kw.get('description', '')
                    new_desc, ok = QInputDialog.getMultiLineText(
                        self,
                        language_manager.tr('kw_edit_desc_title').format(name=target_name),
                        language_manager.tr('kw_edit_desc_prompt'), current_desc
                    )
                    if ok:
                         kw['description'] = new_desc
                         keyword_manager.save_keywords(keywords)
                         self.refresh_keywords()
                         QMessageBox.information(self, language_manager.tr("success"), f"{language_manager.tr('description_updated')}: 「{target_name}」")
                    break
        
        elif url_str.startswith("back:list"):
            self._card_selected_name = None
            # 回到进入详情前的视图：列表视图 → 卡片列表；卡片视图 → HTML 人物列表
            if getattr(self, '_detail_origin_view', ViewMode.CHARACTER_CARD) == ViewMode.LIST:
                self._detail_origin_view = ViewMode.CHARACTER_CARD
                self._switch_to_view(ViewMode.LIST)
                self.render_list_view()
            else:
                self._switch_to_view(ViewMode.CHARACTER_CARD)
                self._render_character_list()
        
        elif url_str.startswith("freq:"):
            parts = url_str[5:].split(':')
            if parts[0] == 'page':
                self._freq_page = parts[1]
                self.render_frequency_view()
            elif parts[0] == 'scan':
                self._start_frequency_scan()
            elif parts[0] == 'replace':
                self._handle_freq_replace(parts[1])
            elif parts[0] == 'unreplace':
                self._handle_freq_unreplace(parts[1])
            elif parts[0] == 'reject':
                self._handle_freq_reject(parts[1])
            elif parts[0] == 'overview':
                sub = parts[1]
                if sub == 'toggle':
                    self._selected_freq_words.symmetric_difference_update({parts[2]})
                    self.render_frequency_view()
                elif sub == 'toggle_all':
                    self._handle_freq_overview_toggle_all()
                elif sub == 'batch_reject':
                    self._handle_freq_overview_batch_reject()
            elif parts[0] == 'recycle':
                sub = parts[1]
                if sub == 'toggle':
                    self._handle_freq_recycle_toggle(parts[2])
                elif sub == 'toggle_all':
                    self._handle_freq_recycle_toggle_all()
                elif sub == 'restore':
                    self._handle_freq_recycle_restore([parts[2]])
                elif sub == 'clear':
                    self._handle_freq_recycle_clear()
                elif sub == 'restore_selected':
                    self._handle_freq_recycle_restore(list(self._selected_rejected_words))
                elif sub == 'add_stopwords':
                    self._handle_freq_recycle_add_stopwords([parts[2]])
                elif sub == 'add_stopwords_selected':
                    self._handle_freq_recycle_add_stopwords(list(self._selected_rejected_words))
            elif parts[0] == 'clear_records':
                self._handle_freq_clear_records()

        elif url_str.startswith("faction:"):
            target_name = url_str[8:]
            self._show_faction_card(target_name)

        elif url_str.startswith("back:factions"):
            self._current_faction_name = None
            self._show_faction_list()
        
        elif url_str.startswith("edit_faction:"):
            target_name = url_str[13:]
            logger.info(f"编辑架构: {target_name}")
            self._edit_faction_structure(target_name)
        
        elif url_str.startswith("export_faction:"):
            target_name = url_str[14:]
            logger.info(f"导出架构图: {target_name}")
            self._export_faction_structure(target_name)
    
    def _start_frequency_scan(self):
        """启动词频扫描（后台线程执行）"""
        from ..models.keyword_manager import KeywordManager

        novel_dir = get_novel_dir()
        if not os.path.exists(novel_dir):
            QMessageBox.warning(self, language_manager.tr('prompt'), language_manager.tr('set_novel_dir_first'))
            return

        if hasattr(self, '_freq_scan_thread') and self._freq_scan_thread is not None and self._freq_scan_thread.isRunning():
            QMessageBox.information(self, language_manager.tr('prompt'), language_manager.tr('scan_in_progress'))
            return

        from PyQt5.QtCore import QThread, QObject, pyqtSignal

        class ScanWorker(QObject):
            finished = pyqtSignal(object)
            error_signal = pyqtSignal(str)

            def __init__(self, novel_dir):
                super().__init__()
                self._novel_dir = novel_dir
                self._cancelled = False

            def cancel(self):
                self._cancelled = True

            def run(self):
                try:
                    result = KeywordManager.scan_frequency(self._novel_dir)
                    if not self._cancelled:
                        self.finished.emit(result)
                except Exception as e:
                    self.error_signal.emit(str(e))

        worker = ScanWorker(novel_dir)
        thread = QThread()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(thread.quit)
        worker.error_signal.connect(thread.quit)

        progress = QProgressDialog(
            language_manager.tr('kw_scanning_frequency'), language_manager.tr('cancel'), 0, 0, self)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(500)
        progress.setCancelButtonText(language_manager.tr('cancel'))
        progress.show()

        progress.canceled.connect(worker.cancel)
        progress.canceled.connect(thread.quit)

        def cleanup():
            self._freq_scan_thread = None
            self._freq_scan_worker = None

        def on_result(data):
            progress.close()
            if data and data.get('words'):
                freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
                try:
                    with open(freq_file, 'w', encoding='utf-8') as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                    logger.info(f"词频数据已保存: {freq_file}")
                except Exception as e:
                    logger.error(f"保存词频数据失败: {e}")
            cleanup()
            try:
                self._handle_breakpoint_prompt(data)
            except Exception as e:
                logger.error(f"断点词询问流程异常: {e}")
            try:
                self._handle_scan_suggestions(data)
            except Exception as e:
                logger.error(f"扫描建议流程异常: {e}")
            self.render_frequency_view()

        def on_error(err):
            progress.close()
            QMessageBox.critical(self, language_manager.tr("error"), f"{language_manager.tr('freq_scan_failed')}:\n{err}")
            cleanup()

        worker.finished.connect(on_result)
        worker.error_signal.connect(on_error)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)

        self._freq_scan_worker = worker
        self._freq_scan_thread = thread
        thread.start()
        logger.info("词频扫描已启动（后台线程）")

    def _handle_scan_suggestions(self, data):
        """扫描后展示自动关联建议，支持一键采纳 / 忽略。"""
        lm = language_manager.tr
        if ConfigManager.get_int('Frequency', 'scan_suggest', fallback=1) != 1:
            return
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        try:
            with open(freq_file, 'r', encoding='utf-8') as f:
                current = json.load(f)
        except Exception:
            current = data if isinstance(data, dict) else {}
        suggestions = current.get('suggestions') or []
        if not suggestions:
            return

        from ..widgets.scan_suggestion_dialog import ScanSuggestionDialog
        from ..models.suggestion_applier import SuggestionApplier

        dialog = ScanSuggestionDialog(self, suggestions, self)
        dialog.exec_()
        if dialog.action != 'apply':
            return
        if not dialog.selected_ids and not dialog.dismissed_ids:
            return

        summary = SuggestionApplier.apply(
            freq_file, dialog.selected_ids, dialog.dismissed_ids)
        try:
            with open(freq_file, 'r', encoding='utf-8') as f:
                self._freq_data = json.load(f)
        except Exception:
            pass
        self._invalidate_neural_cache()

        applied = len(summary.get('applied') or [])
        already = len(summary.get('already_applied') or [])
        skipped = len(summary.get('skipped') or [])
        conflicts = len(summary.get('conflicts') or [])
        lines = [lm('kw_suggestions_applied').format(count=applied)]
        if already:
            lines.append(lm('kw_suggestions_unchanged').format(count=already))
        if conflicts:
            lines.append(lm('kw_suggestions_conflicts').format(count=conflicts))
        if skipped:
            lines.append(lm('kw_suggestions_skipped').format(count=skipped))
        if not summary.get('ok'):
            detail = '；'.join(summary.get('errors') or []) or lm('kw_write_failed')
            QMessageBox.warning(self, lm('kw_scan_suggestion_title'), '\n'.join(lines) + f"\n\n{detail}")
        else:
            QMessageBox.information(self, lm('kw_scan_suggestion_title'), '\n'.join(lines))
        self.refresh_keywords()

    def _handle_breakpoint_prompt(self, data):
        """扫描后主动询问日期断点词：遗忘 / 别名关联 / 添加为新关键词。

        仅在存在 forgotten_candidate（本次骤降或已消失）的词时弹窗，
        可在参数配置 Frequency.stale_prompt=0 关闭。
        """
        lm = language_manager.tr
        if not data or not data.get('words'):
            return
        if ConfigManager.get_int('Frequency', 'stale_prompt', fallback=1) != 1:
            return
        words = data['words']
        # 已入库人物/别名的消失由"扫描建议"的遗忘提醒统一处理，避免两个弹窗重复询问
        known_words = set()
        try:
            for kw in keyword_manager.load_keywords():
                if kw.get('type') == 'character':
                    known_words.add(kw.get('name', ''))
                    known_words.update(kw.get('aliases') or [])
        except Exception:
            pass
        known_words.update((data.get('is_replace') or {}).keys())
        candidates = [w for w, info in words.items()
                      if isinstance(info, dict)
                      and not info.get('reminder_active')
                      and w not in known_words
                      and (info.get('forgotten_candidate') or info.get('status') == 'faded')]
        if not candidates:
            return

        from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
                                     QPushButton, QScrollArea, QWidget, QFrame, QGridLayout)

        dialog = QDialog(self)
        dialog.setWindowTitle(lm('kw_breakpoint_title'))
        dialog.setMinimumSize(640, 480)
        dialog.resize(720, 560)
        root = QVBoxLayout(dialog)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        card_bg = self._t('card_bg', '#FFFFFF')
        card_border = self._t('card_border', '#E5E5E5')
        text_color = self._t('text_primary', '#1A1A1A')
        text_sub = self._t('text_secondary', '#6C757D')
        accent = self._t('accent', '#0078D4')

        header = QLabel(lm('kw_breakpoint_header'))
        header.setWordWrap(True)
        header.setStyleSheet(f"color: {text_color}; font-size: 13px;")
        root.addWidget(header)

        from ..models.keyword_manager import keyword_manager
        type_options = [
            ('character', lm('filter_character')), ('faction', lm('filter_faction')),
            ('location', lm('filter_location')),
            ('item', lm('filter_item')), ('skill', lm('filter_skill')),
            ('foreshadowing', lm('filter_foreshadowing')),
            ('adventure', lm('filter_adventure')), ('time_point', lm('filter_time_point')),
        ]
        existing_names = []
        try:
            existing_names = [kw.get('name', '') for kw in keyword_manager.load_keywords() if kw.get('name')]
        except Exception:
            existing_names = []

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        inner_layout.setSpacing(8)

        decisions = {}  # word -> dict(action, target, ktype)

        for w in sorted(candidates):
            info = words.get(w, {})
            hist = info.get('history', {}) if isinstance(info.get('history'), dict) else {}
            dates = sorted(hist)
            cur = info.get('total_occurrences', 0)
            if info.get('status') == 'faded':
                hint = lm('kw_breakpoint_faded_hint').format(
                    count=hist.get(dates[-1], '?') if dates else '?')
            elif len(dates) >= 2:
                hint = lm('kw_breakpoint_trend_hint').format(
                    prev_date=dates[-2], prev_count=hist[dates[-2]],
                    last_date=dates[-1], last_count=hist[dates[-1]], cur=cur)
            else:
                hint = lm('kw_breakpoint_zero_hint').format(count=cur)

            frame = QFrame()
            frame.setStyleSheet(
                f"QFrame {{ background: {card_bg}; border: 1px solid {card_border}; border-radius: 6px; }}")
            grid = QGridLayout(frame)
            grid.setContentsMargins(12, 8, 12, 8)
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(4)

            title_label = QLabel(f"{w}")
            title_label.setStyleSheet(f"color: {text_color}; font-size: 14px; font-weight: bold; border: none;")
            hint_label = QLabel(hint)
            hint_label.setStyleSheet(f"color: {text_sub}; font-size: 11px; border: none;")
            action_combo = QComboBox()
            action_combo.addItems([
                lm('kw_decision_ignore'), lm('kw_decision_forget'),
                lm('kw_decision_alias'), lm('kw_decision_new_keyword')])
            action_combo.setStyleSheet(
                f"QComboBox {{ background: {card_bg}; color: {text_color}; border: 1px solid {card_border};"
                f" border-radius: 4px; padding: 3px 8px; min-width: 150px; }}")
            grid.addWidget(title_label, 0, 0)
            grid.addWidget(hint_label, 1, 0)
            grid.addWidget(action_combo, 0, 1, 2, 1)

            # 二级选项：别名目标 / 新实体类型
            sub_combo = QComboBox()
            sub_combo.setStyleSheet(action_combo.styleSheet())
            sub_combo.setVisible(False)
            grid.addWidget(sub_combo, 0, 2, 2, 1)

            def sync_sub(word=w, combo=action_combo, sub=sub_combo):
                idx = combo.currentIndex()
                sub.setVisible(idx in (2, 3))
                if idx == 2:
                    sub.clear()
                    sub.addItems(existing_names or [lm('kw_no_existing_keywords')])
                    sub.setEnabled(bool(existing_names))
                elif idx == 3:
                    suggested = keyword_manager.suggest_keyword_type(word)
                    sub.clear()
                    for tid, tname in type_options:
                        suffix = lm('kw_suggested_suffix') if tid == suggested else ""
                        sub.addItem(f"{tname}{suffix}", tid)
                        if tid == suggested:
                            sub.setCurrentIndex(sub.count() - 1)

            action_combo.currentIndexChanged.connect(sync_sub)
            sync_sub()
            decisions[w] = {"action_combo": action_combo, "sub_combo": sub_combo}
            inner_layout.addWidget(frame)

        inner_layout.addStretch(1)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        ok_btn = QPushButton(lm('kw_apply_btn'))
        ok_btn.setStyleSheet(
            f"QPushButton {{ background: {accent}; color: white; border: none; border-radius: 4px;"
            f" padding: 6px 22px; font-size: 13px; }}")
        cancel_btn = QPushButton(lm('kw_ignore_all_btn'))
        cancel_btn.setStyleSheet(
            f"QPushButton {{ background: {card_bg}; color: {text_color}; border: 1px solid {card_border};"
            f" border-radius: 4px; padding: 6px 18px; font-size: 13px; }}")
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        root.addLayout(btn_row)

        cancel_btn.clicked.connect(dialog.reject)
        ok_btn.clicked.connect(dialog.accept)

        if dialog.exec_() != QDialog.Accepted:
            return

        # ---- 应用处理结果 ----
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        try:
            with open(freq_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            return
        words = data.get('words', {})
        rejected = data.setdefault('rejected_words', [])
        is_replace = data.setdefault('is_replace', {})

        for w, widgets in decisions.items():
            action = widgets["action_combo"].currentIndex()
            info = words.get(w, {})
            if action == 1:  # 遗忘 → 回收桶
                if w in words:
                    rejected.append(w)
                    words.pop(w)
            elif action == 2:  # 别名关联
                target = widgets["sub_combo"].currentText()
                if target and target in existing_names:
                    is_replace[w] = target
                    if isinstance(info, dict):
                        info["is_stale"] = False
                        info.pop("forgotten_candidate", None)
            elif action == 3:  # 新关键词（自动注册进神经图数据）
                ktype = widgets["sub_combo"].currentData() or 'character'
                try:
                    kw_list = keyword_manager.load_keywords()
                    if not any(kw.get('name') == w for kw in kw_list):
                        kw_list.append({"name": w, "type": ktype, "description": "", "relationships": []})
                        keyword_manager.save_keywords(kw_list)
                    if isinstance(info, dict):
                        info["type"] = ktype
                        info["is_stale"] = False
                        info["status"] = "active"
                        info.pop("forgotten_candidate", None)
                except Exception as e:
                    logger.error(f"断点词转关键词失败 [{w}]: {e}")
            else:  # 忽略 → 不再询问
                if isinstance(info, dict):
                    info.pop("forgotten_candidate", None)

        try:
            with open(freq_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self._freq_data = data
            self.refresh_keywords()
            logger.info("断点词处理结果已保存")
        except Exception as e:
            logger.error(f"保存断点词处理结果失败: {e}")

    # ====== 配置更新方法 ======
    
    def update_config(self):
        """更新配置（当外部配置改变时调用）"""
        self._load_config()
        self._sync_keyword_browser_font()
        self._sync_faction_card_font()
        if hasattr(self, 'network_graph_view'):
            self.network_graph_view.set_custom_rules(self._load_graph_rules())
        if hasattr(self, 'keyword_view_combo'):
            self.refresh_keywords()
    
    def _load_graph_rules(self):
        try:
            rules_str = ConfigManager.get('Graph', 'custom_rules', fallback='[]')
            rules = json.loads(rules_str)
            return rules if isinstance(rules, list) else []
        except Exception:
            return []
    
    def update_legend_config(self, visible, font_name, font_size):
        """更新图例配置"""
        if hasattr(self, 'network_graph_view'):
            self.network_graph_view.update_legend_config(visible, font_name, font_size)
    
    
    
    def update_glow_config(self, enabled):
        """更新辉光效果开关"""
        if hasattr(self, 'network_graph_view'):
            self.network_graph_view.update_glow_enabled(enabled)
    
    def update_size_sort_config(self, enabled):
        """更新面积排序显示开关"""
        if hasattr(self, 'network_graph_view'):
            self.network_graph_view.update_size_sort_enabled(enabled)

    def update_brightness_sort_config(self, enabled):
        """更新亮度排序显示开关"""
        if hasattr(self, 'network_graph_view'):
            self.network_graph_view.update_brightness_sort_enabled(enabled)
    
    def set_overlay_position(self, pos):
        """设置覆盖层位置"""
        if hasattr(self, 'network_graph_view'):
            self.network_graph_view.set_overlay_position(pos)

    # ====== 视图切换辅助方法（组织卡&族谱图） ======

    def _edit_faction_structure(self, faction_name):
        """打开组织架构编辑器"""
        try:
            from ..ui.faction_editor import FactionEditorDialog
            dialog = FactionEditorDialog(faction_name, self)
            
            def on_saved(fname, structure):
                logger.info(f"架构已保存: {fname}")
                # 保存后自动刷新当前视图
                if self._current_view_mode == ViewMode.FACTION_CARD:
                    if self._current_faction_name == fname:
                        self._show_faction_card(fname)
                    else:
                        self._show_faction_list()
            
            dialog.saved.connect(on_saved)
            dialog.exec_()
        except Exception as e:
            logger.error(f"打开架构编辑器失败: {e}")
            import traceback
            traceback.print_exc()
    
    def _export_faction_structure(self, faction_name):
        """显示组织架构详情视图"""
        try:
            from PyQt5.QtWidgets import QDialog, QVBoxLayout
            from ..ui.faction_detail_view import FactionDetailView
            
            # 创建字体配置
            font_config = {
                'family': self.kwlist_font_family,
                'nav': self._get_body_size(),
                'title': self._kw_h1(),
                'section': self._kw_h2(),
                'btn': self._get_body_size()
            }
            
            # 创建对话框容器
            dialog = QDialog(self)
            dialog.setWindowTitle(
                language_manager.tr('kw_org_structure_title').format(name=faction_name))
            dialog.setMinimumSize(900, 600)
            
            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(0, 0, 0, 0)
            
            # 创建详情视图
            detail_view = FactionDetailView(faction_name, font_config)
            
            # 连接信号
            detail_view.go_back.connect(dialog.accept)
            detail_view.edit_faction.connect(lambda name: dialog.accept())
            detail_view.edit_faction.connect(self._edit_faction_structure)
            
            layout.addWidget(detail_view)
            
            # 显示对话框
            dialog.exec_()
        except Exception as e:
            logger.error(f"显示架构视图失败: {e}")
            import traceback
            traceback.print_exc()
            QMessageBox.warning(
                self, language_manager.tr('prompt'),
                language_manager.tr('kw_show_structure_failed').format(error=str(e)))
    
    def _switch_to_view(self, mode):
        """切换到指定视图模式

        Args:
            mode: ViewMode枚举值
        """
        self._current_view_mode = mode

        # 列表视图用卡片容器，其余视图用共享 QTextBrowser
        if hasattr(self, '_list_cards_scroll'):
            is_list = (mode == ViewMode.LIST)
            self._list_cards_scroll.setVisible(is_list)
            self.keyword_list_text.setVisible(not is_list)

        if hasattr(self, 'stacked_widget'):
            mode_index = {
                ViewMode.LIST: 0,
                ViewMode.CHARACTER_CARD: 0,
                ViewMode.NETWORK_GRAPH: 1,
                ViewMode.FREQUENCY_DASHBOARD: 0,
                ViewMode.FACTION_CARD: 2,
                ViewMode.FAMILY_TREE: 3
            }
            index = mode_index.get(mode, 0)
            self.stacked_widget.setCurrentIndex(index)

        if hasattr(self, 'keyword_view_combo'):
            self.keyword_view_combo.blockSignals(True)
            view_data_map = {
                ViewMode.LIST: "list",
                ViewMode.CHARACTER_CARD: "card",
                ViewMode.NETWORK_GRAPH: "neural",
                ViewMode.FREQUENCY_DASHBOARD: "frequency",
                ViewMode.FACTION_CARD: "faction_card",
                ViewMode.FAMILY_TREE: "family_tree"
            }
            target_data = view_data_map.get(mode, "list")
            for i in range(self.keyword_view_combo.count()):
                if self.keyword_view_combo.itemData(i) == target_data:
                    self.keyword_view_combo.setCurrentIndex(i)
                    break
            self.keyword_view_combo.blockSignals(False)

    def _show_faction_list(self):
        """显示所有组织的卡片列表"""
        lm = language_manager.tr
        try:
            keywords = keyword_manager.load_keywords()
            factions = [kw for kw in keywords if kw.get('type') == 'faction']
        except Exception as e:
            logger.error(f"加载组织列表失败: {e}")
            factions = []

        h1_size = self._kw_h1()
        h2_size = self._kw_h2()
        body_size = self._get_body_size()
        ff = self.kwlist_font_family
        m = self._kw_metrics()
        fs_small = m['small']

        accent_color = self._t('accent_color', '#0078D4')
        text_secondary = self._t('text_secondary', '#6C757D')
        border_color = self._t('border_color', '#DEE2E6')
        fg_color = self._t('fg_color', '#212529')

        if not factions:
            html = (
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:20px;'>"
                f"<tr><td align='center' style='border:1px solid {border_color};"
                f"background-color:{self._kw_soft_bg(accent_color)};padding:40px;'>"
                f"<p style='font-size:{h1_size}px;color:{fg_color};margin:0 0 8px 0;"
                f"font-family:{ff};'>{lm('kw_no_registered_org')}</p>"
                f"<p style='font-size:{body_size}px;color:{text_secondary};margin:0;"
                f"font-family:{ff};'>{lm('kw_add_faction_hint')}</p>"
                f"</td></tr></table>"
            )
        else:
            # 两列网格：每行两张卡片
            rows = ''
            for i in range(0, len(factions), 2):
                cells = ''
                for faction in factions[i:i + 2]:
                    name = faction.get('name', '?')
                    desc = faction.get('description', '')
                    desc_short = (desc[:70] + '…') if desc and len(desc) > 70 else (desc or lm('kw_no_description'))
                    cells += (
                        f"<td width='50%' valign='top' style='border:1px solid {border_color};"
                        f"border-left:4px solid {accent_color};"
                        f"background-color:{self._kw_soft_bg(accent_color)};"
                        f"padding:{m['pad_v']}px {m['pad_h']}px;'>"
                        f"<table width='100%' cellspacing='0' cellpadding='0'><tr>"
                        f"<td align='left' valign='middle'>"
                        f"<span style='color:{accent_color};font-size:{h2_size}px;"
                        f"font-weight:bold;font-family:{ff};'>{name}</span></td>"
                        f"<td align='right' valign='middle'>"
                        f"{self._kw_button(f'faction:{name}', lm('kw_view_details'), accent_color, size=fs_small)}"
                        f"</td></tr></table>"
                        f"<p style='color:{text_secondary};font-size:{fs_small}px;"
                        f"line-height:1.6;margin:{m['item_v']}px 0 0 0;"
                        f"font-family:{ff};'>{desc_short}</p>"
                        f"</td>"
                    )
                if len(factions[i:i + 2]) == 1:
                    cells += "<td width='50%'>&nbsp;</td>"
                rows += f"<tr>{cells}</tr>"

            html = (
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:12px;'>"
                f"<tr><td align='left' valign='middle'>"
                f"<span style='color:{accent_color};font-size:{h1_size}px;font-weight:bold;"
                f"font-family:{ff};'>{lm('kw_org_list_title')}</span></td>"
                f"<td align='right' valign='middle'>"
                f"{self._kw_badge(lm('kw_org_count').format(count=len(factions)), accent_color, solid=False)}</td>"
                f"</tr></table>"
                f"<table width='100%' cellspacing='10' cellpadding='0'>{rows}</table>"
            )

        if hasattr(self, 'faction_card_browser'):
            self._set_faction_browser_html(html)

        # 组织列表页不显示标题卡与架构图（它们仅属于单个组织详情）
        if hasattr(self, '_faction_header_browser'):
            self._faction_header_browser.setVisible(False)
        if hasattr(self, '_faction_canvas_preview'):
            self._faction_canvas_preview.setVisible(False)

        self._set_faction_action_buttons_visible(False)
        self._switch_to_view(ViewMode.FACTION_CARD)
        logger.info(f"已显示组织列表: {len(factions)}个")

    def _show_faction_card(self, faction_name):
        """显示组织卡视图（标题卡 + 架构图预览 + 架构详情）

        Args:
            faction_name: 组织名称
        """
        self._current_faction_name = faction_name

        try:
            from ..models.keyword_manager import KeywordManager
            structure = KeywordManager.load_faction_structure(faction_name)
            members = KeywordManager.get_faction_members(faction_name)
        except Exception as e:
            logger.error(f"加载组织数据失败 [{faction_name}]: {e}")
            structure = {'template': '未知'}
            members = []

        # 标题卡（第一行）→ 架构图预览 → 架构详情（第二块）
        self._set_faction_header_html(self._faction_header_html(faction_name))
        self._load_faction_preview(faction_name, structure)
        html_content = self._render_faction_card_html(
            faction_name, structure, members, include_header=False)

        self._set_faction_browser_html(html_content)

        if hasattr(self, '_faction_header_browser'):
            self._faction_header_browser.setVisible(True)
        if hasattr(self, '_faction_canvas_preview'):
            self._faction_canvas_preview.setVisible(True)

        self._set_faction_action_buttons_visible(True)
        self._switch_to_view(ViewMode.FACTION_CARD)
        logger.info(f"已切换到组织卡视图: {faction_name}")

    def _faction_header_html(self, faction_name):
        """组织卡标题区：返回链接 + 势力标题卡"""
        accent = self._t('accent_color', '#0078D4')
        keywords = keyword_manager.load_keywords()
        faction_data = next(
            (kw for kw in keywords
             if kw.get('name') == faction_name and kw.get('type') == 'faction'),
            None
        )
        description = faction_data.get('description', '') if faction_data else ''
        html = self._kw_back_link('back:factions', language_manager.tr('kw_back_to_faction_list'))
        html += self._kw_title_card(
            title=faction_name, title_color=accent,
            body_html=description,
            badge_html=self._kw_badge(language_manager.tr('kw_type_faction'), accent),
        )
        return html

    def _render_faction_card_html(self, faction_name, structure, members,
                                  include_header=True):
        """渲染组织卡 HTML（统一模板版）

        include_header=False 时只渲染架构详情（标题卡由 _faction_header_html 单独渲染），
        用于在标题卡与详情之间嵌入架构图预览。
        """
        from collections import defaultdict
        lm = language_manager.tr

        nodes = structure.get('nodes') if isinstance(structure, dict) else None
        accent = self._t('accent_color', '#0078D4')
        border = self._t('border_color', '#DEE2E6')
        card_bg = self._t('card_bg', '#FFFFFF')
        body_size = self._get_body_size()
        ff = self.kwlist_font_family

        # --- 空状态 ---
        if not nodes:
            edit_href = f'edit_faction:{faction_name}'
            h1 = self._kw_h1()
            fg_c = self._t('fg_color', '#212529')
            empty_block = (
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:16px;'>"
                f"<tr><td align='center' style='border:1px solid {self._t('border_color', '#DEE2E6')};"
                f"background-color:{self._kw_soft_bg(accent)};padding:40px;'>"
                f"<p style='font-size:{h1}px;color:{fg_c};margin:0 0 8px 0;'>"
                f"{lm('kw_no_structure')}</p>"
                f"<p style='margin:0;'>{self._kw_button(edit_href, lm('kw_init_structure'), accent)}</p>"
                f"</td></tr></table>"
            )
            if include_header:
                return self._faction_header_html(faction_name) + empty_block
            return empty_block

        # --- 基本信息 ---
        keywords = keyword_manager.load_keywords()
        gender_map = {
            kw['name']: kw.get('gender', 'unknown')
            for kw in keywords
            if kw.get('type') == 'character'
        }

        # --- 深度 + DFS 序 ---
        depth, order = {}, {}

        def _depth(nid, seen=None):
            if nid in depth:
                return depth[nid]
            seen = seen or set()
            if nid in seen:
                return 0
            seen.add(nid)
            parent = nodes.get(nid, {}).get('parent')
            d = _depth(parent, seen) + 1 if parent in nodes else 0
            depth[nid] = d
            return d

        def _walk(nid):
            if nid in order:
                return
            order[nid] = len(order)
            for c in nodes.get(nid, {}).get('children') or []:
                if c in nodes:
                    _walk(c)

        roots = [nid for nid, n in nodes.items() if n.get('kind') == 'faction'] or \
                [nid for nid, n in nodes.items() if not n.get('parent')]
        for r in roots:
            _walk(r)
        for nid in nodes:
            _walk(nid)

        by_level = defaultdict(list)
        for nid, node in nodes.items():
            if node.get('kind') == 'faction':
                continue
            _depth(nid)
            by_level[depth[nid]].append((nid, node))

        def _gender_tag(name):
            g = gender_map.get(name, 'unknown')
            return {'male': lm('kw_gender_male'), 'female': lm('kw_gender_female')}.get(g, '')

        # --- 顶部：势力标题卡（仅在合并渲染时需要）---
        html = ''
        if include_header:
            html = self._faction_header_html(faction_name)

        # --- 架构主体：LV 分层 ---
        text_sec = self._t('text_secondary', '#6C757D')
        error_color = self._t('error_color', '#DC3545')
        body_color = self._get_body_color()
        m = self._kw_metrics()
        fs_small = m['small']
        indent = int(body_size * 0.75)
        row_pad = m['item_v']
        soft_line = self._kw_soft_line(accent)
        row_border = self._t('border_color', '#DEE2E6')

        body_rows = ''
        for level in sorted(by_level.keys()):
            if level <= 0:
                continue
            # 层级分隔行
            body_rows += (
                f"<tr><td style='border-top:1px solid {soft_line};"
                f"padding:{m['gap']}px 0 {row_pad}px 0;'>"
                f"<table width='100%' cellspacing='0' cellpadding='0'><tr>"
                f"<td align='left'><span style='color:{text_sec};font-size:{fs_small}px;"
                f"font-weight:bold;font-family:{ff};'>{lm('kw_level_sequence')}</span></td>"
                f"<td align='right'>{self._kw_badge(f'LV{level}', accent, solid=False)}</td>"
                f"</tr></table></td></tr>"
            )

            for nid, node in sorted(by_level[level], key=lambda x: order.get(x[0], 0)):
                kind = node.get('kind')
                name = node.get('name', nid)

                if kind == 'org':
                    ntype = node.get('type') or lm('kw_default_org_type')
                    body_rows += (
                        f"<tr><td style='padding:{row_pad}px 0;'>"
                        f"<table width='100%' cellspacing='0' cellpadding='0'><tr>"
                        f"<td style='border-left:3px solid {accent};"
                        f"background-color:{self._kw_soft_bg(accent)};"
                        f"padding:{row_pad}px {m['pad_h'] // 2}px;'>"
                        f"<span style='color:{self._kw_text_color(accent)};"
                        f"font-weight:bold;font-size:{body_size}px;"
                        f"font-family:{ff};'>{name}</span>"
                        f"<span style='color:{text_sec};font-size:{fs_small}px;'>"
                        f"&nbsp;&nbsp;[{ntype}]</span></td>"
                        f"</tr></table></td></tr>"
                    )

                elif kind == 'office':
                    holder = node.get('holder') or ''
                    authority = node.get('authority') or []
                    optional_tag = (
                        "&nbsp;" + self._kw_badge(lm('kw_optional'), text_sec, solid=False)
                        if node.get('optional') else ''
                    )
                    if holder:
                        holder_html = (
                            f"{self._kw_link(f'character:{holder}', holder, color=accent, bold=True)}"
                            f"<span style='color:{text_sec};font-size:{fs_small}px;'>"
                            f"{_gender_tag(holder)}</span>"
                        )
                    elif node.get('optional'):
                        holder_html = self._kw_badge(lm('kw_vacant'), text_sec, solid=False)
                    else:
                        holder_html = self._kw_badge(lm('kw_required_vacant'), error_color, solid=False)

                    cell = (
                        f"<td style='padding:{row_pad}px 0 {row_pad}px {indent}px;"
                        f"border-bottom:1px solid {row_border};"
                        f"font-family:{ff};line-height:{self.line_height};'>"
                        f"<span style='color:{body_color};font-size:{body_size}px;'>{name}</span>"
                        f"{optional_tag}"
                        f"<span style='color:{text_sec};font-size:{fs_small}px;'>&nbsp;·&nbsp;</span>"
                        f"{holder_html}"
                    )
                    if authority:
                        cell += (
                            f"<br><span style='color:{text_sec};font-size:{fs_small}px;'>"
                            f"{lm('kw_authority_label').format(value=' / '.join(authority))}</span>"
                        )
                    cell += "</td>"
                    body_rows += f"<tr>{cell}</tr>"

                elif kind == 'body':
                    ms = node.get('members') or []
                    if ms:
                        mem_html = '、'.join(
                            f"{self._kw_link(f'character:{m_}', m_, color=accent)}"
                            f"<span style='color:{text_sec};font-size:{fs_small}px;'>"
                            f"{_gender_tag(m_)}</span>" for m_ in ms
                        )
                    else:
                        mem_html = f"<span style='color:{text_sec};'>{lm('kw_no_members')}</span>"
                    body_rows += (
                        f"<tr><td style='padding:{row_pad}px 0 {row_pad}px {indent}px;"
                        f"border-bottom:1px solid {row_border};"
                        f"font-family:{ff};line-height:{self.line_height};'>"
                        f"<span style='color:{body_color};font-size:{body_size}px;'>{name}</span>"
                        f"<span style='color:{text_sec};font-size:{fs_small}px;'>"
                        f"&nbsp;·&nbsp;{lm('kw_people_count').format(count=len(ms))}</span>"
                        f"<br>{mem_html}</td></tr>"
                    )

                elif kind == 'person':
                    body_rows += (
                        f"<tr><td style='padding:{row_pad}px 0 {row_pad}px {indent}px;"
                        f"border-bottom:1px solid {row_border};'>"
                        f"{self._kw_link(f'character:{name}', name, color=accent)}"
                        f"</td></tr>"
                    )

        # 架构主体容器
        html += (
            f"<table width='100%' cellspacing='0' cellpadding='0' "
            f"style='margin-top:{m['gap']}px;'>"
            f"<tr><td style='border:1px solid {border};background-color:"
            f"{self._kw_mix(accent, 0.02)};padding:{m['pad_v']}px {m['pad_h']}px;'>"
            f"<p style='color:{accent};margin:0 0 {m['item_v']}px 0;"
            f"font-size:{self._kw_h2()}px;"
            f"font-weight:bold;font-family:{ff};'>{lm('kw_section_org_structure')}</p>"
            f"<table width='100%' cellspacing='0' cellpadding='0'>{body_rows}</table>"
            f"</td></tr></table>"
        )

        # --- 底部统计 KPI ---
        office_ids = [nid for nid, n in nodes.items() if n.get('kind') == 'office']
        offices_filled = sum(1 for nid in office_ids if nodes[nid].get('holder'))
        body_members = sum(
            len(n.get('members') or [])
            for n in nodes.values()
            if n.get('kind') == 'body'
        )
        html += self._kw_kpi_grid([
            (lm('kw_kpi_total_positions'), len(office_ids), accent),
            (lm('kw_kpi_active'), offices_filled, self._t('success_color', '#28A745')),
            (lm('kw_kpi_staffed'), body_members, self._kw_color('character')),
        ])

        return html

    # ====== 族谱图视图 ======

    def _render_family_tree_view(self):
        """渲染族谱图视图"""
        self.search_bar.setVisible(False)
        self._filter_panel.setVisible(False)
        self._layout_save_btn.setVisible(False)
        self._layout_reset_btn.setVisible(False)
        self._isolated_btn.setVisible(False)
        self._export_png_btn.setVisible(False)
        self._freq_tab_bar.setVisible(False)

        self._populate_root_combo()

    def _populate_root_combo(self):
        """填充根节点下拉框：列出所有有人物关系的关键词"""
        self.family_root_combo.blockSignals(True)
        current_text = self.family_root_combo.currentText()
        self.family_root_combo.clear()

        try:
            keywords = keyword_manager.load_keywords()
            characters = [kw for kw in keywords if kw.get('type') == 'character']

            if not characters:
                self.family_root_combo.addItem(language_manager.tr('kw_root_none_characters'), None)
            else:
                self.family_root_combo.addItem(language_manager.tr('kw_root_select_character'), None)
                for char in sorted(characters, key=lambda x: x.get('name', '')):
                    name = char.get('name', '')
                    rels = char.get('relationships', [])
                    has_family = any(r.get('type') in ('parent', 'child', 'spouse', 'father', 'mother', 'son', 'daughter') for r in rels)
                    display_name = name
                    if has_family:
                        display_name = name
                    self.family_root_combo.addItem(display_name, name)

            if current_text:
                idx = self.family_root_combo.findText(current_text)
                if idx >= 0:
                    self.family_root_combo.setCurrentIndex(idx)

        except Exception as e:
            logger.error(f"填充根节点列表失败: {e}")
            self.family_root_combo.addItem(language_manager.tr('kw_root_load_failed'), None)

        self.family_root_combo.blockSignals(False)

    def _on_family_root_changed(self, text):
        """根节点选择改变时重新渲染族谱"""
        root_name = self.family_root_combo.currentData()
        if root_name:
            self._load_and_display_family_tree(root_name)
        else:
            self._show_family_tree_placeholder()

    def _refresh_family_tree(self):
        """刷新族谱（重新加载数据）"""
        self._populate_root_combo()
        root_name = self.family_root_combo.currentData()
        if root_name:
            self._load_and_display_family_tree(root_name)

    def _load_and_display_family_tree(self, root_name):
        """加载并显示指定人物的家族树

        Args:
            root_name: 根节点人物名称
        """
        try:
            from ..models.keyword_manager import KeywordManager
            tree_data = KeywordManager.build_family_tree(root_name)

            if not tree_data:
                self._show_family_tree_placeholder(
                    language_manager.tr('kw_family_data_not_found').format(name=root_name))
                return

            if hasattr(self, '_family_tree_widget') and self._family_tree_widget:
                layout = self._family_tree_container.layout()
                if layout:
                    layout.removeWidget(self._family_tree_widget)
                    self._family_tree_widget.deleteLater()

            from ..ui.family_tree_view import FamilyTreeView
            self._family_tree_widget = FamilyTreeView(tree_data=tree_data)
            self._family_tree_widget.node_clicked.connect(self._on_family_node_clicked)

            layout = self._family_tree_container.layout()
            if layout:
                layout.replaceWidget(self._family_tree_placeholder, self._family_tree_widget)
                self._family_tree_placeholder.hide()
                self._family_tree_widget.show()

            logger.info(f"已加载族谱: 根节点={root_name}")

        except Exception as e:
            logger.error(f"加载族谱失败 [{root_name}]: {e}")
            import traceback
            traceback.print_exc()
            self._show_family_tree_placeholder(
                language_manager.tr('kw_family_tree_load_failed').format(error=str(e)))

    def _show_family_tree_placeholder(self, message=None):
        """显示占位符提示"""
        if hasattr(self, '_family_tree_widget') and self._family_tree_widget:
            self._family_tree_widget.hide()
        if hasattr(self, '_family_tree_placeholder'):
            if message:
                self._family_tree_placeholder.setText(message)
            self._family_tree_placeholder.show()

    def _on_family_node_clicked(self, node_name):
        """点击族谱节点时的处理"""
        logger.info(f"族谱节点被点击: {node_name}")
        self.keyword_selected.emit(node_name)

    def _export_family_tree_png(self):
        """导出族谱图为PNG"""
        if not hasattr(self, '_family_tree_widget') or not self._family_tree_widget:
            QMessageBox.warning(
                self, language_manager.tr('prompt'), language_manager.tr('select_root_node_first'))
            return

        try:
            from PyQt5.QtWidgets import QFileDialog
            filepath, _ = QFileDialog.getSaveFileName(
                self, language_manager.tr('kw_export_family_tree'), f"family_tree.png",
                language_manager.tr('kw_file_filter_png_all')
            )
            if filepath:
                self._family_tree_widget.export_to_png(filepath)
                QMessageBox.information(
                    self, language_manager.tr('success'),
                    language_manager.tr('export_success').format(filepath))
        except Exception as e:
            logger.error(f"导出族谱图失败: {e}")
            QMessageBox.critical(self, language_manager.tr("error"), f"{language_manager.tr('export_failed')}:\n{str(e)}")

    def show_family_tree_for_character(self, character_name):
        """外部调用：显示指定人物的族谱（从其他视图跳转过来）

        Args:
            character_name: 人物名称
        """
        self._current_view_mode = ViewMode.FAMILY_TREE
        if hasattr(self, 'keyword_view_combo'):
            for i in range(self.keyword_view_combo.count()):
                if self.keyword_view_combo.itemData(i) == "family_tree":
                    self.keyword_view_combo.setCurrentIndex(i)
                    break

        QTimer.singleShot(100, lambda: self._select_and_show_family_tree(character_name))

    def _select_and_show_family_tree(self, character_name):
        """选择根节点并显示族谱"""
        idx = self.family_root_combo.findData(character_name)
        if idx >= 0:
            self.family_root_combo.setCurrentIndex(idx)
        else:
            self.family_root_combo.setCurrentIndex(0)
            if character_name:
                self._load_and_display_family_tree(character_name)