"""关键词频度视图：概览、替换建议、回收站与扫描。"""

import logging
import os
import json
from math import log1p

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QMessageBox, QInputDialog, QApplication, QProgressDialog,
    QDialog, QFormLayout, QComboBox, QDialogButtonBox, QCheckBox
)
from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QColor

from ...core.config_manager import ConfigManager
from ...core.language_manager import language_manager
from ...core.theme_manager import theme_manager
from ...core.file_manager import get_novel_config_dir, get_novel_dir
from ...models.keyword_manager import keyword_manager

logger = logging.getLogger(__name__)


class KeywordFrequencyViewMixin:
    def _freq_heat_color(self, heat_factor):
        """计算热度颜色"""
        r = int(10 + heat_factor * (0 - 10))
        g = int(60 + heat_factor * (255 - 60))
        b = int(40 + heat_factor * (65 - 40))
        return f"#{r:02x}{g:02x}{b:02x}"

    def _freq_word_color(self):
        """词条名颜色：custom 模式用配置色；auto 模式亮底黑字 / 暗底蓝字"""
        mode = ConfigManager.get('Frequency', 'word_color_mode', fallback='auto')
        if mode == 'custom':
            custom = (ConfigManager.get('Frequency', 'word_color_custom',
                                        fallback='') or '').strip()
            if custom:
                return custom
        if theme_manager.is_dark:
            return self._t('accent_color', '#4C9AFF')
        return self._t('fg_color', '#212529')

    def render_frequency_view(self):
        """渲染词频分析视图"""
        # KeywordTab 工具栏控件（FrequencyTab 中不存在这些控件）
        for attr, visible in (('search_bar', False), ('_filter_panel', False),
                              ('_layout_save_btn', False), ('_layout_reset_btn', False),
                              ('_isolated_btn', True), ('_export_png_btn', False),
                              ('_freq_tab_bar', True), ('_list_type_filter', False)):
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.setVisible(visible)
        
        novel_dir = get_novel_dir()
        if not os.path.exists(novel_dir):
            self.keyword_list_text.setHtml(
                f"<p style='color:{self._t('warn_color', '#FF8C00')};'>"
                f"{language_manager.tr('set_novel_dir_first')}</p>")
            return
        
        page = getattr(self, '_freq_page', 'overview')
        self._freq_page = page
        body_size = self._get_body_size()
        self._update_freq_tab_styles(page)
        
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        rejected_count = 0
        if os.path.exists(freq_file):
            try:
                with open(freq_file, 'r', encoding='utf-8') as f:
                    _fdata = json.load(f)
                rejected_count = len(_fdata.get('rejected_words', []))
            except Exception:
                pass
        self._freq_btn_recycle.setText(
            language_manager.tr('kw_recycle_bin_with_count').format(count=rejected_count)
            if rejected_count else language_manager.tr('kw_freq_recycle_btn'))
        
        html = ""
        data = None
        if os.path.exists(freq_file):
            try:
                with open(freq_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if page == 'overview':
                    html += self._render_freq_overview(data)
                elif page == 'recycle_bin':
                    html += self._render_freq_recycle_bin(data)
                else:
                    html += self._render_freq_replace(data)
            except Exception:
                html += (
                    f"<p style='color:{self._t('error_color', '#DC3545')};'>"
                    f"{language_manager.tr('kw_freq_file_corrupted')}</p>")
        else:
            html += (
                f"<p style='color:{self._t('text_secondary', '#6C757D')};'>"
                f"{language_manager.tr('kw_freq_no_data')}</p>")

        self._freq_data = data
        self.keyword_list_text.setHtml(html)

    def _handle_freq_overview_batch_reject(self):
        """批量剔除选中的词"""
        if not self._selected_freq_words:
            return
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        rejected = data.setdefault('rejected_words', [])
        for word in list(self._selected_freq_words):
            if word not in rejected:
                rejected.append(word)
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self._selected_freq_words.clear()
        self.render_frequency_view()

    def _handle_freq_recycle_add_stopwords(self, words):
        sw_file = os.path.join(get_novel_config_dir(), "user_stopwords.json")
        # 权威格式与 create_tab 模板一致：{"stopwords": [...], "regex_patterns": [...]}
        # 兼容读取旧版纯 list 格式，写回时统一为 dict
        existing = {"stopwords": [], "regex_patterns": []}
        if os.path.exists(sw_file):
            try:
                with open(sw_file, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    existing["stopwords"] = list(loaded.get("stopwords", []))
                    existing["regex_patterns"] = list(loaded.get("regex_patterns", []))
                elif isinstance(loaded, list):
                    existing["stopwords"] = loaded
            except Exception:
                pass
        changed = False
        for w in words:
            if w not in existing["stopwords"]:
                existing["stopwords"].append(w)
                changed = True
        if changed:
            with open(sw_file, 'w', encoding='utf-8') as f:
                json.dump(existing, f, ensure_ascii=False, indent=2)
        # 从回收桶移除已加入停用词的词
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if os.path.exists(freq_file):
            with open(freq_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            rejected = data.get('rejected_words', [])
            data['rejected_words'] = [w for w in rejected if w not in words]
            with open(freq_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        self._selected_rejected_words.difference_update(words)
        self.render_frequency_view()

    def _handle_freq_recycle_restore(self, words):
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        rejected = data.get('rejected_words', [])
        data['rejected_words'] = [w for w in rejected if w not in words]
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self._selected_rejected_words.difference_update(words)
        self.render_frequency_view()

    def _handle_freq_overview_toggle_all(self):
        """全选/取消全选总览页所有词"""
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        words = data.get('words', {})
        rejected_words = set(data.get('rejected_words', []))
        visible_words = [w for w in words if w not in rejected_words]

        all_checked = all(w in self._selected_freq_words for w in visible_words) if visible_words else False
        if all_checked:
            self._selected_freq_words.clear()
        else:
            for w in visible_words:
                self._selected_freq_words.add(w)
        self.render_frequency_view()

    def _render_freq_overview(self, data):
        """渲染词频总览"""
        lm = language_manager.tr
        html = ""
        words = data.get('words', {})
        total_chapters = data.get('total_chapters', 0)
        is_replace = data.get('is_replace', {})
        body_size = self._get_body_size()
        body_color = self._get_body_color()
        fs_small = max(10, int(body_size * 0.8))
        
        max_count = 0
        matched = 0
        for w, info in words.items():
            cnt = info.get('total_occurrences', 0)
            if cnt > max_count:
                max_count = cnt
            if info.get('type', '?') != '?':
                matched += 1
        
        if max_count == 0:
            max_count = 1
        log_max = log1p(max_count)
        
        accent_color = self._t('accent_color', '#0078D4')
        text_secondary = self._t('text_secondary', '#6C757D')
        warn_color = self._t('warn_color', '#FF8C00')
        border_color = self._t('border_color', '#DEE2E6')
        body_color = self._get_body_color()
        error_color = self._t('error_color', '#DC3545')

        # --- 顶部 KPI 四卡 ---
        html += self._kw_kpi_grid([
            (lm('kw_kpi_chapters'), total_chapters, accent_color),
            (lm('kw_kpi_words'), len(words), accent_color),
            (lm('kw_kpi_matched'), matched, self._t('success_color', '#28A745')),
            (lm('kw_kpi_unmatched'), len(words) - matched, warn_color),
        ])

        # --- 扫描信息 + TOP5 ---
        top5 = sorted(words.items(), key=lambda x: x[1].get('total_occurrences', 0), reverse=True)[:5]
        top5_str = '&nbsp;&nbsp;'.join(
            f"{self._kw_badge(w, accent_color, solid=False)}"
            f"<span style='color:{text_secondary};font-size:{fs_small}px;'>"
            f"&nbsp;{info.get('total_occurrences', 0)}</span>"
            for w, info in top5
        )
        html += (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:12px;'>"
            f"<tr><td align='left' style='color:{text_secondary};font-size:{fs_small}px;'>"
            f"{lm('kw_last_scan').format(time=data.get('scan_time', '?'))}</td></tr>"
            f"<tr><td align='left' style='padding-top:6px;'>"
            f"<span style='color:{text_secondary};font-size:{fs_small}px;'>{lm('kw_top5_label')}</span>"
            f"{top5_str}</td></tr></table>"
        )

        # --- 明细表 ---
        sorted_words = sorted(words.items(), key=lambda x: x[1].get('total_occurrences', 0), reverse=True)
        rejected_words = set(data.get('rejected_words', []))
        visible_words = [w for w, _ in sorted_words if w not in rejected_words]
        all_checked = all(w in self._selected_freq_words for w in visible_words) if visible_words else False
        master_check = '☑' if all_checked else '☐'

        th_style = (
            f"background-color:{self._kw_soft_bg(accent_color)};"
            f"border-bottom:2px solid {accent_color};padding:8px 6px;"
            f"color:{accent_color};font-weight:bold;"
        )
        header = (
            f"<tr>"
            f"<td width='34' align='center' style='{th_style}'>"
            f"<a href='freq:overview:toggle_all' style='color:{accent_color};"
            f"text-decoration:none;font-size:16px;'>{master_check}</a></td>"
            f"<td align='left' style='{th_style}'>{lm('kw_col_word')}</td>"
            f"<td width='90' align='center' style='{th_style}'>{lm('kw_col_type')}</td>"
            f"<td width='60' align='center' style='{th_style}'>{lm('kw_col_chapters')}</td>"
            f"<td width='60' align='right' style='{th_style}'>{lm('kw_col_count')}</td>"
            f"<td width='150' align='left' style='{th_style}'>{lm('kw_col_heat')}</td>"
            f"<td width='64' align='center' style='{th_style}'>{lm('actions')}</td>"
            f"</tr>"
        )

        rows = ''
        for idx, (word, info) in enumerate(sorted_words):
            if word in rejected_words:
                continue
            wtype = info.get('type', '?')
            ch_count = len(info.get('chapters', {}))
            total = info.get('total_occurrences', 0)
            hf = log1p(total) / log_max
            hc = self._freq_heat_color(hf)
            is_replaced = word in is_replace
            checked = '☑' if word in self._selected_freq_words else '☐'

            if is_replaced:
                target = is_replace[word]
                name_display = (
                    f"<span style='color:{text_secondary};'>{word}</span>"
                    f"<span style='color:{text_secondary};font-size:{fs_small}px;'>"
                    f"&nbsp;→&nbsp;{target}</span>"
                )
            else:
                name_display = (
                    f"<span style='color:{self._freq_word_color()};"
                    f"font-weight:bold;'>{word}</span>"
                )

            if wtype == '?':
                type_cell = f"<span style='color:{warn_color};font-size:{fs_small}px;'>{lm('kw_kpi_unmatched')}</span>"
            else:
                type_cell = self._kw_badge(
                    self._list_type_labels().get(wtype, wtype),
                    self._kw_color(wtype),
                    solid=False,
                )

            bar_px = max(2, int(hf * 96))
            rest_px = 96 - bar_px
            row_bg = (f"bgcolor='{self._kw_row_alt()}'" if idx % 2 == 0 else '')
            cell_style = f"border-bottom:1px solid {border_color};padding:6px;"

            rows += (
                f"<tr {row_bg}>"
                f"<td align='center' style='{cell_style}'>"
                f"<a href='freq:overview:toggle:{word}' style='color:{accent_color};"
                f"text-decoration:none;font-size:16px;'>{checked}</a></td>"
                f"<td align='left' style='{cell_style}font-size:{body_size}px;'>{name_display}</td>"
                f"<td align='center' style='{cell_style}'>{type_cell}</td>"
                f"<td align='center' style='{cell_style}color:{body_color};"
                f"font-size:{fs_small}px;'>{ch_count}</td>"
                f"<td align='right' style='{cell_style}color:{body_color};"
                f"font-size:{fs_small}px;'>{total}</td>"
                f"<td align='left' style='{cell_style}'>"
                f"<table cellspacing='0' cellpadding='0'><tr>"
                f"<td width='{bar_px}' bgcolor='{hc}'><font size='1'>&nbsp;</font></td>"
                f"<td width='{rest_px}' bgcolor='{self._kw_mix(hc, 0.10)}'><font size='1'>&nbsp;</font></td>"
                f"<td style='color:{text_secondary};font-size:11px;'>&nbsp;{int(hf * 100)}%</td>"
                f"</tr></table></td>"
                f"<td align='center' style='{cell_style}'>"
                f"{self._kw_button(f'freq:reject:{word}', lm('kw_reject_btn'), error_color, solid=False, size=fs_small)}"
                f"</td>"
                f"</tr>"
            )

        html += (
            f"<table width='100%' cellspacing='0' cellpadding='0' "
            f"style='margin-bottom:16px;'>{header}{rows}</table>"
        )

        sel_count = len(self._selected_freq_words)
        if sel_count:
            html += (
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:16px;'>"
                f"<tr><td style='border:1px solid {accent_color};"
                f"background-color:{self._kw_soft_bg(accent_color)};padding:10px 16px;'>"
                f"<span style='color:{body_color};font-size:{body_size}px;'>"
                f"{lm('kw_selected_words').format(count=sel_count)}&nbsp;&nbsp;&nbsp;</span>"
                f"{self._kw_button('freq:overview:batch_reject', lm('kw_batch_reject').format(count=sel_count), error_color)}"
                f"</td></tr></table>"
            )
        return html

    def _handle_freq_clear_records(self):
        reply = QMessageBox.question(
            self, language_manager.tr('kw_clear_records_title'),
            language_manager.tr('kw_clear_records_message'),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        rejected = data.get('rejected_words', [])
        keep = {}
        if rejected:
            keep['rejected_words'] = rejected
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(keep, f, ensure_ascii=False, indent=2)
        self.render_frequency_view()

    def _handle_freq_recycle_toggle(self, word):
        if word in self._selected_rejected_words:
            self._selected_rejected_words.discard(word)
        else:
            self._selected_rejected_words.add(word)
        self.render_frequency_view()

    def _handle_freq_recycle_toggle_all(self):
        """全选/取消全选回收桶"""
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        rejected = data.get('rejected_words', [])
        all_checked = all(w in self._selected_rejected_words for w in rejected) if rejected else False
        if all_checked:
            self._selected_rejected_words.clear()
        else:
            for w in rejected:
                self._selected_rejected_words.add(w)
        self.render_frequency_view()

    def _handle_freq_replace(self, stale_word):
        """处理词频替换操作"""
        lm = language_manager.tr
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        keywords_list = keyword_manager.load_keywords()
        kw_names = [kw.get('name', '') for kw in keywords_list if kw.get('type', '?') != '?']
        
        dialog = QDialog(self)
        dialog.setWindowTitle(lm('kw_replace_relation_title').format(word=stale_word))
        layout = QFormLayout(dialog)
        combo = QComboBox()
        combo.addItems(kw_names)
        layout.addRow(lm('kw_replace_relation_prompt').format(word=stale_word), combo)
        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addRow(btn_box)
        
        if dialog.exec_() == QDialog.Accepted:
            target = combo.currentText()
            if target:
                data.setdefault('is_replace', {})[stale_word] = target
                with open(freq_file, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                self.render_frequency_view()

    def _start_frequency_scan(self):
        """启动词频扫描（后台线程执行）"""
        from ...models.keyword_manager import KeywordManager

        novel_dir = get_novel_dir()
        if not os.path.exists(novel_dir):
            QMessageBox.warning(self, language_manager.tr('prompt'), language_manager.tr('set_novel_dir_first'))
            return

        if hasattr(self, '_freq_scan_thread') and self._freq_scan_thread is not None and self._freq_scan_thread.isRunning():
            QMessageBox.information(self, language_manager.tr('prompt'), language_manager.tr('scan_in_progress'))
            return

        from PyQt5.QtCore import QThread, QObject, pyqtSignal

        class ScanWorker(QObject):
            finished = pyqtSignal(object)
            error_signal = pyqtSignal(str)

            def __init__(self, novel_dir):
                super().__init__()
                self._novel_dir = novel_dir
                self._cancelled = False

            def cancel(self):
                self._cancelled = True

            def run(self):
                try:
                    result = KeywordManager.scan_frequency(self._novel_dir)
                    if not self._cancelled:
                        self.finished.emit(result)
                except Exception as e:
                    self.error_signal.emit(str(e))

        worker = ScanWorker(novel_dir)
        thread = QThread()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(thread.quit)
        worker.error_signal.connect(thread.quit)

        progress = QProgressDialog(
            language_manager.tr('kw_scanning_frequency'), language_manager.tr('cancel'), 0, 0, self)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(500)
        progress.setCancelButtonText(language_manager.tr('cancel'))
        progress.show()

        progress.canceled.connect(worker.cancel)
        progress.canceled.connect(thread.quit)

        def cleanup():
            self._freq_scan_thread = None
            self._freq_scan_worker = None

        def on_result(data):
            progress.close()
            if data and data.get('words'):
                freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
                try:
                    with open(freq_file, 'w', encoding='utf-8') as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                    logger.info(f"词频数据已保存: {freq_file}")
                except Exception as e:
                    logger.error(f"保存词频数据失败: {e}")
            cleanup()
            try:
                self._handle_breakpoint_prompt(data)
            except Exception as e:
                logger.error(f"断点词询问流程异常: {e}")
            try:
                self._handle_scan_suggestions(data)
            except Exception as e:
                logger.error(f"扫描建议流程异常: {e}")
            self.render_frequency_view()

        def on_error(err):
            progress.close()
            QMessageBox.critical(self, language_manager.tr("error"), f"{language_manager.tr('freq_scan_failed')}:\n{err}")
            cleanup()

        worker.finished.connect(on_result)
        worker.error_signal.connect(on_error)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)

        self._freq_scan_worker = worker
        self._freq_scan_thread = thread
        thread.start()
        logger.info("词频扫描已启动（后台线程）")

    def _handle_freq_recycle_clear(self):
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        data['rejected_words'] = []
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self._selected_rejected_words.clear()
        self.render_frequency_view()

    def _render_freq_replace(self, data):
        """渲染替换关联页面"""
        lm = language_manager.tr
        html = ""
        words = data.get('words', {})
        total_chapters = data.get('total_chapters', 0)
        is_replace = data.get('is_replace', {})
        split_idx = max(1, total_chapters // 3)
        body_size = self._get_body_size()
        body_color = self._get_body_color()
        fs_small = max(10, int(body_size * 0.8))
        
        keywords_list = keyword_manager.load_keywords()
        kw_names = [kw.get('name', '') for kw in keywords_list if kw.get('type', '?') != '?']
        
        accent_color = self._t('accent_color', '#0078D4')
        text_secondary = self._t('text_secondary', '#6C757D')
        border_color = self._t('border_color', '#DEE2E6')
        error_color = self._t('error_color', '#DC3545')
        warning_color = self._t('warning_color', '#FFC107')
        stale_candidates = [(w, info) for w, info in words.items() if info.get('is_stale', False) or w in is_replace]
        if not stale_candidates:
            html += f"<p style='color:{text_secondary}; font-size:{body_size}px;'>{lm('kw_no_stale_candidates')}</p>"
            return html

        html += f"<p style='color:{body_color}; font-size:{body_size}px; margin-bottom:12px;'>{lm('kw_stale_intro')}</p>"

        th_style = (
            f"background-color:{self._kw_soft_bg(accent_color)};"
            f"border-bottom:2px solid {accent_color};padding:8px 6px;"
            f"color:{accent_color};font-weight:bold;"
        )
        html += "<table width='100%' cellspacing='0' cellpadding='0'>"
        html += (
            f"<tr>"
            f"<td align='left' style='{th_style}'>{lm('kw_col_stale_word')}</td>"
            f"<td align='center' style='{th_style}'>{lm('kw_col_front_period').format(end=split_idx)}</td>"
            f"<td align='center' style='{th_style}'>{lm('kw_col_back_period').format(start=split_idx + 1, end=total_chapters)}</td>"
            f"<td align='center' style='{th_style}'>{lm('kw_col_last_seen')}</td>"
            f"<td align='center' style='{th_style}'>{lm('kw_col_replace_with')}</td>"
            f"<td align='center' style='{th_style}'>{lm('actions')}</td>"
            f"</tr>"
        )

        for idx, (word, info) in enumerate(stale_candidates):
            dist = info.get('chapter_distribution', [])
            front_count = sum(dist[:split_idx]) if dist else 0
            back_count = sum(dist[split_idx:]) if dist else 0

            last_ch = "?"
            chapters_dict = info.get('chapters', {})
            if chapters_dict:
                ch_nums = sorted(int(k) for k in chapters_dict.keys())
                if ch_nums:
                    last_ch = lm('kw_chapter_n').format(n=ch_nums[-1])

            row_bg = (f"bgcolor='{self._kw_row_alt()}'" if idx % 2 == 0 else '')
            cell = f"border-bottom:1px solid {border_color};padding:6px;"
            num_cell = f"{cell}text-align:center;color:{body_color};font-size:{fs_small}px;"

            if word in is_replace:
                target = is_replace[word]
                html += (
                    f"<tr {row_bg}>"
                    f"<td style='{cell}color:{text_secondary};font-size:{body_size}px;'>{word}</td>"
                    f"<td style='{num_cell}'>{front_count}</td>"
                    f"<td style='{num_cell}'>{back_count}</td>"
                    f"<td style='{num_cell}'>{last_ch}</td>"
                    f"<td align='center' style='{cell}'>"
                    f"{self._kw_badge(target, accent_color, solid=False)}</td>"
                    f"<td align='center' style='{cell}'>"
                    f"{self._kw_button(f'freq:unreplace:{word}', lm('kw_unlink_btn'), error_color, solid=False, size=fs_small)}"
                    f"</td></tr>"
                )
            else:
                html += (
                    f"<tr {row_bg}>"
                    f"<td style='{cell}color:{warning_color};font-size:{body_size}px;"
                    f"font-weight:bold;'>{word}</td>"
                    f"<td style='{num_cell}'>{front_count}</td>"
                    f"<td style='{num_cell}'>{back_count}</td>"
                    f"<td style='{num_cell}'>{last_ch}</td>"
                    f"<td align='center' style='{cell}'>—</td>"
                    f"<td align='center' style='{cell}'>"
                    f"{self._kw_button(f'freq:replace:{word}', lm('kw_select_target_btn'), accent_color, solid=False, size=fs_small)}"
                    f"</td></tr>"
                )
        html += "</table>"
        return html

    def _render_freq_recycle_bin(self, data):
        """渲染回收桶"""
        lm = language_manager.tr
        body_size = self._get_body_size()
        body_color = self._get_body_color()
        fs_small = max(10, int(body_size * 0.8))
        accent_color = self._t('accent_color', '#0078D4')
        border_color = self._t('border_color', '#DEE2E6')
        text_secondary = self._t('text_secondary', '#6C757D')

        rejected = data.get('rejected_words', [])
        if not rejected:
            return (
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:16px;'>"
                f"<tr><td align='center' style='border:1px solid {border_color};"
                f"padding:40px;color:{text_secondary};font-size:{body_size}px;'>"
                f"{lm('kw_recycle_empty')}</td></tr></table>"
            )

        html = (
            f"<p style='color:{text_secondary};font-size:{fs_small}px;margin:0 0 12px 0;'>"
            f"{lm('kw_recycle_summary').format(count=len(rejected))}</p>"
        )

        th_style = (
            f"background-color:{self._kw_soft_bg(accent_color)};"
            f"border-bottom:2px solid {accent_color};padding:8px 6px;"
            f"color:{accent_color};font-weight:bold;"
        )
        all_checked_recycle = all(w in self._selected_rejected_words for w in rejected)
        master_check_r = '☑' if all_checked_recycle else '☐'
        html += (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:16px;'>"
            f"<tr>"
            f"<td width='40' align='center' style='{th_style}'>"
            f"<a href='freq:recycle:toggle_all' style='color:{accent_color};"
            f"text-decoration:none;font-size:16px;'>{master_check_r}</a></td>"
            f"<td align='left' style='{th_style}'>{lm('kw_col_word')}</td>"
            f"<td width='200' align='center' style='{th_style}'>{lm('actions')}</td>"
            f"</tr>"
        )

        for idx, word in enumerate(rejected):
            checked = '☑' if word in self._selected_rejected_words else '☐'
            row_bg = (f"bgcolor='{self._kw_row_alt()}'" if idx % 2 == 0 else '')
            cell = f"border-bottom:1px solid {border_color};padding:6px;"
            html += (
                f"<tr {row_bg}>"
                f"<td align='center' style='{cell}'>"
                f"<a href='freq:recycle:toggle:{word}' style='color:{accent_color};"
                f"text-decoration:none;font-size:16px;'>{checked}</a></td>"
                f"<td align='left' style='{cell}font-size:{body_size}px;color:{body_color};'>"
                f"{word}</td>"
                f"<td align='center' style='{cell}'>"
                f"{self._kw_button(f'freq:recycle:restore:{word}', lm('kw_restore_btn'), accent_color, solid=False, size=fs_small)}"
                f"&nbsp;"
                f"{self._kw_button(f'freq:recycle:add_stopwords:{word}', lm('kw_add_stopwords_btn'), text_secondary, solid=False, size=fs_small)}"
                f"</td></tr>"
            )

        html += "</table>"

        sel_count = len(self._selected_rejected_words)
        html += (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:8px;'>"
            f"<tr><td style='padding:4px 0;'>"
            f"{self._kw_button('freq:recycle:clear', lm('kw_clear_all_btn'), text_secondary, solid=False, size=fs_small)}"
        )
        if sel_count:
            html += (
                f"&nbsp;&nbsp;"
                f"{self._kw_button('freq:recycle:restore_selected', lm('kw_restore_selected').format(count=sel_count), accent_color, size=fs_small)}"
                f"&nbsp;&nbsp;"
                f"{self._kw_button('freq:recycle:add_stopwords_selected', lm('kw_add_stopwords_selected').format(count=sel_count), accent_color, solid=False, size=fs_small)}"
            )
        html += "</td></tr></table>"
        return html

    def _handle_freq_reject(self, word):
        """剔除关键词（移至回收桶）"""
        lm = language_manager.tr
        if not self._rejected_confirm_disabled:
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Question)
            msg.setWindowTitle(lm('kw_reject_confirm_title'))
            msg.setText(lm('kw_reject_confirm_message').format(word=word))
            cb = QCheckBox(lm('kw_dont_ask_again'))
            msg.setCheckBox(cb)
            msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            msg.setDefaultButton(QMessageBox.Yes)
            if msg.exec_() != QMessageBox.Yes:
                return
            if cb.isChecked():
                self._rejected_confirm_disabled = True
                ConfigManager.set('Frequency', 'reject_confirm_disabled', '1')

        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return

        try:
            with open(freq_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            data = {}

        rejected = data.setdefault('rejected_words', [])
        if word not in rejected:
            rejected.append(word)
        with open(freq_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self.render_frequency_view()

    def _handle_freq_unreplace(self, stale_word):
        """取消词频替换"""
        freq_file = os.path.join(get_novel_config_dir(), ".frequency.json")
        if not os.path.exists(freq_file):
            return
        
        with open(freq_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        if 'is_replace' in data and stale_word in data['is_replace']:
            del data['is_replace'][stale_word]
            with open(freq_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        self.render_frequency_view()

    def _update_freq_tab_styles(self, active_page):
        from ...core.theme_manager import theme_manager
        accent = theme_manager.get('accent_color', '#0078D4')
        bg = theme_manager.get('card_bg', '#FFFFFF')
        fg = theme_manager.get('fg_color', '#212529')
        bdr = theme_manager.get('border_color', '#DEE2E6')
        btn_r = theme_manager.get('button_radius', '6px')
        # hover/按下用 fg 混入卡片底，亮暗主题均自适应
        hover = self._kw_mix(fg, 0.08)
        pressed = self._kw_mix(fg, 0.16)
        tabs = [
            (self._freq_btn_overview, 'overview'),
            (self._freq_btn_replace, 'replace'),
            (self._freq_btn_recycle, 'recycle_bin'),
        ]
        for btn, page in tabs:
            if page == active_page:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {accent};
                        color: {theme_manager.get('on_accent', '#FFFFFF')};
                        border: none;
                        border-radius: {btn_r};
                        padding: 6px 18px;
                        font-size: 14px;
                        font-weight: bold;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {bg};
                        color: {fg};
                        border: 1px solid {bdr};
                        border-radius: {btn_r};
                        padding: 6px 18px;
                        font-size: 14px;
                    }}
                    QPushButton:hover {{ background-color: {hover}; }}
                    QPushButton:pressed {{ background-color: {pressed}; }}
                """)

    def _switch_freq_page(self, page):
        self._freq_page = page
        self.render_frequency_view()
