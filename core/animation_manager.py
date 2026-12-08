"""
动效管理系统
提供悬停弹跳反馈与悬浮阴影。
"""
import logging
from PyQt5.QtWidgets import QGraphicsDropShadowEffect
from PyQt5.QtCore import QPropertyAnimation, QEasingCurve
from PyQt5.QtGui import QColor

from ..core.config_manager import ConfigManager

logger = logging.getLogger(__name__)


class AnimationConfig:
    """动效配置"""

    EASE_OUT_BOUNCE = QEasingCurve.OutBack
    EASE_OUT_CUBIC = QEasingCurve.OutCubic

    # 悬停弹跳
    HOVER_SCALE = 1.05
    HOVER_DURATION = 200
    HOVER_RETURN_DURATION = 150


def is_animation_enabled() -> bool:
    """检查动效是否开启"""
    return ConfigManager.get_int('UI', 'enable_animations', fallback=1) == 1


class HoverBounceEffect:
    """鼠标悬停弹跳效果
    使用说明：
        btn = QPushButton(...)
        HoverBounceEffect.apply(btn)
    """

    @staticmethod
    def apply(widget):
        """为控件添加悬停弹跳效果"""
        if not is_animation_enabled():
            return

        def on_enter(event):
            if not widget.isEnabled():
                return
            shadow = QGraphicsDropShadowEffect(widget)
            shadow.setBlurRadius(20)
            shadow.setColor(QColor(0, 0, 0, 60))
            shadow.setOffset(0, 4)
            widget.setGraphicsEffect(shadow)
            event.accept()

        def on_leave(event):
            widget.setGraphicsEffect(None)
            event.accept()

        widget.enterEvent = on_enter
        widget.leaveEvent = on_leave

    @staticmethod
    def apply_with_scale(widget, scale=1.05):
        """悬浮时缩放 + 阴影"""
        if not is_animation_enabled():
            return

        orig_geo = None

        def on_enter(event):
            nonlocal orig_geo
            if not widget.isEnabled():
                return
            orig_geo = widget.geometry()

            w, h = orig_geo.width(), orig_geo.height()
            new_w, new_h = int(w * scale), int(h * scale)
            dx, dy = (new_w - w) // 2, (new_h - h) // 2

            anim = QPropertyAnimation(widget, b"geometry")
            anim.setEndValue(orig_geo.adjusted(-dx, -dy, dx, dy))
            anim.setDuration(AnimationConfig.HOVER_DURATION)
            anim.setEasingCurve(AnimationConfig.EASE_OUT_BOUNCE)
            anim.start()

            shadow = QGraphicsDropShadowEffect(widget)
            shadow.setBlurRadius(25)
            shadow.setColor(QColor(0, 0, 0, 80))
            shadow.setOffset(0, 6)
            widget.setGraphicsEffect(shadow)

            event.accept()

        def on_leave(event):
            if orig_geo:
                anim = QPropertyAnimation(widget, b"geometry")
                anim.setEndValue(orig_geo)
                anim.setDuration(AnimationConfig.HOVER_RETURN_DURATION)
                anim.setEasingCurve(AnimationConfig.EASE_OUT_CUBIC)
                anim.start()

            widget.setGraphicsEffect(None)
            event.accept()

        widget.enterEvent = on_enter
        widget.leaveEvent = on_leave
