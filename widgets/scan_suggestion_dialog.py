"""扫描建议弹窗：分组展示新人物、归属、职位、揭示、关系与遗忘提醒。"""

import logging

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

logger = logging.getLogger(__name__)

TYPE_META = {
    'new_character': {'label': '新人物', 'color': '#4ecdc4'},
    'reveal_merge': {'label': '身份揭示', 'color': '#ff8c42'},
    'belongs_to': {'label': '势力归属', 'color': '#9933ff'},
    'role': {'label': '职位身份', 'color': '#ffd700'},
    'relation': {'label': '人物关系', 'color': '#28A745'},
    'forgotten': {'label': '遗忘提醒', 'color': '#D13438'},
}

GROUPS = [
    ('新人物与新势力', ('new_character',)),
    ('身份揭示与别名合并', ('reveal_merge',)),
    ('势力归属与职位', ('belongs_to', 'role')),
    ('人物关系', ('relation',)),
    ('铺垫后久未出场', ('forgotten',)),
]

REL_LABELS = {
    'mentorship': '师徒',
    'family': '血缘',
    'romance': '道侣/夫妻',
    'hostility': '敌对',
    'friendship': '好友',
    'related_to': '关联',
}


class ScanSuggestionDialog(QDialog):
    """扫描建议采纳弹窗。只收集选择，不写任何文件。"""

    def __init__(self, tab, suggestions, parent=None):
        super().__init__(parent)
        self._tab = tab
        self._suggestions = [item for item in (suggestions or [])
                             if item.get('type') in TYPE_META]
        self.selected_ids = set()
        self.dismissed_ids = set()
        self.action = 'later'
        self._checks = {}
        self._dismissed_rows = set()

        self.setWindowTitle('扫描建议')
        self.setMinimumSize(760, 560)
        self.resize(920, 700)
        self._build_ui()

    # ------------------------------------------------------------------
    # 主题
    # ------------------------------------------------------------------
    def _t(self, key, fallback):
        if self._tab is not None and hasattr(self._tab, '_t'):
            try:
                return self._tab._t(key, fallback)
            except Exception:
                pass
        return fallback

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self):
        accent = self._t('accent_color', '#0078D4')
        text_color = self._t('text_color', '#212529')
        secondary = self._t('text_secondary', '#6C757D')
        border = self._t('border_color', '#DEE2E6')
        card_bg = self._t('card_bg', '#FFFFFF')

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        total = len(self._suggestions)
        high = sum(1 for item in self._suggestions
                   if item.get('confidence', 0) >= 0.75
                   and item.get('level') != 'conflict')
        title = QLabel(f'本次扫描发现 {total} 条可自动关联的信息，其中 {high} 条高置信默认勾选')
        title.setStyleSheet(
            f"color:{text_color};font-size:15px;font-weight:bold;")
        root.addWidget(title)

        hint = QLabel('采纳后会写入人物卡、势力架构和神经图；未勾选的条目保留，下次扫描可再次查看。')
        hint.setStyleSheet(f"color:{secondary};font-size:12px;")
        root.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        inner.setStyleSheet(f"background-color:{card_bg};")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(12)

        for group_title, types in GROUPS:
            items = [item for item in self._suggestions if item.get('type') in types]
            if not items:
                continue
            group_label = QLabel(f'{group_title}（{len(items)}）')
            group_label.setStyleSheet(
                f"color:{accent};font-size:13px;font-weight:bold;margin-top:6px;")
            layout.addWidget(group_label)
            for item in items:
                layout.addWidget(self._build_row(item, border, text_color, secondary))

        layout.addStretch(1)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        select_high = QPushButton('全选高置信')
        clear_all = QPushButton('全部取消')
        for button in (select_high, clear_all):
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(
                f"QPushButton {{ background:{card_bg}; color:{text_color};"
                f" border:1px solid {border}; border-radius:5px;"
                f" padding:6px 12px; font-size:12px; }}"
                f"QPushButton:hover {{ border-color:{accent}; color:{accent}; }}")
        select_high.clicked.connect(lambda: self._set_all(True))
        clear_all.clicked.connect(lambda: self._set_all(False))
        toolbar.addWidget(select_high)
        toolbar.addWidget(clear_all)
        toolbar.addStretch(1)

        dismiss_all = QPushButton('全部忽略')
        later = QPushButton('稍后处理')
        apply_btn = QPushButton('采纳选中')
        dismiss_all.setCursor(Qt.PointingHandCursor)
        later.setCursor(Qt.PointingHandCursor)
        apply_btn.setCursor(Qt.PointingHandCursor)
        dismiss_all.setStyleSheet(
            f"QPushButton {{ background:{card_bg}; color:{text_color};"
            f" border:1px solid {border}; border-radius:5px;"
            f" padding:6px 14px; font-size:12px; }}")
        later.setStyleSheet(
            f"QPushButton {{ background:{card_bg}; color:{secondary};"
            f" border:1px solid {border}; border-radius:5px;"
            f" padding:6px 14px; font-size:12px; }}")
        apply_btn.setStyleSheet(
            f"QPushButton {{ background:{accent}; color:#FFFFFF; border:none;"
            f" border-radius:5px; padding:7px 22px; font-size:13px;"
            f" font-weight:bold; }}")
        dismiss_all.clicked.connect(self._dismiss_all)
        later.clicked.connect(self._later)
        apply_btn.clicked.connect(self._apply_selected)
        toolbar.addWidget(dismiss_all)
        toolbar.addWidget(later)
        toolbar.addWidget(apply_btn)
        root.addLayout(toolbar)

    def _build_row(self, item, border, text_color, secondary):
        frame = QFrame()
        frame.setStyleSheet(
            f"QFrame {{ background:transparent; border:1px solid {border};"
            f" border-radius:6px; }}")
        row = QHBoxLayout(frame)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(10)

        check = QCheckBox()
        check.setCursor(Qt.PointingHandCursor)
        conflict = item.get('level') == 'conflict'
        check.setChecked(item.get('confidence', 0) >= 0.75 and not conflict)
        if conflict:
            check.setEnabled(False)
            check.setText('冲突')
        self._checks[id(item)] = check
        row.addWidget(check, 0, Qt.AlignTop)

        meta = TYPE_META.get(item.get('type'), {'label': item.get('type', ''), 'color': secondary})
        badge = QLabel(meta['label'])
        badge.setStyleSheet(
            f"background-color:{meta['color']}; color:#FFFFFF; padding:2px 8px;"
            f" border-radius:8px; font-size:11px; font-weight:bold;")
        row.addWidget(badge, 0, Qt.AlignTop)

        text = QVBoxLayout()
        text.setSpacing(3)
        headline = QLabel(self._headline(item))
        headline.setStyleSheet(
            f"color:{text_color};font-size:13px;font-weight:bold;")
        headline.setWordWrap(True)
        text.addWidget(headline)

        summary = QLabel(self._summary(item))
        summary.setStyleSheet(f"color:{secondary};font-size:12px;")
        summary.setWordWrap(True)
        text.addWidget(summary)

        evidence = self._evidence_text(item)
        if evidence:
            label = QLabel(evidence)
            label.setStyleSheet(f"color:{secondary};font-size:11px;")
            label.setWordWrap(True)
            label.setToolTip(self._full_evidence(item))
            text.addWidget(label)

        if conflict:
            note = QLabel(item.get('note') or '该职位已被占用，无法自动绑定')
            note.setStyleSheet("color:#D13438;font-size:11px;")
            text.addWidget(note)

        row.addLayout(text, 1)

        level_text = {'high': '高', 'medium': '中', 'low': '低'}.get(item.get('level'), '')
        if level_text:
            level = QLabel(level_text)
            level.setStyleSheet(f"color:{secondary};font-size:11px;")
            row.addWidget(level, 0, Qt.AlignTop)

        ignore = QPushButton('忽略')
        ignore.setCursor(Qt.PointingHandCursor)
        ignore.setStyleSheet(
            "QPushButton { background:transparent; color:#8a8a8a; border:none;"
            " font-size:11px; padding:2px 4px; }"
            "QPushButton:hover { color:#D13438; }")
        ignore.clicked.connect(lambda _=False, it=item, btn=check: self._dismiss_row(it, btn))
        row.addWidget(ignore, 0, Qt.AlignTop)
        return frame

    # ------------------------------------------------------------------
    # 文案
    # ------------------------------------------------------------------
    @staticmethod
    def _headline(item):
        stype = item.get('type')
        payload = item.get('payload') or {}
        if stype == 'new_character':
            return f"{payload.get('name') or item.get('subject')}（身份未明）"
        if stype == 'reveal_merge':
            return f"{payload.get('alias')}  →  {payload.get('canonical')}（真名）"
        if stype == 'belongs_to':
            return f"{payload.get('character')}  →  {payload.get('faction')}"
        if stype == 'role':
            return f"{payload.get('character')}  →  {payload.get('role')}"
        if stype == 'relation':
            label = REL_LABELS.get(payload.get('rel_type'), payload.get('rel_type') or '关系')
            return f"{payload.get('source')}  →  {payload.get('target')}（{label}）"
        if stype == 'forgotten':
            return f"{payload.get('character')}（久未出场）"
        return item.get('subject') or stype or ''

    @staticmethod
    def _summary(item):
        stype = item.get('type')
        payload = item.get('payload') or {}
        if stype == 'new_character':
            appearance = payload.get('appearance') or ''
            variants = payload.get('variants') or []
            parts = []
            if appearance:
                parts.append(f'特征：{appearance}')
            if variants:
                parts.append('称呼：' + ' / '.join(variants[:3]))
            parts.append('身份：佚名，待后续揭示')
            return '｜'.join(parts)
        if stype == 'reveal_merge':
            return '采纳后旧称呼会变成别名，人物卡和架构中的名字统一替换为真名'
        if stype == 'belongs_to':
            role = payload.get('role') or '职位未明'
            suffix = '；将同时创建该势力及空架构' if payload.get('create_faction') else ''
            return f'职位：{role}{suffix}'
        if stype == 'role':
            return f'职位：{payload.get("role") or "未明"}'
        if stype == 'relation':
            description = payload.get('description') or ''
            return description or '采纳后写入人物关系与神经图'
        if stype == 'forgotten':
            return (f'最后出场第 {payload.get("last_seen_chapter")} 章，'
                    f'已连续 {payload.get("gap")} 章未出场；采纳后打标提醒并保留统计')
        return ''

    @staticmethod
    def _evidence_text(item):
        evidence = item.get('evidence') or []
        if not evidence:
            return ''
        first = evidence[0]
        sentence = (first.get('sentence') or '').strip()
        if len(sentence) > 60:
            sentence = sentence[:60] + '…'
        return f"第{first.get('chapter')}章：{sentence}"

    @staticmethod
    def _full_evidence(item):
        lines = []
        for entry in item.get('evidence') or []:
            lines.append(f"第{entry.get('chapter')}章：{entry.get('sentence')}")
        return '\n'.join(lines)

    # ------------------------------------------------------------------
    # 操作
    # ------------------------------------------------------------------
    def _set_all(self, checked):
        for item in self._suggestions:
            if id(item) in self._dismissed_rows:
                continue
            check = self._checks.get(id(item))
            if check is None or not check.isEnabled():
                continue
            check.setChecked(checked)

    def _dismiss_row(self, item, check):
        self._dismissed_rows.add(id(item))
        self.dismissed_ids.add(item.get('id'))
        check.setChecked(False)
        check.setEnabled(False)

    def _dismiss_all(self):
        self.dismissed_ids = {item.get('id') for item in self._suggestions if item.get('id')}
        self.selected_ids = set()
        self.action = 'apply'
        self.accept()

    def _later(self):
        self.action = 'later'
        self.selected_ids = set()
        self.dismissed_ids = set()
        self.reject()

    def _apply_selected(self):
        self.selected_ids = set()
        for item in self._suggestions:
            if id(item) in self._dismissed_rows:
                continue
            check = self._checks.get(id(item))
            if check is not None and check.isChecked():
                self.selected_ids.add(item.get('id'))
        self.action = 'apply'
        self.accept()
