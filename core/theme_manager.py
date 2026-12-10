"""
主题管理器
从 themes/*.json 加载主题定义，支持热添加新风格
只需在 themes/ 目录放入 JSON 文件即可注册新主题
"""
import os
import json
import logging
import weakref
from PyQt5.QtGui import QColor
from typing import Dict, Any, Optional

from .file_manager import get_resource_dir
from .theme_tokens import DEFAULT_THEME_TOKENS

# 旧/别名键 → 主题实际键名。集中在读取入口归一，避免各处写错键名后
# 静默回落到硬编码色（典型：暗色主题下 input_bg 回落成纯白）。
_TOKEN_ALIASES = {
    'warning_color': 'warn_color',
    'warn': 'warn_color',
    'input_bg': 'input_bg_color',
    'text_color': 'fg_color',
    'border': 'border_color',
}

logger = logging.getLogger(__name__)

_THEMES_DIR = os.path.join(get_resource_dir(), 'themes')

# 旧主题名 → 当前主题名（配置里可能仍存着历史值）
LEGACY_THEME_ALIASES = {'matrix': 'navy'}


def normalize_theme_name(name: str) -> str:
    """把历史主题名映射到现行主题名。"""
    return LEGACY_THEME_ALIASES.get(name, name)


def _luminance(hex_color: str) -> float:
    h = (hex_color or '').lstrip('#')
    if len(h) != 6:
        return 1.0
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return 1.0
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def _load_theme_from_json(path: str) -> Optional[dict]:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if 'name' in data:
            return data
    except Exception as e:
        logger.warning(f"加载主题失败: {path} — {e}")
    return None


def _discover_themes() -> Dict[str, dict]:
    themes = {}
    if not os.path.isdir(_THEMES_DIR):
        return themes
    for fname in os.listdir(_THEMES_DIR):
        if fname.endswith('.json'):
            path = os.path.join(_THEMES_DIR, fname)
            theme = _load_theme_from_json(path)
            if theme:
                themes[theme['name']] = theme
    return themes


_ALL_THEMES = _discover_themes()
if not _ALL_THEMES:
    _ALL_THEMES['fluent'] = {'name': 'fluent', 'display_name': 'Fluent (fallback)'}
logger.info(f"已发现 {len(_ALL_THEMES)} 个主题: {list(_ALL_THEMES.keys())}")


class ThemeManager:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._current = 'fluent'
            cls._instance._runtime = {}
            # 控件样式绑定注册表：[(widget弱引用, 样式构建器)]
            # builder() 每次实时读取当前主题 token 并返回 QSS 字符串
            cls._instance._style_bindings = []
            # 主题切换回调：[(弱引用, callback)]，供自绘控件/富文本视图重取色
            cls._instance._theme_listeners = []
        return cls._instance

    # ── 主题切换广播 ──
    def add_theme_listener(self, callback):
        """注册主题切换回调（弱引用，控件销毁后自动失效）。

        注册者需自行处理"重取颜色 + 失效缓存"，
        例如画布 apply_theme()、富文本视图重新渲染。
        """
        try:
            ref = weakref.WeakMethod(callback)
        except TypeError:
            ref = weakref.ref(callback)
        self._theme_listeners.append(ref)

    def notify_theme_changed(self):
        """通知所有订阅者主题已切换，返回成功回调数。"""
        alive = []
        called = 0
        for ref in self._theme_listeners:
            cb = ref()
            if cb is None:
                continue
            alive.append(ref)
            try:
                cb()
                called += 1
            except RuntimeError:
                # 绑定的 C++ 对象已销毁
                continue
            except Exception as e:
                logger.error(f"主题切换回调失败: {e}")
        self._theme_listeners = alive
        return called

    # ── 控件样式绑定 ──
    def bind_style(self, widget, builder):
        """注册控件样式：主题切换后 refresh_bound_styles() 会重新应用 builder()。"""
        self._style_bindings.append((weakref.ref(widget), builder))

    def refresh_bound_styles(self):
        """主题切换后重新应用所有已注册控件的样式。"""
        alive = []
        for ref, builder in self._style_bindings:
            widget = ref()
            if widget is None:
                continue
            alive.append((ref, builder))
            try:
                widget.setStyleSheet(builder())
            except RuntimeError:
                # C++ 对象已被删除（窗口关闭但 Python 引用未及时清理）
                continue
        self._style_bindings = alive

    # ── 重新发现主题（热加载） ──
    @staticmethod
    def reload_themes():
        global _ALL_THEMES
        _ALL_THEMES = _discover_themes()
        if not _ALL_THEMES:
            _ALL_THEMES['fluent'] = {'name': 'fluent', 'display_name': 'Fluent (fallback)'}
        logger.info(f"重新发现 {len(_ALL_THEMES)} 个主题")

    # ── 基本信息 ──
    @property
    def current_theme_name(self) -> str:
        return self._current

    def get_current_theme(self) -> dict:
        return _ALL_THEMES.get(self._current, _ALL_THEMES.get('fluent', {}))

    # ── 读写 ──
    def set_theme(self, theme_name: str) -> bool:
        theme_name = normalize_theme_name(theme_name)
        if theme_name in _ALL_THEMES:
            self._current = theme_name
            logger.info(f"主题切换为: {theme_name}")
            return True
        logger.warning(f"未知主题: {theme_name}，可用: {list(_ALL_THEMES.keys())}")
        return False

    @property
    def is_dark(self) -> bool:
        """主题是否为暗色。优先读 JSON 的 is_dark，缺失时按背景亮度推断。"""
        value = self._runtime.get('is_dark')
        if value is None:
            value = self.get_current_theme().get('is_dark')
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ('1', 'true', 'yes')
        return _luminance(self.get('bg_color', '#FFFFFF')) < 0.5

    def get(self, key: str, fallback: Any = None) -> Any:
        # 旧键名归一：部分调用方用的是早期命名（warning_color / input_bg /
        # text_color），若直接查不到会静默回落到硬编码色，导致与主题不符。
        key = _TOKEN_ALIASES.get(key, key)
        if key in self._runtime:
            return self._runtime[key]
        theme = self.get_current_theme()
        if key in theme:
            return theme[key]
        if key in DEFAULT_THEME_TOKENS:
            return DEFAULT_THEME_TOKENS[key]
        return fallback

    def set(self, key: str, value: Any):
        self._runtime[key] = value

    def qcolor(self, key: str, fallback: str = '#000000') -> QColor:
        return QColor(self.get(key, fallback))

    @classmethod
    def list_themes(cls) -> list:
        return [{'id': k, 'name': v['display_name']} for k, v in _ALL_THEMES.items()]

    def theme_css(self) -> str:
        """生成内联CSS字符串，用于QTextBrowser等HTML内容"""
        bg = self.get('bg_color')
        fg = self.get('fg_color')
        accent = self.get('accent_color')
        font = self.get('font_family')
        return f"body{{background-color:{bg};color:{fg};font-family:{font};}}a{{color:{accent};text-decoration:none;}}a:hover{{color:{accent};text-decoration:underline;}}"

theme_manager = ThemeManager()


def apply_dark_titlebar(widget) -> bool:
    """Windows 下按当前主题给顶层窗口标题栏着色（DWM 深色模式）。

    主窗口使用 FluentTitleBar 自绘标题栏，而 QDialog 默认走系统原生
    标题栏——暗色主题下仍是白色，视觉上被"遗漏"。此处对原生窗口
    设置 DWMWA_USE_IMMERSIVE_DARK_MODE 使其跟随主题。
    """
    import sys
    if sys.platform != 'win32':
        return False
    try:
        import ctypes
        hwnd = int(widget.winId())
        dark = ctypes.c_int(1 if theme_manager.is_dark else 0)
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE（Win10 20H1+）；19 为旧构建取值
        for attr in (20, 19):
            res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(dark), ctypes.sizeof(dark))
            if res == 0:
                return True
    except Exception as e:
        logger.debug(f"设置深色标题栏失败: {e}")
    return False
