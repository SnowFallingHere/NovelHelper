"""神经图布局与显示偏好的持久化。

将 ConfigManager 的读写从 UI 组件中抽出，UI 只依赖本模块的接口。
"""

from .config_manager import ConfigManager


class GraphStore:
    def get_node_position(self, name):
        return None

    def set_node_position(self, name, x, y):
        pass

    def clear_node_positions(self):
        pass

    def get_overlay_position(self):
        return 'bottom-right'

    def set_overlay_position(self, pos):
        pass

    def get_legend_settings(self):
        return {
            'visible': True,
            'font': 'Microsoft YaHei',
            'font_size': 16,
        }


class MemoryGraphStore(GraphStore):
    """进程内存储，供独立使用或测试。"""

    def __init__(self):
        self._positions = {}
        self._overlay_position = 'bottom-right'

    def get_node_position(self, name):
        value = self._positions.get(name)
        return tuple(value) if value else None

    def set_node_position(self, name, x, y):
        self._positions[name] = (x, y)

    def clear_node_positions(self):
        self._positions.clear()

    def get_overlay_position(self):
        return self._overlay_position

    def set_overlay_position(self, pos):
        self._overlay_position = pos


class ConfigGraphStore(GraphStore):
    """基于 NovelHelper.ini 的持久化实现。"""

    def get_node_position(self, name):
        pos_str = ConfigManager.get('Graph', f'node_pos_{name}', fallback=None)
        if not pos_str:
            return None
        try:
            x_str, y_str = pos_str.split(',')
            return float(x_str), float(y_str)
        except (ValueError, AttributeError):
            return None

    def set_node_position(self, name, x, y):
        ConfigManager.set('Graph', f'node_pos_{name}', f"{x:.1f},{y:.1f}")

    def clear_node_positions(self):
        config = ConfigManager.load_config()
        if not config.has_section('Graph'):
            return
        for key in list(config.options('Graph')):
            if key.startswith('node_pos_'):
                ConfigManager.remove_option('Graph', key)

    def get_overlay_position(self):
        return ConfigManager.get('UI', 'overlay_position', fallback='bottom-right')

    def set_overlay_position(self, pos):
        ConfigManager.set('UI', 'overlay_position', pos)

    def get_legend_settings(self):
        return {
            'visible': ConfigManager.get_int('UI', 'legend_visible', fallback=1) == 1,
            'font': ConfigManager.get('UI', 'legend_font', fallback='Microsoft YaHei'),
            'font_size': ConfigManager.get_int('UI', 'legend_font_size', fallback=16),
        }
