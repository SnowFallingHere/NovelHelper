"""
势力架构画布编辑大窗口
- 编辑模式以独立大窗口打开，画布占满主体，所有按钮置于底部
- 画布模式预览（右栏）保持只读；仅在本窗口内可编辑
"""
import os
import json
import re
import logging

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QFileDialog,
    QGraphicsItem, QMessageBox, QColorDialog, QMenu, QInputDialog
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QCursor

from ..widgets.faction_canvas import FactionCanvas
from ..widgets.faction_nodes import (
    branch_color_of, weight_size_of, compute_v2_levels,
    BAND_PRESETS, DEFAULT_BAND_PRESET
)
from ..widgets.faction_tools import EditorTool
from ..core.file_manager import get_novel_config_dir
from ..core.language_manager import language_manager
from ..core.theme_manager import apply_dark_titlebar, theme_manager
from ..services.faction_service import faction_service

logger = logging.getLogger(__name__)


def _safe_faction_file_name(faction_name):
    return ''.join(c if c not in '\\/:*?"<>|' else '_' for c in faction_name)


def get_faction_tree_path(faction_name):
    """画布数据文件路径：.novel_structure/factiontree_node_<势力>.json"""
    safe_name = _safe_faction_file_name(faction_name)
    return os.path.join(get_novel_config_dir(), f'factiontree_node_{safe_name}.json')


def load_or_create_tree(faction_name, structure=None):
    """加载画布数据；首次创建时从 v2 架构节点播种。

    播种规则：
    - v2 nodes：faction→root、org→group、office→office（holder 空缺占位）、body→member 汇总节点
    - body.members → 成员节点（node_type=member，挂 body 之下）
    - children → 实线从属；cross_links → relations（虚线，默认隐藏、按需显示）
    """
    data_file = get_faction_tree_path(faction_name)
    if os.path.exists(data_file):
        try:
            with open(data_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return _migrate_cached_labels(data, structure)
        except Exception as e:
            logger.error(f"读取画布数据失败 [{faction_name}]: {e}")

    st = structure or {}
    nodes_v2 = st.get('nodes', {})
    root_id = st.get('root') or 'clan_root'
    if not nodes_v2 or root_id not in nodes_v2:
        nodes_v2 = {root_id: {'kind': 'faction', 'name': faction_name,
                              'parent': None, 'children': []}}
    else:
        root_id = st.get('root')

    depth_cache = {}

    def _depth(nid, seen=None):
        seen = seen or set()
        if nid in depth_cache:
            return depth_cache[nid]
        if nid in seen:
            return 0
        seen.add(nid)
        n = nodes_v2.get(nid)
        if not n:
            return 0
        p = n.get('parent')
        d = _depth(p, seen) + 1 if p and p in nodes_v2 else 0
        depth_cache[nid] = d
        return d

    K2T = {'faction': 'root', 'org': 'group', 'office': 'office',
           'body': 'member', 'person': 'member'}

    # ---- 职级语义分层（与文本模式共用 compute_v2_levels）----
    lv_map = compute_v2_levels(nodes_v2)

    # ---- 分支配色：沿树继承顶层分支色（长老殿紫/职能堂绿/供奉金/刑堂红…）----
    gcolor = {}

    def _walk_color(nid, inherited):
        n = nodes_v2[nid]
        own = branch_color_of(n.get('name', '')) \
            if n.get('kind') in ('org', 'office') else None
        c = inherited or own
        gcolor[nid] = c
        for k in n.get('children') or []:
            if k in nodes_v2 and k not in gcolor:
                _walk_color(k, c)

    for nid in nodes_v2:
        if not nodes_v2[nid].get('parent') and nid not in gcolor:
            _walk_color(nid, None)
    for nid in nodes_v2:
        gcolor.setdefault(nid, branch_color_of(nodes_v2[nid].get('name', '')))

    nodes = []
    node_by_id = {}
    for nid, n in nodes_v2.items():
        kind = n.get('kind', 'org')
        name = n.get('name', nid)
        holder = n.get('holder')
        members = n.get('members') or []
        if kind == 'office':
            label = f"{name}：{holder}" if holder else f"{name}：(空缺)"
        elif kind == 'body':
            label = name          # 人数不再拼进名称，由节点外侧徽标显示
        else:
            label = name
        if kind == 'faction':
            lv = 1.0
        elif kind == 'office':
            lv = float(lv_map.get(nid, 5.0))
        elif kind == 'org':
            lv = float(lv_map.get(nid, 4.0))
        elif kind == 'body':
            lv = 7.0
        else:
            lv = 8.0
        node = {
            "id": nid,
            "name": label,
            "member": holder if kind == 'office' else None,
            "level": lv,
            "size": weight_size_of(kind, name),
            "group_color": gcolor.get(nid),
            "accent_color": n.get('accent_color'),
            "count": len(members) if kind == 'body' else 0,
            "group": None,
            "volume": None,
            "node_type": K2T.get(kind, 'member'),
            "parent": n.get('parent'),
            "children": list(dict.fromkeys(
                c for c in (n.get('children') or []) if c in nodes_v2)),
            "relations": []
        }
        nodes.append(node)
        node_by_id[nid] = node
        # body 成员播种为子节点（固定 LV8，全部编制成员同行，不与编制同层挤压）
        if kind == 'body' and members:
            for m in members:
                mid = f"{nid}__m_{m}"
                mnode = {
                    "id": mid, "name": m, "member": m,
                    "level": 8.0, "size": "sm", "group_color": gcolor.get(nid),
                    "group": None, "volume": None,
                    "node_type": "member", "parent": nid,
                    "children": [], "relations": []
                }
                nodes.append(mnode)
                node_by_id[mid] = mnode
                node['children'].append(mid)

    # cross_links → relations（虚线标注，默认隐藏）
    for link in st.get('cross_links') or []:
        f, t = link.get('from'), link.get('to')
        if f in node_by_id and t in node_by_id and f != t:
            node_by_id[f].setdefault('relations', []).append({
                'target': t,
                'label': link.get('label', ''),
                'style': 'dashed'
            })

    max_level = max([int(nd['level']) for nd in nodes] or [1])
    available = [float(i) for i in range(1, max_level + 1)]

    data = {
        "_meta": {
            "schema": "factiontree_node",
            "version": "2.0",
            "description": "宗族架构树状图节点定义文件（v2 播种·职级语义分层）。连线类型：parent（实线从属）和 relations（虚线交叉关联+标注，默认隐藏）。"
        },
        "level_config": {
            "range": [1, max_level],
            "step": 1,
            "_rule": "按职级语义分层，层数随实际层级自动扩展。",
            "_available": available,
            "label_format": "LV{value}",
            "_label_examples": "1.0→LV1, 3.0→LV3"
        },
        "volumes": [],
        "nodes": nodes,
        "cross_links": [],
        "node_styles": {
            "root": {"width": 150, "height": 42, "bg": "#6B5B95", "text": "#FFFFFF", "radius": 10, "font_size": 14},
            "root_xl": {"width": 160, "height": 46, "bg": "#6B5B95", "text": "#FFFFFF", "radius": 10, "font_size": 15},
            "level": {"width": 100, "height": 32, "bg": "#E8E8F0", "text": "#444444", "radius": 8, "font_size": 12},
            "group": {"width": 100, "height": 30, "bg": "#DDEBF7", "text": "#1F4E79", "radius": 8, "font_size": 11},
            "group_lg": {"width": 124, "height": 34, "bg": "#DDEBF7", "text": "#1F4E79", "radius": 8, "font_size": 12},
            "office": {"width": 108, "height": 30, "bg": "#FFF6DC", "text": "#7A5C00", "radius": 6, "font_size": 10},
            "office_xl": {"width": 156, "height": 44, "bg": "#FFE9B8", "text": "#7A5C00", "radius": 8, "font_size": 13},
            "office_lg": {"width": 132, "height": 34, "bg": "#FFF6DC", "text": "#7A5C00", "radius": 6, "font_size": 11},
            "office_md": {"width": 108, "height": 30, "bg": "#FFF6DC", "text": "#7A5C00", "radius": 6, "font_size": 10},
            "position": {"width": 110, "height": 30, "bg": "#D5E8D4", "text": "#333333", "radius": 6, "font_size": 10},
            "member": {"width": 78, "height": 26, "bg": "#FFFFFF", "text": "#555555", "radius": 6, "font_size": 10},
            "member_md": {"width": 78, "height": 26, "bg": "#FFFFFF", "text": "#555555", "radius": 6, "font_size": 10},
            "member_sm": {"width": 64, "height": 24, "bg": "#FFFFFF", "text": "#555555", "radius": 5, "font_size": 9}
        },
        "line_styles": {
            "solid": {"color": "#666666", "width": 1.5, "dash": None, "arrow": True},
            "dashed": {"color": "#999999", "width": 1.2, "dash": [6, 4], "arrow": True},
            "dotted": {"color": "#BBBBBB", "width": 1.0, "dash": [2, 3], "arrow": False}
        },
        "layout": {
            "horizontal_spacing": 10,
            "vertical_spacing": 42,
            "band_spacing": 56,
            "level_label_offset": 60,
            "node_margin": 24,
            "group_padding": 20
        }
    }

    save_tree(faction_name, data)
    return data

def save_tree(faction_name, data):
    """写盘画布数据"""
    data_file = get_faction_tree_path(faction_name)
    try:
        os.makedirs(os.path.dirname(data_file), exist_ok=True)
        with open(data_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logger.error(f"保存画布数据失败 [{faction_name}]: {e}")
        return False


def _migrate_cached_labels(data, structure=None):
    """旧缓存把人数拼在 body 名称里（如「杂役（4人）」）。
    迁移为纯名称 + count 字段，人数改由节点外侧徽标显示；
    若带结构数据，同时用结构覆盖语义字段（位置与自定义节点保留）。"""
    st_nodes = ((structure or {}).get('nodes') or {})
    if not st_nodes:
        for nd in data.get('nodes') or []:
            m = re.match(r'^(.*?)（(\d+)人）$', nd.get('name') or '')
            if m and nd.get('node_type') == 'member' and nd.get('children'):
                nd['name'] = m.group(1)
                nd['count'] = int(m.group(2))
        return data

    K2T = {'faction': 'root', 'org': 'group', 'office': 'office',
           'body': 'member', 'person': 'member'}
    lv_map = compute_v2_levels(st_nodes)

    # 分支配色（与播种一致）
    gcolor = {}

    def _walk(nid, inherited):
        n = st_nodes[nid]
        own = branch_color_of(n.get('name', '')) \
            if n.get('kind') in ('org', 'office') else None
        c = inherited or own
        gcolor[nid] = c
        for k in n.get('children') or []:
            if k in st_nodes and k not in gcolor:
                _walk(k, c)

    for nid, n in st_nodes.items():
        if not n.get('parent') and nid not in gcolor:
            _walk(nid, None)
    for nid, n in st_nodes.items():
        gcolor.setdefault(nid, branch_color_of(n.get('name', '')))

    by_id = {nd.get('id'): nd for nd in data.get('nodes') or [] if nd.get('id')}
    keep = set()

    def _level_of(kind, nid):
        if kind == 'faction':
            return 1.0
        if kind == 'office':
            return float(lv_map.get(nid, 5.0))
        if kind == 'org':
            return float(lv_map.get(nid, 4.0))
        if kind == 'body':
            return 7.0
        return 8.0

    for nid, n in st_nodes.items():
        kind = n.get('kind', 'org')
        name = n.get('name', nid)
        holder = n.get('holder')
        members = n.get('members') or []
        if kind == 'office':
            label = f"{name}：{holder}" if holder else f"{name}：(空缺)"
        else:
            label = name
        nd = by_id.get(nid)
        if nd is None:
            nd = {'id': nid, 'name': label,
                  'member': holder if kind == 'office' else None,
                  'level': _level_of(kind, nid),
                  'size': weight_size_of(kind, name),
                  'group_color': gcolor.get(nid),
                  'accent_color': n.get('accent_color'),
                  'count': len(members) if kind == 'body' else 0,
                  'group': None, 'volume': None,
                  'node_type': K2T.get(kind, 'member'),
                  'parent': n.get('parent'), 'children': [],
                  'relations': []}
            data.setdefault('nodes', []).append(nd)
            by_id[nid] = nd
        else:
            nd['name'] = label
            nd['member'] = holder if kind == 'office' else nd.get('member')
            nd['level'] = _level_of(kind, nid)
            nd['size'] = weight_size_of(kind, name)
            nd['group_color'] = gcolor.get(nid)
            nd['accent_color'] = n.get('accent_color')
            nd['count'] = len(members) if kind == 'body' else 0
            nd['node_type'] = K2T.get(kind, 'member')
            nd['parent'] = n.get('parent')
        kids = [c for c in (n.get('children') or []) if c in st_nodes]
        if kind == 'body':
            for m in members:
                mid = f"{nid}__m_{m}"
                mnd = by_id.get(mid)
                if mnd is None:
                    mnd = {'id': mid, 'name': m, 'member': m,
                           'level': 8.0, 'size': 'sm',
                           'group_color': gcolor.get(nid),
                           'accent_color': None, 'count': 0,
                           'group': None, 'volume': None,
                           'node_type': 'member', 'parent': nid,
                           'children': [], 'relations': []}
                    data.setdefault('nodes', []).append(mnd)
                    by_id[mid] = mnd
                else:
                    mnd['name'] = m
                    mnd['member'] = m
                    mnd['parent'] = nid
                kids.append(mid)
                keep.add(mid)
        nd['children'] = kids
        keep.add(nid)
    # 结构里已不存在的节点移除（自定义节点保留）
    data['nodes'] = [nd for nd in data.get('nodes') or []
                     if nd.get('id') in keep
                     or str(nd.get('id', '')).startswith(('custom_', 'level_'))]
    return data


class FactionCanvasWindow(QDialog):
    """势力架构画布编辑窗口（按钮置底，独立大窗口）"""

    saved = pyqtSignal()   # 画布保存后通知外部刷新（不必等窗口关闭）

    def __init__(self, faction_name, structure=None, parent=None):
        super().__init__(parent)
        self.faction_name = faction_name
        self._structure = structure if structure is not None else {}
        self.setWindowTitle(language_manager.tr("canvas_window_title").format(name=faction_name))
        self.setWindowFlag(Qt.WindowMinMaxButtonsHint, True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        # 原生标题栏跟随主题（暗色主题下避免白色标题栏）
        apply_dark_titlebar(self)
        self.resize(1200, 800)

        data = load_or_create_tree(faction_name, structure)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)

        self._canvas = FactionCanvas()
        self._canvas.load_faction_tree_data(data)
        self._canvas.set_edit_mode(True)
        layout.addWidget(self._canvas, 1)

        layout.addLayout(self._build_bottom_bar())
        self.setFocusPolicy(Qt.ClickFocus)

        # 主题切换：画布重取底色并失效节点缓存
        theme_manager.add_theme_listener(self._on_theme_changed)

    def _on_theme_changed(self):
        try:
            self._canvas.apply_theme()
        except Exception:
            logger.debug("画布窗口重取色失败", exc_info=True)

    def _build_bottom_bar(self):
        bar = QHBoxLayout()
        bar.setSpacing(8)

        def _btn(text, handler, checkable=False):
            b = QPushButton(text)
            b.setCheckable(checkable)
            b.clicked.connect(handler)
            bar.addWidget(b)
            return b

        self._btn_select = _btn(language_manager.tr("tool_select"), lambda: self._set_tool(EditorTool.SELECT), checkable=True)
        self._btn_select.setChecked(True)
        self._btn_arrow = _btn(language_manager.tr("canvas_new_relation"), lambda: self._set_tool(EditorTool.ARROW), checkable=True)
        _btn(language_manager.tr("canvas_new_text"), self._canvas.create_node_via_dialog)
        _btn(language_manager.tr("canvas_new_sequence"), self._canvas.add_level_row)
        _btn(language_manager.tr("canvas_band"), self._show_band_menu).setToolTip(
            language_manager.tr("canvas_band_tooltip"))
        # 交叉管理线（cross_links）：默认隐藏，按需显隐
        self._btn_cross = _btn(language_manager.tr("canvas_cross_lines"), self._toggle_cross_links, checkable=True)
        self._btn_cross.setChecked(self._canvas.relations_visible)
        self._btn_cross.setToolTip(language_manager.tr("canvas_cross_lines_tooltip"))

        bar.addStretch()

        _btn(language_manager.tr("undo"), self._canvas.undo)
        _btn(language_manager.tr("redo"), self._canvas.redo)

        bar.addStretch()

        _btn(language_manager.tr("export_image"), self._export_to_image)
        _btn(language_manager.tr("save"), self._save)
        _btn(language_manager.tr("canvas_close"), self.close)
        return bar

    def _set_tool(self, tool):
        self._canvas.set_tool(tool)
        self._btn_select.setChecked(tool == EditorTool.SELECT)
        self._btn_arrow.setChecked(tool == EditorTool.ARROW)
        self.setFocus()

    def _toggle_cross_links(self):
        self._canvas.set_relations_visible(not self._canvas.relations_visible)
        self._btn_cross.setChecked(self._canvas.relations_visible)

    def _show_band_menu(self):
        """职级色带菜单：五套系统预设（默认紫玉青云）+ 自定义基色 + 清除"""
        menu = QMenu(self)
        cfg = self._canvas._level_config or {}
        if cfg.get('band_preset'):
            cur = cfg['band_preset']
        elif cfg.get('band_base') or cfg.get('band_off'):
            cur = None
        else:
            cur = DEFAULT_BAND_PRESET
        for p in BAND_PRESETS:
            mark = '● ' if p['name'] == cur else '○ '
            act = menu.addAction(mark + p['name'])
            act.triggered.connect(
                lambda _=False, n=p['name']: self._canvas.set_band_preset(n))
        menu.addSeparator()
        act = menu.addAction(language_manager.tr('canvas_custom_base_color'))
        act.triggered.connect(self._pick_band_base)
        act = menu.addAction(language_manager.tr('canvas_clear_band'))
        act.triggered.connect(lambda: self._canvas.set_band_preset(None))
        menu.exec_(QCursor.pos())

    def _pick_band_base(self):
        """职级色带：255×255 全色板选基色，按职级自动打断点分档配色"""
        cur = (self._canvas._level_config or {}).get('band_base')
        init = QColor(cur) if cur else QColor('#7B68EE')
        color = QColorDialog.getColor(init, self, language_manager.tr("canvas_pick_base_color_title"))
        if color.isValid():
            self._canvas.set_band_base(color)

    def _export_to_image(self):
        """导出图片：短边分辨率自选（1K/2K/4K/8K 或自定义 1024–8192）"""
        custom_option = language_manager.tr("canvas_custom_option")
        options = ["1K (1024)", "2K (2048)", "4K (4096)", "8K (8192)", custom_option]
        choice, ok = QInputDialog.getItem(
            self, language_manager.tr("canvas_export_resolution_title"),
            language_manager.tr("canvas_export_resolution_prompt"), options, 1, False)
        if not ok or not choice:
            return
        if choice == custom_option:
            short_side, ok = QInputDialog.getInt(
                self, language_manager.tr("canvas_custom_resolution_title"),
                language_manager.tr("canvas_custom_resolution_prompt"),
                3000, 1024, 8192, 128)
            if not ok:
                return
        else:
            short_side = int(choice.split("(")[1].rstrip(")"))
        path, _ = QFileDialog.getSaveFileName(
            self, language_manager.tr("export_image"), f"{self.faction_name}_架构_{short_side}.png",
            language_manager.tr("canvas_png_filter"))
        if not path:
            return
        if self._canvas.export_image(path, short_side):
            QMessageBox.information(
                self, language_manager.tr("canvas_export_success_title"),
                language_manager.tr("canvas_export_success_msg").format(size=short_side, path=path))
        else:
            QMessageBox.warning(
                self, language_manager.tr("export_failed"),
                language_manager.tr("canvas_export_failed_msg"))

    def _sync_structure_back(self):
        """把画布中的语义改动回写到 structures/<势力>.json：
        强调色、职位名称/负责人、机构/编制名称、编制成员改名。"""
        st = self._structure
        if not isinstance(st, dict) or not st.get('nodes'):
            return False
        cnodes = {nd.get('id'): nd for nd in
                  (self._canvas.export_data().get('nodes') or [])
                  if nd.get('id')}
        changed = False

        def _set(node, key, val):
            nonlocal changed
            if node.get(key) != val:
                node[key] = val
                changed = True

        for nid, node in st['nodes'].items():
            cn = cnodes.get(nid)
            if not cn:
                continue
            # 强调色
            ac = cn.get('accent_color')
            if ac:
                _set(node, 'accent_color', ac)
            elif 'accent_color' in node:
                node.pop('accent_color', None)
                changed = True
            # 名称 / 负责人（画布名形如「职位：人名」或「职位：(空缺)」）
            kind = node.get('kind')
            raw = (cn.get('name') or '').strip()
            if kind == 'office' and '：' in raw:
                nm, hd = raw.split('：', 1)
                nm, hd = nm.strip(), hd.strip()
                if hd in ('(空缺)', '（空缺）', '空缺'):
                    hd = None
                _set(node, 'name', nm)
                _set(node, 'holder', hd)
            elif kind in ('org', 'body', 'faction') and raw:
                _set(node, 'name', raw)
            # 编制成员改名（画布成员节点 id: <body_id>__m_<旧名>）
            if kind == 'body':
                ms = list(node.get('members') or [])
                for i, m in enumerate(ms):
                    cm = cnodes.get(f"{nid}__m_{m}")
                    new_m = (cm.get('name') or '').strip() if cm else ''
                    if new_m and new_m != m:
                        ms[i] = new_m
                if ms != (node.get('members') or []):
                    node['members'] = ms
                    changed = True
        if changed:
            try:
                faction_service.save_structure(self.faction_name, st)
            except Exception as e:
                logger.error(f"回写架构失败 [{self.faction_name}]: {e}")
                return False
        return changed

    def _save(self):
        ok = save_tree(self.faction_name, self._canvas.export_data())
        synced = self._sync_structure_back()
        QMessageBox.information(
            self, language_manager.tr("save"),
            language_manager.tr("canvas_saved_synced") if (ok and synced) else
            (language_manager.tr("canvas_saved") if ok else language_manager.tr("canvas_save_failed_msg")))
        if ok:
            self.saved.emit()

    def closeEvent(self, event):
        # 关闭时自动保存，防丢失；并回写架构语义数据
        save_tree(self.faction_name, self._canvas.export_data())
        self._sync_structure_back()
        super().closeEvent(event)
