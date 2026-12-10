"""关键词/势力/词频三个标签页共享的样式与 HTML 卡片模板层。

从原 KeywordTab 抽出，供 KeywordTab / FactionTab / FrequencyTab 复用。
"""

import logging

from PyQt5.QtGui import QFont

from ...core.config_manager import ConfigManager
from ...core.language_manager import language_manager
from ...core.theme_manager import theme_manager

logger = logging.getLogger(__name__)


class KeywordStyleMixin:
    """主题取色 + 字号配置 + 统一 HTML 卡片模板"""

    def _load_config(self):
        """加载样式相关配置"""
        self.base_font_size = int(ConfigManager.get('UI', 'base_font_size', fallback='14'))
        self.base_title_size = int(ConfigManager.get('UI', 'base_title_size', fallback='18'))

        # ---- 关键词字体配置 ----
        # 注意：以下 kw_* 值存储在 INI 的 [UI] 节下（如 kw_body_size），
        # 所以从 ConfigManager 读取时必须是 ('UI', 'kw_body_size') 而非 ('Keywords', 'body_size')
        self.kwlist_font_family = ConfigManager.get('UI', 'kwlist_font_family', fallback='Microsoft YaHei')
        self.kw_h1_size = int(ConfigManager.get('UI', 'kw_h1_size', fallback='20'))
        self.kw_h2_size = int(ConfigManager.get('UI', 'kw_h2_size', fallback='16'))
        self.kw_body_size = int(ConfigManager.get('UI', 'kw_body_size', fallback='14'))
        self.kw_link_size = int(ConfigManager.get('UI', 'kw_link_size', fallback='14'))
        self.kw_link_color = ConfigManager.get('UI', 'kw_link_color', fallback='#0078D4')
        self.kw_h1_color = ConfigManager.get('UI', 'kw_h1_color', fallback='#212529')
        self.kw_h2_color = ConfigManager.get('UI', 'kw_h2_color', fallback='#6C757D')
        self.kw_body_color = ConfigManager.get('UI', 'kw_body_color', fallback='#212529')

        # 链接样式
        self.link_bold = ConfigManager.get_bool('UI', 'link_bold', fallback=False)
        self.link_italic = ConfigManager.get_bool('UI', 'link_italic', fallback=True)

        # 图标字体
        self.graph_font_size = int(ConfigManager.get('UI', 'graph_font_size', fallback='14'))

        # 行高
        self.line_height = float(ConfigManager.get('UI', 'line_height', fallback='1.25'))

    def _s(self, size):
        """缩放尺寸（保留接口）"""
        return size

    def _t(self, key, fallback=None):
        """获取当前主题颜色"""
        return theme_manager.get(key, fallback)

    def _is_dark(self):
        """判断当前是否为暗色主题"""
        bg = self._t('bg_color')
        if bg.startswith('#') and len(bg) >= 7:
            r, g, b = int(bg[1:3], 16), int(bg[3:5], 16), int(bg[5:7], 16)
            return (r + g + b) < 384
        return False

    def _theme_colors(self):
        """返回当前主题的 HTML 颜色变量字典"""
        t = theme_manager.get
        return {
            'bg': t('bg_color', '#F8F9FA'),
            'fg': t('fg_color', '#212529'),
            'accent': t('accent_color', '#0078D4'),
            'border': t('border_color', '#D0D4D9'),
            'card_bg': t('card_bg', '#FFFFFF'),
            'hover_bg': t('hover_bg', '#E8E8E8'),
            'text_secondary': t('text_secondary', '#6C757D'),
            'input_bg': t('input_bg', '#FFFFFF'),
            'success': t('success_color', '#28A745'),
            'warning': t('warning_color', '#FFC107'),
            'error': t('error_color', '#DC3545'),
            'graph_accent': t('graph_accent', '#0078D4'),
        }

    def _doc_font(self):
        """QTextDocument 默认字体：用像素字号，与 HTML 内的 font-size:Npx 保持一致。

        若用 QFont(family, N)（点号），N 会被当成点数（25pt≈33px），
        与 HTML 的 25px 混用会导致行高与层级失真。
        """
        font = QFont(self.kwlist_font_family)
        font.setPixelSize(max(8, int(self.kw_body_size)))
        return font

    def _get_link_style(self, color=None):
        c = color if color else self.kw_link_color
        s = f"font-size: {self._s(self.kw_link_size)}px; "
        s += f"color: {c}; "
        if self.link_bold:
            s += "font-weight: bold; "
        if self.link_italic:
            s += "font-style: italic; "
        s += "text-decoration: none;"
        return s

    def _get_h1_size(self):
        return self._s(self.kw_h1_size)

    def _get_h2_size(self):
        return self._s(self.kw_h2_size)

    def _get_body_size(self):
        return self._s(self.kw_body_size)

    def _get_body_color(self):
        """HTML 正文颜色：暗主题下配置色过暗时自动改用主题前景色。"""
        c = self.kw_body_color
        if self._is_dark() and self._kw_luminance(c) < 0.45:
            return self._t('fg_color', '#E8E8E8')
        return c

    def _get_h1_color(self):
        return self.kw_h1_color

    def _get_h2_color(self):
        return self.kw_h2_color

    def _hex_rgba(self, hex_color, alpha):
        h = (hex_color or '').lstrip('#')
        if len(h) == 6:
            try:
                r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
                return f"rgba({r},{g},{b},{alpha})"
            except ValueError:
                pass
        return hex_color

    @staticmethod
    def _list_type_labels():
        lm = language_manager.tr
        return {
            'character': lm('kw_type_role'), 'skill': lm('kw_type_skill'),
            'location': lm('filter_location'), 'item': lm('filter_item'),
            'foreshadowing': lm('filter_foreshadowing'),
            'adventure': lm('filter_adventure'),
            'faction': lm('kw_type_faction'),
            'time_point': lm('filter_time_point'),
            'relationship': lm('filter_relationship'),
            'custom': lm('keyword_type_custom'),
        }

    # ====== 统一 HTML 卡片模板层 ======
    # 所有卡片渲染必须复用以下方法，禁止直接硬编码 border/padding/radius。

    _KW_TYPE_COLORS = {
        'character':    '#0078D4',
        'skill':        '#ffd700',
        'technique':    '#ff66cc',
        'location':     '#00ccff',
        'item':         '#ffcc00',
        'weapon':       '#ff4466',
        'foreshadowing':'#ff8c42',
        'adventure':    '#ff8c42',
        'time_point':   '#ffd700',
        'relationship': '#cc66ff',
        'faction':      '#88ccff',
        'custom':       '#6C757D',
        'element':      '#66ccff',
    }

    def _kw_color(self, kw_type, fallback=None):
        """按关键词类型返回强调色。优先走主题 token 覆盖，没有再用内置映射。"""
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
        }
        token = token_map.get(kw_type)
        if token:
            t = self._t(token)
            if t:
                return t
        return self._KW_TYPE_COLORS.get(kw_type, fallback or '#0078D4')

    def _kw_rgb(self, hex_color):
        """#RRGGBB → (r,g,b)。解析失败回落到主题蓝色。"""
        h = (hex_color or '').lstrip('#')
        if len(h) == 3:
            h = ''.join(c * 2 for c in h)
        if len(h) != 6:
            return (0, 120, 212)
        try:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        except ValueError:
            return (0, 120, 212)

    def _kw_mix(self, hex_color, alpha, base=None):
        """把 hex_color 按 alpha 混到 base 上，返回实色 #RRGGBB。

        QTextBrowser 的 bgcolor 不支持 rgba，必须先算成实色。
        base 缺省用当前主题 card_bg——混白还是混黑由主题决定，
        保证"类型色淡底"在暗主题下不再发白。
        """
        if base is None:
            base = self._t('card_bg', '#FFFFFF')
        r, g, b = self._kw_rgb(hex_color)
        br, bg, bb = self._kw_rgb(base)
        mixed = (
            int(r * alpha + br * (1 - alpha)),
            int(g * alpha + bg * (1 - alpha)),
            int(b * alpha + bb * (1 - alpha)),
        )
        return '#%02X%02X%02X' % mixed

    def _kw_soft_bg(self, color):
        """类型色淡背景（5% 混入主题卡片底），用于卡片/section 底。"""
        return self._kw_mix(color, 0.05)

    def _kw_luminance(self, color):
        r, g, b = self._kw_rgb(color)
        return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0

    def _kw_text_color(self, color, min_lum=0.40):
        """彩色文字的安全色：亮底压暗彩色，暗底直接用原色（亮字更清晰）。"""
        if not color:
            return '#212529'
        if self._is_dark():
            return color
        lum = self._kw_luminance(color)
        if lum <= min_lum:
            return color
        k = min_lum / max(lum, 1e-6)
        r, g, b = self._kw_rgb(color)
        return '#%02X%02X%02X' % (int(r * k), int(g * k), int(b * k))

    def _kw_on_color(self, color):
        """实色底上的文字色：深色底用白字，亮色底用深字。"""
        return '#FFFFFF' if self._kw_luminance(color) <= 0.62 else '#1F2328'

    def _kw_soft_line(self, color):
        """类型色淡分隔线（22% 混入主题卡片底）。"""
        return self._kw_mix(color, 0.22)

    def _kw_row_alt(self):
        """表格交替行底色：前景色 3% 混入主题卡片底（亮/暗主题均自适应）。"""
        return self._kw_mix(self._t('fg_color', '#212529'), 0.03)

    def _kw_metrics(self):
        """按正文字号推导的间距，保证大字号下不拥挤、小字号下不松散。"""
        b = self._get_body_size()
        return {
            'pad_v': max(10, int(b * 0.72)),
            'pad_h': max(12, int(b * 0.92)),
            'gap': max(8, int(b * 0.58)),
            'item_v': max(4, int(b * 0.30)),
            'small': max(10, int(b * 0.62)),
        }

    def _kw_h1(self):
        """卡片大标题字号。尊重配置，但保证与正文的层级关系合理。"""
        b = self._get_body_size()
        return max(b + 4, min(self._get_h1_size(), int(b * 1.9)))

    def _kw_h2(self):
        """区块标题字号。必须大于正文，避免配置失序导致层级倒挂。"""
        b = self._get_body_size()
        lo = b + 1
        hi = int(b * 1.4)
        return max(lo, min(self._get_h2_size(), hi))

    def _kw_badge(self, text, color, size=None, solid=True):
        """小徽标。solid=True 实色底；False 淡底深色字。"""
        m = self._kw_metrics()
        fs = size if size else m['small']
        ff = self.kwlist_font_family
        if solid:
            return (
                f"<span style='background-color:{color};color:{self._kw_on_color(color)};"
                f"padding:2px 9px;"
                f"font-size:{fs}px;font-weight:bold;font-family:{ff};'>{text}</span>"
            )
        return (
            f"<span style='background-color:{self._kw_soft_bg(color)};"
            f"color:{self._kw_text_color(color)};"
            f"padding:2px 9px;font-size:{fs}px;font-weight:bold;"
            f"font-family:{ff};'>{text}</span>"
        )

    def _kw_button(self, href, text, color, solid=True, size=None):
        """可点击按钮（内联底色块）。"""
        fs = size if size else self._get_body_size()
        ff = self.kwlist_font_family
        pad_h = max(10, int(fs * 0.7))
        pad_v = max(3, int(fs * 0.28))
        if solid:
            style = (
                f"background-color:{color};color:{self._kw_on_color(color)};"
                f"padding:{pad_v}px {pad_h}px;"
                f"text-decoration:none;font-size:{fs}px;font-weight:bold;"
                f"font-family:{ff};"
            )
        else:
            style = (
                f"background-color:{self._kw_soft_bg(color)};"
                f"color:{self._kw_text_color(color)};"
                f"padding:{pad_v}px {pad_h}px;text-decoration:none;font-size:{fs}px;"
                f"font-family:{ff};"
            )
        return f"<a href='{href}' style='{style}'>{text}</a>"

    def _kw_title_card(self, title, title_color, body_html='',
                       subtitle_html='', badge_html='', edit_link=''):
        """统一的顶层标题卡片：左 4px 类型色竖条 + 细边框 + 淡底。

        QTextBrowser 不支持 div border / border-radius / flex，
        因此全部用 table + td 实现。
        """
        border_color = self._t('border_color', '#DEE2E6')
        text_sec = self._t('text_secondary', '#6C757D')
        h1 = self._kw_h1()
        body_size = self._get_body_size()
        ff = self.kwlist_font_family
        soft_bg = self._kw_soft_bg(title_color)
        title_txt = self._kw_text_color(title_color)
        m = self._kw_metrics()

        html = (
            f"<table width='100%' cellspacing='0' cellpadding='0' "
            f"style='margin-bottom:{m['gap']}px;'>"
            f"<tr><td style='border:1px solid {border_color};"
            f"border-left:4px solid {title_color};background-color:{soft_bg};"
            f"padding:{m['pad_v']}px {m['pad_h']}px;'>"
            f"<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td align='left' valign='middle'>"
            f"<span style='font-size:{h1}px;font-weight:bold;color:{title_txt};"
            f"font-family:{ff};'>{title}</span></td>"
            f"<td align='right' valign='middle'>{badge_html}</td>"
            f"</tr></table>"
        )
        if body_html:
            body_color = self._get_body_color()
            html += (
                f"<p style='color:{body_color};font-size:{body_size}px;"
                f"line-height:{self.line_height};margin:{m['item_v']}px 0 0 0;'>"
                f"{body_html}</p>"
            )
        if subtitle_html:
            html += (
                f"<p style='color:{text_sec};font-size:{body_size}px;"
                f"margin:{m['item_v']}px 0 0 0;'>{subtitle_html}</p>"
            )
        if edit_link:
            fs_desc = max(10, int(body_size * 0.68))
            html += (
                f"<p style='margin:{m['item_v']}px 0 0 0;'>"
                f"<a href='{edit_link}' style='color:{text_sec};font-size:{fs_desc}px;"
                f"text-decoration:none;'>{language_manager.tr('kw_edit_description')}</a></p>"
            )
        html += "</td></tr></table>"
        return html

    def _kw_section(self, section_title, section_color, items_html,
                    badge_html='', subtitle_html=''):
        """统一的 section 块。items_html 应为若干 <tr> 行。"""
        border_color = self._t('border_color', '#DEE2E6')
        text_sec = self._t('text_secondary', '#6C757D')
        h2 = self._kw_h2()
        ff = self.kwlist_font_family
        soft_bg = self._kw_soft_bg(section_color)
        title_txt = self._kw_text_color(section_color)
        m = self._kw_metrics()

        html = (
            f"<table width='100%' cellspacing='0' cellpadding='0' "
            f"style='margin-top:{m['gap']}px;'>"
            f"<tr><td style='border:1px solid {border_color};"
            f"border-left:3px solid {section_color};background-color:{soft_bg};"
            f"padding:{m['pad_v'] - 2}px {m['pad_h']}px {m['item_v']}px {m['pad_h']}px;'>"
            f"<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td align='left' valign='middle'>"
            f"<span style='color:{title_txt};font-size:{h2}px;font-weight:bold;"
            f"font-family:{ff};'>{section_title}</span></td>"
            f"<td align='right' valign='middle'>{badge_html}</td>"
            f"</tr></table>"
        )
        if subtitle_html:
            html += (
                f"<p style='color:{text_sec};font-size:{m['small']}px;"
                f"margin:{max(2, m['item_v'] // 2)}px 0 0 0;'>{subtitle_html}</p>"
            )
        if items_html:
            html += (
                f"<table width='100%' cellspacing='0' cellpadding='0' "
                f"style='margin-top:{max(2, m['item_v'] // 2)}px;'>{items_html}</table>"
            )
        html += "</td></tr></table>"
        return html

    def _kw_item(self, label_html, desc=None, bottom_border=True):
        """section 内一条记录（返回 <tr>）。名称一行，描述缩进第二行。"""
        text_sec = self._t('text_secondary', '#6C757D')
        body_size = self._get_body_size()
        fs_desc = max(10, int(body_size * 0.78))
        border_color = self._t('border_color', '#DEE2E6')
        border = f"border-bottom:1px solid {border_color};" if bottom_border else ""
        m = self._kw_metrics()

        cell = f"<td style='{border}padding:{m['item_v']}px 0;'>{label_html}"
        if desc:
            cell += (
                f"<br><span style='color:{text_sec};font-size:{fs_desc}px;'>"
                f"&nbsp;&nbsp;&nbsp;{desc}</span>"
            )
        cell += "</td>"
        return f"<tr>{cell}</tr>"

    def _kw_kpi_grid(self, items):
        """等宽 KPI 卡片网格。items = [(标签, 数值, 颜色), ...]"""
        if not items:
            return ''
        border_color = self._t('border_color', '#DEE2E6')
        text_sec = self._t('text_secondary', '#6C757D')
        ff = self.kwlist_font_family
        m = self._kw_metrics()
        n = len(items)
        width = int(100 / n)
        cells = ''
        for label, value, color in items:
            cells += (
                f"<td width='{width}%' valign='top' style='border:1px solid {border_color};"
                f"background-color:{self._kw_soft_bg(color)};"
                f"padding:{m['pad_v'] // 2}px {m['pad_h'] // 2}px;'>"
                f"<span style='color:{text_sec};font-size:{m['small']}px;"
                f"font-family:{ff};'>{label}</span><br>"
                f"<span style='color:{self._kw_text_color(color)};"
                f"font-size:{self._kw_h2()}px;font-weight:bold;"
                f"font-family:{ff};'>{value}</span></td>"
            )
        return (
            f"<table width='100%' cellspacing='{max(6, m['gap'] // 2)}' cellpadding='0' "
            f"style='margin-bottom:{m['gap']}px;'><tr>{cells}</tr></table>"
        )

    def _kw_link(self, href, text, color=None, bold=None):
        """统一链接。color=None 用默认 accent_color；亮色自动压暗保证可读。"""
        if bold is None:
            bold = self.link_bold
        c = self._kw_text_color(color if color else self._t('accent_color', '#0078D4'))
        fs = self._get_body_size()
        style = (
            f"font-size:{fs}px;color:{c};"
            f"font-weight:{'bold' if bold else 'normal'};"
            f"font-style:{'italic' if self.link_italic else 'normal'};"
            f"text-decoration:none;"
        )
        return f"<a href='{href}' style='{style}'>{text}</a>"

    def _kw_back_link(self, href='back:list', text=None):
        if text is None:
            text = language_manager.tr('kw_back_to_list')
        return (
            f"<p style='margin:0 0 12px 0;'>"
            f"{self._kw_link(href, text, color=self._t('text_secondary', '#6C757D'))}"
            f"</p>"
        )

    def _notify_keywords_changed(self):
        """关键词数据变更后通知（由宿主 Tab 提供 keywords_changed 信号）"""
        sig = getattr(self, 'keywords_changed', None)
        if sig is not None:
            sig.emit()

    def _set_toolbar_widgets(self, visibility_map):
        """按 {attr: visible} 批量设置工具栏控件可见性（不存在的控件跳过）"""
        for attr, visible in visibility_map.items():
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.setVisible(visible)
