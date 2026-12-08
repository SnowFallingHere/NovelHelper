"""关键词家族树视图。"""

import logging
import os

from PyQt5.QtWidgets import QMessageBox, QFileDialog
from PyQt5.QtCore import Qt, QUrl, QTimer
from PyQt5.QtGui import QColor

from ...core.config_manager import ConfigManager
from ...core.language_manager import language_manager
from ...core.theme_manager import theme_manager
from ...models.keyword_manager import keyword_manager
from .view_mode import ViewMode

logger = logging.getLogger(__name__)


class KeywordFamilyTreeViewMixin:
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

    def _on_family_root_changed(self, text):
        """根节点选择改变时重新渲染族谱"""
        root_name = self.family_root_combo.currentData()
        if root_name:
            self._load_and_display_family_tree(root_name)
        else:
            self._show_family_tree_placeholder()

    def _show_family_tree_placeholder(self, message=None):
        """显示占位符提示"""
        if hasattr(self, '_family_tree_widget') and self._family_tree_widget:
            self._family_tree_widget.hide()
        if hasattr(self, '_family_tree_placeholder'):
            if message:
                self._family_tree_placeholder.setText(message)
            self._family_tree_placeholder.show()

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

    def _load_and_display_family_tree(self, root_name):
        """加载并显示指定人物的家族树

        Args:
            root_name: 根节点人物名称
        """
        try:
            from ...models.keyword_manager import KeywordManager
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

            from ...ui.family_tree_view import FamilyTreeView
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

    def _refresh_family_tree(self):
        """刷新族谱（重新加载数据）"""
        self._populate_root_combo()
        root_name = self.family_root_combo.currentData()
        if root_name:
            self._load_and_display_family_tree(root_name)

    def _select_and_show_family_tree(self, character_name):
        """选择根节点并显示族谱"""
        idx = self.family_root_combo.findData(character_name)
        if idx >= 0:
            self.family_root_combo.setCurrentIndex(idx)
        else:
            self.family_root_combo.setCurrentIndex(0)
            if character_name:
                self._load_and_display_family_tree(character_name)
    def _on_family_node_clicked(self, node_name):
        """点击族谱节点时的处理"""
        logger.info(f"族谱节点被点击: {node_name}")
        self.keyword_selected.emit(node_name)
