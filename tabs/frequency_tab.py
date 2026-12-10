"""词频标签页：从 KeywordTab 拆出的独立顶级导航页。

复用 KeywordFrequencyViewMixin 的概览/替换/回收站/扫描逻辑，
并承载扫描建议与断点词询问流程。
"""

import json
import logging
import os

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QLabel, QTextBrowser, QPushButton, QVBoxLayout, QHBoxLayout,
    QDialog, QComboBox, QScrollArea, QWidget, QFrame, QGridLayout, QMessageBox
)

from .base_tab import BaseTab
from .keyword_views.style_helpers import KeywordStyleMixin
from .keyword_views.frequency_view import KeywordFrequencyViewMixin
from ..core.config_manager import ConfigManager
from ..core.language_manager import language_manager
from ..core.file_manager import get_novel_config_dir
from ..models.keyword_manager import keyword_manager
from ..core.theme_manager import theme_manager
from ..ui.style_theme import page_title_qss

logger = logging.getLogger(__name__)


class FrequencyTab(KeywordFrequencyViewMixin, KeywordStyleMixin, BaseTab):
    """词频分析页：总览 / 替换关联 / 回收站 / 扫描"""

    keywords_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tab_name = "词频分析"

        self._load_config()

        # 扫描状态
        self._freq_page = 'overview'
        self._freq_data = None
        self._selected_rejected_words = set()
        self._selected_freq_words = set()
        self._rejected_confirm_disabled = ConfigManager.get_bool(
            'Frequency', 'reject_confirm_disabled', fallback=False)
        self._freq_scan_thread = None
        self._freq_scan_worker = None

        # 主题切换：词频表重新渲染（HTML 颜色在渲染时求值）
        self._theme_dirty = False
        theme_manager.add_theme_listener(self._on_theme_changed)

        logger.info(f"[{self.tab_name}] 创建实例")

    def _on_theme_changed(self):
        """主题切换回调：隐藏时只打标记，显示后再重渲染词频 HTML。"""
        self._theme_dirty = True
        if self.isVisible() and self._initialized:
            self._theme_dirty = False
            self.render_frequency_view()

    def on_show(self):
        """页签重新显示时补做切主题遗留的重渲染。"""
        if getattr(self, '_theme_dirty', False):
            self._theme_dirty = False
            if self._initialized:
                self.render_frequency_view()

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 10, 15, 10)

        # ====== 标题 ======
        self._title_label = QLabel(language_manager.tr("tab_frequency"))
        self._title_label.setStyleSheet(page_title_qss())
        theme_manager.bind_style(self._title_label, page_title_qss)
        main_layout.addWidget(self._title_label)

        # ====== 词频页内标签栏 ======
        self._freq_tab_bar = QWidget()
        freq_tab_layout = QHBoxLayout(self._freq_tab_bar)
        freq_tab_layout.setContentsMargins(0, 0, 0, 8)
        freq_tab_layout.setSpacing(6)

        self._freq_tab_title = QLabel(language_manager.tr("view_frequency"))
        self._freq_tab_title.setStyleSheet(
            f"font-size: {self._get_h1_size()}px; font-weight: bold; "
            f"color: {self._t('accent_color', '#0078D4')};"
        )
        freq_tab_layout.addWidget(self._freq_tab_title)
        freq_tab_layout.addSpacing(16)

        self._freq_btn_overview = QPushButton(language_manager.tr('kw_freq_overview_btn'))
        self._freq_btn_replace = QPushButton(language_manager.tr('kw_freq_replace_btn'))
        self._freq_btn_recycle = QPushButton(language_manager.tr('kw_freq_recycle_btn'))
        self._freq_btn_scan = QPushButton(language_manager.tr('kw_freq_scan_btn'))
        self._freq_btn_clear = QPushButton(language_manager.tr('kw_freq_clear_btn'))
        for b in (self._freq_btn_overview, self._freq_btn_replace, self._freq_btn_recycle):
            b.setMinimumHeight(32)
            b.setCursor(Qt.PointingHandCursor)
        for b in (self._freq_btn_scan, self._freq_btn_clear):
            b.setMinimumHeight(32)
            b.setCursor(Qt.PointingHandCursor)

        freq_tab_layout.addWidget(self._freq_btn_overview)
        freq_tab_layout.addWidget(self._freq_btn_replace)
        freq_tab_layout.addWidget(self._freq_btn_recycle)
        freq_tab_layout.addSpacing(8)
        freq_tab_layout.addWidget(self._freq_btn_scan)
        freq_tab_layout.addWidget(self._freq_btn_clear)
        freq_tab_layout.addStretch()

        self._freq_btn_overview.clicked.connect(lambda: self._switch_freq_page('overview'))
        self._freq_btn_replace.clicked.connect(lambda: self._switch_freq_page('replace'))
        self._freq_btn_recycle.clicked.connect(lambda: self._switch_freq_page('recycle_bin'))
        self._freq_btn_scan.clicked.connect(self._start_frequency_scan)
        self._freq_btn_clear.clicked.connect(self._handle_freq_clear_records)

        main_layout.addWidget(self._freq_tab_bar)

        # ====== 渲染目标（共享 QTextBrowser） ======
        self.keyword_list_text = QTextBrowser()
        self.keyword_list_text.setOpenLinks(False)
        self.keyword_list_text.anchorClicked.connect(self._on_keyword_clicked)
        self.keyword_list_text.document().setDefaultFont(self._doc_font())
        main_layout.addWidget(self.keyword_list_text, 1)

        logger.debug(f"[{self.tab_name}] UI构建完成")

    # ---------- 链接分发 ----------

    def _on_keyword_clicked(self, url):
        """词频页链接点击：freq:* URL 分发"""
        url_str = url.toString()
        if not url_str.startswith("freq:"):
            return
        parts = url_str[5:].split(':')
        if parts[0] == 'page':
            self._freq_page = parts[1]
            self.render_frequency_view()
        elif parts[0] == 'scan':
            self._start_frequency_scan()
        elif parts[0] == 'replace':
            self._handle_freq_replace(parts[1])
        elif parts[0] == 'unreplace':
            self._handle_freq_unreplace(parts[1])
        elif parts[0] == 'reject':
            self._handle_freq_reject(parts[1])
        elif parts[0] == 'overview':
            sub = parts[1]
            if sub == 'toggle':
                self._selected_freq_words.symmetric_difference_update({parts[2]})
                self.render_frequency_view()
            elif sub == 'toggle_all':
                self._handle_freq_overview_toggle_all()
            elif sub == 'batch_reject':
                self._handle_freq_overview_batch_reject()
        elif parts[0] == 'recycle':
            sub = parts[1]
            if sub == 'toggle':
                self._handle_freq_recycle_toggle(parts[2])
            elif sub == 'toggle_all':
                self._handle_freq_recycle_toggle_all()
            elif sub == 'restore':
                self._handle_freq_recycle_restore([parts[2]])
            elif sub == 'clear':
                self._handle_freq_recycle_clear()
            elif sub == 'restore_selected':
                self._handle_freq_recycle_restore(list(self._selected_rejected_words))
            elif sub == 'add_stopwords':
                self._handle_freq_recycle_add_stopwords([parts[2]])
            elif sub == 'add_stopwords_selected':
                self._handle_freq_recycle_add_stopwords(list(self._selected_rejected_words))
        elif parts[0] == 'clear_records':
            self._handle_freq_clear_records()

    # ---------- 扫描建议 / 断点词询问（自 KeywordTab 迁移） ----------

    def _handle_scan_suggestions(self, data):
        """扫描后展示自动关联建议，支持一键采纳 / 忽略。"""
        lm = language_manager.tr
        if ConfigManager.get_int('Frequency', 'scan_suggest', fallback=1) != 1:
            return
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        try:
            with open(freq_file, 'r', encoding='utf-8') as f:
                current = json.load(f)
        except Exception:
            current = data if isinstance(data, dict) else {}
        suggestions = current.get('suggestions') or []
        if not suggestions:
            return

        from ..widgets.scan_suggestion_dialog import ScanSuggestionDialog
        from ..models.suggestion_applier import SuggestionApplier

        dialog = ScanSuggestionDialog(self, suggestions, self)
        dialog.exec_()
        if dialog.action != 'apply':
            return
        if not dialog.selected_ids and not dialog.dismissed_ids:
            return

        summary = SuggestionApplier.apply(
            freq_file, dialog.selected_ids, dialog.dismissed_ids)
        try:
            with open(freq_file, 'r', encoding='utf-8') as f:
                self._freq_data = json.load(f)
        except Exception:
            pass
        # 建议可能新增/修改了关键词，通知其他页刷新
        self._notify_keywords_changed()

        applied = len(summary.get('applied') or [])
        already = len(summary.get('already_applied') or [])
        skipped = len(summary.get('skipped') or [])
        conflicts = len(summary.get('conflicts') or [])
        lines = [lm('kw_suggestions_applied').format(count=applied)]
        if already:
            lines.append(lm('kw_suggestions_unchanged').format(count=already))
        if conflicts:
            lines.append(lm('kw_suggestions_conflicts').format(count=conflicts))
        if skipped:
            lines.append(lm('kw_suggestions_skipped').format(count=skipped))
        if not summary.get('ok'):
            detail = '；'.join(summary.get('errors') or []) or lm('kw_write_failed')
            QMessageBox.warning(self, lm('kw_scan_suggestion_title'), '\n'.join(lines) + f"\n\n{detail}")
        else:
            QMessageBox.information(self, lm('kw_scan_suggestion_title'), '\n'.join(lines))
        self.render_frequency_view()

    def _handle_breakpoint_prompt(self, data):
        """扫描后主动询问日期断点词：遗忘 / 别名关联 / 添加为新关键词。

        仅在存在 forgotten_candidate（本次骤降或已消失）的词时弹窗，
        可在参数配置 Frequency.stale_prompt=0 关闭。
        """
        lm = language_manager.tr
        if not data or not data.get('words'):
            return
        if ConfigManager.get_int('Frequency', 'stale_prompt', fallback=1) != 1:
            return
        words = data['words']
        # 已入库人物/别名的消失由"扫描建议"的遗忘提醒统一处理，避免两个弹窗重复询问
        known_words = set()
        try:
            for kw in keyword_manager.load_keywords():
                if kw.get('type') == 'character':
                    known_words.add(kw.get('name', ''))
                    known_words.update(kw.get('aliases') or [])
        except Exception:
            pass
        known_words.update((data.get('is_replace') or {}).keys())
        candidates = [w for w, info in words.items()
                      if isinstance(info, dict)
                      and not info.get('reminder_active')
                      and w not in known_words
                      and (info.get('forgotten_candidate') or info.get('status') == 'faded')]
        if not candidates:
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(lm('kw_breakpoint_title'))
        dialog.setMinimumSize(640, 480)
        dialog.resize(720, 560)
        root = QVBoxLayout(dialog)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        card_bg = self._t('card_bg', '#FFFFFF')
        card_border = self._t('card_border', '#E5E5E5')
        text_color = self._t('fg_color', '#212529')
        text_sub = self._t('text_secondary', '#6C757D')
        accent = self._t('accent_color', '#0078D4')

        header = QLabel(lm('kw_breakpoint_header'))
        header.setWordWrap(True)
        header.setStyleSheet(f"color: {text_color}; font-size: 13px;")
        root.addWidget(header)

        type_options = [
            ('character', lm('filter_character')), ('faction', lm('filter_faction')),
            ('location', lm('filter_location')),
            ('item', lm('filter_item')), ('skill', lm('filter_skill')),
            ('foreshadowing', lm('filter_foreshadowing')),
            ('adventure', lm('filter_adventure')), ('time_point', lm('filter_time_point')),
        ]
        existing_names = []
        try:
            existing_names = [kw.get('name', '') for kw in keyword_manager.load_keywords() if kw.get('name')]
        except Exception:
            existing_names = []

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        inner_layout.setSpacing(8)

        decisions = {}  # word -> dict(action, target, ktype)

        for w in sorted(candidates):
            info = words.get(w, {})
            hist = info.get('history', {}) if isinstance(info.get('history'), dict) else {}
            dates = sorted(hist)
            cur = info.get('total_occurrences', 0)
            if info.get('status') == 'faded':
                hint = lm('kw_breakpoint_faded_hint').format(
                    count=hist.get(dates[-1], '?') if dates else '?')
            elif len(dates) >= 2:
                hint = lm('kw_breakpoint_trend_hint').format(
                    prev_date=dates[-2], prev_count=hist[dates[-2]],
                    last_date=dates[-1], last_count=hist[dates[-1]], cur=cur)
            else:
                hint = lm('kw_breakpoint_zero_hint').format(count=cur)

            frame = QFrame()
            frame.setStyleSheet(
                f"QFrame {{ background: {card_bg}; border: 1px solid {card_border}; border-radius: 8px; }}")
            grid = QGridLayout(frame)
            grid.setContentsMargins(12, 8, 12, 8)
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(4)

            title_label = QLabel(f"{w}")
            title_label.setStyleSheet(f"color: {text_color}; font-size: 14px; font-weight: bold; border: none;")
            hint_label = QLabel(hint)
            hint_label.setStyleSheet(f"color: {text_sub}; font-size: 11px; border: none;")
            action_combo = QComboBox()
            action_combo.addItems([
                lm('kw_decision_ignore'), lm('kw_decision_forget'),
                lm('kw_decision_alias'), lm('kw_decision_new_keyword')])
            action_combo.setStyleSheet(
                f"QComboBox {{ background: {card_bg}; color: {text_color}; border: 1px solid {card_border};"
                f" border-radius: 4px; padding: 3px 8px; min-width: 150px; }}")
            grid.addWidget(title_label, 0, 0)
            grid.addWidget(hint_label, 1, 0)
            grid.addWidget(action_combo, 0, 1, 2, 1)

            # 二级选项：别名目标 / 新实体类型
            sub_combo = QComboBox()
            sub_combo.setStyleSheet(action_combo.styleSheet())
            sub_combo.setVisible(False)
            grid.addWidget(sub_combo, 0, 2, 2, 1)

            def sync_sub(word=w, combo=action_combo, sub=sub_combo):
                idx = combo.currentIndex()
                sub.setVisible(idx in (2, 3))
                if idx == 2:
                    sub.clear()
                    sub.addItems(existing_names or [lm('kw_no_existing_keywords')])
                    sub.setEnabled(bool(existing_names))
                elif idx == 3:
                    suggested = keyword_manager.suggest_keyword_type(word)
                    sub.clear()
                    for tid, tname in type_options:
                        suffix = lm('kw_suggested_suffix') if tid == suggested else ""
                        sub.addItem(f"{tname}{suffix}", tid)
                        if tid == suggested:
                            sub.setCurrentIndex(sub.count() - 1)

            action_combo.currentIndexChanged.connect(sync_sub)
            sync_sub()
            decisions[w] = {"action_combo": action_combo, "sub_combo": sub_combo}
            inner_layout.addWidget(frame)

        inner_layout.addStretch(1)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        ok_btn = QPushButton(lm('kw_apply_btn'))
        ok_btn.setStyleSheet(
            f"QPushButton {{ background: {accent}; color: white; border: none; border-radius: 4px;"
            f" padding: 6px 22px; font-size: 13px; }}")
        cancel_btn = QPushButton(lm('kw_ignore_all_btn'))
        cancel_btn.setStyleSheet(
            f"QPushButton {{ background: {card_bg}; color: {text_color}; border: 1px solid {card_border};"
            f" border-radius: 4px; padding: 6px 18px; font-size: 13px; }}")
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        root.addLayout(btn_row)

        cancel_btn.clicked.connect(dialog.reject)
        ok_btn.clicked.connect(dialog.accept)

        if dialog.exec_() != QDialog.Accepted:
            return

        # ---- 应用处理结果 ----
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        try:
            with open(freq_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            return
        words = data.get('words', {})
        rejected = data.setdefault('rejected_words', [])
        is_replace = data.setdefault('is_replace', {})

        for w, widgets in decisions.items():
            action = widgets["action_combo"].currentIndex()
            info = words.get(w, {})
            if action == 1:  # 遗忘 → 回收桶
                if w in words:
                    rejected.append(w)
                    words.pop(w)
            elif action == 2:  # 别名关联
                target = widgets["sub_combo"].currentText()
                if target and target in existing_names:
                    is_replace[w] = target
                    if isinstance(info, dict):
                        info["is_stale"] = False
                        info.pop("forgotten_candidate", None)
            elif action == 3:  # 新关键词（自动注册进神经图数据）
                ktype = widgets["sub_combo"].currentData() or 'character'
                try:
                    kw_list = keyword_manager.load_keywords()
                    if not any(kw.get('name') == w for kw in kw_list):
                        kw_list.append({"name": w, "type": ktype, "description": "", "relationships": []})
                        keyword_manager.save_keywords(kw_list)
                    if isinstance(info, dict):
                        info["type"] = ktype
                        info["is_stale"] = False
                        info["status"] = "active"
                        info.pop("forgotten_candidate", None)
                except Exception as e:
                    logger.error(f"断点词转关键词失败 [{w}]: {e}")
            else:  # 忽略 → 不再询问
                if isinstance(info, dict):
                    info.pop("forgotten_candidate", None)

        try:
            with open(freq_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self._freq_data = data
            self._notify_keywords_changed()
            self.render_frequency_view()
            logger.info("断点词处理结果已保存")
        except Exception as e:
            logger.error(f"保存断点词处理结果失败: {e}")

    # ---------- 数据 / 生命周期 ----------

    def _load_data(self):
        self.render_frequency_view()

    def retranslate_ui(self):
        lm = language_manager.tr
        if hasattr(self, '_title_label'):
            self._title_label.setText(lm("tab_frequency"))
        if hasattr(self, '_freq_tab_title'):
            self._freq_tab_title.setText(lm("view_frequency"))
        if hasattr(self, '_freq_btn_overview'):
            self._freq_btn_overview.setText(lm('kw_freq_overview_btn'))
        if hasattr(self, '_freq_btn_replace'):
            self._freq_btn_replace.setText(lm('kw_freq_replace_btn'))
        if hasattr(self, '_freq_btn_recycle'):
            self._freq_btn_recycle.setText(lm('kw_freq_recycle_btn'))
        if hasattr(self, '_freq_btn_scan'):
            self._freq_btn_scan.setText(lm('kw_freq_scan_btn'))
        if hasattr(self, '_freq_btn_clear'):
            self._freq_btn_clear.setText(lm('kw_freq_clear_btn'))

    def update_config(self):
        """外部配置变化时刷新字体与视图"""
        self._load_config()
        self._rejected_confirm_disabled = ConfigManager.get_bool(
            'Frequency', 'reject_confirm_disabled', fallback=False)
        if hasattr(self, 'keyword_list_text'):
            self.keyword_list_text.document().setDefaultFont(self._doc_font())
        if self._initialized:
            self.render_frequency_view()

    def on_external_data_changed(self):
        """关键词数据被其他页修改时刷新"""
        if self._initialized:
            self.render_frequency_view()

    def cleanup(self):
        """退出时终止后台扫描线程"""
        try:
            if self._freq_scan_worker is not None:
                self._freq_scan_worker.cancel()
            if self._freq_scan_thread is not None and self._freq_scan_thread.isRunning():
                self._freq_scan_thread.quit()
                self._freq_scan_thread.wait(1500)
        except Exception:
            pass
        super().cleanup()
