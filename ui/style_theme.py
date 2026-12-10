"""
主题样式工具 — 完全通用化
所有样式函数从当前主题 JSON 读取参数，不区分特定风格
用户创建新主题只需在 themes/ 放入对应的 JSON 文件即可
"""
from ..core.theme_manager import theme_manager
from .style_spec import TYPE_BASE, RADIUS_CTRL, RADIUS_CARD


def _t(key, fallback=None):
    return theme_manager.get(key, fallback)


def _is_dark():
    """当前是否暗色主题（由主题 token 决定，而非猜测）。"""
    return theme_manager.is_dark


def _border_width():
    return theme_manager.get('border_width', '1px')


def _base_font():
    """正文基准字号：跟随 UI 配置 base_font_size（默认 14），全站唯一入口。"""
    try:
        from ..core.config_manager import ConfigManager
        return int(ConfigManager.get('UI', 'base_font_size', fallback=TYPE_BASE))
    except Exception:
        return TYPE_BASE


def _radius(token, fallback_px):
    """主题圆角 token；缺失时回落到样式规格阶，避免出现规格外取值。"""
    return theme_manager.get(token) or f'{fallback_px}px'


def _title_font():
    """页面主标题字号：跟随 UI 配置 base_title_size（默认 16）。"""
    try:
        from ..core.config_manager import ConfigManager
        return int(ConfigManager.get('UI', 'base_title_size', fallback=16))
    except Exception:
        return 16


def page_title_qss():
    """页面主标题统一样式：强调色 + 配置字号 + 加粗。

    所有标签页标题必须走这里，避免各页自写一套字号/颜色。
    """
    accent = theme_manager.get('accent_color', '#0078D4')
    return (f"QLabel {{ color: {accent}; font-size: {_title_font()}px;"
            f" font-weight: bold; }}")


def repolish_all(app=None):
    """遍历全部控件重新 polish，让属性选择器/全局 QSS 立即生效。

    主题切换时作为兜底闸门：不依赖控件创建顺序与是否单独注册。
    返回处理的控件数量。
    """
    from PyQt5.QtWidgets import QApplication

    app = app or QApplication.instance()
    if app is None:
        return 0
    count = 0
    for widget in app.allWidgets():
        try:
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()
            count += 1
        except RuntimeError:
            # C++ 对象已销毁
            continue
    return count


def _hex_to_rgb(hex_color, default=(0, 0, 0)):
    h = (hex_color or '').lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    if len(h) != 6:
        return default
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return default


def _mix_hex(base, top, alpha):
    """把 top 按 alpha 混到 base 上，返回实色。

    QSS 里半透明叠加会透出父控件，颜色不可控；先算成实色更稳定。
    """
    br, bg, bb = _hex_to_rgb(base, (255, 255, 255))
    tr, tg, tb = _hex_to_rgb(top, (0, 0, 0))
    r = int(round(tr * alpha + br * (1 - alpha)))
    g = int(round(tg * alpha + bg * (1 - alpha)))
    b = int(round(tb * alpha + bb * (1 - alpha)))
    return '#%02X%02X%02X' % (min(255, r), min(255, g), min(255, b))


def _on_color(hex_color):
    """实色底上的文字色：亮底用深色字，暗底用浅色字。"""
    r, g, b = _hex_to_rgb(hex_color, (255, 255, 255))
    return '#0B1220' if (0.299 * r + 0.587 * g + 0.114 * b) / 255.0 > 0.62 else '#FFFFFF'


def _qss_rgba(hex_color, alpha):
    """#RRGGBB + alpha → QSS 可用的 rgba() 字符串。

    Qt QSS 不支持 #RRGGBBAA 八位写法（会被解析成 alpha 在前的怪色），
    必须转成 rgba(r,g,b,a)。
    """
    h = (hex_color or '').lstrip('#')
    if len(h) != 6:
        return hex_color or '#888888'
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return hex_color
    return f"rgba({r},{g},{b},{alpha})"


# ── 全局变量（向后兼容） ──
BG_COLOR = _t('bg_color')
FG_COLOR = _t('fg_color')
ACCENT_COLOR = _t('accent_color')
ACCENT_DIM = _t('accent_dim')
BORDER_COLOR = _t('border_color')
ERROR_COLOR = _t('error_color')
WARN_COLOR = _t('warn_color')
CARD_BG = _t('card_bg')
CARD_BORDER = _t('card_border')
NODE_COLORS = _t('node_colors')
GRAPH_BG = _t('graph_bg')
GRAPH_GRID = _t('graph_grid')
GRAPH_ACCENT = _t('graph_accent')
RELATION_COLORS = _t('relation_colors')


# ── 语义化按钮样式（按角色，而不是按主题明暗） ──

def button_qss(kind='secondary', color=None, padding='7px 18px'):
    """返回按钮 QSS。

    kind:
      primary   主操作 —— accent 实色底 + 自动对比文字
      danger    危险操作 —— error 色实色底
      warning   警示操作 —— warn 色实色底
      ghost     轻量操作 —— 透明底 + accent 文字
      secondary 默认 —— 抬升表面 + 细边框
    """
    t = theme_manager.get_current_theme()
    accent = color or t.get('accent_color', '#0078D4')
    fg = t.get('fg_color', '#212529')
    surface = t.get('surface_raised') or t.get('card_bg', '#FFFFFF')
    border = t.get('border_color', '#DEE2E6')
    bw = _border_width()
    radius = _radius('button_radius', RADIUS_CTRL)
    ff = t.get('font_family', "'Segoe UI', sans-serif")
    alpha = float(t.get('hover_alpha', 0.08))
    disabled_fg = _qss_rgba(fg, 0.38)
    disabled_bg = _mix_hex(surface, fg, alpha * 0.4)

    if kind == 'ghost':
        return f"""
        QPushButton {{
            background-color: transparent;
            color: {accent};
            border: none;
            border-radius: {radius};
            padding: {padding};
            font-weight: 500;
            font-family: {ff};
        }}
        QPushButton:hover {{ background-color: {_qss_rgba(accent, 0.10)}; }}
        QPushButton:pressed {{ background-color: {_qss_rgba(accent, 0.18)}; }}
        QPushButton:disabled {{ color: {disabled_fg}; background-color: transparent; }}
        """

    if kind in ('primary', 'danger', 'warning'):
        base = {'primary': accent,
                'danger': t.get('error_color', '#D13438'),
                'warning': t.get('warn_color', '#FF8C00')}[kind]
        hover = _mix_hex(base, '#FFFFFF' if _is_dark() else '#000000', 0.12)
        pressed = _mix_hex(base, '#000000', 0.14)
        return f"""
        QPushButton {{
            background-color: {base};
            color: {_on_color(base)};
            border: none;
            border-radius: {radius};
            padding: {padding};
            font-weight: 600;
            font-family: {ff};
        }}
        QPushButton:hover {{ background-color: {hover}; }}
        QPushButton:pressed {{ background-color: {pressed}; }}
        QPushButton:disabled {{ background-color: {disabled_bg}; color: {disabled_fg}; }}
        """

    hover = _mix_hex(surface, fg, alpha)
    pressed = _mix_hex(surface, fg, alpha * 1.8)
    return f"""
    QPushButton {{
        background-color: {surface};
        color: {fg};
        border: {bw} solid {border};
        border-radius: {radius};
        padding: {padding};
        font-weight: 500;
        font-family: {ff};
    }}
    QPushButton:hover {{ background-color: {hover}; }}
    QPushButton:pressed {{ background-color: {pressed}; }}
    QPushButton:disabled {{ background-color: {disabled_bg}; color: {disabled_fg}; }}
    """


def menu_style():
    """统一菜单样式（全部取自主题 token）。"""
    t = theme_manager.get_current_theme()
    fg = t.get('fg_color', '#212529')
    accent = t.get('accent_color', '#0078D4')
    card_bg = t.get('card_bg', '#FFFFFF')
    border = t.get('border_color', '#DEE2E6')
    radius = t.get('widget_radius', '6px')
    ff = t.get('font_family', "'Segoe UI', sans-serif")
    return f"""
    QMenu {{
        background-color: {card_bg};
        color: {fg};
        border: 1px solid {border};
        border-radius: {radius};
        padding: 4px;
        font-family: {ff};
        font-size: 13px;
    }}
    QMenu::item {{
        padding: 7px 22px;
        border-radius: 4px;
        margin: 1px 3px;
    }}
    QMenu::item:selected {{
        background-color: {_qss_rgba(accent, 0.16)};
        color: {accent};
    }}
    QMenu::item:disabled {{
        color: {_qss_rgba(fg, 0.38)};
    }}
    QMenu::separator {{
        height: 1px;
        background-color: {border};
        margin: 5px 10px;
    }}
    """


# ── 通用样式函数（从当前主题 JSON 取值） ──

def button_style():
    """全局默认按钮样式（次要按钮语义，主操作由 widget_factory 指定）。"""
    return button_qss('secondary', padding='9px 20px')


def input_style():
    t = theme_manager.get_current_theme()
    return f"""
    QLineEdit, QTextEdit, QTextBrowser {{
        background-color: {t.get('surface_sunken') or t.get('input_bg_color','#FFFFFF')};
        color: {t.get('fg_color','#212529')};
        border: {_border_width()} solid {t.get('border_color','#DEE2E6')};
        border-radius: {_radius('input_radius', RADIUS_CTRL)};
        padding: 8px 10px;
        font-family: {t.get('font_family', "'Segoe UI',sans-serif")};
        font-size: {_base_font()}px;
    }}
    QLineEdit:focus, QTextEdit:focus {{
        border-color: {t.get('accent_color','#0078D4')};
    }}
    """


def group_box_style(color=None):
    t = theme_manager.get_current_theme()
    fg = color or t.get('fg_color', '#212529')
    return f"""
    QGroupBox {{
        background-color: {t.get('surface_raised') or t.get('card_bg','#FFFFFF')};
        border: {_border_width()} solid {t.get('border_color','#DEE2E6')};
        border-radius: {_radius('card_radius', RADIUS_CARD)};
        padding: 28px 16px 16px 16px;
        color: {fg};
        font-weight: 600;
        font-family: {t.get('font_family', "'Segoe UI',sans-serif")};
        font-size: {_base_font()}px;
    }}
    QGroupBox::title {{
        subcontrol-origin: padding;
        left: 16px;
        top: 8px;
        padding: 0 8px;
        color: {fg};
    }}
    """


def scrollbar_qss(selector='QScrollBar'):
    """生成统一的滚动条样式（垂直 + 水平）。

    颜色全部从当前主题读取；若主题未定义 scroll_* 键，则用
    card_bg / border_color / accent_color 推导，保证新主题也能正常显示。
    """
    t = theme_manager.get_current_theme()

    width = t.get('scroll_width', 12)
    radius = t.get('scroll_radius', '5px')
    track = t.get('scroll_track') or t.get('bg_color', '#F8F9FA')
    track_hover = t.get('scroll_track_hover') or track
    handle = t.get('scroll_handle') or t.get('border_color', '#DEE2E6')
    handle_hover = t.get('scroll_handle_hover') or t.get('accent_color', '#0078D4')
    handle_pressed = t.get('scroll_handle_pressed') or t.get('accent_color', '#0078D4')

    return f"""
    {selector}:vertical {{
        background-color: {track};
        width: {width}px;
        border: none;
        margin: 0px;
    }}
    {selector}:vertical:hover {{
        background-color: {track_hover};
    }}
    {selector}:horizontal {{
        background-color: {track};
        height: {width}px;
        border: none;
        margin: 0px;
    }}
    {selector}:horizontal:hover {{
        background-color: {track_hover};
    }}
    {selector}::handle:vertical {{
        background-color: {handle};
        min-height: 28px;
        border-radius: {radius};
        margin: 2px;
    }}
    {selector}::handle:vertical:hover {{
        background-color: {handle_hover};
    }}
    {selector}::handle:vertical:pressed {{
        background-color: {handle_pressed};
    }}
    {selector}::handle:horizontal {{
        background-color: {handle};
        min-width: 28px;
        border-radius: {radius};
        margin: 2px;
    }}
    {selector}::handle:horizontal:hover {{
        background-color: {handle_hover};
    }}
    {selector}::handle:horizontal:pressed {{
        background-color: {handle_pressed};
    }}
    {selector}::add-line:vertical, {selector}::sub-line:vertical {{
        height: 0px; width: 0px; border: none;
    }}
    {selector}::add-line:horizontal, {selector}::sub-line:horizontal {{
        height: 0px; width: 0px; border: none;
    }}
    {selector}::add-page:vertical, {selector}::sub-page:vertical {{
        background: none;
    }}
    {selector}::add-page:horizontal, {selector}::sub-page:horizontal {{
        background: none;
    }}
    """


def scrollbar_style():
    """全局滚动条样式（供 apply_global_stylesheet 使用）"""
    return scrollbar_qss()


def checkbox_style():
    t = theme_manager.get_current_theme()
    return f"""
    QCheckBox {{
        color: {t.get('fg_color','#212529')};
        font-family: {t.get('font_family', "'Segoe UI',sans-serif")};
        font-size: {_base_font()}px; spacing: 8px;
    }}
    QCheckBox::indicator {{
        width: 20px; height: 20px;
        border: 2px solid {t.get('accent_color','#0078D4')};
        border-radius: 4px;
    }}
    QCheckBox::indicator:checked {{ background-color: {t.get('accent_color','#0078D4')}; }}
    """


def combo_box_style():
    t = theme_manager.get_current_theme()
    fg = t.get('fg_color', '#212529')
    accent = t.get('accent_color', '#0078D4')
    return f"""
    QComboBox {{
        background-color: {t.get('input_bg_color','#FFFFFF')};
        color: {fg};
        border: {_border_width()} solid {t.get('border_color','#DEE2E6')};
        border-radius: {_radius('input_radius', RADIUS_CTRL)};
        padding: 8px 14px;
        font-family: {t.get('font_family', "'Segoe UI',sans-serif")};
        font-size: {_base_font()}px;
    }}
    QComboBox:hover {{ border-color: {accent}; }}
    QComboBox:focus {{ border-color: {accent}; }}
    QComboBox::drop-down {{ border: none; width: 26px; }}
    QComboBox::down-arrow {{
        width: 0; height: 0;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 5px solid {t.get('text_secondary','#6C757D')};
        margin-right: 10px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {t.get('card_bg','#FFFFFF')};
        color: {fg};
        border: 1px solid {t.get('border_color','#DEE2E6')};
        border-radius: 6px;
        padding: 4px;
        outline: none;
    }}
    QComboBox QAbstractItemView::item {{
        padding: 7px 12px;
        margin: 1px 3px;
        border-radius: 4px;
        color: {fg};
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {_qss_rgba(accent, 0.10)};
        color: {fg};
    }}
    QComboBox QAbstractItemView::item:selected {{
        background-color: {_qss_rgba(accent, 0.16)};
        color: {accent};
        font-weight: bold;
    }}
    QComboBox QAbstractItemView QScrollBar:vertical {{
        background: transparent; width: 6px; margin: 2px;
    }}
    QComboBox QAbstractItemView QScrollBar::handle:vertical {{
        background: {t.get('border_color','#C8C8C8')};
        border-radius: 4px; min-height: 24px;
    }}
    QComboBox QAbstractItemView QScrollBar::add-line:vertical,
    QComboBox QAbstractItemView QScrollBar::sub-line:vertical {{ height: 0; }}
    QComboBox QAbstractItemView QScrollBar::add-page:vertical,
    QComboBox QAbstractItemView QScrollBar::sub-page:vertical {{ background: transparent; }}
    """


def tab_style():
    t = theme_manager.get_current_theme()
    return f"""
    QTabWidget::pane {{
        border: none;
        background-color: transparent;
    }}
    QTabBar::tab {{
        color: {t.get('text_secondary','#6C757D')};
        font-weight: 500;
        border-bottom: 2px solid transparent;
        padding: 8px 16px;
        margin-right: 4px;
    }}
    QTabBar::tab:hover {{
        color: {t.get('fg_color','#212529')};
    }}
    QTabBar::tab:selected {{
        color: {t.get('accent_color','#0078D4')};
        border-bottom: 2px solid {t.get('accent_color','#0078D4')};
    }}
    QTabBar::tab:last {{
        margin-right: 0;
    }}
    """


def apply_global_stylesheet(app=None):
    """应用全局样式表到应用程序"""
    from PyQt5.QtWidgets import QApplication

    if app is None:
        app = QApplication.instance()
    if not app:
        return

    t = theme_manager.get_current_theme()

    stylesheet = f"""
    /* ===== 全局基础样式 ===== */
    * {{
        font-family: {t.get('font_family', "'Segoe UI', 'Microsoft YaHei UI', sans-serif")};
        outline: none;
    }}

    QMainWindow {{
        background-color: {t.get('bg_color', '#F8F9FA')};
    }}

    /* ===== 按钮样式 ===== */
    {button_style()}

    /* ===== 输入框样式 ===== */
    {input_style()}

    /* ===== 分组框样式 ===== */
    {group_box_style()}

    /* ===== 滚动条样式 ===== */
    {scrollbar_style()}

    /* ===== 复选框样式 ===== */
    {checkbox_style()}

    /* ===== 下拉框样式 ===== */
    {combo_box_style()}

    /* ===== 数字微调框样式（全局兜底，覆盖未单独着色的裸 QSpinBox） ===== */
    QSpinBox, QDoubleSpinBox {{
        background-color: {t.get('surface_sunken') or t.get('input_bg_color', '#FFFFFF')};
        color: {t.get('fg_color', '#212529')};
        border: {_border_width()} solid {t.get('border_color', '#DEE2E6')};
        border-radius: {t.get('input_radius', '6px')};
        padding: 5px 8px;
        min-height: 30px;
        selection-background-color: {_qss_rgba(t.get('accent_color', '#0078D4'), 0.28)};
        selection-color: {t.get('fg_color', '#212529')};
    }}
    QSpinBox:focus, QDoubleSpinBox:focus {{
        border-color: {t.get('accent_color', '#0078D4')};
    }}
    QSpinBox::up-button, QSpinBox::down-button,
    QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
        background-color: transparent;
        border: none;
        width: 20px;
    }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover,
    QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
        background-color: {_qss_rgba(t.get('accent_color', '#0078D4'), 0.12)};
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        width: 0; height: 0;
        border-left: 3px solid transparent;
        border-right: 3px solid transparent;
        border-bottom: 4px solid {t.get('text_secondary', '#6C757D')};
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        width: 0; height: 0;
        border-left: 3px solid transparent;
        border-right: 3px solid transparent;
        border-top: 4px solid {t.get('text_secondary', '#6C757D')};
    }}

    /* ===== 单选/多选按钮（全局兜底） ===== */
    QRadioButton, QCheckBox {{
        color: {t.get('fg_color', '#212529')};
        spacing: 8px;
    }}
    QRadioButton::indicator, QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        border: 2px solid {t.get('accent_color', '#0078D4')};
        border-radius: 4px;
    }}
    QRadioButton::indicator {{ border-radius: 9px; }}
    QRadioButton::indicator:checked, QCheckBox::indicator:checked {{
        background-color: {t.get('accent_color', '#0078D4')};
    }}
    QRadioButton::indicator:unchecked, QCheckBox::indicator:unchecked {{
        background-color: {t.get('surface_sunken') or t.get('input_bg_color', '#FFFFFF')};
    }}

    /* ===== 树/表格/列表控件（全局兜底，覆盖未单独着色的裸控件） ===== */
    QTreeWidget, QTreeView, QTableWidget, QTableView, QListWidget, QListView {{
        background-color: {t.get('surface_sunken') or t.get('input_bg_color', '#FFFFFF')};
        color: {t.get('fg_color', '#212529')};
        border: {_border_width()} solid {t.get('border_color', '#DEE2E6')};
        border-radius: {t.get('input_radius', '6px')};
        alternate-background-color: {t.get('surface') or t.get('bg_color', '#F8F9FA')};
        selection-background-color: {_qss_rgba(t.get('accent_color', '#0078D4'), 0.30)};
        selection-color: {t.get('fg_color', '#212529')};
        outline: none;
    }}
    QTreeWidget::item, QTreeView::item, QListView::item {{
        padding: 4px 2px;
    }}
    QTreeWidget::item:hover, QTreeView::item:hover, QListView::item:hover {{
        background-color: {_qss_rgba(t.get('accent_color', '#0078D4'), 0.10)};
    }}
    QTreeWidget::item:selected, QTreeView::item:selected,
    QListWidget::item:selected, QListView::item:selected {{
        background-color: {_qss_rgba(t.get('accent_color', '#0078D4'), 0.30)};
    }}
    QHeaderView::section {{
        background-color: {t.get('surface_raised') or t.get('card_bg', '#FFFFFF')};
        color: {t.get('fg_color', '#212529')};
        border: none;
        border-bottom: {_border_width()} solid {t.get('border_color', '#DEE2E6')};
        border-right: {_border_width()} solid {t.get('border_color', '#DEE2E6')};
        padding: 6px 10px;
        font-weight: 600;
    }}
    QTableCornerButton::section {{
        background-color: {t.get('surface_raised') or t.get('card_bg', '#FFFFFF')};
        border: none;
    }}

    /* ===== 滚动区容器透明化：露出主窗口背景，避免 scroll 内容区白块 ===== */
    QScrollArea {{
        background: transparent;
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}

    /* ===== 标签页样式 ===== */
    {tab_style()}

    /* ===== 进度条样式 ===== */
    QProgressBar {{
        background-color: {t.get('surface_sunken') or t.get('input_bg_color', '#FFFFFF')};
        border: {_border_width()} solid {t.get('border_color', '#DEE2E6')};
        border-radius: {t.get('widget_radius', '6px')};
        text-align: center;
        color: {t.get('fg_color', '#212529')};
        font-weight: bold;
    }}
    QProgressBar::chunk {{
        background-color: {t.get('accent_color', '#0078D4')};
        border-radius: {t.get('widget_radius', '6px')};
    }}

    /* ===== 标签样式 ===== */
    QLabel {{
        color: {t.get('fg_color', '#212529')};
        font-family: {t.get('font_family', "'Segoe UI', sans-serif")};
    }}

    /* ===== 分隔线样式 ===== */
    QSplitter::handle {{
        background-color: {t.get('border_color', '#DEE2E6')};
        height: 2px;
    }}

    /* ===== 工具提示样式 ===== */
    QToolTip {{
        background-color: {t.get('card_bg', '#FFFFFF')};
        color: {t.get('fg_color', '#212529')};
        border: 1px solid {t.get('border_color', '#DEE2E6')};
        padding: 6px;
        border-radius: {t.get('widget_radius', '6px')};
    }}

    /* ===== 菜单样式 ===== */
    QMenu {{
        background-color: {t.get('card_bg', '#FFFFFF')};
        color: {t.get('fg_color', '#212529')};
        border: 1px solid {t.get('border_color', '#DEE2E6')};
        border-radius: {t.get('widget_radius', '6px')};
        padding: 4px;
    }}
    QMenu::item:selected {{
        background-color: {_qss_rgba(t.get('accent_color', '#0078D4'), 0.16)};
        color: {t.get('accent_color', '#0078D4')};
    }}

    /* ===== 对话框样式（统一弹窗背景跟随主题）===== */
    QDialog {{
        background-color: {t.get('bg_color', '#F8F9FA')};
        color: {t.get('fg_color', '#212529')};
    }}
    """

    app.setStyleSheet(stylesheet)
    logger_info = __import__('logging').getLogger(__name__)
    logger_info.info(f"已应用全局样式表 - 当前主题: {theme_manager.current_theme_name}")
