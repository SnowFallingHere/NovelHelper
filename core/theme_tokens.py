"""主题 token 注册表。

集中定义主题键名与缺失时的回退值，避免各 UI 模块重复写死颜色。
"""


class ThemeToken:
    """主题键名常量。"""
    BG = 'bg_color'
    FG = 'fg_color'
    BORDER = 'border_color'
    BORDER_WIDTH = 'border_width'
    ACCENT = 'accent_color'
    ACCENT_DIM = 'accent_dim'
    ON_ACCENT = 'on_accent'
    ERROR = 'error_color'
    WARN = 'warn_color'
    SUCCESS = 'success_color'
    INFO = 'info_color'
    IS_DARK = 'is_dark'
    SURFACE = 'surface'
    SURFACE_RAISED = 'surface_raised'
    SURFACE_SUNKEN = 'surface_sunken'
    HOVER_ALPHA = 'hover_alpha'
    BTN_BG = 'btn_bg_color'
    BTN_HOVER = 'btn_hover_color'
    INPUT_BG = 'input_bg_color'
    CARD_BG = 'card_bg'
    CARD_BORDER = 'card_border'
    TEXT_SECONDARY = 'text_secondary'
    HOVER_BG = 'hover_bg'
    FONT_FAMILY = 'font_family'
    TITLE_FONT_FAMILY = 'title_font_family'
    WINDOW_RADIUS = 'window_radius'
    WIDGET_RADIUS = 'widget_radius'
    CARD_RADIUS = 'card_radius'
    BUTTON_RADIUS = 'button_radius'
    INPUT_RADIUS = 'input_radius'
    SCROLL_WIDTH = 'scroll_width'
    SCROLL_RADIUS = 'scroll_radius'
    SCROLL_TRACK = 'scroll_track'
    SCROLL_TRACK_HOVER = 'scroll_track_hover'
    SCROLL_HANDLE = 'scroll_handle'
    SCROLL_HANDLE_HOVER = 'scroll_handle_hover'
    SCROLL_HANDLE_PRESSED = 'scroll_handle_pressed'
    TAB_RADIUS = 'tab_radius'
    GRAPH_BG = 'graph_bg'
    GRAPH_GRID = 'graph_grid'
    GRAPH_ACCENT = 'graph_accent'
    NODE_COLORS = 'node_colors'
    RELATION_COLORS = 'relation_colors'


DEFAULT_THEME_TOKENS = {
    ThemeToken.BG: '#F8F9FA',
    ThemeToken.FG: '#212529',
    ThemeToken.BORDER: '#DEE2E6',
    ThemeToken.BORDER_WIDTH: '1px',
    ThemeToken.ACCENT: '#0078D4',
    ThemeToken.ACCENT_DIM: 'rgba(0,120,212,0.18)',
    ThemeToken.ON_ACCENT: '#FFFFFF',
    ThemeToken.ERROR: '#D13438',
    ThemeToken.WARN: '#FF8C00',
    ThemeToken.SUCCESS: '#107C10',
    ThemeToken.INFO: '#0078D4',
    ThemeToken.IS_DARK: False,
    ThemeToken.SURFACE: '#F8F9FA',
    ThemeToken.SURFACE_RAISED: '#FFFFFF',
    ThemeToken.SURFACE_SUNKEN: '#FFFFFF',
    ThemeToken.HOVER_ALPHA: 0.08,
    ThemeToken.BTN_BG: '#0078D4',
    ThemeToken.BTN_HOVER: '#106EBE',
    ThemeToken.INPUT_BG: '#FFFFFF',
    ThemeToken.CARD_BG: '#FFFFFF',
    ThemeToken.CARD_BORDER: '#E5E5E5',
    ThemeToken.TEXT_SECONDARY: '#6C757D',
    ThemeToken.HOVER_BG: '#E8E8E8',
    ThemeToken.FONT_FAMILY: "'Segoe UI', 'Microsoft YaHei UI', 'PingFang SC', sans-serif",
    ThemeToken.TITLE_FONT_FAMILY: "'Segoe UI', 'Microsoft YaHei UI', sans-serif",
    ThemeToken.WINDOW_RADIUS: '12px',
    ThemeToken.WIDGET_RADIUS: '6px',
    ThemeToken.CARD_RADIUS: '12px',
    ThemeToken.BUTTON_RADIUS: '6px',
    ThemeToken.INPUT_RADIUS: '6px',
    ThemeToken.SCROLL_WIDTH: 12,
    ThemeToken.SCROLL_RADIUS: '5px',
    ThemeToken.SCROLL_TRACK: '#F1F3F5',
    ThemeToken.SCROLL_TRACK_HOVER: '#E9ECEF',
    ThemeToken.SCROLL_HANDLE: '#C3CEDC',
    ThemeToken.SCROLL_HANDLE_HOVER: '#A8BFD8',
    ThemeToken.SCROLL_HANDLE_PRESSED: '#0078D4',
    ThemeToken.TAB_RADIUS: '8px',
    ThemeToken.GRAPH_BG: '#F8F9FA',
    ThemeToken.GRAPH_GRID: '#E9ECEF',
    ThemeToken.GRAPH_ACCENT: '#0078D4',
    ThemeToken.NODE_COLORS: {},
    ThemeToken.RELATION_COLORS: {},
}
