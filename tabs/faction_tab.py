"""势力标签页：从 KeywordTab 拆出的独立顶级导航页。

复用 KeywordFactionViewMixin 的全部渲染/编辑逻辑与 KeywordStyleMixin 的卡片模板层。
"""

import logging

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QLabel, QTextBrowser, QFrame, QPushButton, QVBoxLayout, QHBoxLayout,
    QScrollArea, QWidget
)

from .base_tab import BaseTab
from .keyword_views.style_helpers import KeywordStyleMixin
from .keyword_views.faction_view import KeywordFactionViewMixin
from .keyword_views.view_mode import ViewMode
from ..core.language_manager import language_manager
from ..core.theme_manager import theme_manager
from ..ui.style_theme import page_title_qss
from ..widgets.faction_canvas import FactionCanvas

logger = logging.getLogger(__name__)


class FactionTab(KeywordFactionViewMixin, KeywordStyleMixin, BaseTab):
    """势力管理页：组织列表 / 组织卡 / 架构图预览 / 架构编辑入口"""

    keywords_changed = pyqtSignal()
    open_character_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tab_name = "势力"

        self._load_config()
        self._current_faction_name = None
        self._current_view_mode = ViewMode.FACTION_CARD
        self._faction_canvas_view_dirty = False

        # 主题切换：画布重取色 + 卡片重新渲染
        self._theme_dirty = False
        theme_manager.add_theme_listener(self._on_theme_changed)

        logger.info(f"[{self.tab_name}] 创建实例")

    def _on_theme_changed(self):
        """主题切换回调：画布重取色；隐藏时只打标记，显示后再重渲染。"""
        canvas = getattr(self, '_faction_canvas_preview', None)
        if canvas is not None:
            try:
                canvas.apply_theme()
            except Exception:
                logger.debug("势力画布重取色失败", exc_info=True)
        self._theme_dirty = True
        if self.isVisible() and self._initialized:
            self._theme_dirty = False
            self._load_data()

    def on_show(self):
        """页签重新显示时补做切主题遗留的重渲染。"""
        if getattr(self, '_theme_dirty', False):
            self._theme_dirty = False
            if self._initialized:
                self._load_data()

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 10, 15, 10)

        # ====== 标题 ======
        self._title_label = QLabel(language_manager.tr("tab_faction"))
        self._title_label.setStyleSheet(page_title_qss())
        theme_manager.bind_style(self._title_label, page_title_qss)
        main_layout.addWidget(self._title_label)

        faction_card_layout = QVBoxLayout()
        faction_card_layout.setContentsMargins(0, 0, 0, 0)
        faction_card_layout.setSpacing(6)
        main_layout.addLayout(faction_card_layout, 1)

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

        # 组织列表：控件卡片滚动区（整卡单击进入详情）
        self._faction_list_scroll = QScrollArea()
        self._faction_list_scroll.setWidgetResizable(True)
        self._faction_list_scroll.setFrameShape(QScrollArea.NoFrame)
        self._faction_list_scroll.setStyleSheet(
            'QScrollArea{background:transparent;border:none;}')
        self._faction_list_inner = QWidget()
        self._faction_list_inner.setStyleSheet('QWidget{background:transparent;}')
        self._faction_list_layout = QVBoxLayout(self._faction_list_inner)
        self._faction_list_layout.setContentsMargins(0, 4, 6, 4)
        self._faction_list_layout.setSpacing(8)
        self._faction_list_scroll.setWidget(self._faction_list_inner)
        self._faction_list_scroll.setVisible(False)
        faction_card_layout.addWidget(self._faction_list_scroll, 1)

        # 架构图预览：滚轮缩放 / 左键拖动 / 双击进入架构编辑器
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

        logger.debug(f"[{self.tab_name}] UI构建完成")

    # ---------- 视图控制 ----------

    def _switch_to_view(self, mode):
        """势力页只有一个容器，仅记录当前模式（mixin 内部会调用）"""
        self._current_view_mode = mode

    def _on_keyword_clicked(self, url):
        """势力页链接点击：faction 相关 URL + 人物卡跳转"""
        url_str = url.toString()

        if url_str.startswith("faction:"):
            self._show_faction_card(url_str[8:])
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
        elif url_str.startswith("character:"):
            self.open_character_requested.emit(url_str[10:])

    # ---------- 数据 ----------

    def _load_data(self):
        self._show_faction_list()

    def retranslate_ui(self):
        lm = language_manager.tr
        if hasattr(self, '_title_label'):
            self._title_label.setText(lm("tab_faction"))
        if hasattr(self, '_btn_edit_faction'):
            self._btn_edit_faction.setText(lm('kw_edit_faction'))
        if hasattr(self, '_btn_export_faction'):
            self._btn_export_faction.setText(lm('kw_export_faction_structure'))

    def update_config(self):
        """外部配置变化时刷新字体与视图"""
        self._load_config()
        self._sync_faction_card_font()
        if self._initialized:
            if self._current_faction_name:
                self._show_faction_card(self._current_faction_name)
            else:
                self._show_faction_list()

    def on_external_data_changed(self):
        """关键词数据被其他页修改时刷新"""
        if self._initialized:
            if self._current_faction_name:
                self._show_faction_card(self._current_faction_name)
            else:
                self._show_faction_list()
