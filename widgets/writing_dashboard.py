"""
写作数据仪表板组件
提供实时的写作进度、统计数据和可视化展示

功能：
- 总字数统计（按卷/章节）
- 日均写作速度追踪
- 写作目标进度条
- 章节完成度饼图（文本版）
- 最近活跃度热力图
- 关键词覆盖率分析
- 导出统计报告

使用示例：
    dashboard = WritingDashboard(parent=self)
    dashboard.set_novel_dir('./my_novel')
    dashboard.refresh_data()
    
    layout.addWidget(dashboard)
"""

import os
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from collections import defaultdict

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QGridLayout, QProgressBar, QFrame, QGroupBox, QTextBrowser,
    QComboBox, QSizePolicy
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QRect
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QBrush, QPainterPath

from ..core.config_manager import ConfigManager
from ..core.language_manager import language_manager

logger = logging.getLogger(__name__)


class StatCard(QFrame):
    """统计卡片组件，支持悬浮高亮效果"""
    
    def __init__(self, title: str, value: str, subtitle: str = "",
                 color: str = None, parent=None):
        super().__init__(parent)
        
        self._color = color          # None = 跟随主题强调色
        self._is_hovered = False
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        
        self._title_label = QLabel(title)
        layout.addWidget(self._title_label)
        
        self.value_label = QLabel(value)
        self.value_label.setMinimumHeight(34)
        layout.addWidget(self.value_label)
        
        self._sub_label = None
        if subtitle:
            self._sub_label = QLabel(subtitle)
            layout.addWidget(self._sub_label)
        
        layout.addStretch()

        # 所有颜色在 apply_theme 里按当前主题统一求值
        self.apply_theme()

    def apply_theme(self):
        """按当前主题重取卡片颜色（主题切换后由广播调用）。"""
        from ..core.theme_manager import theme_manager
        t = theme_manager.get_current_theme()
        self._bg_color = t.get('card_bg', '#FFFFFF')
        self._border_color = t.get('card_border', '#E5E5E5')
        accent = self._color or t.get('accent_color', '#0078D4')
        fg_color = t.get('fg_color', '#212529')
        self._title_label.setStyleSheet(
            f"color: {fg_color}; font-size: 13px; font-weight: bold; border: none;")
        self.value_label.setStyleSheet(
            f"color: {accent}; font-size: 22px; font-weight: bold; border: none;")
        if self._sub_label is not None:
            self._sub_label.setStyleSheet(
                f"color: {fg_color}; font-size: 13px; border: none;")
        self._apply_style()
    
    def _apply_style(self):
        """刷新样式"""
        if self._is_hovered:
            bg = QColor(self._bg_color).darker(102).name()
        else:
            bg = self._bg_color
        border_c = self._color if self._is_hovered else self._border_color
        border_w = "2px" if self._is_hovered else "1px"
        self.setStyleSheet(f"""
            StatCard {{
                background-color: {bg};
                border: {border_w} solid {border_c};
                border-radius: 12px;
            }}
        """)
    
    def enterEvent(self, event):
        self._is_hovered = True
        self._apply_style()
        super().enterEvent(event)
    
    def leaveEvent(self, event):
        self._is_hovered = False
        self._apply_style()
        super().leaveEvent(event)
    
    def update_value(self, value: str, subtitle: str = "", unit: str = ""):
        """更新数值。unit 以更小字号跟在数字后，避免单位与数值同权重。"""
        if unit:
            self.value_label.setTextFormat(Qt.RichText)
            self.value_label.setText(
                f"{value}<span style='font-size:13px;'> {unit}</span>")
        else:
            self.value_label.setText(value)
        if subtitle:
            if self.layout().count() > 2:
                self.layout().itemAt(2).widget().setText(subtitle)


class WritingDashboard(QWidget):
    """
    写作数据仪表板
    
    展示内容：
    - 总体统计卡片（总字数、总章节数、总卷数、日均字数）
    - 各卷进度对比
    - 写作趋势图（最近7天/30天）
    - 目标达成率
    - 关键词使用情况
    """
    
    # 信号定义
    data_refreshed = pyqtSignal(dict)  # 数据刷新时发出
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self.novel_dir = None
        self._chapter_cache = None
        self._freq_cache = None
        
        # 统计数据
        self._stats_data = {}
        
        # 自动刷新定时器（每5分钟）
        self._refresh_timer = QTimer()
        self._refresh_timer.timeout.connect(self.refresh_data)
        self._refresh_timer.start(300000)  # 5分钟
        
        logger.info("[WritingDashboard] 初始化")
        self._build_ui()

        # 主题切换：KPI 卡片颜色需重算（其余控件已绑定 builder）
        from ..core.theme_manager import theme_manager as _tm_init
        _tm_init.add_theme_listener(self.apply_theme)

    def apply_theme(self):
        """主题切换：重取四张 KPI 卡片的底色/强调色/文字色。"""
        for card in (self.total_words_card, self.total_chapters_card,
                     self.total_volumes_card, self.daily_avg_card):
            try:
                card.apply_theme()
            except Exception:
                logger.debug("KPI 卡片重取色失败", exc_info=True)
    
    # ---- 主题样式构建器（主题切换时由 bind_style 重新求值）----
    @staticmethod
    def _bind_widget(widget, builder):
        widget.setStyleSheet(builder())
        from ..core.theme_manager import theme_manager as _tm
        _tm.bind_style(widget, builder)

    @staticmethod
    def _qss_group():
        from ..core.theme_manager import theme_manager as _tm
        bg = _tm.get('card_bg', '#FFFFFF')
        fg = _tm.get('fg_color', '#212529')
        border = _tm.get('border_color', '#DEE2E6')
        radius = _tm.get('card_radius', '12px')
        ff = _tm.get('font_family', "'Segoe UI', 'Microsoft YaHei UI', sans-serif")
        return f"""
            QGroupBox {{
                background-color: {bg};
                color: {fg};
                border: 1px solid {border};
                border-radius: {radius};
                padding: 24px 16px 12px 16px;
                font-weight: 600;
                font-family: {ff};
                font-size: 13px;
            }}
            QGroupBox::title {{
                subcontrol-origin: padding;
                left: 16px;
                top: 6px;
                padding: 0 6px;
                color: {fg};
            }}
        """

    @staticmethod
    def _qss_browser():
        from ..core.theme_manager import theme_manager as _tm
        return f"""
            QTextBrowser {{
                background-color: {_tm.get('input_bg_color', '#FFFFFF')};
                color: {_tm.get('fg_color', '#212529')};
                border: none;
                font-size: 13px;
                padding: 8px;
            }}
        """

    def _qss_combo(self):
        from ..core.theme_manager import theme_manager as _tm
        fg = _tm.get('fg_color', '#212529')
        border = _tm.get('border_color', '#DEE2E6')
        return f"""
            QComboBox {{
                background-color: {_tm.get('input_bg_color', '#FFFFFF')};
                color: {fg};
                border: 1px solid {border};
                border-radius: 4px;
                padding: 1px 6px;
                font-size: 11px;
                min-width: 72px;
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 16px;
                border-left: 1px solid {border};
            }}
        """

    def _build_ui(self):
        """构建UI界面"""

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(8)

        # ====== 核心指标卡片区 ======
        stats_grid = QGridLayout()
        stats_grid.setSpacing(15)
        
        # 创建统计卡片
        self.total_words_card = StatCard(language_manager.tr("total_words"), "0", language_manager.tr("dash_cumulative_writing"))
        self.total_chapters_card = StatCard(language_manager.tr("dash_total_chapters"), "0", language_manager.tr("dash_created_chapters"))
        self.total_volumes_card = StatCard(language_manager.tr("dash_total_volumes"), "0", language_manager.tr("dash_completed_volumes"))
        self.daily_avg_card = StatCard(language_manager.tr("dash_daily_avg_words"), "0", language_manager.tr("dash_last_7_days_avg"))
        
        stats_grid.addWidget(self.total_words_card, 0, 0)
        stats_grid.addWidget(self.total_chapters_card, 0, 1)
        stats_grid.addWidget(self.total_volumes_card, 0, 2)
        stats_grid.addWidget(self.daily_avg_card, 0, 3)
        
        main_layout.addLayout(stats_grid)

        # ====== 每日打卡进度条 ======
        checkin_layout = QHBoxLayout()
        checkin_layout.setContentsMargins(0, 0, 0, 0)

        checkin_frame = QFrame()
        from ..core.theme_manager import theme_manager as _tm_f
        _q_f = lambda: f"""
            QFrame {{
                background-color: {_tm_f.get('card_bg', '#FFFFFF')};
                border: 1px solid {_tm_f.get('border_color', '#DEE2E6')};
                border-radius: {_tm_f.get('card_radius', '10px')};
            }}
        """
        checkin_frame.setStyleSheet(_q_f())
        _tm_f.bind_style(checkin_frame, _q_f)
        checkin_inner = QHBoxLayout(checkin_frame)
        checkin_inner.setContentsMargins(16, 10, 16, 10)
        checkin_inner.setSpacing(12)

        checkin_label = QLabel(language_manager.tr("dash_today_checkin"))
        from ..core.theme_manager import theme_manager as _tm_c
        _q_c = lambda: (f"color: {_tm_c.get('fg_color', '#212529')}; font-size: 14px;"
                        f" font-weight: bold; border: none;")
        checkin_label.setStyleSheet(_q_c())
        _tm_c.bind_style(checkin_label, _q_c)
        checkin_inner.addWidget(checkin_label)

        self._today_progress = QProgressBar()
        self._today_progress.setRange(0, 100)
        self._today_progress.setValue(0)
        self._today_progress.setFixedWidth(200)
        self._today_progress.setFixedHeight(18)
        self._today_progress.setTextVisible(False)
        from ..core.theme_manager import theme_manager as _tm_p
        _q_p = lambda: f"""
            QProgressBar {{
                background-color: {_tm_p.get('border_color', '#DEE2E6')};
                border: none;
                border-radius: 8px;
            }}
            QProgressBar::chunk {{
                background-color: {_tm_p.get('accent_color', '#0078D4')};
                border-radius: 8px;
            }}
        """
        self._today_progress.setStyleSheet(_q_p())
        _tm_p.bind_style(self._today_progress, _q_p)
        checkin_inner.addWidget(self._today_progress)

        self._today_label = QLabel(
            language_manager.tr("dash_word_progress").format(current="0", target="2,000")
        )
        from ..core.theme_manager import theme_manager as _tm_t
        _q_t = lambda: (f"color: {_tm_t.get('fg_color', '#212529')}; font-size: 13px; border: none;")
        self._today_label.setStyleSheet(_q_t())
        _tm_t.bind_style(self._today_label, _q_t)
        checkin_inner.addWidget(self._today_label)

        checkin_inner.addStretch()

        self._daily_target_btn = QPushButton(language_manager.tr("dash_change_target"))
        self._daily_target_btn.setFixedHeight(28)
        from ..core.theme_manager import theme_manager as _tm_b
        _q_b = lambda: f"""
            QPushButton {{
                background-color: {_tm_b.get('accent_color', '#0078D4')}18;
                color: {_tm_b.get('accent_color', '#0078D4')};
                border: 1px solid {_tm_b.get('accent_color', '#0078D4')}40;
                border-radius: 4px;
                padding: 4px 14px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: {_tm_b.get('accent_color', '#0078D4')}30;
            }}
        """
        self._daily_target_btn.setStyleSheet(_q_b())
        _tm_b.bind_style(self._daily_target_btn, _q_b)
        self._daily_target_btn.clicked.connect(self._on_change_daily_target)
        checkin_inner.addWidget(self._daily_target_btn)

        checkin_layout.addWidget(checkin_frame)
        main_layout.addLayout(checkin_layout)

        # ====== 详细信息区域 ======
        detail_layout = QHBoxLayout()
        
        # 左侧：各卷统计
        volumes_group = QGroupBox(language_manager.tr("volume_details"))
        self._bind_widget(volumes_group, self._qss_group)
        volumes_layout = QVBoxLayout(volumes_group)
        
        self.volumes_info = QTextBrowser()
        self.volumes_info.setMinimumHeight(300)
        self.volumes_info.setMaximumHeight(600)
        self.volumes_info.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._bind_widget(self.volumes_info, self._qss_browser)
        volumes_layout.addWidget(self.volumes_info)
        
        detail_layout.addWidget(volumes_group, 1)
        
        # 右侧：关键词覆盖
        keywords_group = QGroupBox(language_manager.tr("keyword_coverage"))
        self._bind_widget(keywords_group, self._qss_group)
        keywords_layout = QVBoxLayout(keywords_group)
        
        self.keywords_info = QTextBrowser()
        self.keywords_info.setMinimumHeight(200)
        self.keywords_info.setMaximumHeight(400)
        self.keywords_info.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._bind_widget(self.keywords_info, self._qss_browser)
        keywords_layout.addWidget(self.keywords_info)
        
        detail_layout.addWidget(keywords_group, 1)
        
        main_layout.addLayout(detail_layout)
        
        # ====== 趋势区域 ======
        self._trend_group = QGroupBox(language_manager.tr("writing_trend"))
        self._bind_widget(self._trend_group, self._qss_group)
        trend_layout = QVBoxLayout(self._trend_group)

        # 趋势图工具栏
        trend_toolbar = QHBoxLayout()
        trend_toolbar.setContentsMargins(0, 0, 0, 4)
        trend_toolbar.setSpacing(4)

        interval_label = QLabel(language_manager.tr("dash_interval"))
        from ..core.theme_manager import theme_manager as _tm_i
        _q_i = lambda: (f"color: {_tm_i.get('text_secondary', '#6C757D')}; font-size: 11px;"
                        f" border: none;")
        interval_label.setStyleSheet(_q_i())
        _tm_i.bind_style(interval_label, _q_i)
        trend_toolbar.addWidget(interval_label)

        self._trend_interval = QComboBox()
        self._trend_interval.addItem(language_manager.tr("dash_today_hourly"), 'hourly')
        self._trend_interval.addItem(language_manager.tr("dash_last_7_days"), '7d')
        self._trend_interval.addItem(language_manager.tr("dash_last_30_days"), '30d')
        self._trend_interval.addItem(language_manager.tr("dash_last_90_days"), '90d')
        self._trend_interval.addItem(language_manager.tr("filter_all"), 'all')
        self._trend_interval.setCurrentIndex(0)
        self._trend_interval.setFixedHeight(24)
        from ..core.theme_manager import theme_manager as _tm_cb
        _q_cb = lambda: f"""
            QComboBox {{
                background-color: {_tm_cb.get('input_bg_color', '#FFFFFF')};
                color: {_tm_cb.get('fg_color', '#212529')};
                border: 1px solid {_tm_cb.get('border_color', '#DEE2E6')};
                border-radius: 4px;
                padding: 1px 6px;
                font-size: 11px;
                min-width: 72px;
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 16px;
                border-left: 1px solid {_tm_cb.get('border_color', '#DEE2E6')};
            }}
            QComboBox QAbstractItemView {{
                background-color: {_tm_cb.get('card_bg', '#FFFFFF')};
                color: {_tm_cb.get('fg_color', '#212529')};
                selection-background-color: {_tm_cb.get('accent_color', '#0078D4')}40;
                border: 1px solid {_tm_cb.get('border_color', '#DEE2E6')};
            }}
        """
        self._trend_interval.setStyleSheet(_q_cb())
        _tm_cb.bind_style(self._trend_interval, _q_cb)
        self._trend_interval.currentIndexChanged.connect(self._on_trend_config_changed)
        trend_toolbar.addWidget(self._trend_interval)

        unit_label = QLabel(language_manager.tr("dash_axis_unit"))
        from ..core.theme_manager import theme_manager as _tm_u
        _q_u = lambda: (f"color: {_tm_u.get('text_secondary', '#6C757D')}; font-size: 11px;"
                        f" border: none;")
        unit_label.setStyleSheet(_q_u())
        _tm_u.bind_style(unit_label, _q_u)
        trend_toolbar.addWidget(unit_label)

        self._trend_unit = QComboBox()
        self._trend_unit.addItem(language_manager.tr("dash_unit_char"), 'char')
        self._trend_unit.addItem(language_manager.tr("dash_unit_kilo_char"), 'kchar')
        self._trend_unit.addItem(language_manager.tr("dash_unit_ten_kilo_char"), 'wchar')
        self._trend_unit.setCurrentIndex(0)
        self._trend_unit.setFixedHeight(24)
        self._trend_unit.setStyleSheet(_q_cb())
        _tm_cb.bind_style(self._trend_unit, _q_cb)
        self._trend_unit.currentIndexChanged.connect(self._on_trend_config_changed)
        trend_toolbar.addWidget(self._trend_unit)

        trend_toolbar.addStretch()
        trend_layout.addLayout(trend_toolbar)

        self.trend_chart = TrendChart()
        trend_layout.addWidget(self.trend_chart, 1)
        
        main_layout.addWidget(self._trend_group, 1)
        
        logger.debug("[WritingDashboard] UI构建完成")
    
    def set_novel_dir(self, novel_dir: str):
        """设置小说目录"""
        if os.path.exists(novel_dir):
            self.novel_dir = novel_dir
            
            # 初始化缓存
            try:
                from ..core.chapter_index_cache import ChapterIndexCache
                self._chapter_cache = ChapterIndexCache(novel_dir)
                
                from ..core.frequency_data_cache import FrequencyDataCache
                self._freq_cache = FrequencyDataCache(novel_dir)
            except Exception as e:
                logger.error(f"[WritingDashboard] 初始化缓存失败: {e}")
            
            logger.info(f"[WritingDashboard] 设置目录: {novel_dir}")
    
    def get_chapter_cache(self):
        """获取章节缓存实例（供外部复用）"""
        return getattr(self, '_chapter_cache', None)
    
    def get_freq_cache(self):
        """获取词频缓存实例（供外部复用）"""
        return getattr(self, '_freq_cache', None)
    
    def _on_trend_config_changed(self):
        """趋势图配置变更时刷新"""
        self._update_trend_chart()

    def _get_trend_data_by_interval(self) -> List[Tuple[str, int]]:
        """根据选中的统计间隔获取趋势数据"""
        interval = self._trend_interval.currentData()
        if not self._chapter_cache:
            return []

        now = datetime.now()
        data_points = []

        if interval == 'hourly':
            today_str = now.strftime("%Y-%m-%d")
            data = self._chapter_cache.get_recently_modified(hours=24)
            for h in range(24):
                key = f"{h:02d}:00"
                count = sum(
                    ch.get('word_count', 0) for ch in data
                    if ch.get('modified_at', '').startswith(today_str)
                    and ch.get('modified_at', '')[11:13] == f"{h:02d}"
                )
                data_points.append((key, count))
        elif interval == '7d':
            hours = 24 * 7
            data = self._chapter_cache.get_recently_modified(hours=hours)
            for i in range(6, -1, -1):
                day = now - timedelta(days=i)
                key = day.strftime("%m-%d")
                count = sum(
                    ch.get('word_count', 0) for ch in data
                    if ch.get('modified_at', '').startswith(day.strftime("%Y-%m-%d"))
                )
                data_points.append((key, count))
        elif interval == '30d':
            hours = 24 * 30
            data = self._chapter_cache.get_recently_modified(hours=hours)
            for i in range(29, -1, -1):
                day = now - timedelta(days=i)
                key = day.strftime("%m-%d")
                count = sum(
                    ch.get('word_count', 0) for ch in data
                    if ch.get('modified_at', '').startswith(day.strftime("%Y-%m-%d"))
                )
                data_points.append((key, count))
        elif interval == '90d':
            hours = 24 * 90
            data = self._chapter_cache.get_recently_modified(hours=hours)
            for i in range(89, -1, -1):
                day = now - timedelta(days=i)
                key = day.strftime("%m-%d")
                count = sum(
                    ch.get('word_count', 0) for ch in data
                    if ch.get('modified_at', '').startswith(day.strftime("%Y-%m-%d"))
                )
                data_points.append((key, count))
        else:  # all
            all_chapters = []
            for vol in self._chapter_cache.get_volumes():
                vol_name = vol['name']
                chapters = self._chapter_cache.get_chapters(vol_name)
                for ch in chapters:
                    all_chapters.append(ch)
            if not all_chapters:
                return []
            sorted_chapters = sorted(all_chapters, key=lambda x: x.get('mtime', ''))
            dates = set()
            for ch in sorted_chapters:
                d = ch.get('mtime', '')[:10]
                if d:
                    dates.add(d)
            dates = sorted(list(dates))
            for d in dates:
                count = sum(
                    ch.get('word_count', 0) for ch in sorted_chapters
                    if ch.get('mtime', '').startswith(d)
                )
                data_points.append((d[-5:], count))

        return data_points

    def refresh_data(self):
        """刷新所有数据"""
        if not self.novel_dir or not os.path.exists(self.novel_dir):
            return
        
        logger.info("[WritingDashboard] 开始刷新数据...")
        
        try:
            # 1. 更新章节索引缓存
            if self._chapter_cache:
                chapter_stats = self._chapter_cache.refresh(count_words=True)
            else:
                chapter_stats = {}
            
            # 2. 更新词频缓存
            freq_stats = {}
            if self._freq_cache:
                freq_stats = self._freq_cache.get_stats()
            
            # 3. 计算总体统计
            total_words = chapter_stats.get('total_words', 0)
            total_chapters = chapter_stats.get('total_chapters', 0)
            total_volumes = chapter_stats.get('total_volumes', 0)
            
            # 4. 计算日均字数（基于最近修改的文件）
            daily_avg = self._calculate_daily_average()
            
            # 5. 更新UI
            self._update_stat_cards(total_words, total_chapters, total_volumes, daily_avg)
            self._update_volumes_info()
            self._update_keywords_info(freq_stats)
            self._update_trend_chart()
            self._update_daily_checkin()
            
            # 6. 更新时间戳
            now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            
            # 发出信号
            self._stats_data = {
                **chapter_stats,
                **freq_stats,
                'daily_avg': daily_avg,
                'refresh_time': now_str
            }
            self.data_refreshed.emit(self._stats_data)
            
            logger.info("[WritingDashboard] 数据刷新完成")
            
        except Exception as e:
            logger.error(f"[WritingDashboard] 刷新失败: {e}", exc_info=True)
    
    def _calculate_daily_average(self) -> int:
        """计算近7天日均字数"""
        if not self._chapter_cache:
            return 0
        
        recent = self._chapter_cache.get_recently_modified(hours=24 * 7)
        if not recent:
            return 0
        
        total = sum(item['word_count'] for item in recent)
        return int(total / 7)  # 日均
    
    def _calculate_today_words(self) -> Tuple[bool, int]:
        """计算今日已写字数

        Returns:
            (has_new_chapter, total_words) — 今日是否有写作活动，今日总字数
        """
        if not self._chapter_cache:
            return False, 0
        today_str = datetime.now().strftime("%Y-%m-%d")
        total = 0
        has_new = False
        for vol in self._chapter_cache.get_volumes():
            vol_name = vol['name']
            chapters = self._chapter_cache.get_chapters(vol_name)
            for ch_data in chapters:
                ch_mtime = ch_data.get('mtime', '')
                if ch_mtime.startswith(today_str):
                    total += ch_data.get('word_count', 0)
                    has_new = True
        return has_new, total

    def _update_daily_checkin(self):
        """更新每日打卡进度"""
        from ..core.theme_manager import theme_manager
        t = theme_manager.get_current_theme()
        accent = t.get('accent_color', '#0078D4')
        border = t.get('border_color', '#DEE2E6')

        has_new, today_words = self._calculate_today_words()
        daily_target = ConfigManager.get_int('Stats', 'daily_target_words', fallback=2000)
        progress = min(100, int(today_words / daily_target * 100)) if daily_target > 0 else 0

        self._today_progress.setValue(progress)

        if not has_new:
            self._today_label.setText(language_manager.tr("dash_no_writing_today"))
            self._today_progress.setStyleSheet(f"""
                QProgressBar {{
                    background-color: {border};
                    border: none;
                    border-radius: 8px;
                }}
                QProgressBar::chunk {{
                    background-color: {accent};
                    border-radius: 8px;
                }}
            """)
        elif today_words >= daily_target:
            excess = today_words - daily_target
            steps = excess // 100
            ratio = min(1.0, steps / 10)
            green = QColor('#28A745')
            red = QColor('#DC3545')
            bar_color = QColor(
                int(green.red() + (red.red() - green.red()) * ratio),
                int(green.green() + (red.green() - green.green()) * ratio),
                int(green.blue() + (red.blue() - green.blue()) * ratio),
            )
            self._today_progress.setStyleSheet(f"""
                QProgressBar {{
                    background-color: {border};
                    border: none;
                    border-radius: 8px;
                }}
                QProgressBar::chunk {{
                    background-color: {bar_color.name()};
                    border-radius: 8px;
                }}
            """)
            self._today_label.setText(
                language_manager.tr("dash_word_progress_over").format(
                    current=f"{today_words:,}",
                    target=f"{daily_target:,}",
                    excess=f"{excess:,}",
                )
            )
        else:
            self._today_progress.setStyleSheet(f"""
                QProgressBar {{
                    background-color: {border};
                    border: none;
                    border-radius: 8px;
                }}
                QProgressBar::chunk {{
                    background-color: {accent};
                    border-radius: 8px;
                }}
            """)
            self._today_label.setText(
                language_manager.tr("dash_word_progress").format(
                    current=f"{today_words:,}", target=f"{daily_target:,}"
                )
            )

    def _on_change_daily_target(self):
        """弹出对话框修改每日目标字数"""
        from PyQt5.QtWidgets import QInputDialog
        current = ConfigManager.get_int('Stats', 'daily_target_words', fallback=2000)
        val, ok = QInputDialog.getInt(
            self, language_manager.tr("dash_change_daily_goal_title"),
            language_manager.tr("dash_daily_goal_words_prompt"),
            value=current, min=100, max=100000, step=500
        )
        if ok and val > 0:
            ConfigManager.set('Stats', 'daily_target_words', str(val))
            self._update_daily_checkin()

    def _update_stat_cards(self, words, chapters, volumes, daily_avg):
        """更新统计卡片（数字带千分位，单位以弱化字号后缀）"""
        lm = language_manager.tr
        self.total_words_card.update_value(
            f"{words:,}",
            lm("dash_approx_ten_kilo_words").format(value=words // 10000) if words >= 10000 else "",
            unit=lm("dash_unit_char"))
        self.total_chapters_card.update_value(
            str(chapters), unit=lm("dash_unit_chapter"))
        self.total_volumes_card.update_value(
            str(volumes), unit=lm("dash_unit_volume"))
        self.daily_avg_card.update_value(
            f"{daily_avg:,}", unit=lm("dash_unit_char"))
    
    @staticmethod
    def _clean_volume_name(raw_name):
        """过滤卷名中的方括号标识，移除括号内容中的数字后缀"""
        import re
        match = re.match(r'^(\d+)\[(.+?)\]$', raw_name)
        if match:
            prefix = match.group(1)
            inner = match.group(2)
            inner_clean = re.sub(r'_\d+$', '', inner)
            return f"{prefix}[{inner_clean}]"
        match = re.match(r'^(.+?)\[(.+?)\]$', raw_name)
        if match:
            prefix = match.group(1)
            inner = match.group(2)
            inner_clean = re.sub(r'_\d+$', '', inner)
            return f"{prefix}[{inner_clean}]"
        return raw_name

    def _update_volumes_info(self):
        """更新各卷详细信息"""
        if not self._chapter_cache:
            return
        
        from ..core.theme_manager import theme_manager
        t = theme_manager.get_current_theme()
        fg = t.get('fg_color', '#212529')
        accent = t.get('accent_color', '#0078D4')
        border = t.get('border_color', '#DEE2E6')

        volumes = self._chapter_cache.get_volumes()
        
        html = f"<div style='width:100%;overflow-x:auto;'>"
        html += f"<table style='width:100%;table-layout:fixed;border-collapse:collapse;font-size:13px;color:{fg};'>"
        html += f"<colgroup>"
        html += f"<col style='width:38%;'>"
        html += f"<col style='width:16%;'>"
        html += f"<col style='width:22%;'>"
        html += f"<col style='width:24%;'>"
        html += f"</colgroup>"
        html += f"<tr style='font-weight:bold;color:{fg};'>"
        html += f"<th style='padding:6px 8px;text-align:left;'>{language_manager.tr('dash_col_volume_name')}</th>"
        html += f"<th style='padding:6px 8px;text-align:center;'>{language_manager.tr('dash_col_chapter_count')}</th>"
        html += f"<th style='padding:6px 8px;text-align:right;'>{language_manager.tr('total_words')}</th>"
        html += f"<th style='padding:6px 8px;text-align:center;'>{language_manager.tr('progress')}</th></tr>"
        
        for vol in volumes:
            raw_name = vol['name']
            name = self._clean_volume_name(raw_name)
            ch_count = vol['chapters']
            word_count = vol['total_words']
            
            target = ConfigManager.get_int('Stats', 'volume_target_words', fallback=100000)
            progress = min(100, int(word_count / target * 100)) if target > 0 else 0
            
            bar_color = accent if progress >= 80 else '#ffaa00' if progress >= 50 else accent
            pct_color = '#ffffff' if progress >= 80 else '#333333'
            
            html += f"<tr style='border-bottom:1px solid {border};'>"
            html += f"<td style='padding:5px 8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;' title='{raw_name}'>{name}</td>"
            html += f"<td style='padding:5px 8px;text-align:center;'>{ch_count}</td>"
            html += f"<td style='padding:5px 8px;text-align:right;'>{word_count:,}</td>"
            html += f"<td style='padding:5px 8px;text-align:center;white-space:nowrap;position:relative;'>"
            html += f"<div style='background:{border};border-radius:4px;height:14px;width:70px;display:inline-block;vertical-align:middle;position:relative;overflow:visible;'>"
            html += f"<div style='background:{bar_color};height:100%;width:{progress}%;"
            html += f"border-radius:4px;transition:width 0.3s;min-width:0;'></div>"
            html += f"<span style='position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);font-weight:bold;color:{pct_color};font-size:11px;line-height:14px;text-shadow:0 0 2px rgba(0,0,0,0.3);'>{progress}%</span>"
            html += f"</div></td>"
            html += "</tr>"
        
        html += "</table></div>"
        self.volumes_info.setHtml(html)
    
    def _update_keywords_info(self, freq_stats: Dict):
        """更新关键词覆盖信息"""
        from ..core.theme_manager import theme_manager
        t = theme_manager.get_current_theme()
        fg = t.get('fg_color', '#212529')
        accent = t.get('accent_color', '#0078D4')
        warn = t.get('warning_color', '#FF8C00')
        success = t.get('success_color', '#28A745')

        unique_words = freq_stats.get('unique_words', 0)
        matched = freq_stats.get('matched_keywords', 0)
        stale = freq_stats.get('stale_candidates', 0)
        
        coverage = (matched / unique_words * 100) if unique_words > 0 else 0
        
        html = f"<p style='margin:5px 0;color:{fg};'>"
        html += f"{language_manager.tr('dash_keyword_total')}: <b style='color:{fg};'>{unique_words}</b><br>"
        html += f"{language_manager.tr('dash_keyword_matched')}: <b style='color:{success};'>{matched}</b> "
        html += f"({coverage:.1f}%)<br>"
        html += f"{language_manager.tr('dash_keyword_pending_titles')}: <b style='color:{warn};'>{stale}</b>"
        html += "</p>"
        
        self.keywords_info.setHtml(html)
    
    def _update_trend_chart(self):
        """更新写作趋势图"""
        data_points = self._get_trend_data_by_interval()
        unit = self._trend_unit.currentData()
        self.trend_chart.set_data(data_points, unit=unit)

        interval_text = self._trend_interval.currentText()
        self._trend_group.setTitle(
            language_manager.tr("dash_trend_with_interval").format(interval=interval_text)
        )
    
    def _export_report(self):
        """导出统计报告"""
        from PyQt5.QtWidgets import QFileDialog, QMessageBox
        
        if not self._stats_data:
            QMessageBox.warning(self, language_manager.tr("prompt"), language_manager.tr("no_data_to_export"))
            return
        
        default_path = os.path.join(
            self.novel_dir or ".", 
            f"writing_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        )
        
        filepath, _ = QFileDialog.getSaveFileName(
            self, language_manager.tr("dash_export_report_title"), default_path, "Text Files (*.txt)"
        )
        
        if filepath:
            try:
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write("=" * 60 + "\n")
                    f.write("NovelHelper 写作数据报告\n")
                    f.write("=" * 60 + "\n\n")
                    f.write(f"生成时间: {self._stats_data.get('refresh_time', '')}\n\n")
                    
                    f.write("-" * 40 + "\n")
                    f.write("【总体统计】\n")
                    f.write("-" * 40 + "\n")
                    f.write(f"总字数: {self._stats_data.get('total_words', 0):,}\n")
                    f.write(f"总章节数: {self._stats_data.get('total_chapters', 0)}\n")
                    f.write(f"总卷数: {self._stats_data.get('total_volumes', 0)}\n")
                    f.write(f"日均字数: {self._stats_data.get('daily_avg', 0):,}\n\n")
                    
                    f.write("-" * 40 + "\n")
                    f.write("【各卷详情】\n")
                    f.write("-" * 40 + "\n")
                    
                    if self._chapter_cache:
                        for vol in self._chapter_cache.get_volumes():
                            f.write(f"\n{vol['name']}:\n")
                            f.write(f"  章节数: {vol['chapters']}\n")
                            f.write(f"  总字数: {vol['total_words']:,}\n")
                    
                    f.write("\n" + "=" * 60 + "\n")
                    f.write("报告结束\n")
                
                QMessageBox.information(
                    self, language_manager.tr("success"),
                    language_manager.tr("dash_report_exported").format(path=filepath)
                )
                logger.info(f"[WritingDashboard] 报告已导出: {filepath}")
                
            except Exception as e:
                QMessageBox.critical(self, language_manager.tr("error"), f"{language_manager.tr('export_failed')}: {e}")
                logger.error(f"[WritingDashboard] 导出报告失败: {e}")


class TrendChart(QWidget):
    """简单的趋势图组件（纯PyQt5实现），支持鼠标悬停显示数据"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._data_points: List[Tuple[str, int]] = []
        self._hovered_index = -1
        self._hit_rects = []
        self.setMinimumHeight(250)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setStyleSheet("background-color: transparent;")
    
    def set_data(self, data_points: List[Tuple[str, int]], unit: str = "char"):
        """设置数据点和单位"""
        self._data_points = data_points
        self._unit = unit
        self._hovered_index = -1
        self._hit_rects = []
        self._label_indices = self._compute_label_indices(data_points)
        self.update()
    
    def _compute_label_indices(self, data_points):
        """根据数据点数量计算需要显示的标签索引（密度优化）"""
        n = len(data_points)
        if n <= 7:
            return list(range(n))
        elif n <= 30:
            count = 10
        elif n <= 90:
            count = 15
        else:
            return list(range(n))
        step = max(1, (n - 1) // (count - 1))
        indices = set()
        for i in range(0, n, step):
            indices.add(i)
        if n - 1 not in indices:
            indices.add(n - 1)
        return sorted(indices)
    
    def mouseMoveEvent(self, event):
        self._hovered_index = -1
        for i, rect in enumerate(self._hit_rects):
            if rect.contains(event.pos()):
                self._hovered_index = i
                break
        self.update()
        super().mouseMoveEvent(event)
    
    def leaveEvent(self, event):
        self._hovered_index = -1
        self.update()
        super().leaveEvent(event)
    
    def _format_val(self, val: int) -> str:
        """按当前单位格式化数值"""
        u = getattr(self, '_unit', 'char')
        if u == 'kchar':
            return f"{val/1000:.1f}k"
        elif u == 'wchar':
            return f"{val/10000:.2f}{language_manager.tr('dash_unit_ten_kilo_short')}"
        return f"{val:,}"

    def _format_tooltip(self, val: int) -> str:
        """按当前单位格式化悬浮提示"""
        u = getattr(self, '_unit', 'char')
        if u == 'kchar':
            return language_manager.tr("dash_unit_kilo_char_tooltip").format(value=f"{val/1000:.1f}")
        elif u == 'wchar':
            return language_manager.tr("dash_unit_ten_kilo_char_tooltip").format(value=f"{val/10000:.2f}")
        return language_manager.tr("dash_unit_char_tooltip").format(value=f"{val:,}")

    def paintEvent(self, event):
        """绘制趋势图"""
        from ..core.theme_manager import theme_manager
        t = theme_manager.get_current_theme()
        accent = t.get('accent_color', '#0078D4')
        fg = t.get('fg_color', '#212529')
        border = t.get('border_color', '#DEE2E6')
        text_secondary = t.get('text_secondary', '#6C757D')

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        w = self.width()
        h = self.height()
        
        if not self._data_points or len(self._data_points) < 2:
            painter.setPen(QColor(text_secondary))
            painter.drawText(w//2 - 50, h//2, language_manager.tr("dash_no_enough_data"))
            painter.end()
            return
        
        margin_left = 50
        margin_right = 20
        margin_top = 20
        margin_bottom = 30
        
        chart_w = w - margin_left - margin_right
        chart_h = h - margin_top - margin_bottom
        
        max_val = max(val for _, val in self._data_points) or 1
        min_val = 0
        val_range = max_val - min_val if max_val != min_val else 1

        # 智能Y轴刻度
        step = self._nice_step(max_val)
        ticks = list(range(0, max_val + step, step))
        if ticks[-1] < max_val:
            ticks.append(max_val)
        
        tick_len = 6
        painter.setPen(QPen(QColor(border), 1, Qt.DotLine))
        for val in ticks:
            ratio = val / max_val
            y = int(margin_top + chart_h * (1 - ratio))
            painter.drawLine(margin_left, y, w - margin_right, y)
            painter.setPen(QPen(QColor(text_secondary), 1))
            painter.drawLine(margin_left - tick_len, y, margin_left, y)
            painter.setPen(QPen(QColor(border), 1, Qt.DotLine))
        
        painter.setPen(QColor(text_secondary))
        painter.setFont(QFont('Consolas', 9))
        for val in ticks:
            ratio = val / max_val
            y = int(margin_top + chart_h * (1 - ratio))
            painter.drawText(5, y + 4, self._format_val(val))
        
        points = []
        n = len(self._data_points)
        step_x = chart_w / (n - 1) if n > 1 else chart_w
        
        for i, (label, value) in enumerate(self._data_points):
            x = margin_left + i * step_x
            y = margin_top + chart_h - (value - min_val) / val_range * chart_h
            points.append((x, y, label, value))

        # 构建点击热区
        self._hit_rects.clear()
        for i, (x, y, _, val) in enumerate(points):
            self._hit_rects.append(QRect(int(x) - 16, margin_top, 32, chart_h))
        
        # 面积填充
        path = QPainterPath()
        path.moveTo(points[0][0], margin_top + chart_h)
        for x, y, _, _ in points:
            path.lineTo(x, y)
        path.lineTo(points[-1][0], margin_top + chart_h)
        path.closeSubpath()
        painter.fillPath(path, QBrush(QColor(accent + '20')))
        
        # 折线
        pen = QPen(QColor(accent), 3)
        pen.setJoinStyle(Qt.RoundJoin)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        for i in range(len(points) - 1):
            x1, y1, _, _ = points[i]
            x2, y2, _, _ = points[i + 1]
            painter.drawLine(int(x1), int(y1), int(x2), int(y2))
        
        # X轴标签（密度优化：超30点仅显示采样标签）
        painter.setPen(QColor(text_secondary))
        painter.setFont(QFont('Microsoft YaHei', 9))
        for i, (x, y, label, value) in enumerate(points):
            if i == self._hovered_index:
                continue
            if i not in self._label_indices:
                continue
            painter.drawText(int(x) - 15, h - 8, label)
        
        # 悬浮交叉线
        if self._hovered_index >= 0 and self._hovered_index < len(points):
            hx, hy, _, _ = points[self._hovered_index]
            painter.setPen(QPen(QColor(accent + '60'), 1, Qt.DashLine))
            painter.drawLine(int(hx), margin_top, int(hx), margin_top + chart_h)
            painter.drawLine(margin_left, int(hy), margin_left + chart_w, int(hy))
        
        # 数据点
        for i, (x, y, label, value) in enumerate(points):
            is_hovered = i == self._hovered_index
            r = 5 if is_hovered else 4
            painter.setPen(QPen(QColor(accent).lighter(180), 2))
            if is_hovered:
                painter.setBrush(QBrush(QColor(accent).lighter(130)))
            else:
                painter.setBrush(QBrush(QColor(accent)))
            painter.drawEllipse(int(x) - r, int(y) - r, r * 2, r * 2)
        
        # 悬浮数据标签
        if self._hovered_index >= 0 and self._hovered_index < len(self._data_points):
            label, value = self._data_points[self._hovered_index]
            x, y = points[self._hovered_index][0], points[self._hovered_index][1]
            tw = min(130, len(f"{label}{self._format_tooltip(value)}") * 9)
            th = 36
            tx = int(x - tw / 2)
            ty = int(y - th - 8)
            if tx < 4:
                tx = 4
            if tx + tw > w - 4:
                tx = w - 4 - tw
            if ty < 4:
                ty = int(y + 8)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(48, 48, 48, 230))
            painter.drawRoundedRect(tx, ty, tw, th, 6, 6)
            painter.setPen(QColor('#FFFFFF'))
            painter.setFont(QFont('Microsoft YaHei', 9, QFont.Bold))
            painter.drawText(tx, ty, tw, th // 2, Qt.AlignCenter, label)
            painter.setFont(QFont('Consolas', 9))
            painter.drawText(tx, ty + th // 2, tw, th // 2, Qt.AlignCenter, self._format_tooltip(value))
        
        painter.end()

    @staticmethod
    def _nice_step(max_val):
        if max_val <= 5:
            return 1
        elif max_val <= 20:
            return 5
        elif max_val <= 100:
            return 10
        elif max_val <= 500:
            return 50
        elif max_val <= 2000:
            return 200
        elif max_val <= 10000:
            return 1000
        elif max_val <= 50000:
            return 5000
        else:
            return max(1, max_val // 6)
