"""
主题样式工具 — 完全通用化
所有样式函数从当前主题 JSON 读取参数，不区分特定风格
用户创建新主题只需在 themes/ 放入对应的 JSON 文件即可
"""
from ..core.theme_manager import theme_manager


def _t(key, fallback=None):
    return theme_manager.get(key, fallback)


def _is_dark():
    bg = _t('bg_color')
    r, g, b = int(bg[1:3], 16), int(bg[3:5], 16), int(bg[5:7], 16)
    return (r + g + b) < 384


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
MATRIX_GRADIENT = _t('matrix_gradient')
MATRIX_DIM = _t('matrix_dim')
RELATION_COLORS = _t('relation_colors')


# ── 通用样式函数（从当前主题 JSON 取值） ──

def button_style():
    t = theme_manager.get_current_theme()
    return f"""
    QPushButton {{
        background-color: {t.get('btn_bg_color', '#0078D4')};
        color: {'#FFFFFF' if not _is_dark() else t.get('fg_color','#00FF41')};
        border: {f"2px solid {t.get('border_color','#00AA30')}" if _is_dark() else 'none'};
        border-radius: {t.get('button_radius','6px')};
        padding: 10px 24px;
        font-weight: {'bold' if _is_dark() else '500'};
        font-family: {t.get('font_family', "'Segoe UI',sans-serif")};
        font-size: 14px;
    }}
    QPushButton:hover {{ background-color: {t.get('btn_hover_color','#106EBE')}; }}
    QPushButton:pressed {{ background-color: {t.get('btn_bg_color','#0078D4')}; }}
    """


def input_style():
    t = theme_manager.get_current_theme()
    return f"""
    QLineEdit, QTextEdit, QTextBrowser {{
        background-color: {t.get('input_bg_color','#FFFFFF')};
        color: {t.get('fg_color','#212529')};
        border: {'2px' if _is_dark() else '1px'} solid {t.get('border_color','#DEE2E6')};
        border-radius: {t.get('input_radius','6px')};
        padding: {'8px' if _is_dark() else '10px 12px'};
        font-family: {t.get('font_family', "'Segoe UI',sans-serif")};
        font-size: 14px;
    }}
    QLineEdit:focus, QTextEdit:focus {{
        border-color: {t.get('accent_color','#0078D4')};
    }}
    """


def group_box_style():
    t = theme_manager.get_current_theme()
    dark = _is_dark()
    return f"""
    QGroupBox {{
        {f"background-color: {t.get('card_bg','#FFFFFF')};" if not dark else ''}
        border: {'2px' if dark else '1px'} solid {t.get('border_color','#DEE2E6')};
        border-radius: {t.get('card_radius','12px')};
        padding: 28px 16px 16px 16px;
         {'padding-top: 20px;' if dark else ''}
        color: {t.get('accent_color' if dark else 'fg_color','#212529')};
        font-weight: {'bold' if dark else '600'};
        font-family: {t.get('font_family', "'Segoe UI',sans-serif")};
        font-size: 14px;
    }}
    QGroupBox::title {{
        subcontrol-origin: padding;
        left: {'15px' if dark else '16px'};
        top: {'4px' if dark else '8px'};
        padding: 0 8px;
        color: {t.get('accent_color' if dark else 'fg_color','#212529')};
    }}
    """


def scrollbar_qss(selector='QScrollBar'):
    """生成统一的滚动条样式（垂直 + 水平）。

    颜色全部从当前主题读取；若主题未定义 scroll_* 键，则用
    card_bg / border_color / accent_color 推导，保证新主题也能正常显示。
    """
    t = theme_manager.get_current_theme()
    dark = _is_dark()

    width = t.get('scroll_width', 12)
    radius = t.get('scroll_radius', '2px' if dark else '5px')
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
        font-size: 14px; spacing: 8px;
    }}
    QCheckBox::indicator {{
        width: 20px; height: 20px;
        border: 2px solid {t.get('accent_color','#0078D4')};
        border-radius: {'2px' if _is_dark() else '4px'};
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
        border: {'2px' if _is_dark() else '1px'} solid {t.get('border_color','#DEE2E6')};
        border-radius: {t.get('input_radius','6px')};
        padding: {'6px 12px' if _is_dark() else '8px 14px'};
        font-family: {t.get('font_family', "'Segoe UI',sans-serif")};
        font-size: 14px;
    }}
    QComboBox:hover {{ border-color: {accent}; }}
    QComboBox:focus {{ border: 2px solid {accent}; }}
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
        border-radius: 3px; min-height: 24px;
    }}
    QComboBox QAbstractItemView QScrollBar::add-line:vertical,
    QComboBox QAbstractItemView QScrollBar::sub-line:vertical {{ height: 0; }}
    QComboBox QAbstractItemView QScrollBar::add-page:vertical,
    QComboBox QAbstractItemView QScrollBar::sub-page:vertical {{ background: transparent; }}
    """


def tab_style():
    t = theme_manager.get_current_theme()
    dark = _is_dark()
    return f"""
    QTabWidget::pane {{
        {f"border: 2px solid {t.get('border_color','#00AA30')};" if dark else 'border: none;'}
        background-color: transparent;
    }}
    QTabBar::tab {{
        color: {t.get('fg_color','#212529')};
        font-weight: {'bold' if dark else '500'};
        border-bottom: 2px solid transparent;
        padding: 8px 16px;
        margin-right: 4px;
        {f"border: 2px solid {t.get('border_color','#00AA30')}; border-bottom: none;" if dark else ''}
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
    dark = _is_dark()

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

    /* ===== 标签页样式 ===== */
    {tab_style()}

    /* ===== 进度条样式 ===== */
    QProgressBar {{
        background-color: {t.get('input_bg_color', '#FFFFFF')};
        border: {'2px' if dark else '1px'} solid {t.get('border_color', '#DEE2E6')};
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
        background-color: {t.get('accent_color', '#0078D4')}30;
        color: {t.get('accent_color', '#0078D4')};
    }}

    /* ===== 对话框样式（统一弹窗背景跟随主题）===== */
    QDialog {{
        background-color: {t.get('bg_color', '#F8F9FA')};
        color: {t.get('fg_color', '#212529')};
    }}

    /* ===== 滚动区域容器（统一内容区背景）===== */
    QScrollArea {{
        background-color: {t.get('bg_color', '#F8F9FA')};
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: transparent;
    }}

    /* ===== 底部操作栏样式 ===== */
    #bottomBar {{
        background-color: {t.get('card_bg', '#FFFFFF')};
        border-top: 1px solid {t.get('border_color', '#DEE2E6')};
    }}
    #saveExitBtn {{
        padding: 4px 16px;
        font-size: 13px;
        min-width: 100px;
    }}
    """

    app.setStyleSheet(stylesheet)
    logger_info = __import__('logging').getLogger(__name__)
    logger_info.info(f"已应用全局样式表 - 当前主题: {theme_manager.current_theme_name}")
