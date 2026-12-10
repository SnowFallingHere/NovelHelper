"""关键词卡片视图：人物/地点/物品/技能/时间点卡片。"""

import json
import os

from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextBrowser
from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QColor

from ...core.file_manager import get_novel_config_dir
from ...core.language_manager import language_manager
from ...core.theme_manager import theme_manager
from ...models.keyword_manager import keyword_manager


class KeywordCardViewMixin:
    def _render_timeline_point_card(self, point_name):
        """渲染时间点卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        tp_kw = None
        for kw in keywords:
            if kw.get('type') == 'time_point' and kw.get('name') == point_name:
                tp_kw = kw
                break
        if not tp_kw:
            self._render_character_list()
            return

        name = tp_kw.get('name', '?')
        desc = tp_kw.get('description', '')
        status = tp_kw.get('status', '')
        related = [rel.get('target') for rel in tp_kw.get('relationships', []) if isinstance(rel, dict)]

        related_chars, related_events, related_foreshadowing = [], [], []
        for kw in keywords:
            r_name = kw.get('name', '')
            if r_name not in related:
                continue
            t = kw.get('type', '')
            if t == 'character':
                related_chars.append(r_name)
            elif t == 'adventure':
                related_events.append(r_name)
            elif t == 'foreshadowing':
                related_foreshadowing.append(r_name)

        accent = self._kw_color('time_point')

        subtitle_html = (f"<b>{lm('kw_progress_status_label')}</b> {status}" if status else '')
        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, subtitle_html=subtitle_html,
        )

        if related_chars:
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{c}', c)) for c in related_chars
            )
            html += self._kw_section(lm('kw_section_related_characters'), self._kw_color('character'), items_html)
        if related_events:
            ec = self._kw_color('adventure')
            items_html = ''.join(
                self._kw_item(
                    f"<span style='color:{self._kw_text_color(ec)};'>{e}</span>")
                for e in related_events
            )
            html += self._kw_section(lm('kw_section_related_events'), ec, items_html)
        if related_foreshadowing:
            fc = self._kw_color('foreshadowing')
            items_html = ''.join(
                self._kw_item(
                    f"<span style='color:{self._kw_text_color(fc)};'>{f_}</span>")
                for f_ in related_foreshadowing
            )
            html += self._kw_section(lm('kw_section_related_foreshadowing'), fc, items_html)

        self.keyword_list_text.setHtml(html)

    def _render_character_card(self, char_name):
        """渲染人物卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        if not keywords:
            self.keyword_list_text.setHtml(f"<p>{lm('kw_no_keywords')}</p>")
            return

        char_kw = None
        for kw in keywords:
            if kw.get('type') == 'character' and kw.get('name') == char_name:
                char_kw = kw
                break

        if not char_kw:
            self._render_character_list()
            return

        name = char_kw.get('name', '?')
        desc = char_kw.get('description', '')
        related_names = [rel.get('target') for rel in char_kw.get('relationships', [])]

        # --- 势力归属 ---
        belongings = []
        for rel in char_kw.get('relationships', []):
            if rel.get('type') == 'belongs_to':
                belongings.append({
                    'target': rel.get('target', ''),
                    'role': rel.get('role', ''),
                    'description': rel.get('description', ''),
                })

        # --- 分类关联 ---
        buckets = {
            'skill': [], 'item': [], 'location': [],
            'relationship': [], 'foreshadowing': [],
            'other': [],
        }
        for r_name in related_names:
            for kw in keywords:
                if kw.get('name') == r_name:
                    t = kw.get('type', 'custom')
                    entry = (r_name, kw.get('description', ''))
                    if t in buckets:
                        buckets[t].append(entry)
                    else:
                        buckets['other'].append(entry)
                    break

        # --- 被引用（他人把本人物作为关联目标）---
        referenced_by = []
        for kw in keywords:
            if kw.get('name') == char_name:
                continue
            if kw.get('type') == 'character' and any(
                rel.get('target') == name for rel in kw.get('relationships', [])
            ):
                referenced_by.append(kw.get('name', '?'))

        accent = self._kw_color('character')

        # --- 主卡 ---
        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, edit_link=f'edit_desc:{name}',
        )

        # --- 久未出场提醒 ---
        remind = char_kw.get('reminder') or {}
        if remind.get('active'):
            m = self._kw_metrics()
            warning = self._t('warning_color', '#FFC107')
            border_color = self._t('border_color', '#DEE2E6')
            fs_desc = max(10, int(self._get_body_size() * 0.9))
            html += (
                f"<table width='100%' cellspacing='0' cellpadding='0' "
                f"style='margin-top:{m['gap']}px;'>"
                f"<tr><td style='border:1px solid {border_color};"
                f"border-left:3px solid {warning};"
                f"background-color:{self._kw_soft_bg(warning)};"
                f"padding:{m['pad_v']}px {m['pad_h']}px;'>"
                f"<p style='color:{self._kw_text_color(warning)};margin:0;"
                f"font-weight:bold;font-size:{self._kw_h2()}px;"
                f"font-family:{self.kwlist_font_family};'>{lm('kw_reminder_title')}</p>"
                f"<p style='color:{self._kw_text_color(warning)};"
                f"margin:{max(2, m['item_v'] // 2)}px 0 0 0;font-size:{fs_desc}px;"
                f"font-family:{self.kwlist_font_family};'>"
                f"{lm('kw_reminder_detail').format(chapter=remind.get('last_seen_chapter', '?'), gap=remind.get('gap', '?'))}</p>"
                f"</td></tr></table>"
            )

        # --- 势力归属 ---
        if belongings:
            border_color = self._t('border_color', '#DEE2E6')
            text_sec = self._t('text_secondary', '#6C757D')
            body_size = self._get_body_size()
            m = self._kw_metrics()
            fs_desc = max(10, int(body_size * 0.78))
            warning = self._t('warning_color', '#FFC107')
            success = self._t('success_color', '#28A745')

            rows = ''
            for belong in belongings:
                target = belong.get('target', '')
                role = belong.get('role', '')
                bdesc = belong.get('description', '')
                cell = (
                    f"<td style='border-bottom:1px solid {border_color};"
                    f"padding:{m['item_v']}px 0;'>"
                    f"{self._kw_link(f'faction:{target}', target, color=success, bold=True)}"
                )
                if role:
                    cell += (
                        f"<span style='color:{text_sec};font-size:{fs_desc}px;'>"
                        f"&nbsp;&nbsp;({role})</span>"
                    )
                if bdesc:
                    cell += (
                        f"<br><span style='color:{text_sec};font-size:{fs_desc}px;'>"
                        f"&nbsp;&nbsp;&nbsp;{bdesc}</span>"
                    )
                cell += "</td>"
                rows += f"<tr>{cell}</tr>"

            html += (
                f"<table width='100%' cellspacing='0' cellpadding='0' "
                f"style='margin-top:{m['gap']}px;'>"
                f"<tr><td style='border:1px solid {border_color};border-left:3px solid {warning};"
                f"background-color:{self._kw_soft_bg(warning)};"
                f"padding:{m['pad_v']}px {m['pad_h']}px {m['item_v']}px {m['pad_h']}px;'>"
                f"<p style='color:{self._kw_text_color(warning)};"
                f"margin:0 0 {max(2, m['item_v'] // 2)}px 0;"
                f"font-size:{self._kw_h2()}px;"
                f"font-weight:bold;font-family:{self.kwlist_font_family};'>{lm('kw_section_belonging')}</p>"
                f"<table width='100%' cellspacing='0' cellpadding='0'>{rows}</table>"
                f"</td></tr></table>"
            )

        # --- 各 section ---
        # 顺序和类型标签统一
        section_defs = [
            (lm('kw_section_skill'),     'skill',        '#ffe66d'),
            (lm('kw_section_item'),      'item',         '#dda0dd'),
            (lm('kw_section_location'),  'location',     '#00ccff'),
            (lm('kw_section_relationship'), 'relationship', '#cc66ff'),
            (lm('kw_section_foreshadowing'), 'foreshadowing','#ff8c42'),
            (lm('kw_section_related_characters'),  'other',        accent),
        ]
        for sec_label, bucket, fallback_color in section_defs:
            items = buckets[bucket]
            if not items:
                continue
            color = self._kw_color(bucket, fallback=fallback_color)
            items_html = ''
            for item_name, item_desc in items:
                label = self._kw_link(f'card:{item_name}', item_name, color=color)
                items_html += self._kw_item(label, desc=item_desc)
            html += self._kw_section(sec_label, color, items_html)

        # --- 被以下人物提及 ---
        if referenced_by:
            items_html = ''
            for ref_name in referenced_by:
                label = self._kw_link(f'card:{ref_name}', ref_name)
                items_html += self._kw_item(label)
            html += self._kw_section(lm('kw_section_mentioned_by'), accent, items_html)

        # --- 曾用称谓（词频扫描生成的别名）---
        freq_file = os.path.join(get_novel_config_dir(), '.frequency.json')
        if os.path.exists(freq_file):
            try:
                with open(freq_file, 'r', encoding='utf-8') as f:
                    freq_data = json.load(f)
                is_replace = freq_data.get('is_replace', {})
                aliases = [a for a, t in is_replace.items() if t == char_name]
                if aliases:
                    text_sec = self._t('text_secondary', '#6C757D')
                    items_html = ''
                    for alias in aliases:
                        items_html += self._kw_item(
                            f"<span style='color:{text_sec};'>{alias}</span>",
                            bottom_border=False,
                        )
                    html += self._kw_section(lm('kw_section_aliases'), text_sec, items_html)
            except Exception:
                pass

        self.keyword_list_text.setHtml(html)

    def _render_character_list(self):
        """渲染人物列表（卡片列表，与统一模板一致）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        if not keywords:
            self.keyword_list_text.setHtml(f"<p>{lm('kw_no_keywords')}</p>")
            return

        characters = [kw for kw in keywords if kw.get('type') == 'character']
        if not characters:
            self.keyword_list_text.setHtml(f"<p>{lm('kw_no_character_keywords')}</p>")
            return

        fs = self._get_body_size()
        fs_small = max(10, int(fs * 0.82))
        body_color = self._get_body_color()
        ff = self.kwlist_font_family
        text_secondary = self._t('text_secondary', '#6C757D')
        border_color = self._t('border_color', '#DEE2E6')
        accent = self._kw_color('character')

        html = (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:10px;'>"
            f"<tr><td align='left' valign='middle'>"
            f"<span style='color:{accent};font-size:{self._kw_h1()}px;"
            f"font-weight:bold;font-family:{ff};'>{lm('kw_character_list_title')}</span></td>"
            f"<td align='right' valign='middle'>"
            f"{self._kw_badge(lm('kw_people_count').format(count=len(characters)), accent, solid=False)}</td>"
            f"</tr></table>"
            f"<p style='color:{text_secondary};font-size:{fs_small}px;font-family:{ff};"
            f"margin:0 0 10px 0;'>{lm('kw_character_list_hint')}</p>"
        )

        rows = ''
        for char in characters:
            name = char.get('name', '?')
            desc = char.get('description', '')
            short_desc = desc[:80] + '...' if len(desc) > 80 else desc
            cell = (
                f"<td style='border-bottom:1px solid {border_color};padding:8px 0;'>"
                f"{self._kw_link(f'card:{name}', name, color=accent, bold=True)}"
            )
            remind = char.get('reminder') or {}
            if remind.get('active'):
                cell += ' ' + self._kw_badge(
                    lm('kw_reminder_inactive'), self._t('warning_color', '#FFC107'), solid=False)
                cell += (
                    f"<br><span style='color:{text_secondary};font-size:{fs_small}px;"
                    f"font-family:{ff};'>&nbsp;&nbsp;&nbsp;"
                    f"{lm('kw_reminder_tooltip').format(chapter=remind.get('last_seen_chapter', '?'), gap=remind.get('gap', '?'))}</span>")
            if short_desc:
                cell += (
                    f"<br><span style='color:{body_color};font-size:{fs_small}px;"
                    f"font-family:{ff};'>&nbsp;&nbsp;&nbsp;{short_desc}</span>"
                )
            cell += "</td>"
            rows += f"<tr>{cell}</tr>"

        html += f"<table width='100%' cellspacing='0' cellpadding='0'>{rows}</table>"
        self.keyword_list_text.setHtml(html)

    def render_card_view(self):
        """渲染卡片视图"""
        self._set_toolbar_widgets({
            'search_bar': False, '_filter_panel': False,
            '_layout_save_btn': False, '_layout_reset_btn': False,
            '_isolated_btn': False, '_export_png_btn': False,
            '_freq_tab_bar': False})
        self._list_type_filter.setVisible(False)
        self._card_selected_name = None
        # 从列表视图切过来时，必须隐藏卡片滚动区、显示 HTML 浏览器
        if hasattr(self, '_list_cards_scroll'):
            self._list_cards_scroll.setVisible(False)
        self.keyword_list_text.setVisible(True)
        self.keyword_list_text.document().setDefaultFont(self._doc_font())
        self._render_character_list()

    def _render_skill_card(self, skill_name):
        """渲染技能/功法卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        sk_kw = None
        for kw in keywords:
            if kw.get('type') in ('skill', 'technique') and kw.get('name') == skill_name:
                sk_kw = kw
                break
        if not sk_kw:
            self._render_character_list()
            return

        name = sk_kw.get('name', '?')
        kw_type = sk_kw.get('type', 'skill')
        desc = sk_kw.get('description', '')
        grade = sk_kw.get('grade', '')
        element = sk_kw.get('element', '')
        related = [rel.get('target') for rel in sk_kw.get('relationships', []) if isinstance(rel, dict)]

        related_chars = []
        for kw in keywords:
            r_name = kw.get('name', '')
            if r_name in related and kw.get('type') == 'character':
                related_chars.append(r_name)

        accent = self._kw_color(kw_type)
        type_label = lm('kw_technique_label') if kw_type == 'technique' else lm('kw_skill_label')

        badge_html = self._kw_badge(type_label, accent)
        subtitle_parts = []
        if grade:
            subtitle_parts.append(f"<b>{lm('kw_grade_label')}</b> {grade}")
        if element:
            element_color = self._kw_text_color(self._kw_color('element'))
            subtitle_parts.append(
                f"<span style='color:{element_color};'><b>{lm('kw_attribute_label')}</b> {element}</span>"
            )
        subtitle_html = ' &nbsp;|&nbsp; '.join(subtitle_parts) if subtitle_parts else ''

        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, subtitle_html=subtitle_html,
            badge_html=badge_html,
        )

        if related_chars:
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{c}', c)) for c in related_chars
            )
            html += self._kw_section(lm('kw_section_users'), self._kw_color('character'), items_html)

        self.keyword_list_text.setHtml(html)

    def _render_location_card(self, location_name):
        """渲染地点卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        loc_kw = None
        for kw in keywords:
            if kw.get('type') == 'location' and kw.get('name') == location_name:
                loc_kw = kw
                break
        if not loc_kw:
            self._render_character_list()
            return

        name = loc_kw.get('name', '?')
        desc = loc_kw.get('description', '')
        region = loc_kw.get('region', '')
        related = [rel.get('target') for rel in loc_kw.get('relationships', []) if isinstance(rel, dict)]

        related_chars, related_events, related_other = [], [], []
        for kw in keywords:
            r_name = kw.get('name', '')
            if r_name not in related:
                continue
            t = kw.get('type', '')
            if t == 'character':
                related_chars.append(r_name)
            elif t == 'adventure':
                related_events.append(r_name)
            elif t == 'location':
                related_other.append(r_name)

        accent = self._kw_color('location')

        subtitle_html = (
            f"<b>{lm('kw_region_label')}</b> {region}" if region else ''
        )
        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, subtitle_html=subtitle_html,
        )

        # --- 关联人物 ---
        if related_chars:
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{c}', c)) for c in related_chars
            )
            html += self._kw_section(lm('kw_section_related_characters'), self._kw_color('character'), items_html)

        # --- 关联事件 ---
        if related_events:
            items_html = ''.join(
                self._kw_item(f"<span style='color:{self._kw_color('adventure')};'>{e}</span>")
                for e in related_events
            )
            html += self._kw_section(lm('kw_section_related_events'), self._kw_color('adventure'), items_html)

        self.keyword_list_text.setHtml(html)

    def _render_item_card(self, item_name):
        """渲染物品/武器卡片（统一模板版）"""
        lm = language_manager.tr
        keywords = keyword_manager.load_keywords()
        it_kw = None
        for kw in keywords:
            if kw.get('type') in ('item', 'weapon') and kw.get('name') == item_name:
                it_kw = kw
                break
        if not it_kw:
            self._render_character_list()
            return

        name = it_kw.get('name', '?')
        kw_type = it_kw.get('type', 'item')
        desc = it_kw.get('description', '')
        owner = it_kw.get('owner', '')
        grade = it_kw.get('grade', '')
        related = [rel.get('target') for rel in it_kw.get('relationships', []) if isinstance(rel, dict)]

        related_chars, related_items = [], []
        for kw in keywords:
            r_name = kw.get('name', '')
            if r_name not in related:
                continue
            t = kw.get('type', '')
            if t == 'character':
                related_chars.append(r_name)
            elif t in ('item', 'weapon'):
                related_items.append(r_name)

        accent = self._kw_color(kw_type)
        type_label = lm('kw_weapon_label') if kw_type == 'weapon' else lm('kw_item_label')

        # 类型标签（右侧小徽标）
        badge_html = self._kw_badge(type_label, accent)
        # 副标题信息
        subtitle_parts = []
        if owner:
            subtitle_parts.append(f"<b>{lm('kw_holder_label')}</b> {owner}")
        if grade:
            grade_color = self._kw_text_color(self._kw_color('item'))
            subtitle_parts.append(
                f"<span style='color:{grade_color};'><b>{lm('kw_grade_label')}</b> {grade}</span>"
            )
        subtitle_html = ' &nbsp;|&nbsp; '.join(subtitle_parts) if subtitle_parts else ''

        html = self._kw_back_link()
        html += self._kw_title_card(
            title=name, title_color=accent,
            body_html=desc, subtitle_html=subtitle_html,
            badge_html=badge_html,
        )

        if related_chars:
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{c}', c)) for c in related_chars
            )
            html += self._kw_section(lm('kw_section_related_characters'), self._kw_color('character'), items_html)
        if related_items:
            ic = self._kw_color('item')
            items_html = ''.join(
                self._kw_item(self._kw_link(f'card:{i}', i, color=ic))
                for i in related_items
            )
            html += self._kw_section(lm('kw_section_related_items'), ic, items_html)

        self.keyword_list_text.setHtml(html)
