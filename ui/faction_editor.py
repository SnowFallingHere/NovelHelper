
"""组织架构编辑器 - 三栏重构版

布局：
  左栏：待处理区（上半：全部成员列表，下半：待编辑队列）
  中栏：架构主编辑区（成员卡片：序列/职位/职能/下辖机构）
  右栏：架构预览（双模式：树状图 + 可视化画布编辑）

功能：
  - 从角色列表拖入或单击添加到待编辑队列
  - 卡片式编辑每位成员的序列/职位/职能/下辖机构
  - 双模式预览当前架构（文本模式 + 画布模式）
"""

import copy
import json
import os
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QGraphicsRectItem,
    QGraphicsEllipseItem,
    QGraphicsPathItem,
    QGroupBox,
    QGridLayout,
    QHBoxLayout,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QMenu,
    QColorDialog,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStyle,
    QTextBrowser,
    QToolButton,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget
)
from PyQt5.QtCore import Qt, pyqtSignal, QRectF, QPointF, QTimer
from PyQt5.QtGui import QFont, QFontMetrics, QPainter, QColor, QPen, QBrush, QPainterPath
import logging
from ..services.faction_service import faction_service
from ..core.theme_manager import ThemeManager, apply_dark_titlebar
from ..core.language_manager import language_manager
from ..core.file_manager import get_novel_config_dir
from .style_theme import _qss_rgba

from ..widgets.faction_canvas import FactionCanvas
from ..widgets.faction_nodes import (
    branch_color_of, weight_size_of, compute_v2_levels,
    band_colors_from_base, resolve_overlaps_pass,
    BAND_PRESETS, DEFAULT_BAND_PRESET
)

logger = logging.getLogger(__name__)

try:
    from ..core.config_manager import ConfigManager
    _HAS_CONFIG = True
except ImportError:
    _HAS_CONFIG = False

_POSITION_PRESETS = ["族长", "长老", "执事", "堂主", "护法", "供奉", "弟子", "门主", "盟主", "会长"]
_FUNCTION_PRESETS = []

# 人数徽标（body 节点矩形右侧外侧）
BADGE_W = 18.0
BADGE_GAP = 4.0


def _rounded_polyline(points, radius=8.0):
    """带圆角的正交折线路径（商业软件式走线的核心原语）"""
    pts = [QPointF(float(x), float(y)) for x, y in points]
    path = QPainterPath()
    if len(pts) < 2:
        return path
    path.moveTo(pts[0])
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        dx1, dy1 = p1.x() - p0.x(), p1.y() - p0.y()
        dx2, dy2 = p2.x() - p1.x(), p2.y() - p1.y()
        l1 = (dx1 * dx1 + dy1 * dy1) ** 0.5
        l2 = (dx2 * dx2 + dy2 * dy2) ** 0.5
        if l1 < 1 or l2 < 1:
            continue
        r = min(radius, l1 / 2, l2 / 2)
        ax = p1.x() - dx1 / l1 * r
        ay = p1.y() - dy1 / l1 * r
        bx = p1.x() + dx2 / l2 * r
        by = p1.y() + dy2 / l2 * r
        path.lineTo(ax, ay)
        path.quadTo(p1.x(), p1.y(), bx, by)
    path.lineTo(pts[-1].x(), pts[-1].y())
    return path


def _tr(key):
    return language_manager.tr(key)


def _gender_tag(gender):
    if gender == 'male':
        return _tr('faction_gender_male')
    if gender == 'female':
        return _tr('faction_gender_female')
    return ''


class FactionTreeNode(QGraphicsItem):
    """架构树节点"""
    # 双击回调钩子：(text, node_type)，由宿主设置（用于定位中间表单）
    double_click_hook = None
    # 可见性变化钩子：节点收起/展开后由宿主刷新机构分组框
    visibility_hook = None
    # 悬浮钩子：(node, entered)，用于显示/隐藏管理者标记
    hover_hook = None
    # 右键强调色回调：(node, 'set'|'clear')，由宿主实现（写回架构 JSON）
    accent_hook = None

    def __init__(self, text, node_type='member', parent=None, placeholder=False,
                 size=None, group_color=None, band_color=None, accent_color=None,
                 count=None):
        super().__init__(parent)
        self.text = text
        self.node_type = node_type
        self._collapsed = False
        self._child_items = []
        self._placeholder = placeholder
        self._count = int(count) if count else 0
        self.setAcceptHoverEvents(True)

        if node_type == 'root':
            self._w, self._h = 160, 44
            self._bg_color = QColor('#6B5B95')
            self._text_color = QColor('#FFFFFF')
            self._radius = 10
            self._font_size = 14
        elif node_type == 'level':
            self._w, self._h = 100, 34
            self._bg_color = QColor('#E8E8F0')
            self._text_color = QColor('#333333')
            self._radius = 8
            self._font_size = 12
        elif node_type == 'org':
            self._w, self._h = 100, 32
            self._bg_color = QColor('#DDEBF7')
            self._text_color = QColor('#1F4E79')
            self._radius = 8
            self._font_size = 12
        elif node_type == 'office':
            self._w, self._h = 96, 30
            self._bg_color = QColor('#FFF6DC')
            self._text_color = QColor('#7A5C00')
            self._radius = 6
            self._font_size = 11
        elif node_type == 'body':
            self._w, self._h = 104, 30
            self._bg_color = QColor('#E6F4EA')
            self._text_color = QColor('#1E6B33')
            self._radius = 14
            self._font_size = 11
        elif node_type == 'position':
            self._w, self._h = 90, 30
            self._bg_color = QColor('#F0F0F5')
            self._text_color = QColor('#444444')
            self._radius = 6
            self._font_size = 11
        else:
            self._w, self._h = 92, 26
            self._bg_color = QColor('#FFFFFF')
            self._text_color = QColor('#555555')
            self._border_color = QColor('#D0D4D9')
            self._radius = 6
            self._font_size = 10

        # 尺寸权重变体：office/org 放大、member 收紧（宗主醒目、弟子次要）
        _SIZE_DIMS = {
            ('office', 'xl'): (156, 44, 13),
            ('office', 'lg'): (132, 34, 11),
            ('org', 'lg'): (124, 34, 12),
            ('member', 'md'): (78, 26, 10),
            ('member', 'sm'): (64, 24, 9),
        }
        dims = _SIZE_DIMS.get((node_type, size))
        if dims:
            self._w, self._h, self._font_size = dims

        # 分支配色：同分支统一色系（bg 浅 tint、border/文字深组色）
        self._group_color = None
        if group_color:
            try:
                g = QColor(group_color)
                self._group_color = g
                self._bg_color = QColor(g.lighter(176))
                self._border_color = QColor(g.darker(112))
                self._text_color = QColor(g.darker(170))
            except Exception:
                self._group_color = None

        # 职级色带 / 强调色 / 结构节点 id（供右键强调色回写）
        self.nid = None
        self._band_color = QColor(band_color) if band_color is not None else None
        self._accent_color = QColor(accent_color) if accent_color is not None else None

        # 占位（office 无 holder）：灰化，绘制为虚线边框
        if self._placeholder:
            self._bg_color = QColor('#F2F2F2')
            self._text_color = QColor('#999999')
            self._border_color = QColor('#BBBBBB')

        # 尺寸自适应：长名字竖排（节点变窄变高、完整显示），短名横排
        self._vertical = False
        self._v_rows = 6
        self._v_cols = 1
        self._fit_text_dims()

        # 折叠提示：可收起分支的节点
        if self.node_type not in ('member', 'position'):
            self.setToolTip(_tr("faction_toggle_branch_tooltip"))

    def _disp_text(self):
        """横排显示：中文冒号改为破折号（执事：李木 → 执事——李木）"""
        return self.text.replace('：', '——')

    def _fit_text_dims(self):
        """超过 4 字竖排：单列通排到底，节点高度随名字长度撑开"""
        fs = self._font_size
        if len(self.text) > 4:
            self._vertical = True
            n = len(self.text)
            self._v_rows = n
            self._v_cols = 1
            self._w = fs + 22
            self._h = n * (fs + 7) + 14
        else:
            self._vertical = False
            fm = QFontMetrics(QFont('Microsoft YaHei', fs))
            need = fm.horizontalAdvance(self._disp_text()) + 24
            self._w = max(self._w, min(need, 260))

    def mouseDoubleClickEvent(self, event):
        """双击节点 → 通知宿主定位到对应表单卡片"""
        if FactionTreeNode.double_click_hook:
            try:
                FactionTreeNode.double_click_hook(self.text, self.node_type)
            except Exception as e:
                logger.error(f"节点双击定位失败: {e}")
        event.accept()

    @property
    def collapsed(self):
        return self._collapsed

    def toggle(self):
        """递归收起/展开整棵子树（隐藏/恢复所有子孙节点）"""
        self._collapsed = not self._collapsed
        self._set_children_visible_recursive(not self._collapsed)
        self.update()
        # 机构分组框/连线需跟随节点显隐
        if FactionTreeNode.visibility_hook:
            try:
                FactionTreeNode.visibility_hook()
            except Exception as e:
                logger.error(f"刷新机构框失败: {e}")
        return self._collapsed

    def _set_children_visible_recursive(self, visible):
        """递归设置所有子孙节点可见性；恢复时尊重子节点自身的收起状态"""
        for child in self._child_items:
            child.setVisible(visible)
            if visible:
                # 恢复时：若子节点自身处于收起状态，其子树保持隐藏
                if child._collapsed:
                    child._set_children_visible_recursive(False)
                else:
                    child._set_children_visible_recursive(True)
            else:
                child._set_children_visible_recursive(False)

    def add_child(self, child):
        self._child_items.append(child)

    def boundingRect(self):
        # 有人数徽标时向右外扩，避免绘制被裁剪
        extra = BADGE_W + BADGE_GAP if self._count > 0 else 0
        return QRectF(-self._w / 2, -self._h / 2, self._w + extra, self._h)

    def paint(self, painter, option, widget=None):
        is_hovered = option.state & QStyle.State_MouseOver

        # 颜色链：强调色 > 占位灰 > 职级色带 > 分支配色 > 类型默认
        if self._accent_color is not None:
            bg = self._accent_color.lighter(145) if is_hovered else self._accent_color
            border = self._accent_color.darker(115)
            text_c = (QColor('#FFFFFF') if self._accent_color.lightness() < 150
                      else QColor('#332900'))
            pen_style = Qt.SolidLine
        elif self._placeholder:
            bg = QColor('#F7F7F7') if not is_hovered else QColor('#EDEDED')
            border = QColor('#BBBBBB')
            text_c = QColor('#999999')
            pen_style = Qt.DashLine
        elif self._band_color is not None:
            bg = self._band_color.lighter(158) if is_hovered else self._band_color.lighter(148)
            border = self._band_color.darker(112)
            text_c = (QColor('#FFFFFF') if self._band_color.lightness() < 112
                      else self._band_color.darker(200))
            pen_style = Qt.SolidLine
        elif self._group_color is not None:
            bg = self._bg_color.lighter(106) if is_hovered else self._bg_color
            border = self._border_color
            text_c = self._text_color
            pen_style = Qt.SolidLine
        elif self.node_type == 'member':
            bg = QColor('#F8FAFC') if not is_hovered else QColor('#EDF2F7')
            border = self._border_color
            text_c = self._text_color
            pen_style = Qt.SolidLine
        else:
            bg = self._bg_color.lighter(105) if is_hovered else self._bg_color
            border = self._bg_color.darker(120 if self.node_type == 'root' else 115)
            text_c = self._text_color
            pen_style = Qt.SolidLine

        painter.setBrush(QBrush(bg))
        pen = QPen(border, 1)
        pen.setStyle(pen_style)
        painter.setPen(pen)
        path = QPainterPath()
        path.addRoundedRect(-self._w / 2, -self._h / 2, self._w, self._h,
                            self._radius, self._radius)
        painter.drawPath(path)

        painter.setPen(text_c)
        bold_types = ('root', 'level', 'office')
        font = QFont('Microsoft YaHei', self._font_size,
                      QFont.Bold if self.node_type in bold_types else QFont.Normal)
        painter.setFont(font)
        if self._vertical:
            fs = self._font_size
            line_h = fs + 7
            col_w = self._w - 10
            cy = -self._h / 2 + 7
            for ch in self.text:
                if ch in ('：', ':'):
                    # 竖排分隔符：短竖线（职位段 | 人名段）
                    mid = cy + line_h / 2
                    painter.setPen(QPen(text_c, 2))
                    painter.drawLine(QPointF(0, mid - fs * 0.4),
                                     QPointF(0, mid + fs * 0.4))
                    painter.setPen(text_c)
                else:
                    painter.drawText(QRectF(-self._w / 2 + 5, cy, col_w, line_h),
                                     Qt.AlignCenter, ch)
                cy += line_h
        else:
            fm = QFontMetrics(font)
            disp = self._disp_text()
            elided = fm.elidedText(disp, Qt.ElideRight, self._w - 12)
            painter.drawText(QRectF(-self._w / 2 + 6, -self._h / 2, self._w - 12, self._h),
                          Qt.AlignCenter, elided)

        # office（单数职位）右上角金色锁点：人物唯一、不可隐藏
        if self.node_type == 'office' and not self._placeholder:
            painter.setBrush(QBrush(QColor('#E7A100')))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QRectF(self._w / 2 - 10, -self._h / 2 + 4, 6, 6))

        if self._child_items and self.node_type != 'member':
            icon = '+' if self._collapsed else '-'
            painter.setFont(QFont('Segoe UI Symbol', 9, QFont.Bold))
            painter.drawText(QRectF(self._w / 2 - 16, -self._h / 2, 14, self._h), Qt.AlignCenter, icon)

        # 人数徽标：矩形右外侧的小圆角数字（不算文字，不影响节点内排版）
        if self._count > 0:
            bh = max(16.0, self._h - 10.0)
            br = QRectF(self._w / 2 + BADGE_GAP, -bh / 2, BADGE_W, bh)
            bfill = QColor('#FFFFFF')
            bfill.setAlpha(235)
            painter.setBrush(QBrush(bfill))
            painter.setPen(QPen(border, 1))
            painter.drawRoundedRect(br, 6, 6)
            painter.setFont(QFont('Microsoft YaHei',
                                  max(8, self._font_size - 1), QFont.Bold))
            painter.setPen(QColor(border).darker(130))
            painter.drawText(br, Qt.AlignCenter, str(self._count))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._child_items and self.node_type != 'member':
            self.toggle()

    def contextMenuEvent(self, event):
        """右键：强调色（单点钦定，只改本节点，不影响其他）"""
        if not (FactionTreeNode.accent_hook and self.nid):
            event.accept()
            return
        menu = QMenu()
        if self._accent_color is not None:
            act = menu.addAction(_tr('faction_clear_accent'))
            act.triggered.connect(
                lambda: FactionTreeNode.accent_hook(self, 'clear'))
        else:
            act = menu.addAction(_tr('faction_set_accent'))
            act.triggered.connect(
                lambda: FactionTreeNode.accent_hook(self, 'set'))
        menu.exec_(event.globalPos())
        event.accept()

    def hoverEnterEvent(self, event):
        self.update()
        if FactionTreeNode.hover_hook:
            try:
                FactionTreeNode.hover_hook(self, True)
            except Exception as e:
                logger.debug(f"悬浮提示失败: {e}")

    def hoverLeaveEvent(self, event):
        self.update()
        if FactionTreeNode.hover_hook:
            try:
                FactionTreeNode.hover_hook(self, False)
            except Exception as e:
                logger.debug(f"悬浮提示失败: {e}")


class OrgBoxItem(QGraphicsRectItem):
    """机构分组框：平时淡雅半透明，悬浮时加深并唤起管理者标记"""

    def __init__(self, rect, pen, brush, on_hover):
        super().__init__(rect)
        self.setPen(pen)
        self.setBrush(brush)
        self._on_hover = on_hover
        self.setAcceptHoverEvents(True)
        self.setZValue(-1)
        self.setFlag(QGraphicsItem.ItemIsSelectable, False)

    def hoverEnterEvent(self, event):
        if self._on_hover:
            self._on_hover(True)
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event):
        if self._on_hover:
            self._on_hover(False)
        super().hoverLeaveEvent(event)


class PreviewGraphicsView(QGraphicsView):
    """文本模式预览视图：支持滚轮缩放 + 左键平移（与画布模式一致的浏览体验）"""

    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        # 只重绘变化区域，节点数量多时平移更流畅
        self.setViewportUpdateMode(QGraphicsView.MinimalViewportUpdate)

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


class FactionEditorDialog(QDialog):
    """重构版组织架构编辑器"""
    saved = pyqtSignal(str, dict)

    def __init__(self, faction_name, parent=None):
        super().__init__(parent)
        self.faction_name = faction_name
        self.original_structure = None
        self.current_structure = {}
        self._editing_queue = []
        self._member_cards = {}
        self._gender_map = {}
        self._max_sequence = 5
        self._faction_tree_data = None
        self._org_records = []
        self._dirty = False
        self._undo_stack = []   # 内存快照：撤销栈（roles deepcopy）
        self._redo_stack = []   # 内存快照：重做栈
        # 预览防抖：连续输入只在停顿后重建一次预览场景
        self._preview_refresh_timer = QTimer(self)
        self._preview_refresh_timer.setSingleShot(True)
        self._preview_refresh_timer.setInterval(250)
        self._preview_refresh_timer.timeout.connect(self._refresh_preview)
        self._init_ui()
        # 深色主题下隐藏"?"帮助按钮，并让原生标题栏跟随主题着色
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        apply_dark_titlebar(self)
        self._load_data()
        logger.info(f"架构编辑器已打开: {faction_name}")

    # ============================================================
    # 样式方法
    # ============================================================

    def _fs(self, base):
        return base

    def _tc(self, key, fallback=''):
        tm = ThemeManager()
        return tm.get(key, fallback) if tm else fallback

    def _st_main(self):
        bg = self._tc('bg_color', '#F8F9FA')
        fg = self._tc('fg_color', '#212529')
        return f"QDialog {{ background-color: {bg}; color: {fg}; }}"

    def _st_group(self):
        bg = self._tc('card_bg', '#FFFFFF')
        bd = self._tc('border_color', '#D0D4D9')
        fg = self._tc('fg_color', '#212529')
        radius = self._tc('card_radius', '12px')
        return f"""
        QGroupBox {{
            background-color: {bg};
            border: 1px solid {bd};
            border-radius: {radius};
            margin-top: 10px;
            padding-top: 12px;
            color: {fg};
            font-weight: bold;
            font-size: 18px;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 8px;
            color: {fg};
        }}
        """

    def _st_btn(self, primary=False, danger=False):
        accent = self._tc('accent_color', '#0078D4')
        bg_color = self._tc('bg_color', '#F8F9FA')
        hover = self._tc('hover_bg', '#E8E8E8')
        bd = self._tc('border_color', '#D0D4D9')
        card = self._tc('card_bg', '#FFFFFF')
        fg = self._tc('fg_color', '#212529')
        err = self._tc('error_color', '#D13438')
        if primary:
            bg = accent
            c = bg_color
            hbg = hover
            b = accent
        elif danger:
            bg = card
            c = err
            hbg = _qss_rgba(err, 0.13)
            b = err
        else:
            bg = card
            c = fg
            hbg = hover
            b = bd
        return f"""
        QPushButton {{
            background-color: {bg}; border: 1px solid {b};
            border-radius: 4px; color: {c}; font-weight: bold;
            padding: 10px 20px; font-size: 16px; min-height: 36px;
        }}
        QPushButton:hover {{ background-color: {hbg}; border-color: {accent}; }}
        QPushButton:pressed {{ background-color: {accent}; color: {bg_color}; }}
        QPushButton:disabled {{ color: {self._tc('text_secondary', '#6C757D')}; border-color: {bd}; }}
        """

    def _st_combo(self):
        ibg = self._tc('input_bg', '#FFFFFF')
        fg = self._tc('fg_color', '#212529')
        bd = self._tc('border_color', '#D0D4D9')
        accent = self._tc('accent_color', '#0078D4')
        hover = self._tc('hover_bg', '#E8E8E8')
        return f"""
        QComboBox {{
            background-color: {ibg}; color: {fg};
            border: 1.5px solid {bd}; border-radius: 6px;
            padding: 6px 30px 6px 12px; min-height: 20px;
        }}
        QComboBox:hover {{
            border-color: {accent};
            background-color: {hover};
        }}
        QComboBox:focus {{
            border-color: {accent};
        }}
        QComboBox::drop-down {{
            border: none; width: 24px;
        }}
        QComboBox::down-arrow {{
            width: 0px; height: 0px;
            border-left: 5px solid transparent;
            border-right: 5px solid transparent;
            border-top: 6px solid {accent};
        }}
        QComboBox QAbstractItemView {{
            background-color: {ibg}; color: {fg};
            border: 1px solid {bd}; border-radius: 6px;
            selection-background-color: {_qss_rgba(accent, 0.20)};
            selection-color: {fg};
            outline: none;
            padding: 2px;
        }}
        QComboBox QAbstractItemView::item {{
            padding: 4px 10px; min-height: 22px;
        }}
        """

    def _st_input(self):
        ibg = self._tc('input_bg', '#FFFFFF')
        fg = self._tc('fg_color', '#212529')
        bd = self._tc('border_color', '#D0D4D9')
        accent = self._tc('accent_color', '#0078D4')
        return f"""
        QLineEdit {{
            background-color: {ibg}; color: {fg};
            border: 1px solid {bd}; border-radius: 4px;
            padding: 8px 12px; font-size: 16px; min-height: 36px;
        }}
        QLineEdit:focus {{ border-color: {accent}; }}
        """

    def _st_spin(self):
        ibg = self._tc('input_bg', '#FFFFFF')
        fg = self._tc('fg_color', '#212529')
        bd = self._tc('border_color', '#D0D4D9')
        return f"""
        QSpinBox {{
            background-color: {ibg}; color: {fg};
            border: 1px solid {bd}; border-radius: 4px;
            padding: 8px 10px; font-size: 16px; min-height: 36px;
        }}
        """

    def _st_list(self):
        ibg = self._tc('input_bg', '#FFFFFF')
        fg = self._tc('fg_color', '#212529')
        bd = self._tc('border_color', '#D0D4D9')
        accent = self._tc('accent_color', '#0078D4')
        hover = self._tc('hover_bg', '#E8E8E8')
        return f"""
        QListWidget {{
            background-color: {ibg}; color: {fg};
            border: 1px solid {bd}; border-radius: 4px;
            padding: 6px; font-size: 16px;
        }}
        QListWidget::item:selected {{
            background-color: {hover}; color: {accent};
        }}
        QListWidget::item:hover {{ background-color: {hover}; }}
        """

    def _st_browser(self):
        ibg = self._tc('input_bg', '#FFFFFF')
        fg = self._tc('fg_color', '#212529')
        bd = self._tc('border_color', '#D0D4D9')
        return f"""
        QTextBrowser {{
            background-color: {ibg}; color: {fg};
            border: 1px solid {bd}; border-radius: 4px;
            padding: 14px; font-size: 16px;
        }}
        """

    def _st_frame(self):
        card = self._tc('card_bg', '#FFFFFF')
        bd = self._tc('border_color', '#D0D4D9')
        return f"""
        QFrame {{
            border: 1px solid {bd}; border-radius: 6px;
            background-color: {card}; padding: 10px;
        }}
        """

    def _st_scroll(self):
        bd = self._tc('border_color', '#D0D4D9')
        card = self._tc('card_bg', '#FFFFFF')
        return f"""
        QScrollArea {{
            border: 1px solid {bd}; border-radius: 4px;
            background-color: {card};
        }}
        """

    # ============================================================
    # UI 构建
    # ============================================================

    def _init_ui(self):
        self.setWindowTitle(f"{_tr('structure_editor')} - {self.faction_name}")
        self.setMinimumSize(800, 520)
        self.setModal(True)
        self.setStyleSheet(self._st_main())

        if _HAS_CONFIG:
            try:
                w = int(ConfigManager.get('UI', 'faction_editor_width') or 900)
                h = int(ConfigManager.get('UI', 'faction_editor_height') or 620)
                self.resize(w, h)
            except Exception:
                self.resize(900, 620)

        main_layout = QHBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(12, 10, 12, 10)

        splitter = QSplitter(Qt.Horizontal)
        bd = self._tc('border_color', '#D0D4D9')
        splitter.setStyleSheet(f"QSplitter::handle {{ background-color: {bd}; width: 2px; }}")

        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_center_panel())
        splitter.addWidget(self._build_right_panel())

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 4)
        splitter.setStretchFactor(2, 4)

        main_layout.addWidget(splitter)

    # ---- 左栏 ----
    def _build_left_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(6)

        # 上半：全部成员
        upper = QGroupBox(_tr("all_members"))
        upper.setStyleSheet(self._st_group())
        ul = QVBoxLayout(upper)
        ul.setSpacing(6)

        # 搜索 + 排序行
        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self._member_search = QLineEdit()
        self._member_search.setStyleSheet(self._st_input())
        self._member_search.setPlaceholderText(_tr("faction_search_members_placeholder"))
        self._member_search.setClearButtonEnabled(True)
        self._member_search.textChanged.connect(self._filter_member_items)
        filter_row.addWidget(self._member_search, 3)

        self._member_sort_combo = QComboBox()
        self._member_sort_combo.setStyleSheet(self._st_combo())
        self._member_sort_combo.addItems([_tr("faction_sort_original"), _tr("faction_sort_name"), _tr("faction_sort_level")])
        self._member_sort_combo.currentIndexChanged.connect(
            lambda _: self._populate_member_list())
        filter_row.addWidget(self._member_sort_combo, 2)
        ul.addLayout(filter_row)

        self._all_members_list = QListWidget()
        self._all_members_list.setStyleSheet(self._st_list())
        self._all_members_list.setSelectionMode(QListWidget.ExtendedSelection)
        self._all_members_list.itemDoubleClicked.connect(self._add_to_queue)
        ul.addWidget(self._all_members_list)

        ul2 = QHBoxLayout()
        ul2.setSpacing(6)
        add_sel_btn = QPushButton(_tr("add_to_queue"))
        add_sel_btn.setStyleSheet(self._st_btn(primary=True))
        add_sel_btn.clicked.connect(lambda: self._add_selected_to_queue())
        ul2.addWidget(add_sel_btn)

        add_all_btn = QPushButton(_tr("add_all_to_queue"))
        add_all_btn.setStyleSheet(self._st_btn())
        add_all_btn.clicked.connect(self._add_all_to_queue)
        ul2.addWidget(add_all_btn)
        ul.addLayout(ul2)
        layout.addWidget(upper, 3)

        # 下半：待编辑队列
        lower = QGroupBox(_tr("edit_queue"))
        lower.setStyleSheet(self._st_group())
        ll = QVBoxLayout(lower)
        ll.setSpacing(6)
        self._queue_list = QListWidget()
        self._queue_list.setStyleSheet(self._st_list())
        self._queue_list.setDragDropMode(QListWidget.InternalMove)
        self._queue_list.model().rowsInserted.connect(
            lambda *_: self._show_status(_tr("faction_queue_updated")))
        ll.addWidget(self._queue_list)

        ll2 = QHBoxLayout()
        ll2.setSpacing(6)
        rm_btn = QPushButton(_tr("remove_from_queue"))
        rm_btn.setStyleSheet(self._st_btn())
        rm_btn.clicked.connect(self._remove_from_queue)
        ll2.addWidget(rm_btn)

        clr_btn = QPushButton(_tr("clear_queue"))
        clr_btn.setStyleSheet(self._st_btn(danger=True))
        clr_btn.clicked.connect(self._clear_queue)
        ll2.addWidget(clr_btn)
        ll.addLayout(ll2)
        layout.addWidget(lower, 2)

        return panel

    def _member_role_map(self):
        """成员名 → [(职位, level), ...]（用于列表徽标）"""
        roles = getattr(self, '_v2_seed_roles', None) or \
            (self.current_structure or {}).get('roles', {})
        result = {}
        for rinfo in roles.values():
            m = rinfo.get('member')
            if m:
                result.setdefault(m, []).append(
                    (rinfo.get('title', ''), rinfo.get('level', 0)))
        return result

    def _filter_member_items(self, text):
        """按搜索词过滤成员列表项"""
        text = (text or '').strip().lower()
        for i in range(self._all_members_list.count()):
            item = self._all_members_list.item(i)
            name = item.data(Qt.UserRole) or ''
            item.setHidden(bool(text) and text not in name.lower())

    # ---- 中栏（主编辑区） ----
    def _build_center_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        accent = self._tc('accent_color', '#0078D4')
        header_label = QLabel(_tr("structure_edit"))
        header_label.setStyleSheet(f"color:{accent};font-weight:bold;font-size:22px;")
        layout.addWidget(header_label)

        self._center_scroll = QScrollArea()
        self._center_scroll.setStyleSheet(self._st_scroll())
        self._center_scroll.setWidgetResizable(True)
        self._center_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._center_container = QWidget()
        self._center_layout = QVBoxLayout(self._center_container)
        self._center_layout.setAlignment(Qt.AlignTop)
        self._center_layout.setSpacing(8)

        self._center_scroll.setWidget(self._center_container)
        layout.addWidget(self._center_scroll, 1)

        # 底部操作栏
        bottom_row = QHBoxLayout()
        self._undo_btn = QPushButton(_tr("undo"))
        self._undo_btn.setStyleSheet(self._st_btn())
        self._undo_btn.setEnabled(False)
        self._undo_btn.clicked.connect(self._undo_structure)
        bottom_row.addWidget(self._undo_btn)

        self._redo_btn = QPushButton(_tr("redo"))
        self._redo_btn.setStyleSheet(self._st_btn())
        self._redo_btn.setEnabled(False)
        self._redo_btn.clicked.connect(self._redo_structure)
        bottom_row.addWidget(self._redo_btn)

        self._apply_all_btn = QPushButton(_tr("apply_queue"))
        self._apply_all_btn.setStyleSheet(self._st_btn(primary=True))
        self._apply_all_btn.clicked.connect(self._apply_queue_to_center)
        bottom_row.addWidget(self._apply_all_btn)

        ts = self._tc('text_secondary', '#6C757D')
        max_seq_label = QLabel(_tr("max_sequence"))
        max_seq_label.setStyleSheet(f"color:{ts};font-size:16px;")
        bottom_row.addWidget(max_seq_label)

        self._max_seq_spin = QSpinBox()
        self._max_seq_spin.setStyleSheet(self._st_spin())
        self._max_seq_spin.setRange(1, 99)
        self._max_seq_spin.setValue(3)
        self._max_seq_spin.valueChanged.connect(self._on_max_seq_changed)
        bottom_row.addWidget(self._max_seq_spin)

        bottom_row.addStretch()
        layout.addLayout(bottom_row)

        return panel

    # ---- 右栏（预览） ----
    def _build_right_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(6)

        preview_group = QGroupBox(_tr("structure_preview"))
        preview_group.setStyleSheet(self._st_group())
        pl = QVBoxLayout(preview_group)

        # 预览模式切换栏
        mode_row = QHBoxLayout()
        self._preview_mode_combo = QComboBox()
        self._preview_mode_combo.setStyleSheet(self._st_combo())
        self._preview_mode_combo.addItems([_tr("text_mode"), _tr("canvas_mode")])
        self._preview_mode_combo.currentIndexChanged.connect(self._on_preview_mode_changed)
        mode_label = QLabel(_tr("preview_mode"))
        mode_label.setToolTip(_tr("faction_mode_tooltip"))
        mode_desc = QLabel(_tr("faction_mode_desc"))
        mode_desc.setStyleSheet(f"color:{self._tc('text_secondary', '#6C757D')};font-size:13px;")
        mode_row.addWidget(mode_label)
        mode_row.addWidget(self._preview_mode_combo)
        mode_row.addWidget(mode_desc, 1)
        pl.addLayout(mode_row)

        # 文本模式预览（滚轮缩放 + 左键平移）
        self._preview_scene = QGraphicsScene()
        self._preview_view = PreviewGraphicsView(self._preview_scene)
        bg = self._tc('bg_color', '#F8F9FA')
        bd = self._tc('border_color', '#DEE2E6')
        self._preview_view.setStyleSheet(f"""
            QGraphicsView {{
                background-color: {bg};
                border: 1px solid {bd};
                border-radius: 6px;
            }}
        """)
        self._preview_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._preview_view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        pl.addWidget(self._preview_view, 1)

        # 画布模式预览（只读；编辑在独立大窗口进行）
        self._canvas = FactionCanvas()
        self._canvas.hide()
        pl.addWidget(self._canvas, 1)

        # 画布工具栏：编辑模式入口 + 交叉线显隐（编辑操作都在大窗口底部）
        canvas_toolbar = QHBoxLayout()
        self._edit_mode_btn = QPushButton(_tr("edit_mode"))
        self._edit_mode_btn.setStyleSheet(self._st_btn())
        self._edit_mode_btn.clicked.connect(self._open_canvas_window)
        canvas_toolbar.addWidget(self._edit_mode_btn)

        self._cross_toggle_btn = QToolButton()
        self._cross_toggle_btn.setText(_tr("faction_cross_lines"))
        self._cross_toggle_btn.setCheckable(True)
        self._cross_toggle_btn.setToolTip(_tr("faction_cross_lines_tooltip"))
        self._cross_toggle_btn.toggled.connect(
            lambda on: self._canvas.set_relations_visible(on))
        canvas_toolbar.addWidget(self._cross_toggle_btn)

        hint_label = QLabel(_tr("faction_canvas_hint"))
        hint_label.setStyleSheet(f"color:{self._tc('text_secondary', '#6C757D')};font-size:13px;")
        hint_label.setWordWrap(True)
        self._canvas_edit_hint_label = hint_label
        canvas_toolbar.addWidget(hint_label, 1)

        pl.addLayout(canvas_toolbar)

        # 节点类型图例
        legend_row = QHBoxLayout()
        legend_row.setSpacing(4)
        legend_items = [
            ('#6B5B95', _tr("faction_legend_faction")),
            ('#DDEBF7', _tr("faction_legend_org")),
            ('#FFF6DC', _tr("faction_legend_office")),
            ('#E6F4EA', _tr("faction_legend_body")),
            ('#FFFFFF', _tr("faction_legend_member")),
        ]
        for color, label in legend_items:
            dot = QLabel()
            dot.setFixedSize(11, 11)
            dot.setStyleSheet(
                f"background-color: {color}; border: 1px solid {bd}; border-radius: 4px;")
            txt = QLabel(label)
            txt.setStyleSheet(f"color:{self._tc('text_secondary', '#6C757D')};font-size:13px;")
            legend_row.addWidget(dot)
            legend_row.addWidget(txt)
            legend_row.addSpacing(6)
        legend_row.addStretch()
        pl.addLayout(legend_row)

        layout.addWidget(preview_group, 3)

        # 统计
        stats_group = QGroupBox(_tr("statistics"))
        stats_group.setStyleSheet(self._st_group())
        sl = QVBoxLayout(stats_group)
        ts = self._tc('text_secondary', '#6C757D')
        self._stats_label = QLabel("")
        self._stats_label.setStyleSheet(f"color:{ts};font-size:14px;")
        self._stats_label.setWordWrap(True)
        sl.addWidget(self._stats_label)
        layout.addWidget(stats_group)

        # 状态反馈条（非阻塞提示）
        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        self._status_label.setStyleSheet(
            f"color:{ts};font-size:13px;padding:2px 6px;min-height:20px;")
        layout.addWidget(self._status_label)

        # 操作（紧凑两列网格，不再全宽堆叠）
        action_group = QGroupBox(_tr("actions"))
        action_group.setStyleSheet(self._st_group())
        al = QGridLayout(action_group)
        al.setSpacing(6)

        def _act_btn(text, handler, kind='normal'):
            b = QPushButton(text)
            b.setStyleSheet(self._st_btn(
                primary=(kind == 'primary'), danger=(kind == 'danger')))
            b.clicked.connect(handler)
            return b

        self._save_btn = _act_btn(_tr("save"), self._validate_and_save, 'primary')
        al.addWidget(self._save_btn, 0, 0)

        self._cancel_btn = _act_btn(_tr("cancel"), self.reject)
        al.addWidget(self._cancel_btn, 0, 1)

        self._reset_btn = _act_btn(_tr("reset"), self._reset_to_original, 'danger')
        al.addWidget(self._reset_btn, 1, 0)

        self._template_btn = _act_btn(_tr("save_as_template"), self._save_as_template)
        al.addWidget(self._template_btn, 1, 1)

        self._import_btn = _act_btn(_tr("import_from_template"), self._import_from_template)
        al.addWidget(self._import_btn, 2, 0, 1, 2)

        layout.addWidget(action_group)
        return panel

    # ============================================================
    # 数据加载
    # ============================================================

    def _derive_roles_view(self, st):
        """v2 nodes → 卡片视图（roles 形状，仅编辑内存中转；落盘始终是 v2）"""
        nodes = st.get('nodes', {}) if isinstance(st, dict) else {}
        if not nodes:
            return {}
        depth = {}

        def d(nid, seen=None):
            seen = seen or set()
            if nid in depth:
                return depth[nid]
            if nid in seen:
                return 0
            seen.add(nid)
            n = nodes.get(nid)
            if not n:
                return 0
            p = n.get('parent')
            v = d(p, seen) + 1 if p and p in nodes else 0
            depth[nid] = v
            return v

        for nid in nodes:
            d(nid)
        roles = {}
        for nid, n in nodes.items():
            kind = n.get('kind')
            lv = max(depth.get(nid, 0) - 1, 0)
            if kind == 'office':
                roles[nid] = {'title': n.get('name', nid), 'member': n.get('holder'),
                              'level': lv, 'function': '、'.join(n.get('authority') or []),
                              'subordinate': None}
            elif kind == 'body':
                for i, m in enumerate(n.get('members') or []):
                    roles[f'{nid}__m{i}'] = {'title': n.get('name', nid), 'member': m,
                                             'level': lv, 'function': '', 'subordinate': None}
        return roles

    def _load_data(self):
        try:
            self.original_structure = faction_service.load_structure(self.faction_name) or {}
            if self.original_structure:
                self.current_structure = copy.deepcopy(self.original_structure)
            else:
                self.current_structure = {
                    'schema': 'faction_structure/v2', 'faction': self.faction_name,
                    'root': 'clan_root', 'nodes': {}, 'cross_links': [], 'rules': [],
                    'metadata': {}}
            # v2 → 卡片视图 seed（office.holder / body.members 派生 roles 视图，仅内存中转）
            self._v2_seed_roles = self._derive_roles_view(self.current_structure)

            keywords = faction_service.load_keywords()
            for kw in keywords:
                if kw.get('type') == 'character':
                    self._gender_map[kw.get('name', '')] = kw.get('gender', 'unknown')

            self._populate_member_list()
            self._populate_from_structure()
            self._load_faction_tree_node()
            self._refresh_preview()
            self._update_stats()
            # 双击预览节点 → 定位中间表单
            FactionTreeNode.double_click_hook = self._locate_card_from_node
            # 节点收起/展开 → 树连线/机构框联动；悬浮人物 → 显示/隐藏管理者蓝点
            FactionTreeNode.visibility_hook = self._update_tree_overlays
            FactionTreeNode.accent_hook = self._set_node_accent
            FactionTreeNode.hover_hook = self._on_node_hover
        except Exception as e:
            logger.error(f"加载数据失败 [{self.faction_name}]: {e}")

    def _locate_card_from_node(self, text, node_type):
        """预览节点双击 → 中间表单滚动定位 + 展开 + 高亮"""
        target = None
        if node_type == 'member':
            target = text.split(' ', 1)[1].strip() if ' ' in text else text.strip()
        elif node_type in ('position', 'office'):
            title = text.split('：', 1)[0].strip()
            roles = getattr(self, '_v2_seed_roles', None) or \
                (self.current_structure or {}).get('roles', {})
            for rinfo in roles.values():
                if rinfo.get('title') == title and rinfo.get('member'):
                    target = rinfo['member']
                    break
        if not target or target not in self._member_cards:
            return
        card = self._member_cards[target]
        frame = card['frame']
        # 收起状态先展开
        if not card['body'].isVisible():
            card['header'].click()
        self._center_scroll.ensureWidgetVisible(frame, 40, 60)
        # 临时高亮边框 1.2s
        accent = self._tc('accent_color', '#0078D4')
        frame.setStyleSheet(
            f"QFrame {{ border: 2px solid {accent}; border-radius: 6px;"
            f"background-color: {self._tc('card_bg', '#FFFFFF')}; padding: 10px; }}"
        )
        QTimer.singleShot(1200, lambda: frame.setStyleSheet(self._st_frame()))
        self._show_status(_tr("faction_located").format(name=target))

    def _load_faction_tree_node(self):
        """加载或创建 factiontree_node_<势力>.json（存于当前小说配置目录）"""
        try:
            from .faction_canvas_window import load_or_create_tree
            self._faction_tree_data = load_or_create_tree(
                self.faction_name, self.current_structure)
            self._canvas.load_faction_tree_data(self._faction_tree_data)
        except Exception as e:
            logger.error(f"加载 faction_tree_node.json 失败: {e}")

    def _populate_member_list(self):
        self._all_members_list.clear()
        try:
            keywords = faction_service.load_keywords()
            role_map = self._member_role_map()
            assigned = set(role_map.keys())
            sort_mode = self._member_sort_combo.currentIndex() if hasattr(self, '_member_sort_combo') else 0

            entries = []
            for kw in keywords:
                if kw.get('type') == 'character':
                    entries.append(kw)

            def _min_lv(name):
                pairs = role_map.get(name, [])
                return min((lv for _, lv in pairs), default=99)

            if sort_mode == 1:
                entries.sort(key=lambda k: k.get('name', ''))
            elif sort_mode == 2:
                entries.sort(key=lambda k: _min_lv(k.get('name', '')))

            for kw in entries:
                name = kw.get('name', '')
                gender = kw.get('gender', 'unknown')
                gtag = _gender_tag(gender)
                # 职位/层级徽标（多职位取最高层 + 计数）
                role_tag = ''
                pairs = role_map.get(name, [])
                if pairs:
                    title, lv = min(pairs, key=lambda p: p[1])
                    more = _tr("faction_more_positions").format(count=len(pairs)) if len(pairs) > 1 else ''
                    role_tag = f" · {title} LV{lv + 1} {more}".rstrip()
                display = f"{name} {gtag}".rstrip() + role_tag
                item = QListWidgetItem(display)
                item.setData(Qt.UserRole, name)
                if name in assigned:
                    item.setForeground(Qt.gray)
                    item.setText(f"{display} ({_tr('faction_assigned')})")
                self._all_members_list.addItem(item)

            self._filter_member_items(self._member_search.text()
                                      if hasattr(self, '_member_search') else '')
        except Exception as e:
            logger.error(f"填充成员列表失败: {e}")

    def _populate_from_structure(self):
        """从已保存的结构填充编辑队列和卡片"""
        self._queue_list.clear()
        roles = self._v2_seed_roles if getattr(self, '_v2_seed_roles', None) \
            else self.current_structure.get('roles', {})
        if not roles:
            return

        # 先计算最大序列值
        max_seq = 1
        levels = {}
        for rid, rinfo in roles.items():
            lv = rinfo.get('level', 0)
            max_seq = max(max_seq, lv + 1)
            if lv not in levels:
                levels[lv] = []
            levels[lv].append((rid, rinfo))

        # 更新最大序列设置
        self._max_sequence = max(5, max_seq)
        self._max_seq_spin.setValue(self._max_sequence)

        # 填充队列
        for lv in sorted(levels.keys()):
            for rid, rinfo in levels[lv]:
                member = rinfo.get('member')
                if member:
                    item = QListWidgetItem(f"{member} (LV{lv+1})")
                    item.setData(Qt.UserRole, member)
                    item.setData(Qt.UserRole + 1, rinfo)
                    self._queue_list.addItem(item)

        self._apply_queue_to_center()

    # ---- 队列操作 ----

    def _on_max_seq_changed(self, new_max):
        """当最大序列值改变时，更新所有已创建卡片的序列下拉框"""
        self._max_sequence = new_max
        
        # 更新所有现有卡片的序列下拉框
        for card in self._member_cards.values():
            seq_combo = card['seq']
            current_val = seq_combo.currentData()
            
            # 清除并重新填充
            seq_combo.blockSignals(True)
            seq_combo.clear()
            for s in range(1, new_max + 1):
                seq_combo.addItem(f"LV{s}", s)
            
            # 尝试恢复原来选择的值
            if current_val is not None and current_val <= new_max:
                idx = seq_combo.findData(current_val)
                if idx >= 0:
                    seq_combo.setCurrentIndex(idx)
            seq_combo.blockSignals(False)
        
        self._refresh_preview()

    def _add_to_queue(self, item):
        member_name = item.data(Qt.UserRole)
        if not member_name:
            return
        for i in range(self._queue_list.count()):
            if self._queue_list.item(i).data(Qt.UserRole) == member_name:
                return
        new_item = QListWidgetItem(member_name)
        new_item.setData(Qt.UserRole, member_name)
        self._queue_list.addItem(new_item)

    def _add_selected_to_queue(self):
        for item in self._all_members_list.selectedItems():
            self._add_to_queue(item)

    def _add_all_to_queue(self):
        for i in range(self._all_members_list.count()):
            item = self._all_members_list.item(i)
            self._add_to_queue(item)

    def _remove_from_queue(self):
        for item in self._queue_list.selectedItems():
            row = self._queue_list.row(item)
            self._queue_list.takeItem(row)

    def _clear_queue(self):
        self._push_undo_snapshot()
        self._queue_list.clear()
        self._rebuild_center_cards()
        self._show_status(_tr("faction_queue_cleared"), 'info')

    # ---- 中心编辑区卡片 ----

    def _apply_queue_to_center(self):
        self._push_undo_snapshot()
        self._rebuild_center_cards()
        self._refresh_preview()
        self._update_stats()
        self._show_status(_tr("faction_queue_applied").format(count=self._queue_list.count()))

    def _rebuild_center_cards(self):
        while self._center_layout.count():
            child = self._center_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        self._member_cards.clear()

        for i in range(self._queue_list.count()):
            item = self._queue_list.item(i)
            member_name = item.data(Qt.UserRole)
            if not member_name:
                continue
            card = self._create_member_card(member_name, i)
            self._center_layout.addWidget(card)

        self._center_layout.addStretch()

    def _create_member_card(self, member_name, idx):
        frame = QFrame()
        frame.setStyleSheet(self._st_frame())
        frame.setProperty("member_name", member_name)
        layout = QVBoxLayout(frame)
        layout.setSpacing(6)
        layout.setContentsMargins(12, 10, 12, 10)

        accent = self._tc('accent_color', '#0078D4')
        err = self._tc('error_color', '#D13438')
        gender = self._gender_map.get(member_name, 'unknown')
        gtag = _gender_tag(gender)

        # ====== 手风琴头部（点击展开/收起） ======
        header_btn = QToolButton()
        header_btn.setText(f"{'▼' if idx == 0 else '▶'}  {member_name}  {gtag}".rstrip())
        header_btn.setCheckable(False)
        header_btn.setStyleSheet(
            f"QToolButton {{ background: transparent; border: none; color: {accent};"
            f"font-weight: bold; font-size: 18px; text-align: left; padding: 2px; }}"
            f"QToolButton:hover {{ color: {self._tc('accent_color', '#0078D4')}; }}"
        )
        header_btn.setCursor(Qt.PointingHandCursor)
        header_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        layout.addWidget(header_btn)

        # ====== 表单体（栅格对齐） ======
        body = QWidget()
        form = QFormLayout(body)
        form.setContentsMargins(4, 4, 4, 4)
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        row1 = QHBoxLayout()
        seq_combo = QComboBox()
        seq_combo.setStyleSheet(self._st_combo())
        seq_combo.setEditable(True)
        for s in range(1, self._max_sequence + 1):
            seq_combo.addItem(f"LV{s}", s)
        seq_combo.setCurrentIndex(0)
        row1.addWidget(seq_combo, 1)

        pos_label = QLabel(_tr("faction_position_required"))
        pos_label.setStyleSheet(f"color:{err};")
        pos_combo = QComboBox()
        pos_combo.setStyleSheet(self._st_combo())
        pos_combo.setEditable(True)
        pos_combo.addItems(_POSITION_PRESETS)
        pos_combo.setInsertPolicy(QComboBox.NoInsert)
        pos_combo.setToolTip(_tr("faction_position_tooltip"))
        row1.addWidget(pos_label)
        row1.addWidget(pos_combo, 2)
        form.addRow(_tr("faction_sequence_level"), row1)
        seq_combo.setToolTip(_tr("faction_sequence_tooltip"))

        func_input = QPlainTextEdit()
        func_input.setStyleSheet(self._st_input())
        func_input.setPlaceholderText(_tr("function_placeholder"))
        func_input.setFixedHeight(64)
        form.addRow(f"{_tr('function')}:", func_input)

        row3 = QHBoxLayout()
        sub_type = QComboBox()
        sub_type.setStyleSheet(self._st_combo())
        sub_type.addItems([_tr("none"), _tr("manager"), _tr("managed")])
        row3.addWidget(sub_type, 1)

        sub_name = QLineEdit()
        sub_name.setStyleSheet(self._st_input())
        sub_name.setPlaceholderText(_tr("org_name"))
        sub_name.setEnabled(False)
        sub_type.currentTextChanged.connect(lambda t: sub_name.setEnabled(t != _tr("none")))
        row3.addWidget(sub_name, 2)

        quick_btn = QToolButton()
        quick_btn.setText(_tr("faction_new_btn"))
        quick_btn.setStyleSheet(
            f"QToolButton {{ background: transparent; border: 1px solid {accent};"
            f"border-radius: 4px; color: {accent}; padding: 4px 8px; }}"
        )
        quick_btn.setToolTip(_tr("faction_quick_add_org_tooltip"))
        quick_btn.setCursor(Qt.PointingHandCursor)
        quick_btn.clicked.connect(lambda: self._quick_add_org_name(sub_name))
        row3.addWidget(quick_btn)
        form.addRow(f"{_tr('subordinate_org')}:", row3)

        layout.addWidget(body)
        if idx != 0:
            body.setVisible(False)

        def _toggle():
            showing = not body.isVisible()
            body.setVisible(showing)
            header_btn.setText(f"{'▼' if showing else '▶'}  {member_name}  {gtag}".rstrip())

        header_btn.clicked.connect(_toggle)

        # 存储控件引用
        self._member_cards[member_name] = {
            'frame': frame,
            'body': body,
            'header': header_btn,
            'seq': seq_combo,
            'position': pos_combo,
            'function': func_input,
            'sub_type': sub_type,
            'sub_name': sub_name
        }

        # 将原结构中的已有值填回控件
        self._fill_card_from_structure(member_name)

        # 实时预览 + 未保存标记（预览防抖，避免每个按键全量重建场景）
        seq_combo.currentIndexChanged.connect(lambda: self._request_preview_refresh())
        pos_combo.currentTextChanged.connect(lambda: self._request_preview_refresh())
        func_input.textChanged.connect(lambda: self._request_preview_refresh())
        sub_type.currentTextChanged.connect(lambda: self._request_preview_refresh())
        sub_name.textChanged.connect(lambda: self._request_preview_refresh())
        for w, sig in ((seq_combo, 'currentIndexChanged'), (pos_combo, 'currentTextChanged'),
                       (func_input, 'textChanged'), (sub_type, 'currentTextChanged'),
                       (sub_name, 'textChanged')):
            getattr(w, sig).connect(self._mark_dirty)

        return frame

    def _quick_add_org_name(self, target_input):
        """就地快速新增机构名称"""
        text, ok = QInputDialog.getText(self, _tr("faction_new_org_title"), f"{_tr('org_name')}:")
        if ok and text.strip():
            target_input.setText(text.strip())
            target_input.setEnabled(True)
            self._show_status(_tr("faction_org_added").format(name=text.strip()))

    def _mark_dirty(self, *args):
        """未保存标记：标题加 *"""
        self._dirty = True
        if '*' not in self.windowTitle():
            self.setWindowTitle(f"{self.windowTitle()} *")

    def _mark_clean(self):
        """已保存/已重置：清除 * 标记"""
        self._dirty = False
        self.setWindowTitle(self.windowTitle().rstrip(' *').rstrip('*'))

    def _show_status(self, message, level='info'):
        """非阻塞状态反馈：info=灰 / success=绿 / error=红，3 秒后自动清除"""
        colors = {
            'info': self._tc('text_secondary', '#6C757D'),
            'success': self._tc('success_color', '#28A745'),
            'error': self._tc('error_color', '#D13438'),
        }
        self._status_label.setText(message)
        self._status_label.setStyleSheet(
            f"color:{colors.get(level, colors['info'])};font-size:13px;"
            f"padding:2px 6px;min-height:20px;"
        )
        QTimer.singleShot(3000, lambda: self._status_label.setText(''))

    def _push_undo_snapshot(self):
        """在结构性变更前压入快照（快照恢复过程中跳过）"""
        if getattr(self, '_restoring', False):
            return
        import copy
        self._undo_stack.append(copy.deepcopy(self.current_structure))
        if len(self._undo_stack) > 30:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._update_undo_buttons()

    def _update_undo_buttons(self):
        if hasattr(self, '_undo_btn'):
            self._undo_btn.setEnabled(bool(self._undo_stack))
            self._redo_btn.setEnabled(bool(self._redo_stack))

    def _undo_structure(self):
        import copy
        if not self._undo_stack:
            return
        self._redo_stack.append(copy.deepcopy(self.current_structure))
        self.current_structure = self._undo_stack.pop()
        self._restore_structure()

    def _redo_structure(self):
        import copy
        if not self._redo_stack:
            return
        self._undo_stack.append(copy.deepcopy(self.current_structure))
        self.current_structure = self._redo_stack.pop()
        self._restore_structure()

    def _restore_structure(self):
        """从快照恢复：重建成员列表/队列/卡片/预览（恢复过程中不压撤销栈）"""
        self._restoring = True
        try:
            self._populate_member_list()
            self._populate_from_structure()
            self._refresh_preview()
            self._update_stats()
        finally:
            self._restoring = False
        self._update_undo_buttons()
        self._show_status(_tr("faction_restored_snapshot"))

    def _fill_card_from_structure(self, member_name):
        """如果成员在已有结构中，将值填回卡片"""
        roles = getattr(self, '_v2_seed_roles', None) or \
            (self.current_structure or {}).get('roles', {})
        for rid, rinfo in roles.items():
            if rinfo.get('member') == member_name:
                card = self._member_cards.get(member_name)
                if not card:
                    return
                lv = rinfo.get('level', 0)
                target_seq = lv + 1

                # 确保下拉框包含目标序列值
                has_seq = False
                for i in range(card['seq'].count()):
                    if card['seq'].itemData(i) == target_seq:
                        has_seq = True
                        break
                if not has_seq:
                    card['seq'].addItem(f"LV{target_seq}", target_seq)

                seq_idx = card['seq'].findData(target_seq)
                if seq_idx >= 0:
                    card['seq'].setCurrentIndex(seq_idx)

                pos_title = rinfo.get('title', '')
                if pos_title:
                    pi = card['position'].findText(pos_title)
                    if pi >= 0:
                        card['position'].setCurrentIndex(pi)
                    else:
                        card['position'].setEditText(pos_title)

                func = rinfo.get('function', '')
                if func:
                    card['function'].setPlainText(func)

                sub = rinfo.get('subordinate', {})
                if sub:
                    stype = sub.get('type', '')
                    if stype in ('管理者', '被管理者'):
                        card['sub_type'].setCurrentText(stype)
                    sname = sub.get('name', '')
                    if sname:
                        card['sub_name'].setText(sname)
                        card['sub_name'].setEnabled(True)
                return

    # ---- 预览 ----
    def _request_preview_refresh(self):
        """防抖刷新：连续输入时只在停顿后重建一次预览场景"""
        self._preview_refresh_timer.start()

    def _refresh_preview(self):
        self._update_stats()
        if self._preview_mode_combo.currentIndex() == 0:
            self._render_tree_preview()
        # 画布模式通过数据同步自动更新

    def _on_preview_mode_changed(self, index):
        """预览模式切换"""
        if index == 0:
            self._preview_view.show()
            self._canvas.hide()
            self._edit_mode_btn.hide()
            self._canvas_edit_hint_label.hide()
            self._render_tree_preview()
        else:
            self._preview_view.hide()
            self._canvas.show()
            self._edit_mode_btn.show()
            self._canvas_edit_hint_label.show()
            self._canvas.focus_content()

    def _open_canvas_window(self):
        """打开独立画布编辑大窗口（按钮置底）"""
        from .faction_canvas_window import FactionCanvasWindow
        dlg = FactionCanvasWindow(self.faction_name, self.current_structure, parent=self)
        dlg.show()
        # 保存即回写；关闭（finished）后再刷新一次。
        # 注意：不能用 destroyed——非模态对话框关闭只是隐藏，对象不会销毁
        dlg.saved.connect(self._on_canvas_window_closed)
        dlg.finished.connect(
            lambda _=0: QTimer.singleShot(0, self._on_canvas_window_closed))

    def _on_canvas_window_closed(self):
        """画布窗口关闭：重读画布缓存 + 结构 JSON，刷新文本/画布预览"""
        self._reload_canvas_preview()
        try:
            st = faction_service.load_structure(self.faction_name)
            if st:
                self.current_structure = st
        except Exception as e:
            logger.debug(f"重载架构失败: {e}")
        if self._preview_mode_combo.currentIndex() == 0:
            self._render_tree_preview()

    def _reload_canvas_preview(self):
        """从磁盘重读画布数据并刷新右栏只读预览"""
        from .faction_canvas_window import load_or_create_tree
        try:
            data = load_or_create_tree(self.faction_name, self.current_structure)
            self._faction_tree_data = data
            self._canvas.load_faction_tree_data(data)
            if self._preview_mode_combo.currentIndex() == 1:
                self._canvas.focus_content()
        except Exception as e:
            logger.error(f"刷新画布预览失败: {e}")

    def _render_tree_preview(self):
        """v3 架构树渲染：与画布一致的族谱分栏布局。

        - 深度分栏：父节点永远在子节点上一行，顶层分支之间留栏距
        - 子树区间定位：父节点居中于子孙之上（barycenter 修正）
        - 纯叶子子女 ≥3 个收成网格（分两列），避免一排长龙
        - 权重尺寸 + 分支配色；机构分组框 + 树连线随收起联动
        """
        self._preview_scene.clear()
        self._org_records = []
        self._ortho_lines = {}
        self._tree_org_boxes = []

        st = self.current_structure or {}
        nodes = st.get('nodes', {})
        root_id = st.get('root')
        if not nodes or root_id not in nodes:
            ts = self._tc('text_secondary', '#6C757D')
            empty = QGraphicsTextItem(_tr("no_data_preview"))
            empty.setDefaultTextColor(QColor(ts))
            empty.setFont(QFont('Microsoft YaHei', 13))
            self._preview_scene.addItem(empty)
            return

        line_color = QColor(self._tc('border_color', '#A0AEC0'))
        band_gap, v_gap, h_gap, leaf_gap = 56.0, 42.0, 10.0, 6.0
        MEM_W, MEM_GAP, MEM_COLS = 78, 8, 4
        TALL_H = 90.0   # 竖排高节点阈值：超过则独占上档，矮节点整体下移

        KIND_TO_TYPE = {'faction': 'root', 'org': 'org', 'office': 'office',
                        'body': 'body', 'person': 'member'}

        # ---- 职级语义分层（与画布播种共用）----
        lv_map = compute_v2_levels(nodes)

        # ---- 树深（父节点永远在子节点上一行）----
        depth = {}

        def _depth(nid, seen=None):
            seen = seen or set()
            if nid in depth:
                return depth[nid]
            if nid in seen:
                return 0
            seen.add(nid)
            p = nodes[nid].get('parent')
            d = _depth(p, seen) + 1 if p and p in nodes else 0
            depth[nid] = d
            return d

        for nid in nodes:
            _depth(nid)

        # ---- 分支配色：沿树继承顶层分支色（长老殿紫/职能堂绿/供奉金…）----
        gcolor = {}

        def _walk_color(nid, inherited):
            node = nodes[nid]
            own = branch_color_of(node.get('name', '')) \
                if node.get('kind') in ('org', 'office') else None
            c = inherited or own
            gcolor[nid] = c
            for k in node.get('children') or []:
                if k in nodes and k not in gcolor:
                    _walk_color(k, c)

        for nid, node in nodes.items():
            if not node.get('parent') and nid not in gcolor:
                _walk_color(nid, None)
        for nid in nodes:
            gcolor.setdefault(nid, branch_color_of(nodes[nid].get('name', '')))

        # ---- 职级色带：系统预设（默认紫玉青云）/ 自定义基色 / 清除回退组色 ----
        band_colors = None
        cfg = ((self._faction_tree_data or {}).get('level_config') or {})
        if not cfg.get('band_off'):
            if cfg.get('band_preset'):
                p = next((x for x in BAND_PRESETS
                          if x['name'] == cfg['band_preset']), None)
                if p:
                    band_colors = [QColor(c) for c in p['colors']]
            elif cfg.get('band_base'):
                max_lv = max((int(float(v)) for v in lv_map.values()), default=1)
                band_colors = band_colors_from_base(QColor(cfg['band_base']), max_lv)
            else:
                p = next((x for x in BAND_PRESETS
                          if x['name'] == DEFAULT_BAND_PRESET), None)
                if p:
                    band_colors = [QColor(c) for c in p['colors']]

        # ---- 创建节点（权重尺寸 + 分支配色）----
        item_by_nid = {}
        for nid, node in nodes.items():
            kind = node.get('kind')
            name = node.get('name', nid)
            t = KIND_TO_TYPE.get(kind, 'member')
            placeholder = (kind == 'office' and not node.get('holder'))
            text = name
            body_count = 0
            if kind == 'office' and placeholder:
                text = f"{name} · {_tr('faction_vacant')}"
            elif kind == 'office':
                text = f"{name}：{node.get('holder')}"
            elif kind == 'body':
                # 人数不进名称，改为节点矩形外侧徽标
                body_count = len(node.get('members') or [])
            band_c = None
            if band_colors is not None:
                idx = int(float(lv_map.get(nid, 8.0))) - 1
                if 0 <= idx < len(band_colors):
                    band_c = band_colors[idx]
            ac = node.get('accent_color')
            item = FactionTreeNode(text, t, placeholder=placeholder,
                                   size=weight_size_of(kind, name),
                                   group_color=gcolor.get(nid),
                                   band_color=band_c,
                                   accent_color=QColor(ac) if ac else None,
                                   count=body_count)
            # 设备坐标缓存：平移/滚动时直接复用位图，大量节点不再卡顿
            item.setCacheMode(QGraphicsItem.DeviceCoordinateCache)
            item.nid = nid
            tip = name
            if node.get('holder'):
                tip += _tr("faction_holder_tip").format(holder=node['holder'])
            if node.get('authority'):
                tip += _tr("faction_authority_tip").format(items='、'.join(node['authority']))
            item.setToolTip(tip)
            self._preview_scene.addItem(item)
            item_by_nid[nid] = item

        # 折叠联动：把子节点挂到父节点
        children_map = {}
        for nid, node in nodes.items():
            kids = [c for c in (node.get('children') or []) if c in nodes]
            if kids:
                children_map[nid] = kids
                for c in kids:
                    item_by_nid[nid].add_child(item_by_nid[c])

        node_w, node_h = {}, {}
        for nid, item in item_by_nid.items():
            br = item.boundingRect()
            node_w[nid] = br.width()
            node_h[nid] = br.height()

        # body 成员网格的额外纵向占用（成员挂在 body 节点下方）
        extra_below = {}
        for nid, node in nodes.items():
            if node.get('kind') != 'body':
                continue
            ms = node.get('members') or []
            if not ms:
                continue
            rows = (len(ms) + MEM_COLS - 1) // MEM_COLS
            extra_below[nid] = 43 + (rows - 1) * 32 + 14

        # ---- 叶子网格判定：子女全为叶子且 ≥3 个（分列收排，不长龙）----
        def _order_kids(kids):
            """布局排序：职位/机构在前、body（挂成员胶囊）排最后，
            避免父节点到职位的干线纵穿成员行被胶囊遮挡"""
            return sorted(kids, key=lambda k: (
                1 if nodes[k].get('kind') == 'body' else 0,
                nodes[k].get('kind') != 'office'))

        grid_info = {}
        for nid, kids in children_map.items():
            if len(kids) >= 3 and all(
                    k not in children_map and k not in extra_below
                    for k in kids):
                kids = _order_kids(kids)
                n = len(kids)
                cols = n if n <= 3 else (n + 1) // 2
                rows = (n + cols - 1) // cols
                cell_w = max(node_w[k] for k in kids)
                grid_w = cols * cell_w + (cols - 1) * leaf_gap
                grid_info[nid] = {'kids': kids, 'cols': cols, 'rows': rows,
                                  'cell_w': cell_w, 'grid_w': grid_w}

        # ---- 间隙函数：顶层栏距大、深层叶子紧凑 ----
        def _gap_for(d):
            if d <= 2:
                return band_gap
            if d == 3:
                return band_gap * 0.55
            return h_gap

        # ---- 自底向上子树宽（与分配使用同一间隙函数）----
        subtree = dict(node_w)
        # body 的成员胶囊网格比本体宽得多：子树宽度必须容纳整排成员，
        # 否则相邻 body 会争同一片横向空间、胶囊互压
        for nid, node in nodes.items():
            if node.get('kind') == 'body' and (node.get('members') or []):
                cols = min(len(node['members']), MEM_COLS)
                grid_w = cols * MEM_W + (cols - 1) * MEM_GAP
                subtree[nid] = max(subtree[nid], grid_w)
        for nid in sorted(nodes, key=lambda x: -depth[x]):
            if nid in grid_info:
                subtree[nid] = max(subtree[nid], grid_info[nid]['grid_w'])
                continue
            kids = children_map.get(nid)
            if kids:
                g = _gap_for(depth[nid])
                w = sum(subtree[k] for k in kids) + g * (len(kids) - 1)
                subtree[nid] = max(subtree[nid], w)

        # ---- x 区间分配（父居中于子树之上；网格叶子落到父脚下）----
        center_x, range_left = {}, {}
        grid_leaf_pos = {}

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
                kids = _order_kids(kids)
                g = _gap_for(depth[nid])
                kw = sum(subtree[k] for k in kids) + g * (len(kids) - 1)
                kleft = left + (subtree[nid] - kw) / 2
                for k in kids:
                    _assign(k, kleft)
                    kleft += subtree[k] + g

        roots = [nid for nid, node in nodes.items() if not node.get('parent')]
        total_w = sum(subtree[r] for r in roots) + band_gap * (len(roots) - 1)
        left = -total_w / 2
        for r in roots:
            _assign(r, left)
            left += subtree[r] + band_gap

        # ---- barycenter 父居中修正（跳过网格父节点）----
        for nid in sorted(nodes, key=lambda x: -depth[x]):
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

        # ---- y：逐层排布（网格叶子占后续行；body 成员网格撑高行距）----
        eff_depth = dict(depth)
        for leaf, (lx, d_ov) in grid_leaf_pos.items():
            eff_depth[leaf] = d_ov

        depth_nodes = {}
        for nid in nodes:
            depth_nodes.setdefault(eff_depth[nid], []).append(nid)

        level_y = {}
        max_half_w = 100.0
        y_cursor = 0.0
        for d in sorted(depth_nodes):
            row_nodes = [n for n in depth_nodes[d] if n in item_by_nid]
            # 高矮分档：竖排高节点独占上档，矮节点（含 body 及其胶囊）整体落到其下
            tall = [n for n in row_nodes if node_h[n] > TALL_H]
            short = [n for n in row_nodes if node_h[n] <= TALL_H]
            tall_band = max((node_h[n] for n in tall), default=0.0)
            sub_shift = (tall_band + v_gap) if (tall and short) else 0.0
            for nid in row_nodes:
                top = y_cursor if node_h[nid] > TALL_H else y_cursor + sub_shift
                if nid in grid_leaf_pos:
                    lx, _ = grid_leaf_pos[nid]
                    item_by_nid[nid].setPos(lx, top + node_h[nid] / 2)
                else:
                    item_by_nid[nid].setPos(center_x[nid],
                                            top + node_h[nid] / 2)
            level_y[d] = y_cursor
            trunk = [subtree[n] for n in row_nodes if n not in grid_leaf_pos]
            if trunk:
                max_half_w = max(max_half_w, max(trunk) / 2)
            # 行高 = 上档(高节点) + 下档(矮节点)；胶囊由 extra_below 撑高
            row_h = 0.0
            if tall:
                row_h += tall_band + max((extra_below.get(n, 0.0) for n in tall),
                                         default=0.0)
            if short:
                if tall:
                    row_h += v_gap
                row_h += max(node_h[n] for n in short) + \
                    max((extra_below.get(n, 0.0) for n in short), default=0.0)
            y_cursor += row_h + v_gap

        # ---- body + 成员胶囊 = 刚体簇（整簇水平滑动，绝不拆分/漂移）----
        capsule_clusters = []
        for nid, node in nodes.items():
            if node.get('kind') != 'body':
                continue
            ms = node.get('members') or []
            if not ms:
                continue
            item = item_by_nid[nid]
            bx = item.pos().x()
            by = item.pos().y() + node_h[nid] / 2
            cols = min(len(ms), MEM_COLS)
            cl_items = [item]
            for i, m in enumerate(ms):
                r, c = divmod(i, cols)
                mn = FactionTreeNode(m, 'member', size='sm',
                                     group_color=gcolor.get(nid))
                off = 56 + r * 32 - 13
                mn.setPos(bx - (cols - 1) * (MEM_W + MEM_GAP) / 2
                          + c * (MEM_W + MEM_GAP),
                          by + off)
                self._preview_scene.addItem(mn)
                item.add_child(mn)
                cl_items.append(mn)
            # 水平滑动范围：钳制在父节点所在列的区间 + 一个栏距余量内
            p = node.get('parent')
            if p in center_x and p in subtree:
                half = max(subtree[p] / 2,
                           (cols * MEM_W + (cols - 1) * MEM_GAP) / 2 + band_gap)
                xmin, xmax = center_x[p] - half, center_x[p] + half
            else:
                xmin = xmax = bx
            capsule_clusters.append({'nid': nid, 'items': cl_items,
                                     'xmin': xmin, 'xmax': xmax})

        # ---- 自避让：整簇刚体水平滑动 + 结构节点避让 ----
        # 有子节点或竖排高节点只许左右挪（保持父在上、不纵穿他行）
        cluster_nids = {cl['nid'] for cl in capsule_clusters}
        for _ in range(4):
            rects = []
            for nid in item_by_nid:
                if nid in cluster_nids:
                    continue
                it = item_by_nid[nid]
                if nid in children_map or node_h[nid] > TALL_H:
                    mode = 'x_only'
                else:
                    mode = 'free'
                rects.append((nid, it.sceneBoundingRect(), mode))
            for ci, cl in enumerate(capsule_clusters):
                r = cl['items'][0].sceneBoundingRect()
                for it in cl['items'][1:]:
                    r = r.united(it.sceneBoundingRect())
                rects.append((('cl', ci), r, 'x_only'))
            shifts = resolve_overlaps_pass(rects)
            if not shifts:
                break
            for key, d in shifts.items():
                if isinstance(key, tuple):
                    cl = capsule_clusters[key[1]]
                    cur_cx = cl['items'][0].pos().x()
                    new_cx = min(max(cur_cx + d.x(), cl['xmin']), cl['xmax'])
                    dx = new_cx - cur_cx
                    if abs(dx) > 0.01:
                        for it in cl['items']:
                            it.setPos(it.pos().x() + dx, it.pos().y())
                else:
                    it = item_by_nid[key]
                    it.setPos(it.pos() + d)

        # ---- 树连线（注册到 _ortho_lines，收起时联动隐藏）----
        for p, kids in children_map.items():
            pn = item_by_nid.get(p)
            kn = [item_by_nid[k] for k in kids if k in item_by_nid]
            if pn and kn:
                self._draw_ortho(pn, kn, line_color)

        # ---- 机构分组框：org + 直接 office 子节点围淡框 ----
        for nid, node in nodes.items():
            if node.get('kind') != 'org':
                continue
            members = [item_by_nid[nid]] + [
                item_by_nid[c] for c in (node.get('children') or [])
                if c in item_by_nid and nodes[c].get('kind') == 'office']
            if len(members) < 2:
                continue
            box = OrgBoxItem(QRectF(), self._org_pen(False),
                             QBrush(self._org_fill(False)), None)
            box._on_hover = lambda entered, b=box: self._style_tree_org_box(b, entered)
            self._preview_scene.addItem(box)
            tag = QGraphicsTextItem(_tr("faction_org_tag").format(name=node.get('name', nid)))
            tag.setFont(QFont('Microsoft YaHei', 8))
            tag.setDefaultTextColor(QColor(self._tc('text_secondary', '#6C757D')))
            tag.setZValue(1)
            self._preview_scene.addItem(tag)
            self._tree_org_boxes.append((box, tag, members))

        # ---- 层级标尺 ----
        for d in sorted(level_y):
            lbl = QGraphicsTextItem(f"L{d + 1}")
            lbl.setDefaultTextColor(QColor(line_color))
            lbl.setFont(QFont('Segoe UI', 9))
            lbl.setPos(-max_half_w - 58, level_y[d] - 10)
            self._preview_scene.addItem(lbl)

        self._update_tree_overlays()
        self._preview_view.fitInView(self._preview_scene.sceneRect(), Qt.KeepAspectRatio)

    def _draw_ortho(self, parent_node, children, color):
        """正交直角布线：父底部中心出 → 通道带内水平 → 子顶部中心入（8px 圆角）。

        连线把节点当作障碍：在父底与子顶之间扫描水平通道，
        选不被任何节点遮挡的靠上位（找不到时取遮挡最少者）。
        路径注册到 _ortho_lines[parent_node]，节点收起时联动隐藏。"""
        scene = parent_node.scene()
        if not scene or not children:
            return
        pr = parent_node.sceneBoundingRect()
        px, pb = pr.center().x(), pr.bottom()
        pairs = []
        for c in children:
            if c.scene() is None:
                continue
            cr = c.sceneBoundingRect()
            pairs.append((c, cr.center().x(), cr.top()))
        if not pairs:
            return
        # 障碍集合：除父节点外的全部节点（含兄弟节点——通往网格
        # 第二行的线必须绕过第一行兄弟，不能把兄弟当空气）
        obs_pairs = [(it, it.sceneBoundingRect()) for it in scene.items()
                     if isinstance(it, FactionTreeNode) and it is not parent_node]
        pen = QPen(color, 1.1)
        registry = self._ortho_lines.setdefault(parent_node, [])
        for c, cx, ctop in pairs:
            obstacles = [r for it, r in obs_pairs if it is not c]
            pts = self._route_ortho_pts(px, pb, cx, ctop, obstacles)
            item = scene.addPath(_rounded_polyline(pts), pen)
            item.setZValue(-0.5)
            registry.append((c, item))

    @staticmethod
    def _seg_hits(x1, y1, x2, y2, obstacles):
        """线段与障碍矩形相交计数（按包围盒近似）"""
        r = QRectF(min(x1, x2) - 1, min(y1, y2) - 1,
                   abs(x2 - x1) + 2, abs(y2 - y1) + 2)
        return sum(1 for o in obstacles if o.intersects(r))

    def _route_ortho_pts(self, px, pb, cx, ctop, obstacles):
        """选一条不被节点遮挡的正交路径。

        先尝试「父底→水平通道→子顶」的直连式（扫描通道高度）；
        若仍被挡（典型：网格第二行的子节点），改为侧向绕行：
        父底→侧向→纵向走廊（取障碍左右边缘外侧的空白列）→子顶上方→子顶。"""
        # ---- 直连式：扫描无遮挡的水平通道 ----
        lo, hi = pb + 8, ctop - 8
        if hi > lo:
            for i in range(11):
                y = lo + (hi - lo) * i / 10
                cost = (self._seg_hits(px, pb, px, y, obstacles)
                        + self._seg_hits(px, y, cx, y, obstacles)
                        + self._seg_hits(cx, y, cx, ctop, obstacles))
                if cost == 0:
                    return [(px, pb), (px, y), (cx, y), (cx, ctop)]
        # ---- 绕行式：沿障碍边缘寻找空白纵向走廊 ----
        y1 = pb + 12
        y2 = ctop - 6
        xlo = min(px, cx) - 420
        xhi = max(px, cx) + 420
        band = QRectF(xlo, min(y1, y2), xhi - xlo, abs(y2 - y1) + 4)
        cand = {px, cx}
        edges = set()
        for o in obstacles:
            if o.intersects(band):
                edges.add(o.left())
                edges.add(o.right())
                cand.add(o.left() - 7)
                cand.add(o.right() + 7)
        # 相邻障碍之间的缝隙中点（比贴边偏移更安全，避免擦到邻节点）
        es = sorted(edges)
        for a, b in zip(es, es[1:]):
            if b - a > 5:
                cand.add((a + b) / 2)
        zero, best = [], None
        for xc in cand:
            pts = [(px, pb), (px, y1), (xc, y1), (xc, y2),
                   (cx, y2), (cx, ctop)]
            cost = sum(self._seg_hits(pts[i][0], pts[i][1],
                                      pts[i + 1][0], pts[i + 1][1], obstacles)
                       for i in range(len(pts) - 1))
            dist = abs(xc - cx)
            if cost == 0:
                zero.append((dist, pts))
            elif (best is None or cost < best[0]
                  or (cost == best[0] and dist < best[2])):
                best = (cost, pts, dist)
        if zero:
            zero.sort(key=lambda t: t[0])
            return zero[0][1]
        if best:
            return best[1]
        mid = (pb + ctop) / 2
        return [(px, pb), (px, mid), (cx, mid), (cx, ctop)]

    def _update_tree_overlays(self):
        """收起/展开联动：树连线随子节点显隐；机构框跟随成员显隐重建"""
        for parent_node, pairs in getattr(self, '_ortho_lines', {}).items():
            for child, item in pairs:
                item.setVisible(child.isVisible() and parent_node.isVisible())
        for box, tag, members in getattr(self, '_tree_org_boxes', []):
            vis = [m for m in members if m.isVisible()]
            if not vis:
                box.setVisible(False)
                tag.setVisible(False)
                continue
            rect = vis[0].sceneBoundingRect()
            for m in vis[1:]:
                rect = rect.united(m.sceneBoundingRect())
            rect = rect.adjusted(-14, -22, 14, 10)
            box.setRect(rect)
            box.setVisible(True)
            tag.setPos(rect.left() + 2, rect.top() - 18)
            tag.setVisible(True)

    def _style_tree_org_box(self, box, entered):
        """机构框悬浮态：加深描边与填充"""
        box.setPen(self._org_pen(entered))
        box.setBrush(QBrush(self._org_fill(entered)))

    def _set_node_accent(self, item, action):
        """文本模式右键强调色：写回 current_structure 节点并刷新预览"""
        nid = getattr(item, 'nid', None)
        nodes = (self.current_structure or {}).get('nodes') or {}
        if not nid or nid not in nodes:
            return
        if action == 'set':
            color = QColorDialog.getColor(QColor('#FFD700'), self, _tr("faction_select_accent_color"))
            if not color.isValid():
                return
            nodes[nid]['accent_color'] = color.name()
        else:
            nodes[nid].pop('accent_color', None)
        self._dirty = True
        self._render_tree_preview()

    # ---------- 机构可视化 ----------

    def _org_pen(self, hovered):
        c = QColor(self._tc('accent_color', '#0078D4'))
        c.setAlpha(180 if hovered else 80)
        pen = QPen(c, 1.4 if hovered else 1.0)
        pen.setStyle(Qt.SolidLine if hovered else Qt.DashLine)
        return pen

    def _org_fill(self, hovered):
        c = QColor(self._tc('accent_color', '#0078D4'))
        c.setAlpha(30 if hovered else 10)
        return c

    def _build_org_overlays(self, data, member_node_by_name, org_positions, accent):
        """机构可视化：
        - 被管理者：淡雅半透明分组框（机构名在框外上方）
        - 管理者：底部蓝点，默认隐藏，悬浮框或人物时显示
        - 连线：每个所属职位只拉一根线，直接连到框顶
        """
        managed_names, manager_names = {}, {}
        for e in data:
            sub = e.get('subordinate') or {}
            if not sub.get('name'):
                continue
            bucket = managed_names if sub.get('type') == '被管理者' else manager_names
            bucket.setdefault(sub['name'], []).append(e['name'])

        for org_name in list(managed_names) + [n for n in manager_names if n not in managed_names]:
            rec = {
                'name': org_name,
                'members': [member_node_by_name[n] for n in managed_names.get(org_name, [])
                            if n in member_node_by_name],
                'managers': [member_node_by_name[n] for n in manager_names.get(org_name, [])
                             if n in member_node_by_name],
                'positions': list(org_positions.get(org_name, [])),
                'box': None,
                'tag': None,
                'dots': [],
                'lines': [],
                'hover': False,
            }

            if rec['members']:
                box = OrgBoxItem(QRectF(), self._org_pen(False),
                                 QBrush(self._org_fill(False)),
                                 lambda entered, n=org_name: self._set_org_hover(n, entered))
                self._preview_scene.addItem(box)
                rec['box'] = box

                tag = QGraphicsTextItem(_tr("faction_org_tag").format(name=org_name))
                tag.setFont(QFont('Microsoft YaHei', 8))
                tag.setDefaultTextColor(QColor(self._tc('text_secondary', '#6C757D')))
                tag.setZValue(1)
                self._preview_scene.addItem(tag)
                rec['tag'] = tag

                for _p in rec['positions']:
                    line = QGraphicsPathItem()
                    line.setPen(QPen(QColor(self._tc('accent_color', '#0078D4')), 1.1))
                    line.setZValue(-0.5)
                    self._preview_scene.addItem(line)
                    rec['lines'].append(line)

            for mnode in rec['managers']:
                dot = QGraphicsEllipseItem()
                dot.setBrush(QBrush(accent))
                dot.setPen(QPen(accent))
                dot.setZValue(2)
                dot.setVisible(False)
                dot.setToolTip(_tr("faction_manager_dot_tooltip").format(org=org_name))
                self._preview_scene.addItem(dot)
                rec['dots'].append((dot, mnode))
                org_tip = _tr("faction_manager_org_tooltip").format(org=org_name)
                mnode.setToolTip((mnode.toolTip() + "\n" + org_tip).strip())

            self._org_records.append(rec)

        self._update_org_visuals()

    def _update_org_visuals(self):
        """按节点当前显隐重算机构框/标签/连线/蓝点"""
        if not hasattr(self, '_org_records'):
            return
        secondary = QColor(self._tc('text_secondary', '#6C757D'))
        for rec in self._org_records:
            if rec['box'] is None:
                # 只有管理者的机构：不画框，只保留悬浮蓝点
                for dot, node in rec['dots']:
                    vis = rec['hover'] and node.isVisible()
                    if vis:
                        self._place_dot(dot, node)
                    dot.setVisible(vis)
                continue

            vis_nodes = [n for n in rec['members'] if n.isVisible()]
            if not vis_nodes:
                rec['box'].setVisible(False)
                rec['tag'].setVisible(False)
                for line in rec['lines']:
                    line.setVisible(False)
                for dot, node in rec['dots']:
                    dot.setVisible(False)
                continue

            rect = vis_nodes[0].sceneBoundingRect()
            for n in vis_nodes[1:]:
                rect = rect.united(n.sceneBoundingRect())
            # 框更宽松；上方留出机构名与连线空间
            rect = rect.adjusted(-24, -36, 24, 16)

            rec['box'].setRect(rect)
            rec['box'].setPen(self._org_pen(rec['hover']))
            rec['box'].setBrush(QBrush(self._org_fill(rec['hover'])))
            rec['box'].setVisible(True)

            rec['tag'].setPlainText(_tr("faction_org_tag").format(name=rec['name']))
            rec['tag'].setDefaultTextColor(secondary)
            rec['tag'].setPos(rect.left() + 2, rect.top() - 19)
            rec['tag'].setVisible(True)

            # 每个所属职位一根线，接到框顶（框隐藏时线也隐藏）
            for line, pos_node in zip(rec['lines'], rec['positions']):
                if not pos_node.isVisible():
                    line.setVisible(False)
                    continue
                pb = pos_node.sceneBoundingRect()
                x = min(max(pb.center().x(), rect.left() + 20), rect.right() - 20)
                y1, y2 = pb.bottom(), rect.top()
                mid = (y1 + y2) / 2
                pts = [(pb.center().x(), y1), (pb.center().x(), mid),
                       (x, mid), (x, y2)]
                line.setPath(_rounded_polyline(pts))
                line.setVisible(True)

            for dot, node in rec['dots']:
                vis = rec['hover'] and node.isVisible()
                if vis:
                    self._place_dot(dot, node)
                dot.setVisible(vis)

    def _place_dot(self, dot, node):
        r = node.sceneBoundingRect()
        dot.setRect(r.center().x() - 5, r.bottom() + 3, 10, 10)

    def _set_org_hover(self, org_name, entered):
        for rec in self._org_records:
            if rec['name'] == org_name:
                rec['hover'] = entered
        self._update_org_visuals()

    def _on_node_hover(self, node, entered):
        org = getattr(node, '_org_for_hover', None)
        if org:
            self._set_org_hover(org, entered)

    def _update_stats(self):
        data = self._collect_card_data()
        n = len(data)
        levels = {}
        positions = set()
        for e in data:
            lv = e['sequence']
            levels[lv] = levels.get(lv, 0) + 1
            positions.add((lv, e['position']))
        with_sub = sum(1 for e in data if e.get('subordinate'))
        # 分类展示：按层级分布逐行
        dist = ' | '.join(
            _tr("faction_level_dist_item").format(level=lv, count=levels[lv]) for lv in sorted(levels.keys())
        ) or '—'
        self._stats_label.setText(
            f"{_tr('members')}: {n} | {_tr('levels')}: {len(levels)} | {_tr('positions')}: {len(positions)} | "
            f"{_tr('with_sub')}: {with_sub}\n"
            f"{_tr('faction_level_dist').format(dist=dist)}"
        )

    def _collect_card_data(self):
        data = []
        for member_name, card in self._member_cards.items():
            seq = card['seq'].currentData()
            if seq is None:
                try:
                    txt = card['seq'].currentText().strip()
                    seq = int(''.join(c for c in txt if c.isdigit()))
                except Exception:
                    seq = 1
            gender = self._gender_map.get(member_name, 'unknown')
            d = {
                'name': member_name,
                'sequence': int(seq) if seq else 1,
                'position': card['position'].currentText().strip(),
                'function': card['function'].toPlainText().strip(),
                'subordinate': None,
                'gender_tag': _gender_tag(gender)
            }
            st = card['sub_type'].currentText()
            sn = card['sub_name'].text().strip()
            if st != _tr("none") and sn:
                d['subordinate'] = {'type': st, 'name': sn}
            data.append(d)
        return sorted(data, key=lambda x: (x['sequence'], x['position']))

    # ============================================================
    # 保存与验证
    # ============================================================

    def _validate_and_save(self):
        data = self._collect_card_data()
        # 必填校验：职位
        missing = [d['name'] for d in data if not d['position']]
        if missing:
            self._show_status(_tr("faction_validate_failed").format(names=', '.join(missing)), 'error')
            return
        if not data:
            reply = QMessageBox.question(
                self, _tr("confirm"), _tr("confirm_save_empty"),
                QMessageBox.Yes | QMessageBox.No
            )
            if reply != QMessageBox.Yes:
                return

        # ---- v2 写回：卡片改动更新节点 holder/members，树结构/authority/cross_links/rules 保留 ----
        nodes = self.current_structure.get('nodes', {})
        by_title = {}
        for nid, n in nodes.items():
            if n.get('kind') in ('office', 'body'):
                by_title.setdefault(n.get('name', ''), nid)
        for nid, n in nodes.items():
            if n.get('kind') == 'office':
                n['holder'] = None
            elif n.get('kind') == 'body':
                n['members'] = []
        for entry in data:
            nid = by_title.get(entry['position'])
            if nid and nodes[nid].get('kind') == 'body':
                nodes[nid].setdefault('members', []).append(entry['name'])
            elif nid:
                if not nodes[nid].get('holder'):
                    nodes[nid]['holder'] = entry['name']
                # 单数职位已有人：忽略多余指派（cardinality=single 约束）
            else:
                new_id = f"office_new_{len(nodes)}"
                nodes[new_id] = {'kind': 'office', 'name': entry['position'],
                                 'cardinality': 'single', 'holder': entry['name'],
                                 'parent': self.current_structure.get('root'),
                                 'children': []}
                r = self.current_structure.get('root')
                if r in nodes:
                    nodes[r].setdefault('children', []).append(new_id)
                by_title[entry['position']] = new_id
        # 旧 roles 视图退役
        self.current_structure.pop('roles', None)
        self.current_structure.pop('template', None)

        success = faction_service.save_structure(
            self.faction_name, self.current_structure
        )
        if success:
            logger.info(f"架构保存成功: {self.faction_name}")
            self.saved.emit(self.faction_name, self.current_structure)
            self._show_status(_tr("faction_save_success"), 'success')
            self.accept()
        else:
            self._show_status(_tr("faction_save_failed_hint"), 'error')
            QMessageBox.critical(self, _tr("error"), _tr("save_failed"))

    def _reset_to_original(self):
        reply = QMessageBox.question(
            self, _tr("confirm_reset"),
            _tr("confirm_reset_msg"),
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        self._push_undo_snapshot()
        self.current_structure = copy.deepcopy(self.original_structure) if self.original_structure else {
            'schema': 'faction_structure/v2', 'faction': self.faction_name,
            'root': 'clan_root', 'nodes': {}, 'cross_links': [], 'rules': [],
            'metadata': {}
        }
        self._v2_seed_roles = self._derive_roles_view(self.current_structure)
        self._populate_member_list()
        self._queue_list.clear()
        self._populate_from_structure()
        self._refresh_preview()
        self._update_stats()
        self._mark_clean()
        self._show_status(_tr("faction_reset_done"), 'success')

    def _save_as_template(self):
        data = self._collect_card_data()
        if not data:
            QMessageBox.warning(self, _tr("prompt"), _tr("no_data_to_save"))
            return
        tid, ok = QLineEdit.getText(self, _tr("template_id"), _tr("template_id_prompt"))
        if not ok or not tid.strip():
            return
        tname, ok = QLineEdit.getText(self, _tr("template_name"), _tr("template_name_prompt"))
        if not ok or not tname.strip():
            return

        levels = []
        seen = set()
        for e in data:
            pos = e['position']
            if pos not in seen:
                seen.add(pos)
                levels.append({
                    'id': f"{tid}_{len(levels)}",
                    'label': pos,
                    'level': e['sequence'] - 1
                })

        templates = faction_service.load_templates()
        templates[tid] = {
            'id': tid, 'name': tname, 'name_en': tname,
            'supports_genealogy': False, 'levels': levels
        }
        if faction_service.save_templates(templates):
            QMessageBox.information(self, _tr("success"), f"{_tr('template_saved')}: '{tname}'")
        else:
            QMessageBox.critical(self, _tr("error"), _tr("template_save_failed"))

    def _import_from_template(self):
        templates = faction_service.load_templates()
        if not templates:
            QMessageBox.information(self, _tr("prompt"), _tr("no_templates_available"))
            return
        names = [f"{t.get('name', tid)} ({tid})" for tid, t in templates.items()]
        choice, ok = QLineEdit.getChooseItem(self, _tr("select_template"), _tr("select_template_prompt"), names)
        if not ok or not choice:
            return
        idx = names.index(choice)
        tid = list(templates.keys())[idx]
        tdata = templates[tid]

        self._push_undo_snapshot()
        # v2：模板 levels 展开为 root 下的 office 节点（holder 留空占位）
        nodes = self.current_structure.setdefault('nodes', {})
        root = self.current_structure.get('root') or 'clan_root'
        if root not in nodes:
            nodes[root] = {'kind': 'faction', 'name': self.faction_name,
                           'parent': None, 'children': []}
            self.current_structure['root'] = root
        self.current_structure.setdefault('cross_links', [])
        self.current_structure.setdefault('rules', [])
        levels = tdata.get('levels', [])
        for i, lv in enumerate(levels):
            nid = f"office_tpl_{len(nodes)}"
            nodes[nid] = {'kind': 'office', 'name': lv.get('label', ''),
                          'cardinality': 'single', 'holder': None,
                          'parent': root, 'children': []}
            nodes[root].setdefault('children', []).append(nid)
        self._v2_seed_roles = self._derive_roles_view(self.current_structure)
        self._populate_member_list()
        self._queue_list.clear()
        self._rebuild_center_cards()
        self._refresh_preview()
        self._update_stats()
        self._mark_clean()
        self._show_status(_tr("faction_template_imported").format(name=tdata.get('name', tid)), 'success')

    def _save_window_size(self):
        if not _HAS_CONFIG:
            return
        try:
            size = self.size()
            ConfigManager.set('UI', 'faction_editor_width', str(size.width()))
            ConfigManager.set('UI', 'faction_editor_height', str(size.height()))
        except Exception:
            pass

    def reject(self):
        self._save_window_size()
        super().reject()

    def closeEvent(self, event):
        self._save_window_size()
        super().closeEvent(event)

