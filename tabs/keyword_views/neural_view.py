"""关键词神经网络视图。"""

import hashlib
import json
import logging
import os

from PyQt5.QtWidgets import (
    QMessageBox, QInputDialog, QApplication, QProgressDialog, QFileDialog,
    QMenu, QLineEdit, QLabel
)
from PyQt5.QtCore import Qt, QTimer, QUrl
from PyQt5.QtGui import QColor, QFont, QFontMetrics

from ...core.config_manager import ConfigManager
from ...core.language_manager import language_manager
from ...core.theme_manager import theme_manager
from ...core.file_manager import get_novel_config_dir, get_base_dir, get_novel_dir
from ...models.keyword_manager import keyword_manager
from .view_mode import ViewMode

logger = logging.getLogger(__name__)


class KeywordNeuralViewMixin:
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

    def _render_neural_view_lazy(self):
        """延迟渲染神经网络图（带缓存）"""
        self._set_toolbar_widgets({
            'search_bar': True, '_filter_panel': True,
            '_layout_save_btn': True, '_layout_reset_btn': True,
            '_isolated_btn': True, '_export_png_btn': True,
            '_freq_tab_bar': False})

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
            self._notify_keywords_changed()
            self.refresh_keywords()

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
            self._notify_keywords_changed()
            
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

    def _invalidate_neural_cache(self):
        """使神经图缓存失效"""
        self._neural_graph_built = False
        self._neural_graph_hash = None
        logger.info("神经图缓存已失效，下次切换将重新构建")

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

    def _on_filter_changed(self, node_type, state):
        """过滤条件改变"""
        visible = state == Qt.Checked
        self.network_graph_view.toggle_node_filter(node_type, visible)
        self.network_graph_view.apply_filter()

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
        
        from ..keyword_tab import KeywordTab

        type_colors = KeywordTab._list_type_colors()
        
        old_type = target_kw.get('type', 'custom')
        target_kw['type'] = new_type
        color = type_colors.get(new_type, theme_manager.get('text_secondary', '#6C757D'))
        target_kw['color'] = color
        
        keyword_manager.update_keyword(node_name, new_type, target_kw.get('description', ''), color)
        self._invalidate_neural_cache()
        self._notify_keywords_changed()
        
        if node_name in self.network_graph_view.node_items:
            item = self.network_graph_view.node_items[node_name]['item']
            item.node_type = new_type
            item.base_color = QColor(color)
            item.update()
        
        logger.info(f"[OK] 节点类型已更改: {node_name} ({old_type} → {new_type})")

    def render_neural_view(self):
        """渲染神经网络图视图"""
        self._set_toolbar_widgets({
            'search_bar': True, '_filter_panel': True,
            '_layout_save_btn': True, '_layout_reset_btn': True,
            '_isolated_btn': True, '_export_png_btn': True,
            '_freq_tab_bar': False})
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

    def _get_graph_layout_path(self):
        """获取布局文件路径"""
        return os.path.join(get_base_dir(), "graph_layout.json")

    def _save_graph_layout(self):
        """保存布局"""
        path = self._get_graph_layout_path()
        if self.network_graph_view.save_layout(path):
            logger.info("[OK] 布局已保存")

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
            self._notify_keywords_changed()
            logger.info(f"[OK] 连线已删除: {from_name} -- {to_name}")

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

    def _reset_graph_layout(self):
        """重置布局"""
        path = self._get_graph_layout_path()
        if os.path.exists(path):
            os.remove(path)
        self.network_graph_view.clear_saved_positions()
        keywords = keyword_manager.load_keywords()
        self.network_graph_view.build_graph(keywords)
        logger.info("[OK] 布局已重置，重新计算力导向位置")
