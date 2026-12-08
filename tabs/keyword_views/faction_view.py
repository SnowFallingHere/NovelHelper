"""关键词势力视图。"""

import logging

from PyQt5.QtWidgets import (
    QMessageBox, QFileDialog, QInputDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel
)
from PyQt5.QtCore import Qt, QTimer, QUrl, QEvent
from PyQt5.QtGui import QColor, QFont

from ...core.config_manager import ConfigManager
from ...core.language_manager import language_manager
from ...core.theme_manager import theme_manager
from ...services.faction_service import faction_service
from ...widgets.faction_canvas import FactionCanvas
from .view_mode import ViewMode

logger = logging.getLogger(__name__)


class KeywordFactionViewMixin:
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

    def _show_faction_list(self):
        """显示所有组织的卡片列表"""
        lm = language_manager.tr
        try:
            keywords = faction_service.load_keywords()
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

    def _sync_faction_card_font(self):
        if not hasattr(self, 'faction_card_browser'):
            return
        self.faction_card_browser.document().setDefaultFont(self._doc_font())
        if hasattr(self, '_faction_header_browser'):
            self._faction_header_browser.document().setDefaultFont(self._doc_font())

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

    def _resize_faction_header(self):
        """按文档实际高度调整标题卡高度，避免留白或裁切"""
        if not hasattr(self, '_faction_header_browser'):
            return
        br = self._faction_header_browser
        h = int(br.document().size().height()) + 10
        h = max(60, min(h, 400))
        if abs(br.height() - h) > 2:
            br.setFixedHeight(h)

    def _load_faction_preview(self, faction_name, structure):
        """把势力架构数据载入内嵌预览画布"""
        if not hasattr(self, '_faction_canvas_preview'):
            return
        try:
            from ...ui.faction_canvas_window import load_or_create_tree
            data = load_or_create_tree(faction_name, structure)
            self._faction_canvas_view_dirty = False
            self._faction_canvas_preview.load_faction_tree_data(data)
            QTimer.singleShot(0, self._fit_faction_preview)
        except Exception as e:
            logger.error(f"加载架构预览失败 [{faction_name}]: {e}")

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
        keywords = faction_service.load_keywords()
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

    def _faction_header_html(self, faction_name):
        """组织卡标题区：返回链接 + 势力标题卡"""
        accent = self._t('accent_color', '#0078D4')
        keywords = faction_service.load_keywords()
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

    def _on_export_faction_clicked(self):
        """导出架构图按钮点击"""
        if self._current_faction_name:
            logger.info(f"导出架构图: {self._current_faction_name}")
            self._export_faction_structure(self._current_faction_name)

    def _show_faction_card(self, faction_name):
        """显示组织卡视图（标题卡 + 架构图预览 + 架构详情）

        Args:
            faction_name: 组织名称
        """
        self._current_faction_name = faction_name

        try:
            structure = faction_service.load_structure(faction_name)
            members = faction_service.get_members(faction_name)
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

    def _on_edit_faction_clicked(self):
        """编辑架构按钮点击"""
        if self._current_faction_name:
            logger.info(f"编辑架构: {self._current_faction_name}")
            self._edit_faction_structure(self._current_faction_name)

    def _on_faction_header_doc_resized(self, size):
        self._resize_faction_header()

    def _export_faction_structure(self, faction_name):
        """显示组织架构详情视图"""
        try:
            from PyQt5.QtWidgets import QDialog, QVBoxLayout
            from ...ui.faction_detail_view import FactionDetailView
            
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

    def _edit_faction_structure(self, faction_name):
        """打开组织架构编辑器"""
        try:
            from ...ui.faction_editor import FactionEditorDialog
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
