"""扫描建议弹窗：分组展示新人物、归属、职位、揭示、关系与遗忘提醒。"""

import logging

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from ..core.language_manager import language_manager

logger = logging.getLogger(__name__)

TYPE_META = {
    'new_character': {'label_key': 'scan_type_new_character', 'color': '#4ecdc4'},
    'reveal_merge': {'label_key': 'scan_type_reveal_merge', 'color': '#ff8c42'},
    'belongs_to': {'label_key': 'scan_type_belongs_to', 'color': '#9933ff'},
    'role': {'label_key': 'scan_type_role', 'color': '#ffd700'},
    'relation': {'label_key': 'scan_type_relation', 'color': '#28A745'},
    'forgotten': {'label_key': 'scan_type_forgotten', 'color': '#D13438'},
}

GROUPS = [
    ('scan_group_new', ('new_character',)),
    ('scan_group_reveal', ('reveal_merge',)),
    ('scan_group_faction_role', ('belongs_to', 'role')),
    ('scan_group_relation', ('relation',)),
    ('scan_group_forgotten', ('forgotten',)),
]

REL_LABELS = {
    'mentorship': 'scan_rel_mentorship',
    'family': 'scan_rel_family',
    'romance': 'scan_rel_romance',
    'hostility': 'scan_rel_hostility',
    'friendship': 'scan_rel_friendship',
    'related_to': 'scan_rel_related_to',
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

        self.setWindowTitle(language_manager.tr('scan_title'))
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
        title = QLabel(language_manager.tr('scan_summary').format(total=total, high=high))
        title.setStyleSheet(
            f"color:{text_color};font-size:15px;font-weight:bold;")
        root.addWidget(title)

        hint = QLabel(language_manager.tr('scan_hint'))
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

        for group_key, types in GROUPS:
            items = [item for item in self._suggestions if item.get('type') in types]
            if not items:
                continue
            group_label = QLabel(
                language_manager.tr('scan_group_count').format(
                    title=language_manager.tr(group_key), count=len(items)
                )
            )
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

        select_high = QPushButton(language_manager.tr('scan_select_high'))
        clear_all = QPushButton(language_manager.tr('scan_clear_all'))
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

        dismiss_all = QPushButton(language_manager.tr('scan_dismiss_all'))
        later = QPushButton(language_manager.tr('scan_later'))
        apply_btn = QPushButton(language_manager.tr('scan_apply_selected'))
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
            check.setText(language_manager.tr('scan_conflict'))
        self._checks[id(item)] = check
        row.addWidget(check, 0, Qt.AlignTop)

        meta = TYPE_META.get(item.get('type'), {'label_key': None, 'color': secondary})
        badge_text = (language_manager.tr(meta['label_key'])
                      if meta.get('label_key') else item.get('type', ''))
        badge = QLabel(badge_text)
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
            note = QLabel(item.get('note') or language_manager.tr('scan_role_occupied'))
            note.setStyleSheet("color:#D13438;font-size:11px;")
            text.addWidget(note)

        row.addLayout(text, 1)

        level_text = {
            'high': language_manager.tr('scan_level_high'),
            'medium': language_manager.tr('scan_level_medium'),
            'low': language_manager.tr('scan_level_low'),
        }.get(item.get('level'), '')
        if level_text:
            level = QLabel(level_text)
            level.setStyleSheet(f"color:{secondary};font-size:11px;")
            row.addWidget(level, 0, Qt.AlignTop)

        ignore = QPushButton(language_manager.tr('scan_ignore'))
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
            return language_manager.tr('scan_headline_unknown_identity').format(
                name=payload.get('name') or item.get('subject'))
        if stype == 'reveal_merge':
            return language_manager.tr('scan_headline_true_name').format(
                alias=payload.get('alias'), canonical=payload.get('canonical'))
        if stype == 'belongs_to':
            return f"{payload.get('character')}  →  {payload.get('faction')}"
        if stype == 'role':
            return f"{payload.get('character')}  →  {payload.get('role')}"
        if stype == 'relation':
            rel_type = payload.get('rel_type')
            if rel_type in REL_LABELS:
                label = language_manager.tr(REL_LABELS[rel_type])
            else:
                label = rel_type or language_manager.tr('scan_rel_unknown')
            return f"{payload.get('source')}  →  {payload.get('target')}（{label}）"
        if stype == 'forgotten':
            return language_manager.tr('scan_headline_forgotten').format(
                character=payload.get('character'))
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
                parts.append(language_manager.tr('scan_sum_feature').format(value=appearance))
            if variants:
                parts.append(language_manager.tr('scan_sum_alias').format(
                    value=' / '.join(variants[:3])))
            parts.append(language_manager.tr('scan_sum_identity_unknown'))
            return '｜'.join(parts)
        if stype == 'reveal_merge':
            return language_manager.tr('scan_sum_reveal')
        if stype == 'belongs_to':
            role = payload.get('role') or language_manager.tr('scan_sum_role_unknown')
            suffix = (language_manager.tr('scan_sum_create_faction')
                      if payload.get('create_faction') else '')
            return language_manager.tr('scan_sum_role').format(role=role, suffix=suffix)
        if stype == 'role':
            role = payload.get('role') or language_manager.tr('scan_sum_unknown')
            return language_manager.tr('scan_sum_role').format(role=role, suffix='')
        if stype == 'relation':
            description = payload.get('description') or ''
            return description or language_manager.tr('scan_sum_relation_default')
        if stype == 'forgotten':
            return language_manager.tr('scan_sum_forgotten').format(
                last=payload.get("last_seen_chapter"), gap=payload.get("gap"))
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
        return language_manager.tr('scan_evidence_line').format(
            chapter=first.get('chapter'), sentence=sentence)

    @staticmethod
    def _full_evidence(item):
        lines = []
        for entry in item.get('evidence') or []:
            lines.append(language_manager.tr('scan_evidence_line').format(
                chapter=entry.get('chapter'), sentence=entry.get('sentence')))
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
