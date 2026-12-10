"""
设定管理标签页（原关键词管理）
提供实体列表、卡片视图、神经网络图、家族树等功能
"""

import json
import logging
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QTextBrowser, QComboBox, QCheckBox,
    QInputDialog, QMessageBox,
    QScrollArea
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QFont

from .base_tab import BaseTab
from ..core.language_manager import language_manager
from ..core.config_manager import ConfigManager
from ..core.theme_manager import theme_manager
from ..core.graph_store import ConfigGraphStore
from ..models.keyword_manager import keyword_manager
from ..ui.network_graph import NetworkGraphView, NodeIndexOverlay
from ..ui.style_theme import page_title_qss
from .keyword_views.list_view import KeywordListViewMixin
from .keyword_views.card_view import KeywordCardViewMixin
from .keyword_views.neural_view import KeywordNeuralViewMixin
from .keyword_views.family_tree_view import KeywordFamilyTreeViewMixin
from .keyword_views.style_helpers import KeywordStyleMixin
from .keyword_views.view_mode import ViewMode

logger = logging.getLogger(__name__)


class KeywordTab(KeywordListViewMixin, KeywordCardViewMixin,
                 KeywordNeuralViewMixin, KeywordFamilyTreeViewMixin,
                 KeywordStyleMixin, BaseTab):
    """设定管理标签页"""

    # 信号定义
    keyword_selected = pyqtSignal(str)  # 选中关键词时发出
    keywords_changed = pyqtSignal()     # 关键词数据变更（供势力/词频页刷新）
    open_faction_requested = pyqtSignal(str)  # 请求跳转到势力页

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tab_name = "设定管理"

        # 配置属性（从 ConfigManager 加载）
        self._load_config()

        # 状态变量
        self._keyword_tab_initialized = False
        self._neural_graph_built = False
        self._neural_graph_hash = None
        self._card_selected_name = None

        # 视图管理（族谱图）
        self._current_view_mode = ViewMode.LIST
        self._detail_origin_view = ViewMode.CHARACTER_CARD
        self._family_tree_widget = None

        # 主题切换：重取自绘视图颜色并重渲染 HTML
        self._theme_dirty = False
        theme_manager.add_theme_listener(self._on_theme_changed)

        logger.info(f"[{self.tab_name}] 创建实例")

    def _on_theme_changed(self):
        """主题切换回调：画布重取色；隐藏时只打标记，显示后再重渲染。"""
        view = getattr(self, 'network_graph_view', None)
        if view is not None:
            try:
                view.apply_theme()
            except Exception:
                logger.debug("网络图重取色失败", exc_info=True)
        self._theme_dirty = True
        if self.isVisible() and self._keyword_tab_initialized:
            self._theme_dirty = False
            self.refresh_keywords()

    def on_show(self):
        """页签重新显示时补做切主题遗留的重渲染。"""
        if getattr(self, '_theme_dirty', False):
            self._theme_dirty = False
            if self._keyword_tab_initialized:
                self.refresh_keywords()

    def _build_ui(self):
        """构建UI界面"""
        from ..ui.widget_factory import create_button, create_combo

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 10, 15, 10)

        # ====== 标题 ======
        self._title_label = QLabel(language_manager.tr("keyword_tab_title"))
        self._title_label.setStyleSheet(page_title_qss())
        theme_manager.bind_style(self._title_label, page_title_qss)
        main_layout.addWidget(self._title_label)

        # ====== 工具栏 ======
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.keyword_view_combo = create_combo([
            language_manager.tr("view_list"),
            language_manager.tr("view_card"),
            language_manager.tr("view_neural"),
            language_manager.tr("kw_view_family_tree"),
        ])
        self.keyword_view_combo.setMinimumWidth(150)
        # 为每个条目设置 data 值（与原有逻辑兼容）
        combo_data = ["list", "card", "neural", "family_tree"]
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
        # 颜色交给全局 QSS（随主题切换刷新），这里只控制字体形态
        for key, label in node_types:
            cb = QCheckBox(label)
            cb.setChecked(True)
            cb.setMinimumWidth(70)
            cb.setStyleSheet(
                "QCheckBox { font-size: 13px; font-weight: bold; padding: 2px 4px; }")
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
        self.network_graph_view.set_faction_detail_callback(self.open_faction_detail)
        follow = ConfigManager.get_bool('Theme', 'graph_bg_follow_theme', fallback=True)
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

        # 页面2: 族谱图视图（完整功能）
        self._family_tree_container = QWidget()
        family_tree_layout = QVBoxLayout(self._family_tree_container)
        family_tree_layout.setContentsMargins(0, 0, 0, 0)
        family_tree_layout.setSpacing(5)

        # 族谱工具栏
        tree_toolbar = QHBoxLayout()
        tree_toolbar.setSpacing(8)

        self._root_label = QLabel(language_manager.tr('kw_root_node_label'))
        _root_qss = lambda: (f"color: {theme_manager.get('fg_color', '#212529')};"
                             f" font-size: 13px;")
        self._root_label.setStyleSheet(_root_qss())
        theme_manager.bind_style(self._root_label, _root_qss)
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

        self.stacked_widget.addWidget(self._family_tree_container)  # 索引 2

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
            self.keyword_view_combo.setItemText(3, lm("kw_view_family_tree"))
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

    def _t(self, key, fallback=None):
        """获取当前主题颜色"""
        return theme_manager.get(key, fallback)

    def _is_dark(self):
        """判断当前是否为暗色主题"""
        bg = self._t('bg_color')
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
        elif view_mode == "family_tree":
            self._switch_to_view(ViewMode.FAMILY_TREE)
            self._render_family_tree_view()

        self._animate_view_fade()
    
    def _animate_view_fade(self):
        pass
    
    # ====== 列表视图 ======
    

    # ====== 列表卡片辅助 ======



    # ====== 视图切换与链接分发 ======


    def _enter_detail_view(self):
        """进入卡片详情视图：隐藏列表视图专属控件并切到共享 QTextBrowser"""
        for attr in ('search_bar', '_filter_panel', '_layout_save_btn',
                     '_layout_reset_btn', '_isolated_btn', '_export_png_btn',
                     '_freq_tab_bar', '_list_type_filter'):
            if hasattr(self, attr):
                getattr(self, attr).setVisible(False)
        # 列表视图下卡片区可见、HTML 浏览器隐藏；进详情必须反过来，
        # 否则 HTML 写进隐藏的浏览器，用户看不到任何变化。
        if hasattr(self, '_list_cards_scroll'):
            self._list_cards_scroll.setVisible(False)
        if hasattr(self, 'keyword_list_text'):
            self.keyword_list_text.setVisible(True)
        self._switch_to_view(ViewMode.CHARACTER_CARD)

    def _on_keyword_clicked(self, url):
        """设定页链接点击分发：卡片详情 / 描述编辑 / 返回列表"""
        url_str = url.toString()

        if url_str.startswith("card:"):
            self.show_card_for(url_str[5:])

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
                        self._notify_keywords_changed()
                        self.refresh_keywords()
                        QMessageBox.information(self, language_manager.tr("success"),
                                                f"{language_manager.tr('description_updated')}: 「{target_name}」")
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

    def show_card_for(self, name):
        """外部跳转入口：显示指定关键词的卡片详情（势力类型转交势力页）"""
        keywords = keyword_manager.load_keywords()
        target_type = None
        for kw in keywords:
            if kw.get('name') == name:
                target_type = kw.get('type')
                break

        if target_type == 'faction':
            self.open_faction_requested.emit(name)
            return

        # 记录进入详情的来源视图，供「返回列表」判断
        if self._current_view_mode == ViewMode.LIST:
            self._detail_origin_view = ViewMode.LIST
        # 关键：列表视图下 keyword_list_text 是隐藏的，
        # 必须先切换到卡片详情视图，否则 HTML 写进去用户看不到
        self._enter_detail_view()
        self._card_selected_name = name
        if target_type == 'location':
            self._render_location_card(name)
        elif target_type == 'time_point':
            self._render_timeline_point_card(name)
        elif target_type in ('item', 'weapon'):
            self._render_item_card(name)
        elif target_type in ('skill', 'technique'):
            self._render_skill_card(name)
        else:
            self._render_character_card(name)

    def open_faction_detail(self, faction_name):
        """图谱右键「导出架构」：直接打开架构详情对话框（不跳转势力页）"""
        try:
            from ..ui.faction_detail_view import open_faction_detail_dialog
            font_config = {
                'family': self.kwlist_font_family,
                'nav': self._get_body_size(),
                'title': self._kw_h1(),
                'section': self._kw_h2(),
                'btn': self._get_body_size()
            }
            open_faction_detail_dialog(self, faction_name, font_config)
        except Exception as e:
            logger.error(f"打开架构详情失败 [{faction_name}]: {e}")

    def on_external_data_changed(self):
        """关键词数据被其他页修改时：失效神经图缓存并刷新当前视图"""
        self._invalidate_neural_cache()
        if self._initialized:
            self.refresh_keywords()

    def update_config(self):
        """更新配置（当外部配置改变时调用）"""
        self._load_config()
        self._sync_keyword_browser_font()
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
        """切换当前视图模式（list/card 共用索引 0）"""
        self._current_view_mode = mode
        index_map = {
            ViewMode.LIST: 0,
            ViewMode.CHARACTER_CARD: 0,
            ViewMode.NETWORK_GRAPH: 1,
            ViewMode.FAMILY_TREE: 2,
        }
        self.stacked_widget.setCurrentIndex(index_map.get(mode, 0))
