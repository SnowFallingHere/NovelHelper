"""统一控件工厂：所有控件样式由主题 token 驱动，不再区分主题类型。

颜色/圆角/边框宽度全部来自 themes/*.json，
新增主题时无需修改本文件。
"""
from PyQt5.QtWidgets import (QPushButton, QLineEdit, QLabel, QGroupBox,
                             QRadioButton, QSpinBox, QComboBox, QHBoxLayout)

from ..core.theme_manager import theme_manager
from .style_theme import _qss_rgba, _mix_hex, button_qss


def _tok(key, fallback=None):
    return theme_manager.get(key, fallback)


def _font_family():
    return _tok('font_family', "'Segoe UI', 'Microsoft YaHei UI', sans-serif")


def _font_size():
    try:
        return int(_tok('base_font_size', 14))
    except (TypeError, ValueError):
        return 14


def create_button(text, color=None, on_click=None, min_height=40, min_width=None, kind='primary'):
    btn = QPushButton(text)
    btn.setMinimumHeight(min_height)
    if min_width:
        btn.setMinimumWidth(min_width)
    btn.setStyleSheet(button_qss(kind, color=color, padding='6px 18px'))
    if on_click:
        btn.clicked.connect(on_click)
    return btn


def create_input(placeholder="", min_height=42, read_only=False):
    inp = QLineEdit()
    inp.setMinimumHeight(min_height)
    inp.setReadOnly(read_only)
    if placeholder:
        inp.setPlaceholderText(placeholder)

    surface = _tok('surface_sunken') or _tok('input_bg_color', '#FFFFFF')
    fg = _tok('fg_color', '#212529')
    border = _tok('border_color', '#DEE2E6')
    accent = _tok('accent_color', '#0078D4')
    inp.setStyleSheet(f"""
        QLineEdit {{
            background-color: {surface};
            color: {fg};
            border: {_tok('border_width', '1px')} solid {border};
            border-radius: {_tok('input_radius', '6px')};
            padding: 8px 10px;
            font-family: {_font_family()};
            font-size: 14px;
            selection-background-color: {_qss_rgba(accent, 0.28)};
            selection-color: {fg};
        }}
        QLineEdit:hover {{ border-color: {_mix_hex(border, fg, 0.18)}; }}
        QLineEdit:focus {{ border-color: {accent}; }}
    """)
    return inp


def create_label(text, color=None, font_size=None, bold=False):
    if color is None:
        color = _tok('fg_color', '#212529')
    if font_size is None:
        font_size = _font_size()
    lbl = QLabel(text)
    lbl.setStyleSheet(f"""
        QLabel {{
            color: {color};
            font-size: {font_size}px;
            font-weight: {'bold' if bold else 'normal'};
            font-family: {_font_family()};
        }}
    """)
    return lbl


def create_group_box(title, color=None):
    surface = _tok('surface_raised') or _tok('card_bg', '#FFFFFF')
    fg = _tok('fg_color', '#212529')
    gb = QGroupBox(title)
    gb.setStyleSheet(f"""
        QGroupBox {{
            background-color: {surface};
            border: {_tok('border_width', '1px')} solid {_tok('border_color', '#DEE2E6')};
            border-radius: {_tok('card_radius', '12px')};
            padding: 32px 20px 20px 20px;
            color: {fg};
            font-weight: 600;
            font-family: {_font_family()};
            font-size: 14px;
        }}
        QGroupBox::title {{
            subcontrol-origin: padding;
            left: 20px;
            top: 10px;
            padding: 0 8px;
            color: {fg};
        }}
    """)
    return gb


def create_radio(text, color=None, checked=False):
    accent = color or _tok('accent_color', '#0078D4')
    rb = QRadioButton(text)
    rb.setChecked(checked)
    rb.setStyleSheet(f"""
        QRadioButton {{
            color: {_tok('fg_color', '#212529')};
            font-size: {_font_size()}px;
            spacing: 8px;
            font-family: {_font_family()};
        }}
        QRadioButton::indicator {{
            width: 18px;
            height: 18px;
            border: 2px solid {accent};
            border-radius: 9px;
        }}
        QRadioButton::indicator:checked {{ background-color: {accent}; }}
    """)
    return rb


def create_spinbox(min_val=0, max_val=9999, default=0, color=None):
    accent = color or _tok('accent_color', '#0078D4')
    surface = _tok('surface_sunken') or _tok('input_bg_color', '#FFFFFF')
    sb = QSpinBox()
    sb.setRange(min_val, max_val)
    sb.setValue(default)
    sb.setStyleSheet(f"""
        QSpinBox {{
            background-color: {surface};
            color: {_tok('fg_color', '#212529')};
            border: {_tok('border_width', '1px')} solid {_tok('border_color', '#DEE2E6')};
            border-radius: {_tok('input_radius', '6px')};
            padding: 5px 8px;
            min-height: 30px;
            font-family: {_font_family()};
            font-size: 14px;
        }}
        QSpinBox:focus {{ border-color: {accent}; }}
        QSpinBox::up-button, QSpinBox::down-button {{
            background-color: transparent;
            border: none;
            width: 20px;
        }}
        QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
            background-color: {_qss_rgba(accent, 0.12)};
        }}
    """)
    return sb


def create_combo(items=None, color=None):
    accent = color or _tok('accent_color', '#0078D4')
    fg = _tok('fg_color', '#212529')
    border = _tok('border_color', '#DEE2E6')
    surface = _tok('surface_sunken') or _tok('input_bg_color', '#FFFFFF')
    card_bg = _tok('surface_raised') or _tok('card_bg', '#FFFFFF')
    bw = _tok('border_width', '1px')
    ff = _font_family()

    cb = QComboBox()
    if items:
        cb.addItems(items)
    cb.setStyleSheet(f"""
        QComboBox {{
            background-color: {surface};
            color: {fg};
            border: {bw} solid {border};
            border-radius: {_tok('input_radius', '6px')};
            padding: 7px 12px;
            min-height: 30px;
            font-family: {ff};
            font-size: 14px;
        }}
        QComboBox:hover {{ border-color: {_mix_hex(border, fg, 0.18)}; }}
        QComboBox:focus {{ border-color: {accent}; }}
        QComboBox::drop-down {{ border: none; width: 26px; }}
        QComboBox::down-arrow {{
            width: 0; height: 0;
            border-left: 4px solid transparent;
            border-right: 4px solid transparent;
            border-top: 5px solid {_tok('text_secondary', '#6C757D')};
            margin-right: 10px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {card_bg};
            color: {fg};
            border: 1px solid {border};
            border-radius: 6px;
            padding: 4px;
            font-family: {ff};
            font-size: 14px;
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
            background: {border};
            border-radius: 3px; min-height: 24px;
        }}
        QComboBox QAbstractItemView QScrollBar::add-line:vertical,
        QComboBox QAbstractItemView QScrollBar::sub-line:vertical {{ height: 0; }}
        QComboBox QAbstractItemView QScrollBar::add-page:vertical,
        QComboBox QAbstractItemView QScrollBar::sub-page:vertical {{ background: transparent; }}
    """)
    return cb


def create_form_row(label_text, widget, label_color=None):
    layout = QHBoxLayout()
    lbl = create_label(label_text, color=label_color, bold=True)
    lbl.setMinimumWidth(100)
    layout.addWidget(lbl)
    layout.addWidget(widget)
    layout.setStretch(1, 1)
    return layout
