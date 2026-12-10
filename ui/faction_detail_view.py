from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QFrame, QSizePolicy,
                             QTextBrowser, QSplitter, QDialog)
from PyQt5.QtCore import Qt, pyqtSignal
import logging
from ..services.faction_service import faction_service
from ..core.theme_manager import theme_manager
from ..core.language_manager import language_manager

logger = logging.getLogger(__name__)

_t = lambda k, d=None: theme_manager.get(k, d)


def open_faction_detail_dialog(parent, faction_name, font_config=None):
    """在独立对话框中打开势力架构详情视图（KeywordTab 图谱回调 / FactionTab 共用）。

    详情页内的「编辑架构」按钮会关闭本对话框并打开架构编辑器。
    """
    dialog = QDialog(parent)
    dialog.setWindowTitle(
        language_manager.tr('kw_org_structure_title').format(name=faction_name))
    dialog.setMinimumSize(900, 600)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(0, 0, 0, 0)

    detail_view = FactionDetailView(faction_name, font_config)
    detail_view.go_back.connect(dialog.accept)

    def _open_editor(name):
        dialog.accept()
        try:
            from .faction_editor import FactionEditorDialog
            editor = FactionEditorDialog(name, parent)
            editor.exec_()
        except Exception:
            logger.exception(f"打开架构编辑器失败 [{name}]")

    detail_view.edit_faction.connect(_open_editor)
    layout.addWidget(detail_view)
    dialog.exec_()
    return dialog


class FactionDetailView(QWidget):
    """
    组织详情视图 — 主题感知
    """

    go_back = pyqtSignal()
    edit_faction = pyqtSignal(str)
    character_clicked = pyqtSignal(str)

    def __init__(self, faction_name, font_config=None, parent=None):
        super().__init__(parent)
        self.faction_name = faction_name
        self.font_config = font_config or {}
        self.structure = None
        self.members = []
        self._init_ui()
        self._load_data()

    def _get_font_size(self, key, default=22):
        return self.font_config.get(key, default)

    def _get_font_family(self):
        return _t('font_family', "'Segoe UI', 'Microsoft YaHei', sans-serif")

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 20, 25, 20)
        layout.setSpacing(15)

        family = self._get_font_family()
        nav_size = self._get_font_size('nav', 22)
        title_size = self._get_font_size('title', 30)

        nav_widget = QWidget()
        nav_layout = QHBoxLayout(nav_widget)
        nav_layout.setContentsMargins(0, 0, 0, 6)

        back_btn = QPushButton(language_manager.tr('factiondetail_back'))
        back_btn.setStyleSheet(self._nav_button_style(nav_size, family))
        back_btn.clicked.connect(self.go_back.emit)
        nav_layout.addWidget(back_btn)

        nav_layout.addStretch()

        title_label = QLabel(f"[ {self.faction_name} ]")

        def _title_qss():
            return (f"color: {_t('accent_color', '#0078D4')}; font-size: {title_size}px;"
                    f" font-weight: bold; font-family: {family}, 'Microsoft YaHei';")

        title_label.setStyleSheet(_title_qss())
        theme_manager.bind_style(title_label, _title_qss)
        nav_layout.addWidget(title_label)

        nav_layout.addStretch()
        layout.addWidget(nav_widget)

        splitter = QSplitter(Qt.Vertical)
        splitter.setStyleSheet(f"""
            QSplitter::handle {{
                background-color: {_t('border_color', '#DEE2E6')};
                height: 1px;
            }}
        """)

        top_widget = QWidget()
        top_layout = QVBoxLayout(top_widget)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(8)

        info_splitter = QSplitter(Qt.Horizontal)

        structure_frame = QFrame()
        structure_frame.setStyleSheet(self._frame_style())
        structure_layout = QVBoxLayout(structure_frame)
        structure_layout.setContentsMargins(20, 15, 20, 15)

        section_size = self._get_font_size('section', 24)

        structure_title = QLabel(language_manager.tr('factiondetail_structure'))
        structure_title.setStyleSheet(self._section_title_style(section_size, family))
        structure_layout.addWidget(structure_title)

        self.structure_browser = QTextBrowser()
        self.structure_browser.setOpenLinks(False)
        self.structure_browser.anchorClicked.connect(self._on_structure_link_clicked)
        self.structure_browser.setStyleSheet(self._browser_style(family))
        structure_layout.addWidget(self.structure_browser, 1)

        info_splitter.addWidget(structure_frame)

        right_frame = QFrame()
        right_frame.setStyleSheet(self._frame_style())
        right_layout = QVBoxLayout(right_frame)
        right_layout.setContentsMargins(20, 15, 20, 15)

        members_title = QLabel(language_manager.tr('factiondetail_members'))
        members_title.setStyleSheet(self._section_title_style(section_size, family))
        right_layout.addWidget(members_title)

        self.members_browser = QTextBrowser()
        self.members_browser.setOpenLinks(False)
        self.members_browser.anchorClicked.connect(self._on_member_link_clicked)
        self.members_browser.setStyleSheet(self._browser_style(family))
        right_layout.addWidget(self.members_browser, 1)

        btn_size = self._get_font_size('btn', 22)

        action_layout = QHBoxLayout()
        action_layout.setSpacing(8)

        edit_btn = QPushButton(language_manager.tr('factiondetail_edit'))
        edit_btn.setStyleSheet(self._action_button_style(btn_size, family))
        edit_btn.clicked.connect(lambda: self.edit_faction.emit(self.faction_name))
        action_layout.addWidget(edit_btn)

        right_layout.addLayout(action_layout)

        info_splitter.addWidget(right_frame)
        info_splitter.setStretchFactor(0, 3)
        info_splitter.setStretchFactor(1, 2)

        top_layout.addWidget(info_splitter, 1)
        splitter.addWidget(top_widget)

        layout.addWidget(splitter, 1)

    def _load_data(self):
        try:
            self.structure = faction_service.load_structure(self.faction_name)
            self.members = faction_service.get_members(self.faction_name)
            self._render_structure()
            self._render_members()
        except Exception as e:
            logger.error(f"加载组织数据失败 [{self.faction_name}]: {e}")
            self._show_error(str(e))

    def _html_style(self):
        accent = _t('accent_color', '#0078D4')
        fg = _t('fg_color', '#212529')
        dim = _t('accent_dim', '#0078D420')
        font = self._get_font_family()
        return f"<style>body{{color:{fg};font-family:{font};font-size:18px;}}a{{color:{accent};text-decoration:none;font-weight:bold;}}</style>"

    def _render_structure(self):
        from collections import defaultdict

        nodes = (self.structure or {}).get('nodes') if isinstance(self.structure, dict) else None
        if not nodes:
            html = f"""<style>body{{color:{_t('fg_color','#212529')};font-family:{self._get_font_family()};font-size:18px;}}</style>
                <div style='padding:12px;text-align:center;'>
                    <p>{language_manager.tr('factiondetail_not_configured')}</p>
                    <p style='font-size:11px;margin-top:6px;'>>>> {language_manager.tr('factiondetail_configure_hint')}</p>
                </div>"""
            self.structure_browser.setHtml(html)
            return

        accent = _t('accent_color', '#0078D4')
        fg = _t('fg_color', '#212529')
        dim = _t('accent_dim', '#0078D420')
        warn = _t('warn_color', '#FF8C00')
        font = self._get_font_family()

        # 节点深度
        depth = {}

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

        # DFS 序，保持同一父节点子节点连续
        order = {}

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
            by_level[_depth(nid)].append((nid, node))

        html_parts = [f"""<style>body{{color:{fg};font-family:{font};font-size:18px;}}a{{color:{accent};text-decoration:none;font-weight:bold;}}</style>
            <div style='padding:12px;font-size:18px;'>
                <p style='color:{accent};font-size:18px;margin:0 0 12px 0;'>{language_manager.tr('factiondetail_structure_label')}</p>"""]

        for level in sorted(by_level.keys()):
            if level <= 0:
                continue
            html_parts.append(
                f"<p style='color:{warn};font-size:22px;font-weight:bold;margin:8px 0;'>"
                f"{language_manager.tr('factiondetail_level').format(level=level)}"
                f"</p>"
            )
            for nid, node in sorted(by_level[level], key=lambda x: order.get(x[0], 0)):
                kind = node.get('kind')
                name = node.get('name', nid)
                if kind == 'org':
                    ntype = node.get('type') or language_manager.tr('factiondetail_org_default')
                    html_parts.append(
                        f"<div style='margin-left:8px;margin-bottom:6px;'>"
                        f"<span style='color:{accent};font-size:18px;font-weight:bold;'>{name}</span> "
                        f"<span style='color:{fg};font-size:18px;'>[{ntype}]</span>"
                        f"</div>"
                    )
                elif kind == 'office':
                    holder = node.get('holder') or ''
                    if holder:
                        holder_html = f"<a href='character:{holder}' style='color:{accent};'>{holder}</a>"
                    else:
                        holder_html = f"<span style='color:#666;'>{language_manager.tr('factiondetail_vacant')}</span>"
                    html_parts.append(
                        f"<div style='margin-left:20px;margin-bottom:6px;'>"
                        f"<span style='color:{fg};font-size:18px;'>| {name}</span>: {holder_html}"
                        f"</div>"
                    )
                elif kind == 'body':
                    ms = node.get('members') or []
                    if ms:
                        mem_html = '、'.join(
                            f"<a href='character:{m}' style='color:{accent};'>{m}</a>" for m in ms)
                    else:
                        mem_html = f"<span style='color:#666;'>{language_manager.tr('factiondetail_no_members')}</span>"
                    html_parts.append(
                        f"<div style='margin-left:20px;margin-bottom:6px;'>"
                        f"<span style='color:{fg};font-size:18px;'>| {name}</span>"
                        f"<span style='color:{fg};font-size:18px;'>{language_manager.tr('factiondetail_member_count').format(count=len(ms))}</span>: {mem_html}"
                        f"</div>"
                    )
                elif kind == 'person':
                    html_parts.append(
                        f"<div style='margin-left:20px;margin-bottom:6px;'>"
                        f"<a href='character:{name}' style='color:{accent};'>{name}</a>"
                        f"</div>"
                    )

        html_parts.append("</div>")
        self.structure_browser.setHtml('\n'.join(html_parts))

    def _render_members(self):
        accent = _t('accent_color', '#0078D4')
        fg = _t('fg_color', '#212529')
        warn = _t('warn_color', '#FF8C00')
        font = self._get_font_family()
        css = f"<style>body{{color:{fg};font-family:{font};font-size:18px;}}a{{color:{accent};text-decoration:none;font-weight:bold;}}</style>"

        if not self.members:
            html = f"""{css}
                <div style='padding:12px;text-align:center;'>
                    <p>{language_manager.tr('factiondetail_members_empty')}</p>
                </div>"""
            self.members_browser.setHtml(html)
            return

        html_parts = [f"{css}<div style='padding:12px;font-size:18px;'>"]
        for idx, member in enumerate(self.members, 1):
            member_name = member.get('name', member) if isinstance(member, dict) else member
            desc = ''
            if isinstance(member, dict):
                desc = member.get('description', '')
                if desc and len(desc) > 40:
                    desc = desc[:37] + "..."
            html_parts.append(
                f"<div style='padding:10px 12px;margin-bottom:8px;"
                f"border-left:2px solid {_t('border_color','#DEE2E6')};'>"
                f"<span style='color:{warn};font-weight:bold;font-size:22px;'>{idx}. </span>"
                f"<a href='character:{member_name}'>{member_name}</a>"
            )
            if desc:
                html_parts.append(f"<br><span style='color:{fg};font-size:18px;margin-left:16px;'>>>> {desc}</span>")
            html_parts.append("</div>")
        html_parts.append("</div>")
        self.members_browser.setHtml('\n'.join(html_parts))

    def _on_structure_link_clicked(self, url):
        url_str = url.toString()
        if url_str.startswith('character:'):
            name = url_str.replace('character:', '')
            self.character_clicked.emit(name)

    def _on_member_link_clicked(self, url):
        url_str = url.toString()
        if url_str.startswith('character:'):
            name = url_str.replace('character:', '')
            self.character_clicked.emit(name)

    def refresh(self):
        self._load_data()

    def _show_error(self, error_msg):
        error_html = f"<div style='color:{_t('error_color','#D13438')};padding:15px;'>>>> {language_manager.tr('factiondetail_error').format(error=error_msg)}</div>"
        self.structure_browser.setHtml(error_html)
        self.members_browser.setHtml(error_html)

    def _frame_style(self):
        return f"""
        QFrame {{
            background-color: {_t('card_bg', '#FFFFFF')};
            border: 1px solid {_t('border_color', '#DEE2E6')};
            border-radius: {_t('card_radius', '12px')};
        }}
        """

    def _section_title_style(self, font_size, font_family):
        return (
            f"color: {_t('accent_color', '#0078D4')}; font-size: {font_size}px; font-weight: bold; "
            f"font-family: {font_family}, 'Microsoft YaHei'; margin: 0 0 8px 0; "
            f"padding-bottom: 5px; border-bottom: 1px solid {_t('border_color', '#DEE2E6')};"
        )

    def _browser_style(self, font_family):
        return f"""
        QTextBrowser {{
            background-color: {_t('input_bg_color', '#FFFFFF')};
            color: {_t('fg_color', '#212529')};
            border: 1px solid {_t('border_color', '#DEE2E6')};
            border-radius: {_t('input_radius', '6px')};
            padding: 12px;
            font-family: {font_family}, 'Microsoft YaHei';
            font-size: 18px;
        }}
        """

    def _nav_button_style(self, font_size, font_family):
        accent = _t('accent_color', '#0078D4')
        btn_bg = _t('btn_bg_color', '#0078D4')
        return f"""
        QPushButton {{
            background-color: transparent;
            color: {accent};
            border: 1px solid {_t('border_color', '#DEE2E6')};
            border-radius: {_t('button_radius', '6px')};
            padding: 10px 20px;
            font-size: {font_size}px;
            font-family: {font_family}, 'Microsoft YaHei';
        }}
        QPushButton:hover {{
            background-color: {btn_bg};
            color: #FFFFFF;
        }}
        """

    def _action_button_style(self, font_size, font_family, primary=False):
        btn_bg = _t('btn_bg_color', '#0078D4')
        return f"""
        QPushButton {{
            background-color: {btn_bg};
            color: #FFFFFF;
            border: none;
            border-radius: {_t('button_radius', '6px')};
            padding: 12px 24px;
            font-size: {font_size}px;
            font-weight: bold;
            font-family: {font_family}, 'Microsoft YaHei';
        }}
        QPushButton:hover {{
            background-color: {_t('btn_hover_color', '#106EBE')};
        }}
        """
