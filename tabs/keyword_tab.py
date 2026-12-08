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
from .keyword_views.list_view import KeywordListCard, KeywordListViewMixin
from .keyword_views.card_view import KeywordCardViewMixin
from .keyword_views.frequency_view import KeywordFrequencyViewMixin
from .keyword_views.neural_view import KeywordNeuralViewMixin
from .keyword_views.faction_view import KeywordFactionViewMixin
from .keyword_views.family_tree_view import KeywordFamilyTreeViewMixin

logger = logging.getLogger(__name__)


class ViewMode:
    """视图模式枚举"""
    LIST = 'list'
    CHARACTER_CARD = 'character_card'
    NETWORK_GRAPH = 'network_graph'
    FREQUENCY_DASHBOARD = 'frequency_dashboard'
    FACTION_CARD = 'faction_card'
    FAMILY_TREE = 'family_tree'




class KeywordTab(KeywordListViewMixin, KeywordCardViewMixin, KeywordFrequencyViewMixin,
                 KeywordNeuralViewMixin, KeywordFactionViewMixin, KeywordFamilyTreeViewMixin,
                 BaseTab):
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
    

    # ====== 组织卡：标题卡 + 架构图预览 ======






    
    
    
    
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
    

    # ====== 列表卡片辅助 ======



    def _hex_rgba(self, hex_color, alpha):
        h = (hex_color or '').lstrip('#')
        if len(h) == 6:
            try:
                r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
                return f"rgba({r},{g},{b},{alpha})"
            except ValueError:
                pass
        return hex_color






    
    # ====== 卡片视图 ======
    
    
    
    
    
    

    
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



    
    
    
    
    











    # ====== 神经网络图视图 ======
    
    
    
    
    
    
    
    
    
    
    
    
    # ====== 节点和边的事件处理 ======
    
    
    
    
    
    
    
    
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





    # ====== 族谱图视图 ======










