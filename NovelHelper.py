"""
NovelHelper 主应用程序启动入口
基于 qfluentwidgets / qframelesswindow 实现亚克力窗口

启动引导说明：
包内模块一律使用相对导入，入口脚本在运行时把"本脚本所在目录"
注册为一个 Python 包（包名取自目录名，通常为 NovelHelper），
因此程序不依赖 sys.path 中父目录的存在、也不依赖目录名的大小写，
移动或重命名项目目录均可直接运行。
"""
import importlib.util
import logging
import os
import sys
import types
from datetime import datetime

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

_package_name = None  # 由 bootstrap_package() 设置


def bootstrap_package():
    """将脚本所在目录注册为包，返回包名。

    优先通过目录内 __init__.py 以正式 package 方式注册；
    若 __init__.py 缺失则回退为命名空间式 ModuleType 注册。
    """
    global _package_name
    # PyInstaller 打包运行：模块已按固定包名 NovelHelper 冻结，直接复用
    if getattr(sys, 'frozen', False):
        _package_name = 'NovelHelper'
        return _package_name

    _script_dir = os.path.dirname(os.path.abspath(__file__))
    _package_name = os.path.basename(_script_dir) or 'NovelHelper'

    _init_file = os.path.join(_script_dir, '__init__.py')
    if os.path.isfile(_init_file):
        spec = importlib.util.spec_from_file_location(
            _package_name,
            _init_file,
            submodule_search_locations=[_script_dir],
        )
        package = importlib.util.module_from_spec(spec)
        sys.modules[_package_name] = package
        spec.loader.exec_module(package)
    else:
        package = types.ModuleType(_package_name)
        package.__path__ = [_script_dir]
        package.__package__ = _package_name
        sys.modules[_package_name] = package

    if _script_dir not in sys.path:
        sys.path.insert(0, _script_dir)
    os.chdir(_script_dir)
    return _package_name


def init_logging():
    from importlib import import_module
    log_manager = import_module(f'{_package_name}.core.log_manager')
    log_manager.setup_logging(
        log_name=f"NovelHelper_{datetime.now().strftime('%Y%m%d')}",
        max_bytes=5 * 1024 * 1024,
        backup_count=10
    )


def install_excepthook():
    """全局异常钩子：Qt 信号槽内的未捕获异常默认只打印到 stderr，
    挂上钩子后同时写入应用日志，便于事后排查。"""
    import traceback

    def _hook(exc_type, exc_value, exc_tb):
        logger = logging.getLogger('uncaught')
        logger.error(
            "未捕获异常:\n" + ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
        )
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName("NovelHelper")
    app.setOrganizationName("NovelHelper")

    try:
        bootstrap_package()
    except Exception as e:  # 引导失败时尚无项目日志，退化为 stderr 输出
        print(f"包引导失败: {e}", file=sys.stderr)
        return 1

    init_logging()
    install_excepthook()
    logger = logging.getLogger(__name__)
    logger.info("=" * 60)
    logger.info("NovelHelper 启动中...")

    try:
        from importlib import import_module

        from qfluentwidgets import setTheme, Theme

        config_module = import_module(f'{_package_name}.core.config_manager')
        ConfigManager = config_module.ConfigManager
        theme_module = import_module(f'{_package_name}.core.theme_manager')
        theme_manager = theme_module.theme_manager

        theme_name = ConfigManager.get('UI', 'theme', fallback='fluent')
        normalized = theme_module.normalize_theme_name(theme_name)
        if normalized != theme_name:
            # 历史主题名迁移（matrix → navy）
            ConfigManager.set('UI', 'theme', normalized)
        theme_manager.set_theme(normalized)
        setTheme(Theme.DARK if theme_manager.is_dark else Theme.LIGHT)

        main_window_module = import_module(f'{_package_name}.main_window')
        MainWindow = main_window_module.NovelHelper
        window = MainWindow()
        window.show()

        logger.info("NovelHelper 启动成功！")
        return app.exec_()

    except Exception as e:
        logger.critical(f"启动失败: {str(e)}", exc_info=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
