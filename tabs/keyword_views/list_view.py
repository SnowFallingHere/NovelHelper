"""关键词列表视图：卡片组件与列表渲染。"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
    QToolButton, QDialog, QFormLayout, QLineEdit, QComboBox,
    QPlainTextEdit, QDialogButtonBox, QMessageBox, QGraphicsOpacityEffect
)
from PyQt5.QtCore import Qt, QUrl, QEvent

from ...core.language_manager import language_manager
from ...core.theme_manager import theme_manager
from ...models.keyword_manager import keyword_manager


class KeywordListCard(QFrame):
    """关键词列表卡片：类型色条 + 徽标 + 名称 + 单条操作按钮 + 描述，hover 高亮"""

    def __init__(self, tab, kw, index, total):
        super().__init__()
        self._tab = tab
        self._kw = kw
        self._kw_name = kw.get('name', '')
        self._dbl_children = []
        self.setObjectName('KeywordListCard')

        name = kw.get('name', '?')
        kw_type = kw.get('type', 'custom')
        tc = tab._list_type_colors().get(kw_type, tab._t('text_secondary', '#6C757D'))
        tl = tab._list_type_labels().get(kw_type, kw_type)
        border = tab._t('border_color', '#DEE2E6')
        card_bg = tab._t('card_bg', '#FFFFFF')
        accent = tab._t('accent_color', '#0078D4')
        hover_bg = tab._hex_rgba(accent, 0.08)
        fs = tab._get_body_size()
        fs_small = max(10, int(fs * 0.82))
        ff = tab.kwlist_font_family
        body_color = tab._get_body_color()
        secondary = tab._t('text_secondary', '#6C757D')

        self._normal_qss = (
            f"KeywordListCard {{ background-color: {card_bg}; "
            f"border: 1px solid {border}; border-radius: 8px; }}"
        )
        self._hover_qss = (
            f"KeywordListCard {{ background-color: {hover_bg}; "
            f"border: 1px solid {accent}; border-radius: 8px; }}"
        )
        self.setStyleSheet(self._normal_qss)

        row = QHBoxLayout(self)
        # 与 HTML 卡片共用同一套间距节奏（随正文字号自适应）
        _m = tab._kw_metrics()
        row.setContentsMargins(_m['pad_h'], _m['pad_v'], _m['pad_h'], _m['pad_v'])
        row.setSpacing(_m['gap'])

        # 左侧类型色条
        bar = QFrame()
        bar.setFixedWidth(4)
        bar.setStyleSheet(f"background-color: {tc}; border: none; border-radius: 4px;")
        row.addWidget(bar)

        body = QVBoxLayout()
        body.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)

        # 类型徽标（文字标签，色盲友好）
        badge = QLabel(tl)
        badge.setStyleSheet(
            f"background-color: {tc}; color: #FFFFFF; padding: 2px 10px; "
            f"border-radius: 8px; font-size: {fs_small}px; font-weight: bold; "
            f"font-family: {ff};"
        )
        top.addWidget(badge)

        # 名称（粗体，可点击 → 打开对应卡片视图）
        name_label = QLabel(
            f"<a href='card:{name}' style=\"color:{accent};text-decoration:none;"
            f"font-weight:bold;font-size:{fs}px;font-family:{ff};\">{name}</a>"
        )
        name_label.setTextFormat(Qt.RichText)
        # QLabel 默认 NoTextInteraction，链接单击不会触发 linkActivated，必须显式开启
        name_label.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        name_label.setCursor(Qt.PointingHandCursor)
        name_label.linkActivated.connect(
            lambda _url, n=name: tab._on_keyword_clicked(QUrl(f'card:{n}')))
        top.addWidget(name_label)

        remind = kw.get('reminder') or {}
        if remind.get('active'):
            remind_badge = QLabel(language_manager.tr('kw_reminder_inactive'))
            remind_badge.setStyleSheet(
                f"background-color:{tab._t('warning_color', '#FFC107')}; color:#212529;"
                f" padding:2px 8px; border-radius:8px; font-size:{fs_small}px;"
                f" font-weight:bold; font-family:{ff};")
            remind_badge.setToolTip(
                language_manager.tr('kw_reminder_tooltip').format(
                    chapter=remind.get('last_seen_chapter', '?'),
                    gap=remind.get('gap', '?')))
            top.addWidget(remind_badge)

        top.addStretch()

        # 单条操作按钮（扁平小按钮）
        btn_qss = (
            "QToolButton { background: transparent; color: %s; border: none; "
            "padding: 2px 6px; font-size: %spx; border-radius: 4px; } "
            "QToolButton:hover { background-color: %s; } "
            "QToolButton:disabled { color: %s; }"
        ) % (secondary, fs_small, hover_bg, border)
        up_btn = QToolButton(); up_btn.setText(language_manager.tr('kw_move_up'))
        down_btn = QToolButton(); down_btn.setText(language_manager.tr('kw_move_down'))
        edit_btn = QToolButton(); edit_btn.setText(language_manager.tr('kw_edit'))
        del_btn = QToolButton(); del_btn.setText(language_manager.tr('kw_delete'))
        self._action_btns = [up_btn, down_btn, edit_btn, del_btn]
        for b in self._action_btns:
            b.setStyleSheet(btn_qss)
            b.setCursor(Qt.PointingHandCursor)
            # 操作按钮平时半透明，悬停卡片时提亮（用透明度而非隐藏，避免布局跳动）
            _eff = QGraphicsOpacityEffect(b)
            _eff.setOpacity(0.4)
            b.setGraphicsEffect(_eff)
            top.addWidget(b)
        up_btn.setEnabled(index > 0)
        down_btn.setEnabled(index < total - 1)
        up_btn.clicked.connect(lambda _, n=name: tab._on_kw_move(n, -1))
        down_btn.clicked.connect(lambda _, n=name: tab._on_kw_move(n, +1))
        edit_btn.clicked.connect(lambda _, n=name: tab._on_kw_edit(n))
        del_btn.clicked.connect(lambda _, n=name: tab._on_kw_delete(n))

        body.addLayout(top)

        # 描述独立一行（浅色小字，自动换行）
        desc = kw.get('description', '')
        desc_label = None
        if desc:
            desc_label = QLabel(desc)
            desc_label.setWordWrap(True)
            desc_label.setStyleSheet(
                f"color: {secondary}; font-size: {fs_small}px; font-family: {ff};"
            )
            body.addWidget(desc_label)

        row.addLayout(body, 1)
        self.setToolTip(f"{tl} · {name}" + (f"\n{desc}" if desc else ""))

        # 卡片内非交互子控件也响应双击：安装事件过滤器
        self._dbl_children = [bar, badge, name_label]
        if desc_label is not None:
            self._dbl_children.append(desc_label)
        for w in self._dbl_children:
            w.installEventFilter(self)

    def enterEvent(self, event):
        self._set_action_opacity(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._set_action_opacity(0.4)
        super().leaveEvent(event)

    def _set_action_opacity(self, value):
        for btn in getattr(self, '_action_btns', []):
            eff = btn.graphicsEffect()
            if eff is not None:
                eff.setOpacity(value)

    def _open_detail(self):
        """打开该关键词对应的详情卡"""
        self._tab._on_keyword_clicked(QUrl(f'card:{self._kw_name}'))

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._open_detail()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):
        """整卡单击跳转（操作按钮会自行消费事件，不会误触发）"""
        if event.button() == Qt.LeftButton:
            self._open_detail()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def eventFilter(self, obj, event):
        if obj in self._dbl_children and event.type() == QEvent.MouseButtonDblClick:
            self._open_detail()
            return True
        return super().eventFilter(obj, event)

    def enterEvent(self, event):
        self.setStyleSheet(self._hover_qss)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setStyleSheet(self._normal_qss)
        super().leaveEvent(event)


class KeywordListViewMixin:
    def _on_kw_delete(self, name):
        """删除单个关键词（确认后立即保存）"""
        answer = QMessageBox.question(
            self, language_manager.tr('kw_delete_keyword_title'),
            language_manager.tr('kw_delete_keyword_message').format(name=name),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer != QMessageBox.Yes:
            return
        keywords = keyword_manager.load_keywords()
        keywords = [k for k in keywords if k.get('name') != name]
        keyword_manager.save_keywords(keywords)
        self._notify_keywords_changed()
        self.refresh_keywords()

    def render_list_view(self):
        """渲染列表视图（卡片式：图例 + 分行卡片 + 单条操作 + hover 高亮）"""
        self._set_toolbar_widgets({
            'search_bar': False, '_filter_panel': False,
            '_layout_save_btn': False, '_layout_reset_btn': False,
            '_isolated_btn': False, '_export_png_btn': False,
            '_freq_tab_bar': False, '_list_type_filter': True})

        self.keyword_list_text.setVisible(False)
        self._list_cards_scroll.setVisible(True)
        self._clear_list_cards()

        keywords = keyword_manager.load_keywords()
        if not keywords:
            guide = language_manager.tr('kw_list_empty_guide')
            self._list_cards_layout.addWidget(self._make_list_placeholder(guide))
            self._list_cards_layout.addStretch()
            return

        # 顶部图例：所有类型色点 + 名称
        self._list_cards_layout.addWidget(self._build_list_legend())

        # 获取选中的类型筛选
        selected_type = self._list_type_filter.currentData()
        if selected_type and selected_type != 'all':
            keywords = [kw for kw in keywords if kw.get('type') == selected_type]

        if not keywords:
            self._list_cards_layout.addWidget(
                self._make_list_placeholder(language_manager.tr('kw_no_matching_keywords')))
            self._list_cards_layout.addStretch()
            return

        for i, kw in enumerate(keywords):
            self._list_cards_layout.addWidget(KeywordListCard(self, kw, i, len(keywords)))
        self._list_cards_layout.addStretch()

    def _build_list_legend(self):
        """图例行：所有类型的色点 + 名称"""
        bar = QWidget()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 6, 10, 2)
        layout.setSpacing(6)
        colors = self._list_type_colors()
        title = QLabel(language_manager.tr('kw_legend'))
        title.setStyleSheet(
            f"color: {self._t('text_secondary', '#6C757D')}; "
            f"font-size: {self._s(self._get_body_size())}px;"
        )
        layout.addWidget(title)
        fs_small = max(10, int(self._get_body_size() * 0.82))
        for t, label in self._list_type_labels().items():
            dot = QLabel()
            dot.setFixedSize(12, 12)
            dot.setStyleSheet(f"background-color: {colors[t]}; border-radius: 6px;")
            text = QLabel(label)
            text.setStyleSheet(
                f"color: {self._get_body_color()}; font-size: {fs_small}px;"
            )
            layout.addWidget(dot)
            layout.addWidget(text)
            layout.addSpacing(6)
        layout.addStretch()
        return bar

    def _clear_list_cards(self):
        while self._list_cards_layout.count():
            item = self._list_cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _on_kw_move(self, name, delta):
        """上移/下移关键词（在完整列表中交换位置）"""
        keywords = keyword_manager.load_keywords()
        idx = next((i for i, k in enumerate(keywords) if k.get('name') == name), -1)
        new_idx = idx + delta
        if idx < 0 or not (0 <= new_idx < len(keywords)):
            return
        keywords[idx], keywords[new_idx] = keywords[new_idx], keywords[idx]
        keyword_manager.save_keywords(keywords)
        self._notify_keywords_changed()
        self.refresh_keywords()

    def _make_list_placeholder(self, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(
            f"color: {self._t('text_secondary', '#6C757D')}; "
            f"font-size: {self._s(max(10, int(self._get_body_size() * 0.85)))}px; "
            f"font-family: {self.kwlist_font_family}; padding: 24px 16px;"
        )
        return label

    def _on_kw_edit(self, name):
        """编辑单个关键词（名称/类型/描述）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        kw = next((k for k in keywords if k.get('name') == name), None)
        if kw is None:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(lm('kw_edit_keyword_title').format(name=name))
        dlg.setMinimumWidth(420)
        form = QFormLayout(dlg)

        name_edit = QLineEdit(kw.get('name', ''))
        type_combo = QComboBox()
        labels = self._list_type_labels()
        type_keys = list(labels.keys())
        for t, label in labels.items():
            type_combo.addItem(label, t)
        current_type = kw.get('type', 'custom')
        type_combo.setCurrentIndex(
            type_keys.index(current_type) if current_type in type_keys else len(type_keys) - 1)
        desc_edit = QPlainTextEdit(kw.get('description', ''))
        desc_edit.setFixedHeight(90)

        form.addRow(lm('kw_name_label'), name_edit)
        form.addRow(lm('keyword_type_label'), type_combo)
        form.addRow(lm('keyword_desc_label'), desc_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)

        if dlg.exec_() != QDialog.Accepted:
            return
        old_name = kw.get('name', '')
        new_name = name_edit.text().strip()
        if not new_name:
            QMessageBox.warning(self, lm('kw_invalid_name'), lm('kw_keyword_name_empty'))
            return
        ktype = type_combo.currentData()
        desc = desc_edit.toPlainText().strip()
        if new_name != old_name:
            if not keyword_manager.rename_keyword(old_name, new_name):
                QMessageBox.warning(self, lm('save_failed'), lm('kw_rename_failed'))
                return
            updated = keyword_manager.load_keywords()
            for item in updated:
                if item.get('name') == new_name:
                    item['type'] = ktype
                    item['description'] = desc
                    break
            keyword_manager.save_keywords(updated)
        else:
            kw['type'] = ktype
            kw['description'] = desc
            keyword_manager.save_keywords(keywords)
        self._notify_keywords_changed()
        self.refresh_keywords()
        msg = (lm('kw_keyword_updated_renamed').format(old=old_name, new=new_name)
               if new_name != old_name else lm('kw_keyword_updated').format(name=new_name))
        QMessageBox.information(self, lm('kw_saved'), msg)

    @staticmethod
    def _list_type_colors():
        from .style_helpers import KeywordStyleMixin  # 避开循环导入
        base = KeywordStyleMixin._KW_TYPE_COLORS.copy()
        # theme_manager 主题覆盖
        token_map = {
            'character': 'accent_color',
            'skill': 'skill_color', 'technique': 'skill_color',
            'location': 'location_color',
            'item': 'item_color', 'weapon': 'item_color',
            'foreshadowing': 'foreshadowing_color',
            'adventure': 'adventure_color',
            'time_point': 'time_point_color',
            'relationship': 'relationship_color',
            'faction': 'faction_color',
            'custom': 'text_secondary',
        }
        for t, token in token_map.items():
            v = theme_manager.get(token)
            if v:
                base[t] = v
        return base
