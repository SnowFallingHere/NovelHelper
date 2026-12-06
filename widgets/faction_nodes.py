
"""组织架构编辑器 - 可编辑节点类

包含：
- EditableNode: 可编辑节点基类
- GroupBoxNode: 分组框节点
- TextAnnotation: 文本标注
"""

import json
import os
from typing import Dict, List, Optional, Any
from PyQt5.QtWidgets import (
    QGraphicsObject, QGraphicsItem, QGraphicsTextItem,
    QMenu, QInputDialog, QStyle, QColorDialog
)
from PyQt5.QtCore import Qt, QRectF, QPointF, pyqtSignal, QRect
from PyQt5.QtGui import (
    QColor, QFont, QPen, QBrush, QPainter,
    QPainterPath, QCursor, QFontMetrics
)

from ..core.language_manager import language_manager


def _tr(key):
    return language_manager.tr(key)


# 人数徽标（body 节点矩形右侧外侧）
_BADGE_W = 18.0
_BADGE_GAP = 4.0


def _generate_level_styles(level_config):
    """根据 level_config 动态生成每层样式
    """
    palette = [
        ('#6B5B95', '#4A3F6B'), ('#7B9CC2', '#5A7A9E'),
        ('#89B894', '#6A9A75'), ('#B8A9D4', '#9688B3'),
        ('#D4A76A', '#B88A50'), ('#D48B8B', '#B87070'),
        ('#A0A0A0', '#808080'), ('#5B8DEF', '#4A6FBF'),
        ('#9B59B6', '#7D3C98'), ('#E67E22', '#BA5C12'),
        ('#2ECC71', '#239B56'),
    ]
    styles = {}
    for i, lv in enumerate(level_config.get('_available', [])):
        bg, border = palette[i % len(palette)]
        styles[lv] = {'bg': bg, 'text': '#FFFFFF', 'border': border}
    return styles


# 同一人物在多个职位节点上的识别色（同人同色，便于多重身份识别）
_MEMBER_COLOR_PALETTE = [
    '#E74C3C', '#2980B9', '#27AE60', '#F39C12', '#8E44AD',
    '#16A085', '#D35400', '#2C3E50', '#C0392B', '#7F8C8D',
]


def member_ident_color(member_name):
    """根据成员名稳定散列出识别色"""
    if not member_name:
        return None
    code = sum(ord(c) for c in member_name)
    return _MEMBER_COLOR_PALETTE[code % len(_MEMBER_COLOR_PALETTE)]


# ---- 分支配色 + 权重尺寸（文本预览与画布播种共用）----

# 顶层分支配色规则：按名称关键字定色（长老殿紫/弟子院蓝/供奉金/刑堂红/庶务橙/外务青/职能堂绿）
_BRANCH_COLOR_RULES = [
    (('长老',), '#8E5BC0'),
    (('弟子',), '#2E86DE'),
    (('供奉',), '#D99A00'),
    (('刑', '罚', '戒律'), '#E74C3C'),
    (('庶务', '杂务', '后勤', '库房', '仓储'), '#E67E22'),
    (('外务', '外交', '迎客', '客卿', '接待'), '#16A085'),
    (('丹', '符', '剑', '器', '阵', '兽', '灵', '药', '堂', '殿', '阁', '塔', '院'), '#27AE60'),
]

# 一把手称谓（权重最高 xl）
TOP_TITLES = ('宗主', '教主', '门主', '族长', '盟主', '会长', '掌门')


def branch_color_of(name):
    """按名称关键字匹配分支色；未命中返回 None"""
    if not name:
        return None
    for keys, color in _BRANCH_COLOR_RULES:
        if any(k in name for k in keys):
            return color
    return None


def weight_size_of(kind, name=''):
    """节点权重尺寸：宗主 xl → 机构/长老/堂主 lg → 执事/供奉/管事 md → 成员 sm"""
    if kind == 'faction':
        return 'xl'
    if kind == 'office':
        if name in TOP_TITLES:
            return 'xl'
        if '长老' in name or '堂主' in name or name == '总供奉' or '大弟子' in name:
            return 'lg'
        return 'md'
    if kind == 'org':
        return 'lg'
    if kind == 'body':
        return 'md'
    return 'sm'


# 职级色带系统预设：8 档对应 LV1宗主 → LV8弟子（档位不足时从深到浅截取）
BAND_PRESETS = [
    {'name': '紫玉青云', 'colors': ['#4A2D8F', '#5E43A8', '#7161BE', '#7B85D0',
                                     '#5E97D9', '#4FA8C7', '#46B5A9', '#3FBF98']},
    {'name': '丹霞暖金', 'colors': ['#8C2F2F', '#A63D2E', '#BF5230', '#D4682F',
                                     '#E07E2E', '#E89530', '#E7AC3C', '#D9C25C']},
    {'name': '松石青绿', 'colors': ['#1E5B4F', '#256E5C', '#2E8268', '#389674',
                                     '#45A97F', '#58BA8A', '#72C796', '#8FD2A6']},
    {'name': '黛蓝墨阶', 'colors': ['#1F3A6E', '#2A4C86', '#3560A0', '#4076B5',
                                     '#4E8CC7', '#62A2D6', '#7FB6E0', '#9ECBE8']},
    {'name': '玄墨朱砂', 'colors': ['#A83232', '#3A3A44', '#4C4C58', '#60606C',
                                     '#75757F', '#8B8B94', '#A2A2A9', '#BBBCC0']},
]

# 未选配色时的默认预设
DEFAULT_BAND_PRESET = BAND_PRESETS[0]['name']


def band_colors_from_base(base_color, n):
    """基色 → n 档职级色带：明度深→浅、色相小幅偏移，相邻档肉眼可辨"""
    base = QColor(base_color)
    h = base.hslHue()
    if h < 0:
        h = 210
    s = min(220, max(150, base.hslSaturation()))
    n = max(1, int(n))
    colors = []
    for i in range(n):
        t = i / (n - 1) if n > 1 else 0.0
        hue = int((h + (t - 0.5) * 40) % 360)
        light = int(107 + t * 92)   # 42% → 78%
        colors.append(QColor.fromHsl(hue, s, light))
    return colors


def compute_v2_levels(nodes_v2):
    """职级语义分层（画布播种与文本预览共用）：
    faction=1 / 掌门=2 / 长老·总供奉=3 / 无下属机构=4 /
    堂主·管事·大弟子·供奉=5 / 执事=6 / 编制(body)=7 / 成员=8
    返回 {nid: float level}"""
    def _office_level(name):
        if name in TOP_TITLES:
            return 2
        if name == '总供奉':
            return 3
        if '长老' in name:
            return 3
        if name.endswith('供奉'):
            return 5
        if '堂主' in name or '管事' in name or '大弟子' in name:
            return 5
        if '执事' in name:
            return 6
        return None

    office_lv = {}
    for nid, n in nodes_v2.items():
        if n.get('kind') == 'office':
            lv = _office_level(n.get('name', ''))
            if lv is None:
                plv = office_lv.get(n.get('parent'))
                lv = (plv + 1) if plv else 5
            office_lv[nid] = lv

    org_lv = {}

    def _org_level(nid):
        if nid in org_lv:
            return org_lv[nid]
        kids = [c for c in (nodes_v2[nid].get('children') or [])
                if c in nodes_v2 and nodes_v2[c].get('kind') == 'office']
        if kids:
            lv = min(office_lv.get(k, 5) for k in kids)
        else:
            plv = office_lv.get(nodes_v2[nid].get('parent'))
            lv = (plv + 1) if plv else 4
        org_lv[nid] = lv
        return lv

    levels = {}
    for nid, n in nodes_v2.items():
        kind = n.get('kind')
        if kind == 'faction':
            levels[nid] = 1.0
        elif kind == 'office':
            levels[nid] = float(office_lv.get(nid, 5))
        elif kind == 'org':
            levels[nid] = float(_org_level(nid))
        elif kind == 'body':
            levels[nid] = 7.0
        else:
            levels[nid] = 8.0
    return levels


def find_free_spot(rect, placed, mode='free', step=8.0, max_radius=480.0):
    """最小位移找空位：同半径下水平优先、垂直只向下（保持父在上不变量）；
    x_only 模式只左右挪；找不到返回原位"""
    cx, cy = rect.center().x(), rect.center().y()
    w, h = rect.width(), rect.height()
    if mode == 'x_only':
        dirs = lambda r: ((r, 0), (-r, 0))
    else:
        dirs = lambda r: ((r, 0), (-r, 0), (0, r),
                          (r, r / 2), (-r, r / 2),
                          (r / 2, r), (-r / 2, r),
                          (r, r), (-r, r))

    def ok(ncx, ncy):
        nr = QRectF(ncx - w / 2, ncy - h / 2, w, h)
        return not any(nr.intersects(f) for f in placed)

    r = step
    while r <= max_radius:
        for dx, dy in dirs(r):
            if ok(cx + dx, cy + dy):
                return QRectF(cx + dx - w / 2, cy + dy - h / 2, w, h)
        r += step
    return rect


def resolve_overlaps_pass(rects):
    """自避让单遍：按给定放置顺序遍历，重叠时把后到的往最近空处推。

    rects: [(key, QRectF, mode)]，mode in ('free','x_only','fixed')。
    先到的永远不动；返回 {key: QPointF 位移}。"""
    placed = []
    shifts = {}
    for key, rect, mode in rects:
        if mode != 'fixed' and any(rect.intersects(f) for f in placed):
            nr = find_free_spot(rect, placed, mode)
            d = QPointF(nr.left() - rect.left(), nr.top() - rect.top())
            if d.manhattanLength() > 0.01:
                shifts[key] = d
            rect = nr
        placed.append(rect)
    return shifts


class EditableNode(QGraphicsObject):
    """所有可编辑节点的统一基类
    """
    position_changed = pyqtSignal(str)
    content_changed = pyqtSignal(str, str)
    selected = pyqtSignal(str)
    delete_requested = pyqtSignal(str)

    def __init__(self, node_id, node_type, node_data, level_config, node_styles, parent=None):
        super().__init__(parent)
        self.node_id = node_id
        self.node_type = node_type
        self.node_data = node_data
        self.level_config = level_config
        self.node_styles = node_styles
        self._is_editing = False
        self._show_alignment = False

        # 设置标志
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)

        # 获取样式（尺寸权重变体优先：root_xl / office_lg / member_sm ...）
        size = node_data.get('size')
        if size and f"{node_type}_{size}" in node_styles:
            style_key = f"{node_type}_{size}"
        else:
            style_key = node_type
        self._has_size_variant = style_key != node_type
        style = self.node_styles.get(
            style_key,
            self.node_styles.get(node_type, self.node_styles.get('member', {})))
        self._w = style.get('width', 100)
        self._h = style.get('height', 30)
        self._bg = QColor(style.get('bg', '#FFFFFF'))
        self._text_color = QColor(style.get('text', '#555555'))
        self._border = QColor(style.get('border', '#D0D4D9'))
        self._radius = style.get('radius', 6)
        self._font_size = style.get('font_size', 10)

        # 同一人物的识别色：node_data['member'] 相同的节点描边同色
        self._member = node_data.get('member')
        # body 人数徽标（矩形外侧显示，不占节点内文字）
        self._count = int(node_data.get('count') or 0)
        self._member_color = None
        if self._member:
            mc = member_ident_color(self._member)
            if mc:
                self._member_color = QColor(mc)

        # 生成层级样式（如果有 level）；显式尺寸变体的节点以自身样式为准
        self._level_style = {}
        level = node_data.get('level')
        if level is not None and not self._has_size_variant:
            lv_styles = _generate_level_styles(level_config)
            if level in lv_styles:
                ls = lv_styles[level]
                self._level_bg = QColor(ls['bg'])
                self._level_border = QColor(ls['border'])

        # 分支配色（group_color）：同分支统一色系，bg 浅 tint、border/文字为深组色
        self._group_color = None
        gc = node_data.get('group_color')
        if gc:
            try:
                g = QColor(gc)
                self._group_color = g
                self._group_bg = QColor(g.lighter(176))
                self._group_border = QColor(g.darker(112))
                self._text_color = QColor(g.darker(170))
            except Exception:
                self._group_color = None

        # 职级色带（画布/编辑器调用 apply_band_color 注入）
        self._band_color = None

        # 强调色（单点钦定，优先级最高）
        self._accent_color = None
        ac = node_data.get('accent_color')
        if ac:
            try:
                self._accent_color = QColor(ac)
            except Exception:
                self._accent_color = None

        self._text = node_data.get('name', '')
        # 长名字竖排：节点变窄变高，避免横向省略截断
        self._vertical = False
        self._v_rows = 6
        self._v_cols = 1
        self._layout_text_dims()
        # 完整名称进提示，节点内按像素宽度省略
        self.setToolTip(self._text)

    def _disp_text(self):
        """横排显示：中文冒号改为破折号（执事：李木 → 执事——李木）"""
        return self._text.replace('：', '——')

    def _layout_text_dims(self):
        """超过 4 字竖排：单列通排到底，节点高度随名字长度撑开"""
        fs = self._font_size
        if len(self._text) > 4:
            self._vertical = True
            n = len(self._text)
            self._v_rows = n
            self._v_cols = 1
            self._w = fs + 20.0
            self._h = n * (fs + 7) + 14.0
        else:
            self._vertical = False
            fm = QFontMetrics(QFont('Microsoft YaHei', fs))
            need = fm.horizontalAdvance(self._disp_text()) + 16
            self._w = max(self._w, min(need, 200))

    def update_level_style(self, lv_styles):
        """按新 level_config 样式刷新节点层配色（新建序列后调用）"""
        level = self.node_data.get('level')
        if level is not None and not self._has_size_variant and level in lv_styles:
            ls = lv_styles[level]
            self._level_bg = QColor(ls['bg'])
            self._level_border = QColor(ls['border'])
        elif hasattr(self, '_level_bg'):
            del self._level_bg
            del self._level_border
        self.update()

    def boundingRect(self):
        extra = _BADGE_W + _BADGE_GAP if self._count > 0 else 0
        return QRectF(-self._w / 2, -self._h / 2, self._w + extra, self._h)

    def paint(self, painter, option, widget=None):
        is_hovered = option.state & QStyle.State_MouseOver
        is_selected = option.state & QStyle.State_Selected

        # 背景和边框颜色：强调色 > 职级色带 > 分支配色 > 层级配色 > 类型样式
        text = self._text_color
        if self._accent_color is not None:
            bg = self._accent_color.lighter(145) if is_hovered else self._accent_color
            border = self._accent_color.darker(115)
            text = (QColor('#FFFFFF') if self._accent_color.lightness() < 150
                    else QColor('#332900'))
        elif self._band_color is not None:
            bg = self._band_color.lighter(158) if is_hovered else self._band_color.lighter(148)
            border = self._band_color.darker(112)
            text = (QColor('#FFFFFF') if self._band_color.lightness() < 112
                    else self._band_color.darker(200))
        elif self._group_color is not None:
            bg = self._group_bg.lighter(112) if is_hovered else self._group_bg
            border = self._group_border
        elif hasattr(self, '_level_bg'):
            bg = self._level_bg.lighter(108) if is_hovered else self._level_bg
            border = self._level_border
        else:
            bg = self._bg.lighter(105) if is_hovered else self._bg
            border = self._border

        # 同一人物识别色（强调色之下让位）：加粗描边标识多重身份
        if self._member_color is not None and self._accent_color is None:
            border = self._member_color

        painter.setBrush(QBrush(bg))
        pen_width = (2.5 if is_selected else
                     (2.2 if self._accent_color is not None else
                      (1.8 if self._member_color is not None else 1)))
        painter.setPen(QPen(border, pen_width))

        path = QPainterPath()
        path.addRoundedRect(-self._w / 2, -self._h / 2, self._w, self._h, self._radius, self._radius)
        painter.drawPath(path)

        # 绘制文字（短名横排按宽度省略；长名竖排逐字完整显示）
        painter.setPen(text)
        font = QFont('Microsoft YaHei', self._font_size,
                      QFont.Bold if self.node_type in ('root', 'level') else QFont.Normal)
        painter.setFont(font)
        if self._vertical:
            fs = self._font_size
            line_h = fs + 7
            col_w = self._w - 6
            cy = -self._h / 2 + 7
            for ch in self._text:
                if ch in ('：', ':'):
                    # 竖排分隔符：短竖线（职位段 | 人名段）
                    mid = cy + line_h / 2
                    painter.setPen(QPen(text, 2))
                    painter.drawLine(QPointF(0, mid - fs * 0.4),
                                     QPointF(0, mid + fs * 0.4))
                    painter.setPen(text)
                else:
                    painter.drawText(QRectF(-self._w / 2 + 3, cy, col_w, line_h),
                                     Qt.AlignCenter, ch)
                cy += line_h
        else:
            fm = QFontMetrics(font)
            elided = fm.elidedText(self._disp_text(), Qt.ElideRight, self._w - 12)
            painter.drawText(QRectF(-self._w / 2 + 6, -self._h / 2, self._w - 12, self._h),
                             Qt.AlignCenter, elided)

        # 人数徽标：矩形右外侧的小圆角数字
        if self._count > 0:
            bh = max(16.0, self._h - 10.0)
            br = QRectF(self._w / 2 + _BADGE_GAP, -bh / 2, _BADGE_W, bh)
            bfill = QColor('#FFFFFF')
            bfill.setAlpha(235)
            painter.setBrush(QBrush(bfill))
            painter.setPen(QPen(border, 1))
            painter.drawRoundedRect(br, 6, 6)
            painter.setFont(QFont('Microsoft YaHei',
                                  max(8, self._font_size - 1), QFont.Bold))
            painter.setPen(QColor(border).darker(130))
            painter.drawText(br, Qt.AlignCenter, str(self._count))

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange:
            self.position_changed.emit(self.node_id)
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, event):
        self._enter_edit_mode()

    def _enter_edit_mode(self):
        """进入编辑模式
        """
        text, ok = QInputDialog.getText(
            None,
            _tr('edit_node_title'),
            _tr('edit_node_prompt'),
            text=self._text
        )
        if ok and text:
            old_text = self._text
            self.prepareGeometryChange()
            self._text = text
            self._layout_text_dims()
            self.content_changed.emit(self.node_id, text)
            self.update()

    def apply_band_color(self, color=None):
        """职级色带配色（color=None 时回退组色/层级/类型样式）"""
        self._band_color = QColor(color) if color is not None else None
        self.update()

    def set_accent_color(self, color=None):
        """强调色（单点钦定；None 清除），随画布数据落盘"""
        self._accent_color = QColor(color) if color is not None else None
        if color is not None:
            self.node_data['accent_color'] = QColor(color).name()
        else:
            self.node_data.pop('accent_color', None)
        self.update()

    def _pick_accent(self):
        color = QColorDialog.getColor(QColor('#FFD700'), None, _tr('node_pick_accent_color'))
        if color.isValid():
            self.set_accent_color(color)

    def contextMenuEvent(self, event):
        menu = QMenu()
        edit_action = menu.addAction(_tr('edit_text'))
        edit_action.triggered.connect(self._enter_edit_mode)

        change_color_action = menu.addAction(_tr('change_color'))
        change_color_action.triggered.connect(self._change_color)

        menu.addSeparator()
        if self._accent_color is not None:
            clear_a = menu.addAction(_tr('node_clear_accent_color'))
            clear_a.triggered.connect(lambda: self.set_accent_color(None))
        else:
            accent_a = menu.addAction(_tr('node_set_accent_color'))
            accent_a.triggered.connect(self._pick_accent)

        menu.addSeparator()
        delete_action = menu.addAction(_tr('delete_node'))
        delete_action.triggered.connect(lambda: self.delete_requested.emit(self.node_id))

        menu.exec_(event.screenPos())

    def _change_color(self):
        # TODO: 实现颜色选择
        pass


class GroupBoxNode(QGraphicsObject):
    """可拖拽的分组框（大模块框/模块分组框）
    """
    bounds_changed = pyqtSignal(str)

    def __init__(self, box_id, name, box_type='group', rect=QRectF(0, 0, 200, 100), color='#5B8DEF', parent=None):
        super().__init__(parent)
        self.box_id = box_id
        self._name = name
        self.box_type = box_type
        self._rect = rect
        self.box_color = QColor(color)
        self.border_style = 'solid'
        self._resize_handle = False

        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)

    def boundingRect(self):
        return self._rect.adjusted(-10, -10, 10, 10)

    def paint(self, painter, option, widget=None):
        is_hovered = option.state & QStyle.State_MouseOver
        is_selected = option.state & QStyle.State_Selected

        # 半透明背景
        bg_color = self.box_color
        bg_color.setAlpha(30)
        painter.setBrush(QBrush(bg_color))

        # 边框
        pen_width = 2.5 if self.box_type == 'module' else 2
        if self.border_style == 'dashed':
            pen = QPen(self.box_color, pen_width, Qt.DashLine)
        elif self.border_style == 'dotted':
            pen = QPen(self.box_color, pen_width, Qt.DotLine)
        else:
            pen = QPen(self.box_color, pen_width, Qt.SolidLine)

        if is_selected:
            pen.setWidthF(pen_width + 1)

        painter.setPen(pen)
        painter.drawRoundedRect(self._rect, 10, 10)

        # 标题
        painter.setPen(self.box_color)
        font = QFont('Microsoft YaHei', 11, QFont.Bold)
        painter.setFont(font)
        painter.drawText(self._rect.adjusted(10, 4, 0, 0),
                     Qt.AlignLeft | Qt.AlignTop, self._name)

    def get_contained_nodes(self, all_nodes):
        """返回完全在分组框内的节点列表
        """
        contained = []
        for node in all_nodes:
            if node.sceneBoundingRect().intersects(self.sceneBoundingRect()):
                contained.append(node)
        return contained


class TextAnnotation(QGraphicsTextItem):
    """可拖拽的文本标注
    """

    def __init__(self, text='', parent=None):
        super().__init__(text, parent)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setTextInteractionFlags(Qt.TextEditorInteraction)

        # 默认样式
        self.setDefaultTextColor(QColor('#555555'))
        font = QFont('Microsoft YaHei', 10)
        self.setFont(font)

    def contextMenuEvent(self, event):
        menu = QMenu()

        edit_action = menu.addAction(_tr('edit_text'))
        edit_action.triggered.connect(self._start_editing)

        font_menu = menu.addMenu(_tr('font'))
        font_menu.addAction(_tr('increase_font')).triggered.connect(lambda: self._change_font_size(1))
        font_menu.addAction(_tr('decrease_font')).triggered.connect(lambda: self._change_font_size(-1))

        color_menu = menu.addMenu(_tr('color'))
        for name, color in [
            (_tr('color_black'), '#000000'),
            (_tr('color_gray'), '#666666'),
            (_tr('color_red'), '#C0392B'),
            (_tr('color_blue'), '#2980B9')
        ]:
            color_menu.addAction(name, lambda c=color: self.setDefaultTextColor(QColor(c)))

        menu.addSeparator()
        delete_action = menu.addAction(_tr('delete_annotation'))
        delete_action.triggered.connect(lambda: self.scene().removeItem(self))

        menu.exec_(event.screenPos())

    def _start_editing(self):
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.setFocus()

    def _change_font_size(self, delta):
        font = self.font()
        font.setPointSize(max(6, min(24, font.pointSize() + delta)))
        self.setFont(font)

