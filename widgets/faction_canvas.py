
"""组织架构编辑器 - 可视化画布核心
"""

import json
import logging
import os
from typing import Dict, List, Optional, Tuple
from PyQt5.QtWidgets import (
    QFileDialog,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QHBoxLayout,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QToolBar,
    QVBoxLayout,
    QWidget
)
from PyQt5.QtCore import Qt, QPointF, QRectF, pyqtSignal
from PyQt5.QtGui import QPainter, QColor, QPen, QBrush, QImage, QFont

from .faction_nodes import (
    EditableNode, GroupBoxNode, TextAnnotation, _generate_level_styles,
    band_colors_from_base, resolve_overlaps_pass,
    BAND_PRESETS, DEFAULT_BAND_PRESET
)
from .faction_connections import FactionConnection
from .faction_tools import (
    EditorTool, AlignmentManager, CommandStack,
    MoveNodeCommand, ChangeTextCommand, AddNodeCommand, RemoveNodeCommand
)
from ..core.language_manager import language_manager
from ..core.theme_manager import theme_manager

logger = logging.getLogger(__name__)


def _tr(key):
    return language_manager.tr(key)


# 连线判定点颜色：蓝色=可作起点，黄色=等待被连接
ANCHOR_BLUE = '#2196F3'
ANCHOR_YELLOW = '#FFC107'
ANCHOR_RADIUS = 6


class FactionCanvas(QGraphicsView):
    """可视化编辑画布
    """

    structure_changed = pyqtSignal(dict)
    edit_mode_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene()
        self.setScene(self._scene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        # 只重绘变化区域，节点数量多时平移/缩放更流畅
        self.setViewportUpdateMode(QGraphicsView.MinimalViewportUpdate)

        # 配置主题背景
        t = theme_manager.get_current_theme()
        self.setStyleSheet(f"""
            QGraphicsView {{
                background-color: {t.get('graph_bg', '#F8F9FA')};
            }}
        """)

        # 工具状态
        self._current_tool = EditorTool.SELECT
        self._edit_mode = False

        # 子系统
        self._nodes = {}
        self._node_data = {}
        self._connections = []
        self._annotations = []
        self._group_boxes = []
        self._level_guides = []
        self._command_stack = CommandStack()
        self._alignment_manager = AlignmentManager(self._scene)

        # 数据
        self._faction_tree_data = None
        self._level_config = None
        self._node_styles = {}

        # 拖动状态
        self._dragging_node = None
        self._drag_start_pos = None
        self._mouse_press_pos = None

        # 连线状态机：None=蓝点待选起点；node_id=橡皮筋延伸中
        self._link_source_id = None
        self._anchor_dots = {}       # node_id -> QGraphicsEllipseItem
        self._rubber_line = None     # 橡皮筋连线

        # 同人联动高亮防递归标志
        self._syncing_selection = False

        # 橡皮筋需要无按键也跟踪鼠标移动
        self.setMouseTracking(True)
        self._scene.selectionChanged.connect(self._on_scene_selection_changed)

    def apply_theme(self):
        """主题切换：更新画布底色并失效节点位图缓存。

        节点自身的分支/职级配色来自结构数据，不随主题变化；
        这里只需重取背景色并让 DeviceCoordinateCache 重新生成。
        """
        t = theme_manager.get_current_theme()
        bg = t.get('graph_bg', '#F8F9FA')
        self.setStyleSheet(f"QGraphicsView {{ background-color: {bg}; }}")
        for node in self._nodes.values():
            node.setCacheMode(QGraphicsItem.NoCache)
            node.setCacheMode(QGraphicsItem.DeviceCoordinateCache)
            node.update()
        for box in self._group_boxes:
            box.update()
        self._scene.update()

    def set_edit_mode(self, enabled):
        """切换编辑/预览模式
        """
        self._edit_mode = enabled
        # 预览态左键平移画布；编辑态固定视图、拖动节点
        self.setDragMode(QGraphicsView.NoDrag if enabled else QGraphicsView.ScrollHandDrag)
        for node in self._nodes.values():
            node.setFlag(QGraphicsItem.ItemIsMovable, enabled)
            node.setFlag(QGraphicsItem.ItemIsSelectable, enabled)
        for box in self._group_boxes:
            box.setFlag(QGraphicsItem.ItemIsMovable, enabled)
            box.setFlag(QGraphicsItem.ItemIsSelectable, enabled)
        for ann in self._annotations:
            ann.setFlag(QGraphicsItem.ItemIsMovable, enabled)
            ann.setFlag(QGraphicsItem.ItemIsSelectable, enabled)
        self.edit_mode_changed.emit(enabled)

    def load_faction_tree_file(self, file_path):
        """从 factiontree_node.json 文件加载
        """
        if os.path.exists(file_path):
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            self.load_faction_tree_data(data)
            return True
        return False

    def load_faction_tree_data(self, data):
        """从数据结构加载
        """
        self._clear_all()
        self._faction_tree_data = data
        self._level_config = data.get('level_config', {})
        node_styles = data.get('node_styles', {})
        self._node_styles = node_styles
        line_styles = data.get('line_styles', {})
        layout = data.get('layout', {})

        # 层级标签在 _auto_layout_nodes 里按实际行 y 重建（不再画横贯虚线）
        self._level_guides = []

        # 创建卷分组框
        for volume in data.get('volumes', []):
            self._create_volume_group_box(volume)

        # 创建所有节点
        for node_data in data.get('nodes', []):
            self._create_node(node_data, node_styles)

        # 补齐：无显式父节点的职位一律挂到宗门根节点（否则会悬空无线）
        root_data = self._node_data.get('clan_root')
        if root_data is not None:
            referenced = set()
            for nd in self._node_data.values():
                referenced.update(nd.get('children', []) or [])
            root_children = root_data.setdefault('children', [])
            for nid, nd in self._node_data.items():
                if nid == 'clan_root' or nd.get('node_type') == 'level':
                    continue
                if nid not in referenced and not nd.get('parent') and nid not in root_children:
                    root_children.append(nid)

        # 创建父子关系连线
        for node_id, node in self._nodes.items():
            node_data = self._node_data.get(node_id, {})
            children = node_data.get('children', [])
            for child_id in children:
                child_node = self._nodes.get(child_id)
                if child_node:
                    self._create_connection(node, child_node, 'hierarchy', '',
                                           line_styles.get('solid', {}))

        # 创建节点级特殊关联
        for node_id, node in self._nodes.items():
            node_data = self._node_data.get(node_id, {})
            relations = node_data.get('relations', [])
            for rel in relations:
                target_id = rel.get('target')
                target_node = self._nodes.get(target_id)
                if target_node:
                    style_key = rel.get('style', 'dashed')
                    self._create_connection(node, target_node, 'special',
                                           rel.get('label', ''),
                                           line_styles.get(style_key, line_styles.get('dashed', {})))

        # 创建跨层级连线
        for link in data.get('cross_links', []):
            source_id = link.get('source')
            target_id = link.get('target')
            source_node = self._nodes.get(source_id)
            target_node = self._nodes.get(target_id)
            if source_node and target_node:
                style_key = link.get('style', 'solid')
                self._create_connection(source_node, target_node, 'special',
                                       link.get('label', ''),
                                       line_styles.get(style_key, line_styles.get('solid', {})))

        # 自动布局节点（用于层级标尺与缺省位置）
        self._auto_layout_nodes()

        # 有手动位置则覆盖自动布局（位置随「保存」持久化）
        restored = False
        for nid, node in self._nodes.items():
            nd = self._node_data.get(nid) or {}
            x, y = nd.get('x'), nd.get('y')
            if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                node.setPos(float(x), float(y))
                restored = True
        if restored:
            level_y = {}
            for nid, node in self._nodes.items():
                lv = int(float((self._node_data.get(nid) or {}).get('level', 1)))
                y = node.pos().y()
                level_y[lv - 1] = min(level_y.get(lv - 1, y), y)
            half = max([100.0] + [abs(n.pos().x())
                                  for n in self._nodes.values()])
            self._rebuild_guides_at(level_y, half)

        # 布局完成后统一刷新连线路径（避免个别连线停留为空路径）
        for conn in self._connections:
            try:
                conn._update_path()
            except Exception as e:
                logger.debug(f"刷新连线失败: {e}")

        # 同父出线总线错位 + 交叉线默认隐藏（按需显示）
        self._assign_route_slots()
        # 职级色带（若已设置基色）
        self._apply_band_colors()
        self._relations_visible = False
        self._apply_relations_visibility()

        # 同步节点可编辑状态并聚焦内容区
        self.set_edit_mode(self._edit_mode)
        self.focus_content()

    def _assign_route_slots(self):
        """同一父节点的多条出线分配错位槽位（通道带内依次偏移 9px）"""
        groups = {}
        for c in self._connections:
            groups.setdefault(id(c.parent_node), []).append(c)
        for conns in groups.values():
            n = len(conns)
            for i, c in enumerate(conns):
                c._route_slot = i
                c._route_count = n

    def set_relations_visible(self, visible):
        """交叉/虚线关联显隐开关（树线不受影响）"""
        self._relations_visible = bool(visible)
        self._apply_relations_visibility()

    def set_band_base(self, color=None):
        """职级色带自定义基色（None 清除自定义，回退预设）；立即刷新节点配色"""
        if not self._level_config:
            self._level_config = {}
        if color is not None:
            self._level_config['band_base'] = QColor(color).name()
            self._level_config.pop('band_off', None)
            self._apply_band_colors()
        else:
            self._level_config.pop('band_base', None)
            self._apply_band_colors()

    def set_band_preset(self, name=None):
        """选择职级色带系统预设；None=清除色带回退分支组色"""
        if not self._level_config:
            self._level_config = {}
        if name:
            self._level_config['band_preset'] = name
            self._level_config.pop('band_off', None)
        else:
            self._level_config.pop('band_preset', None)
            self._level_config['band_off'] = True
        self._apply_band_colors()

    def _band_color_list(self):
        """当前生效的职级色带色表：预设 > 自定义基色 > 默认预设（band_off 时不生效）"""
        cfg = self._level_config or {}
        if cfg.get('band_off'):
            return None
        if cfg.get('band_preset'):
            p = next((x for x in BAND_PRESETS
                      if x['name'] == cfg['band_preset']), None)
            if p:
                return [QColor(c) for c in p['colors']]
        if cfg.get('band_base'):
            max_lv = 1
            for nd in self._node_data.values():
                try:
                    max_lv = max(max_lv, int(float(nd.get('level') or 1)))
                except Exception:
                    pass
            return band_colors_from_base(QColor(cfg['band_base']), max_lv)
        p = next((x for x in BAND_PRESETS
                  if x['name'] == DEFAULT_BAND_PRESET), None)
        return [QColor(c) for c in p['colors']] if p else None

    def _apply_band_colors(self):
        """给所有节点刷职级色带（档位=node.level，宗主最深、弟子最浅）"""
        colors = self._band_color_list()
        for nid, node in self._nodes.items():
            c = None
            if colors:
                try:
                    idx = int(float(self._node_data.get(nid, {}).get('level') or 1)) - 1
                except Exception:
                    idx = -1
                c = colors[idx] if 0 <= idx < len(colors) else None
            node.apply_band_color(c)

    @property
    def relations_visible(self):
        return getattr(self, '_relations_visible', False)

    def _apply_relations_visibility(self):
        for c in self._connections:
            if getattr(c, 'connection_type', '') == 'special':
                c.setVisible(self._relations_visible)

    def focus_content(self):
        """将视图聚焦到内容区（节点/分组框/标注），忽略全宽层级辅助线"""
        items_rect = QRectF()
        for node in self._nodes.values():
            items_rect = items_rect.united(node.sceneBoundingRect())
        for box in self._group_boxes:
            items_rect = items_rect.united(box.sceneBoundingRect())
        for ann in self._annotations:
            items_rect = items_rect.united(ann.sceneBoundingRect())

        if items_rect.isNull() or items_rect.isEmpty():
            self.centerOn(0, 0)
            return

        items_rect = items_rect.adjusted(-60, -60, 60, 60)
        if self.width() < 50 or self.height() < 50:
            # 尚未显示（如在隐藏页签中加载），仅居中
            self.centerOn(items_rect.center())
            return

        self.resetTransform()
        self.fitInView(items_rect, Qt.KeepAspectRatio)
        # 内容很小时限制放大倍数，避免节点被放得过大
        if self.transform().m11() > 1.25:
            self.resetTransform()
            self.centerOn(items_rect.center())

    def _create_node(self, node_data, node_styles):
        """创建单个节点
        """
        node_id = node_data.get('id')
        node_type = node_data.get('node_type', 'member')
        node = EditableNode(node_id, node_type, node_data,
                           self._level_config, node_styles)
        # 设备坐标缓存：平移/缩放时复用位图，大量节点时明显更流畅
        node.setCacheMode(QGraphicsItem.DeviceCoordinateCache)
        self._nodes[node_id] = node
        self._node_data[node_id] = node_data

        # 连接信号
        node.position_changed.connect(lambda *args: self._on_node_position_changed(node_id))
        node.content_changed.connect(self._on_node_content_changed)
        node.delete_requested.connect(self._on_node_delete_requested)

        self._scene.addItem(node)

    def _create_connection(self, parent_node, child_node, connection_type, label, style_config):
        """创建连线
        """
        conn = FactionConnection(parent_node, child_node, connection_type,
                                  label, style_config=style_config)
        self._connections.append(conn)
        self._scene.addItem(conn)

        # 连接位置改变信号
        parent_node.position_changed.connect(conn._update_path)
        child_node.position_changed.connect(conn._update_path)

        if label:
            conn.set_label(label)

        # 增量创建连线后重分配总线槽位
        self._assign_route_slots()

    def _create_volume_group_box(self, volume):
        """创建卷分组框（按 level_range 与辅助线对位，避免重叠）"""
        from PyQt5.QtCore import QRectF
        available = self._level_config.get('_available', []) if self._level_config else []
        spacing = 80
        if self._faction_tree_data:
            spacing = self._faction_tree_data.get('layout', {}).get('vertical_spacing', 80)

        lv_range = volume.get('level_range', [1.0, 2.0])
        start_idx, end_idx = 0, min(1, max(0, len(available) - 1))
        if available:
            try:
                start_idx = min(range(len(available)),
                                key=lambda i: abs(float(available[i]) - float(lv_range[0])))
                end_idx = min(range(len(available)),
                              key=lambda i: abs(float(available[i]) - float(lv_range[1])))
            except (TypeError, ValueError):
                start_idx, end_idx = 0, min(1, len(available) - 1)

        # 框体覆盖层线区间 [start*spacing, end*spacing]，上下各留 20px，相邻框自然留出空隙
        y = start_idx * spacing - 20
        height = max(40, (end_idx - start_idx) * spacing + 40)
        rect = QRectF(-500, y, 1000, height)
        box = GroupBoxNode(
            f"volume_{volume.get('name')}",
            volume.get('name'),
            'module',
            rect,
            volume.get('color', '#5B8DEF')
        )
        self._group_boxes.append(box)
        self._scene.addItem(box)

    def _auto_layout_nodes(self):
        """族谱式分栏布局 v3：层级管行、分支管列、叶子网格。

        - y = 树深逐层（父子永远只隔一行，顶层对齐）
        - x = 子树区间（父节点居中于子孙之上，barycenter 修正）
        - 纯叶子子女（执事/成员等，>=3 个）在父脚下收成网格：占后续行、按列排
        - 顶层分支之间用栏距隔开，栏内间隙随深度递减
        """
        layout = self._faction_tree_data.get('layout', {})
        h_gap = float(layout.get('horizontal_spacing', 10))   # 深层叶子间隙
        band_gap = float(layout.get('band_spacing', 56))      # 顶层分支栏距
        v_gap = float(layout.get('vertical_spacing', 42))     # 层间间隙
        leaf_gap = 6.0
        nd = self._node_data

        children_map = {}
        for nid, d in nd.items():
            kids = list(dict.fromkeys(
                c for c in (d.get('children') or []) if c in nd))
            if kids:
                children_map[nid] = kids

        # ---- 树深 ----
        depth = {}

        def _depth(nid, seen=None):
            seen = seen or set()
            if nid in depth:
                return depth[nid]
            if nid in seen:
                return 0
            seen.add(nid)
            p = nd.get(nid, {}).get('parent')
            d = _depth(p, seen) + 1 if p and p in nd else 0
            depth[nid] = d
            return d

        for nid in nd:
            _depth(nid)

        # ---- 节点尺寸 ----
        node_w, node_h = {}, {}
        for nid, node in self._nodes.items():
            br = node.boundingRect()
            node_w[nid] = max(20.0, br.width())
            node_h[nid] = max(20.0, br.height())

        # ---- 叶子网格判定：所有子女皆为叶子且 >=3 个 ----
        grid_info = {}
        for nid, kids in children_map.items():
            if len(kids) >= 3 and all(k not in children_map for k in kids):
                n = len(kids)
                cols = n if n <= 3 else (n + 1) // 2
                rows = (n + cols - 1) // cols
                cell_w = max(node_w[k] for k in kids)
                grid_w = cols * cell_w + (cols - 1) * leaf_gap
                grid_info[nid] = {'kids': kids, 'cols': cols, 'rows': rows,
                                  'cell_w': cell_w, 'grid_w': grid_w}

        # ---- 间隙函数：随深度递减（顶层栏距大、叶子紧凑）----
        def _gap_for(d):
            if d <= 2:
                return band_gap
            if d == 3:
                return band_gap * 0.55
            return h_gap

        # ---- 自底向上子树宽（与分配使用同一间隙函数，防止内容溢出区间）----
        subtree = dict(node_w)
        for nid in sorted(nd, key=lambda x: -depth[x]):
            if nid in grid_info:
                subtree[nid] = max(subtree[nid], grid_info[nid]['grid_w'])
                continue
            kids = children_map.get(nid)
            if kids:
                g = _gap_for(depth[nid])
                w = sum(subtree[k] for k in kids) + g * (len(kids) - 1)
                subtree[nid] = max(subtree[nid], w)

        # ---- x 区间分配（网格父节点不递归）----
        center_x, range_left = {}, {}
        grid_leaf_pos = {}   # leaf_nid -> (x_center, depth_override)

        def _assign(nid, left):
            range_left[nid] = left
            center_x[nid] = left + subtree[nid] / 2
            gi = grid_info.get(nid)
            if gi:
                x0 = center_x[nid] - gi['grid_w'] / 2
                base_d = depth[nid]
                for i, k in enumerate(gi['kids']):
                    r, c = divmod(i, gi['cols'])
                    lx = x0 + c * (gi['cell_w'] + leaf_gap) + gi['cell_w'] / 2
                    grid_leaf_pos[k] = (lx, base_d + 1 + r)
                return
            kids = children_map.get(nid)
            if kids:
                g = _gap_for(depth[nid])
                kw = sum(subtree[k] for k in kids) + g * (len(kids) - 1)
                kleft = left + (subtree[nid] - kw) / 2
                for k in kids:
                    _assign(k, kleft)
                    kleft += subtree[k] + g

        roots = [nid for nid, d in nd.items()
                 if not d.get('parent') and nid in self._nodes]
        total_w = sum(subtree[r] for r in roots) + band_gap * (len(roots) - 1)
        left = -total_w / 2
        for r in roots:
            _assign(r, left)
            left += subtree[r] + band_gap

        # ---- barycenter 父居中（跳过网格父节点）----
        for nid in sorted(nd, key=lambda x: -depth[x]):
            if nid in grid_info:
                continue
            kids = children_map.get(nid)
            if not kids:
                continue
            real_kids = [k for k in kids if k not in grid_leaf_pos]
            if not real_kids:
                continue
            mid = sum(center_x[k] for k in real_kids) / len(real_kids)
            lo = range_left[nid] + node_w[nid] / 2
            hi = range_left[nid] + subtree[nid] - node_w[nid] / 2
            center_x[nid] = min(max(mid, lo), hi)

        # ---- y：逐层排布（网格叶子落到父深度之后的行）----
        eff_depth = {nid: depth[nid] for nid in nd}
        for leaf, (lx, d_ov) in grid_leaf_pos.items():
            eff_depth[leaf] = d_ov

        depth_nodes = {}
        for nid in nd:
            depth_nodes.setdefault(eff_depth[nid], []).append(nid)

        level_y = {}
        max_half_w = 100.0
        y_cursor = 0.0
        for d in sorted(depth_nodes):
            row_h = max(node_h[n] for n in depth_nodes[d] if n in self._nodes)
            for nid in depth_nodes[d]:
                if nid not in self._nodes:
                    continue
                if nid in grid_leaf_pos:
                    lx, _ = grid_leaf_pos[nid]
                    self._nodes[nid].setPos(lx, y_cursor + node_h[nid] / 2)
                else:
                    self._nodes[nid].setPos(center_x[nid],
                                            y_cursor + node_h[nid] / 2)
            level_y[d] = y_cursor
            trunk = [subtree[n] for n in depth_nodes[d]
                     if n not in grid_leaf_pos]
            if trunk:
                max_half_w = max(max_half_w, max(trunk) / 2)
            y_cursor += row_h + v_gap

        # ---- 自避让：按放置顺序遍历，重叠时把后到的往空处扯 ----
        # 有子节点的只许左右挪（保持父在上/父居中不变量），叶子可向下让位
        if self._nodes:
            order = sorted(self._nodes,
                           key=lambda k: (self._nodes[k].pos().y(),
                                          self._nodes[k].pos().x()))
            for _ in range(4):
                rects = []
                for nid in order:
                    node = self._nodes[nid]
                    mode = 'x_only' if nid in children_map else 'free'
                    rects.append((nid, node.sceneBoundingRect(), mode))
                shifts = resolve_overlaps_pass(rects)
                if not shifts:
                    break
                for nid, d in shifts.items():
                    self._nodes[nid].setPos(self._nodes[nid].pos() + d)

        # ---- 层级辅助线按实际层 y 重建 ----
        self._rebuild_guides_at(level_y, max_half_w)

    def _rebuild_guides_at(self, level_y, max_half_w=100.0):
        """按实际层级 y 重建层级标签（只留标签，不画横贯虚线）"""
        for g in self._level_guides:
            try:
                self._scene.removeItem(g)
            except Exception:
                pass
        self._level_guides = []
        if not self._level_config:
            return
        label_format = self._level_config.get('label_format', 'LV{value}')
        label_x = -max_half_w - 60
        for level in sorted(level_y):
            lbl = QGraphicsTextItem(label_format.format(value=int(level) + 1))
            lbl.setDefaultTextColor(QColor('#8A8F98'))
            lbl.setFont(QFont('Microsoft YaHei', 10))
            lbl.setZValue(-2)
            lbl.setPos(label_x, level_y[level] - 10)
            self._scene.addItem(lbl)
            self._level_guides.append(lbl)

    def _clear_all(self):
        """清空所有内容
        """
        # 移除所有项目
        self._scene.clear()
        self._nodes.clear()
        self._node_data.clear()
        self._connections.clear()
        self._annotations.clear()
        self._group_boxes.clear()
        self._level_guides.clear()
        self._anchor_dots.clear()
        self._link_source_id = None
        self._rubber_line = None
        self._node_styles = {}
        self._command_stack = CommandStack()

    def _on_node_position_changed(self, node_id):
        """节点位置改变
        """
        node = self._nodes.get(node_id)
        if node:
            for conn in self._connections:
                if conn.parent_node == node or conn.child_node == node:
                    conn._update_path()

    def _on_node_content_changed(self, node_id, new_text):
        """节点内容改变
        """
        if node_id in self._node_data:
            self._node_data[node_id]['name'] = new_text

    def _on_node_delete_requested(self, node_id):
        """删除节点请求
        """
        node = self._nodes.get(node_id)
        if node:
            cmd = RemoveNodeCommand(self._scene, node)
            self._command_stack.execute(cmd)
            del self._nodes[node_id]
            del self._node_data[node_id]
            # 清理其他节点中指向该节点的从属/关联引用
            for other_data in self._node_data.values():
                children = other_data.get('children')
                if children and node_id in children:
                    other_data['children'] = [c for c in children if c != node_id]
                relations = other_data.get('relations')
                if relations:
                    other_data['relations'] = [r for r in relations
                                               if r.get('target') != node_id]

            # 移除相关连线
            self._connections = [c for c in self._connections
                               if c.parent_node != node and c.child_node != node]
            # 若正处连线状态且删除的是起点，取消连线
            if self._link_source_id == node_id:
                self._cancel_link()

    def mousePressEvent(self, event):
        """鼠标按下事件
        """
        self._mouse_press_pos = event.pos()

        if self._current_tool == EditorTool.SELECT:
            item = self.itemAt(event.pos())
            # 只拖拽可编辑对象（节点/分组框/标注），避免抓到辅助线或连线
            if isinstance(item, (EditableNode, GroupBoxNode, TextAnnotation)):
                self._dragging_node = item
                self._drag_start_pos = item.pos()
            else:
                self._dragging_node = None
            super().mousePressEvent(event)
        elif self._current_tool == EditorTool.ARROW:
            self._on_link_press(event)
        elif self._current_tool == EditorTool.TEXT:
            ann = TextAnnotation(_tr('new_annotation'))
            ann.setPos(self.mapToScene(event.pos()))
            self._annotations.append(ann)
            self._scene.addItem(ann)
            cmd = AddNodeCommand(self._scene, ann)
            self._command_stack.execute(cmd)
            self._current_tool = EditorTool.SELECT

    def mouseMoveEvent(self, event):
        """鼠标移动事件：橡皮筋箭头跟随指针
        """
        if self._current_tool == EditorTool.ARROW and self._rubber_line is not None:
            start_node = self._nodes.get(self._link_source_id)
            if start_node:
                start = start_node.sceneBoundingRect().center()
                end = self.mapToScene(event.pos())
                self._rubber_line.setLine(start.x(), start.y(), end.x(), end.y())
        else:
            super().mouseMoveEvent(event)

        if self._dragging_node and self._current_tool == EditorTool.SELECT:
            snap_x, snap_y = self._alignment_manager.calculate_snaps(
                self._dragging_node, self._nodes.values())
            self._alignment_manager.show_guides(snap_x, snap_y, self._dragging_node)

    def mouseReleaseEvent(self, event):
        """鼠标释放事件
        """
        if self._current_tool == EditorTool.SELECT and \
                self._dragging_node and self._drag_start_pos is not None:
            if self._drag_start_pos != self._dragging_node.pos():
                cmd = MoveNodeCommand(self._dragging_node,
                                     self._drag_start_pos,
                                     self._dragging_node.pos())
                self._command_stack.execute(cmd)
            self._alignment_manager.clear_guides()
            self._dragging_node = None
            self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        """Esc 取消连线；其余交给默认处理"""
        if event.key() == Qt.Key_Escape and self._current_tool == EditorTool.ARROW:
            self._cancel_link()
            return
        super().keyPressEvent(event)

    # ============================================================
    # 连线状态机：蓝点(起点) → 橡皮筋 → 黄点(落子)，首端为父、末端为子
    # ============================================================

    def _show_anchor_dots(self):
        """在所有节点中心显示判定点（起点阶段为蓝色）"""
        self._hide_anchor_dots()
        color = QColor(ANCHOR_YELLOW if self._link_source_id else ANCHOR_BLUE)
        for node_id, node in self._nodes.items():
            if node_id == self._link_source_id:
                continue  # 起点自身不显示
            center = node.sceneBoundingRect().center()
            dot = QGraphicsEllipseItem(
                center.x() - ANCHOR_RADIUS, center.y() - ANCHOR_RADIUS,
                ANCHOR_RADIUS * 2, ANCHOR_RADIUS * 2)
            dot.setBrush(QBrush(QColor(color)))
            dot.setPen(QPen(QColor('#FFFFFF'), 1))
            dot.setZValue(500)
            # 判定点不拦截鼠标，点击穿透到节点
            dot.setAcceptedMouseButtons(Qt.NoButton)
            self._scene.addItem(dot)
            self._anchor_dots[node_id] = dot

    def _hide_anchor_dots(self):
        for dot in self._anchor_dots.values():
            if dot.scene() == self._scene:
                self._scene.removeItem(dot)
        self._anchor_dots.clear()

    def _on_link_press(self, event):
        """箭头工具点击：选起点 → 选落点 → 完成连线"""
        # items() 按层级从上到下，锚点点不接收鼠标，取第一个命中的节点
        target_node = None
        for it in self.items(event.pos()):
            if isinstance(it, EditableNode):
                target_node = it
                break

        if self._link_source_id is None:
            # 阶段一：选起点（蓝色判定点）
            if target_node is None:
                return
            self._link_source_id = target_node.node_id
            self._show_anchor_dots()  # 其余节点转为黄色判定点
            # 橡皮筋
            self._rubber_line = QGraphicsLineItem()
            self._rubber_line.setPen(QPen(QColor(ANCHOR_YELLOW), 2, Qt.DashLine))
            self._rubber_line.setZValue(499)
            start = target_node.sceneBoundingRect().center()
            self._rubber_line.setLine(start.x(), start.y(), start.x(), start.y())
            self._scene.addItem(self._rubber_line)
            return

        source_node = self._nodes.get(self._link_source_id)
        if target_node is None or target_node is source_node:
            # 点击空白或自身：取消本次连线，回到蓝点状态
            self._cancel_link()
            return

        # 阶段二：点击黄色判定点 → 完成连线
        self._finish_link(source_node, target_node)

    def _finish_link(self, source_node, target_node):
        """完成连线：首端=父，末端=子。输入标注可为空（空=从属实线）"""
        source_name = self._node_data.get(source_node.node_id, {}).get("name", "")
        target_name = self._node_data.get(target_node.node_id, {}).get("name", "")
        label, ok = QInputDialog.getText(
            self, _tr('connection_label'),
            _tr('canvas_link_label_prompt').format(source=source_name, target=target_name))
        if not ok:
            self._cancel_link()
            return

        line_styles = (self._faction_tree_data or {}).get('line_styles', {})
        source_id = source_node.node_id
        target_id = target_node.node_id
        source_data = self._node_data.get(source_id, {})

        if label.strip():
            # 虚线特殊关联（兼任/监管等），挂在父节点的 relations
            source_data.setdefault('relations', []).append(
                {'target': target_id, 'label': label.strip(), 'style': 'dashed'})
            self._create_connection(
                source_node, target_node, 'special', label.strip(),
                line_styles.get('dashed',
                                {'color': '#999999', 'width': 1.2, 'dash': [6, 4], 'arrow': True}))
        else:
            # 实线从属关系（父子），挂在父节点的 children
            children = source_data.setdefault('children', [])
            if target_id not in children:
                children.append(target_id)
            self._create_connection(
                source_node, target_node, 'hierarchy', '',
                line_styles.get('solid',
                                {'color': '#666666', 'width': 1.5, 'dash': None, 'arrow': True}))

        self.structure_changed.emit(self.export_data())
        # 回到蓝点状态，可继续连下一条
        self._link_source_id = None
        self._remove_rubber_line()
        self._show_anchor_dots()

    def _cancel_link(self):
        """取消连线，回到蓝点待选起点状态"""
        self._link_source_id = None
        self._remove_rubber_line()
        if self._current_tool == EditorTool.ARROW:
            self._show_anchor_dots()

    def _remove_rubber_line(self):
        if self._rubber_line is not None:
            if self._rubber_line.scene() == self._scene:
                self._scene.removeItem(self._rubber_line)
            self._rubber_line = None

    def undo(self):
        """撤销
        """
        self._command_stack.undo()

    def redo(self):
        """重做
        """
        self._command_stack.redo()

    def set_tool(self, tool: EditorTool):
        """设置当前工具；箭头工具激活时显示蓝色判定点"""
        self._current_tool = tool
        if tool == EditorTool.ARROW:
            self._link_source_id = None
            self._show_anchor_dots()
        else:
            self._cancel_link()
            self._hide_anchor_dots()

    def create_node_via_dialog(self):
        """新建文本节点（人物+职位）：对话框输入职位与人物名"""
        title, ok = QInputDialog.getText(
            self, _tr('canvas_new_position_node'), _tr('canvas_position_name_prompt'))
        if not ok or not title.strip():
            return
        member, ok = QInputDialog.getText(
            self, _tr('canvas_new_position_node'),
            _tr('canvas_member_name_prompt').format(title=title.strip()))
        if not ok:
            return
        level = max(self._level_config.get('_available', [1.0])) if self._level_config else 1.0
        self.create_node(title.strip(), member.strip(), level)

    def create_node(self, title, member='', level=1.0):
        """创建职位节点并放置在视图中心"""
        import uuid
        node_id = f"custom_{uuid.uuid4().hex[:8]}"
        name = f'{title}：{member}' if member else title
        node_data = {
            'id': node_id,
            'name': name,
            'title': title,
            'member': member or None,
            'level': float(level),
            'node_type': 'position',
            'children': [],
            'relations': [],
        }
        self._node_data[node_id] = node_data

        node = EditableNode(node_id, 'position', node_data,
                            self._level_config, self._node_styles)
        center = self.mapToScene(self.viewport().rect().center())
        node.setPos(center.x() - node.boundingRect().width() / 2,
                    center.y() - node.boundingRect().height() / 2)
        self._scene.addItem(node)
        self._nodes[node_id] = node

        if self._edit_mode:
            node.setFlag(QGraphicsItem.ItemIsMovable, True)
            node.setFlag(QGraphicsItem.ItemIsSelectable, True)

        cmd = AddNodeCommand(self._scene, node)
        self._command_stack.execute(cmd)
        node.position_changed.connect(self._on_node_position_changed)
        node.content_changed.connect(self._on_node_content_changed)
        node.delete_requested.connect(self._on_node_delete_requested)
        self.structure_changed.emit(self.export_data())
        return node

    def add_level_row(self):
        """新建序列：追加一条层级辅助线（自动往下加一）"""
        available = self._level_config.setdefault('_available', [])
        nxt = (float(available[-1]) + 1.0) if available else 1.0
        available.append(nxt)
        self._rebuild_level_guides()
        self.structure_changed.emit(self.export_data())
        return nxt

    def _rebuild_level_guides(self):
        """按 level_config 刷新节点层配色（层级标签由布局按实际行 y 重建）"""
        # 移除旧标签
        for item in self._level_guides:
            try:
                if item.scene() == self._scene:
                    self._scene.removeItem(item)
            except Exception:
                pass
        self._level_guides = []

        # 节点按新层级重新着色
        styles = _generate_level_styles(self._level_config)
        for node in self._nodes.values():
            node.update_level_style(styles)
        self._auto_layout_nodes()

    def export_data(self):
        """导出当前画布完整数据（用于落盘）"""
        data = dict(self._faction_tree_data or {})
        nodes_out = []
        for nid, nd in self._node_data.items():
            node = self._nodes.get(nid)
            if node is not None:
                nd['x'] = node.pos().x()
                nd['y'] = node.pos().y()
            nodes_out.append(nd)
        data['nodes'] = nodes_out
        data['level_config'] = self._level_config or {}
        return data

    def _on_scene_selection_changed(self):
        """同人联动高亮：选中任一节点时，同成员的其他职位节点一并选中"""
        if self._syncing_selection:
            return
        selected = [n for n in self._nodes.values() if n.isSelected()]
        members = {n._member for n in selected if getattr(n, '_member', None)}
        if not members:
            return
        self._syncing_selection = True
        try:
            for node in self._nodes.values():
                if node._member in members and not node.isSelected():
                    node.setSelected(True)
        finally:
            self._syncing_selection = False

    def wheelEvent(self, event):
        """滚轮缩放（围绕光标位置），范围钳制 [0.3, 3.5]"""
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        factor = 1.15 if delta > 0 else 1 / 1.15
        scale = self.transform().m11()
        new_scale = min(3.5, max(0.3, scale * factor))
        factor = new_scale / scale
        if abs(factor - 1.0) < 1e-4:
            return
        self.scale(factor, factor)

    def fitInView(self, rect, mode=Qt.KeepAspectRatio):
        """覆盖 fitInView：内容极小/极大时不无限缩放"""
        super().fitInView(rect, mode)
        scale = self.transform().m11()
        if scale > 1.5:
            self.resetTransform()
            self.centerOn(rect.center())
        elif scale < 0.15:
            self.resetTransform()
            self.centerOn(rect.center())

    def export_to_image(self, file_path):
        """导出为图片
        """
        # 计算场景实际大小
        rect = self._scene.sceneRect()

        # 渲染到 QImage
        image = QImage(rect.size().toSize() * 2, QImage.Format_ARGB32)  # 2x 高清
        image.fill(Qt.white)

        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        self._scene.render(painter, QRectF(), rect)
        painter.end()

        image.save(file_path)

    def export_image(self, file_path, short_side=2160):
        """按目标短边分辨率矢量重绘导出（1K–8K，字线均锐利）"""
        rect = self._scene.itemsBoundingRect().adjusted(-40, -40, 40, 40)
        if rect.isEmpty():
            rect = self._scene.sceneRect()
        w, h = max(1.0, rect.width()), max(1.0, rect.height())
        short_side = int(max(1024, min(8192, short_side)))
        scale = short_side / min(w, h)
        img_w = max(1, int(round(w * scale)))
        img_h = max(1, int(round(h * scale)))
        image = QImage(img_w, img_h, QImage.Format_ARGB32)
        image.fill(QColor('#FFFFFF'))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.scale(scale, scale)
        # render() 已按 source→target 完成偏移映射，无需再手动 translate，
        # 否则会二次偏移导致只导出半边
        self._scene.render(painter, QRectF(0, 0, w, h), rect)
        painter.end()
        return image.save(file_path)

