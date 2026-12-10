"""
使用说明标签页
提供完整的使用手册和帮助文档
"""

import logging
import re
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QTextBrowser, QSplitter,
                             QListWidget, QListWidgetItem)
from PyQt5.QtCore import Qt

from .base_tab import BaseTab
from ..core.config_manager import ConfigManager
from ..core.language_manager import language_manager
from ..ui.style_theme import _mix_hex

logger = logging.getLogger(__name__)


class HelpTab(BaseTab):
    """使用说明标签页"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tab_name = "使用说明"

        # 配置属性
        self.base_font_size = int(ConfigManager.get('UI', 'base_font_size', fallback='18'))
        self.base_title_size = int(ConfigManager.get('UI', 'base_title_size', fallback='22'))

        logger.info(f"[{self.tab_name}] 创建实例")

    def _build_ui(self):
        """构建UI界面"""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 10, 15, 10)

        # ====== 左侧章节导航 + 右侧帮助文本 ======
        self._toc = QListWidget()
        self._toc.setMinimumWidth(160)
        self._toc.setMaximumWidth(240)
        self._toc.setFrameShape(QListWidget.NoFrame)
        self._toc.itemClicked.connect(self._on_toc_clicked)

        self.help_text = QTextBrowser()
        self.help_text.setOpenExternalLinks(True)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._toc)
        splitter.addWidget(self.help_text)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([190, 800])
        main_layout.addWidget(splitter)

        self._render_help_html()

        logger.debug(f"[{self.tab_name}] UI构建完成")

    def _on_toc_clicked(self, item):
        """点击目录跳转到对应章节锚点。"""
        anchor = item.data(Qt.UserRole)
        if anchor:
            self.help_text.scrollToAnchor(anchor)

    def retranslate_ui(self):
        self._render_help_html()

    def _load_data(self):
        """加载数据"""
        pass

    def _s(self, base, scale=1.0):
        """
        缩放字体大小

        Args:
            base: 基础大小
            scale: 缩放因子

        Returns:
            int: 缩放后的字体大小
        """
        return int(base * scale)

    def _render_help_html(self):
        """渲染帮助HTML内容"""
        if not hasattr(self, 'help_text'):
            return

        from ..core.theme_manager import theme_manager
        t = theme_manager.get_current_theme()
        bg = t.get('bg_color', '#F8F9FA')
        fg = t.get('fg_color', '#212529')
        accent = t.get('accent_color', '#0078D4')
        border = t.get('border_color', '#DEE2E6')
        font = t.get('font_family', "'Segoe UI', 'Microsoft YaHei', sans-serif")
        card = t.get('card_bg', '#FFFFFF')

        fs = self._s(self.base_font_size)
        fs_h2 = self._s(self.base_title_size)
        fs_h3 = self._s(self.base_font_size, 0.9)
        fs_h4 = self._s(self.base_font_size, 0.85)

        html_content = f"""
        <style>
        body {{ background:{bg}; color:{fg}; font-family:{font}; padding:1em 1.5em; line-height:1.7; font-size:{fs}px; }}
        h2 {{ color:{accent}; border-bottom:2px solid {border}; padding-bottom:6px; margin-top:0; font-size:{fs_h2}px; }}
        h3 {{ color:{accent}; margin-top:1.5em; font-size:{fs_h3}px; }}
        h4 {{ color:{fg}; font-size:{fs_h4}px; }}
        hr {{ border:0; border-top:1px solid {border}; }}
        code {{ background:{_mix_hex(bg, accent, 0.12)}; color:{accent}; padding:1px 5px; border-radius:4px; font-family:Consolas; font-size:{int(fs*0.9)}px; }}
        blockquote {{ border-left:3px solid {accent}; margin:0.5em 0; padding:0.3em 1em; background:{_mix_hex(bg, accent, 0.06)}; }}
        ul {{ padding-left:1.5em; }}
        li {{ margin:0.3em 0; }}
        .tag {{ display:inline-block; background:{_mix_hex(bg, accent, 0.15)}; color:{accent}; padding:0 6px; border-radius:4px; font-size:{int(fs*0.85)}px; }}
        </style>

        <h2>{language_manager.tr('app_title')} — 使用手册</h2>

        <h3>一、功能概览</h3>
        <p>本工具面向长篇小说创作，提供 7 个标签页：</p>
        <ul>
        <li><b>初始化与创建章节</b>：初始化小说目录、创建卷与章节</li>
        <li><b>卷与章合并</b>：统计卷字数、重命名卷目录、合并全书</li>
        <li><b>监控管理</b>：监听目录变化、自动增章与增卷</li>
        <li><b>关键词管理</b>：列表、卡片、神经图、频度、势力、家族树 6 种视图</li>
        <li><b>统计与分析</b>：写作仪表板、趋势图、章节时间线</li>
        <li><b>参数配置</b>：界面、图谱、监控、词频、格式、语言等设置</li>
        <li><b>使用说明</b>：本页面</li>
        </ul>

        <hr>

        <h3>二、初始化与创建章节 <span class="tag">Create</span></h3>
        <ol>
        <li>在「初始化与创建章节」中选择小说根目录并初始化</li>
        <li>程序会创建 <code>all/</code>、<code>novel/</code>、<code>log/</code>、<code>.novel_structure/</code> 与 <code>NovelHelper.ini</code></li>
        <li><code>.novel_structure/</code> 中保存关键词、势力、关系、词频、章节索引等数据文件</li>
        <li>初始化时默认创建第一卷与 10 个空章节，之后可继续创建新卷和新章节</li>
        </ol>

        <h4>卷与章节命名</h4>
        <ul>
        <li>章节格式支持：<code>{{cn.up.Chapter}}</code>、<code>{{cn.low.Chapter}}</code>、<code>{{cn.num.Chapter}}</code>、<code>{{en.Chapter}}</code>、<code>{{title}}</code>、<code>{{types:md}}</code></li>
        <li>卷目录格式支持：<code>{{cn.up.Volume}}</code>、<code>{{cn.low.Volume}}</code>、<code>{{cn.num.Volume}}</code>、<code>{{en.Volume}}</code>、<code>{{title}}</code></li>
        <li>导出卷/章标题支持附加 <code>{{name}}</code>、<code>{{word_count}}</code></li>
        <li>示例：<code>{{cn.low.Chapter}}{{title}}</code> → <code>第一百五十三章_标题</code></li>
        <li>小说标签与简介会自动保存，标签存放在 <code>.chapter_index_cache.json</code></li>
        </ul>

        <hr>

        <h3>三、卷与章合并 <span class="tag">Summary</span></h3>
        <p>将小说目录下的章节按卷合并，并统计字数。</p>
        <ul>
        <li><b>仅统计</b>：只统计各卷字数，不修改目录名</li>
        <li><b>统计并重命名</b>：统计后按规则为旧卷加 <code>[old_字数]</code>、新卷加 <code>[new_字数]</code> 标记</li>
        <li>卷按数字编号升序、卷内章节按编号升序合并</li>
        <li>可过滤空章节，合并结果保存在小说目录下</li>
        </ul>

        <hr>

        <h3>四、监控管理 <span class="tag">Monitor</span></h3>
        <p>监控小说目录变化，并驱动自动增章、自动增卷与自动合并。</p>
        <ul>
        <li><b>启动/停止监控</b>：控制监控线程</li>
        <li><b>检查间隔</b>：在参数配置中设置，默认 15 秒</li>
        <li><b>日志区</b>：成功为绿色、警告为黄色、错误为红色</li>
        </ul>

        <h4>自动增章</h4>
        <ul>
        <li>每个检查周期确认各卷最新章节</li>
        <li>当最新章节字数达到「触发字数」后，自动在卷末追加「预生成章节数」个空章节</li>
        </ul>

        <h4>自动增卷与旧卷处理</h4>
        <ol>
        <li>检测到新的纯数字卷目录后，清理上一卷的空章节</li>
        <li>承接上一卷最后一个有内容的章节号，继续生成空章节</li>
        <li>统计旧卷字数并重命名为 <code>[old_字数]</code>，新卷标记为 <code>[new_字数]</code></li>
        <li>自动执行一次 Summary 合并</li>
        </ol>

        <hr>

        <h3>五、统计与分析 <span class="tag">Stats</span></h3>
        <ul>
        <li><b>写作仪表板</b>：总字数、章节数、卷数、日均字数、目标进度</li>
        <li><b>写作趋势</b>：今日逐时与近 7/30/90 天字数变化，悬停显示参考线</li>
        <li><b>章节时间线</b>：按卷浏览章节，快速定位</li>
        <li>监控检测到新章节时统计页会自动刷新</li>
        </ul>

        <h3>六、参数配置 <span class="tag">Config</span></h3>
        <p>修改后点击「保存并应用」生效；「恢复默认」会重置为默认主题与默认参数。</p>
        <ul>
        <li><b>界面</b>：基础字号、标题字号、日志字号、网络图字号、行高、初始窗口尺寸、关键词字体、主题、动效</li>
        <li><b>关键词排版</b>：标题/正文/链接的字号与颜色，链接加粗与斜体</li>
        <li><b>网络图</b>：背景色与跟随主题、图例位置/字体/字号、辉光、面积排序、亮度排序、自定义视觉规则</li>
        <li><b>监控</b>：检查间隔、预生成章节数、触发字数、小说目录</li>
        <li><b>词频</b>：最小词长、最小出现次数、停用词过滤、仅关键词、旧称谓比例与间隔</li>
        <li><b>格式</b>：章节/卷目录/导出文件命名格式，以及格式预览颜色与字号</li>
        <li><b>统计目标</b>：卷目标字数、每日目标字数</li>
        <li><b>语言</b>：简体中文 / English / 日本語，切换后部分内容需重启生效</li>
        </ul>

        <hr>

        <h3>七、关键词管理 <span class="tag">Keywords</span></h3>
        <p>管理人物、地点、物品、技能、伏笔、事件、势力、时间点等关键词，共 6 种视图。</p>

        <h4>7.1 列表视图</h4>
        <ul>
        <li>按类型筛选并展示名称、类型与简介</li>
        <li>支持搜索与编辑关键词描述</li>
        </ul>

        <h4>7.2 卡片视图</h4>
        <ul>
        <li>人物卡、地点卡、物品卡、技能卡</li>
        <li>展示关联关键词与反向引用，可点击跳转</li>
        </ul>

        <h4>7.3 神经网络图</h4>
        <ul>
        <li>力导向关系图，节点颜色区分类型，连线样式区分关系语义</li>
        <li>滚轮缩放、拖拽平移、点击高亮、双击查看详情</li>
        <li>拖拽节点右下角 <code>+</code> 可建立关系</li>
        <li>右键节点或连线可编辑、改类型或删除</li>
        <li>工具栏支持搜索、保存/重置布局、导出 PNG、隔离选中节点</li>
        </ul>

        <h4>7.4 频度仪表盘</h4>
        <ul>
        <li>统计关键词在章节中的出现频率与分布</li>
        <li>检测临时称谓与久未出现的旧称谓，并给出替换建议</li>
        <li>扫描后可查看「扫描建议」，一键写入新人物、势力归属、职位、别名合并与人物关系</li>
        </ul>

        <h4>7.5 势力视图</h4>
        <ul>
        <li>势力列表与架构详情</li>
        <li>右栏画布为只读预览，支持滚轮缩放与左键平移</li>
        <li>点击编辑进入独立大窗口，可拖拽节点、创建分组与文本标注、连线、撤销重做</li>
        <li>节点代表职位，成员挂靠职位；同一人兼任多个职位时使用同色描边</li>
        </ul>

        <h4>7.6 家族树</h4>
        <ul>
        <li>按血缘与亲属关系生成树形图</li>
        <li>支持缩放、平移与节点定位</li>
        </ul>

        <hr>

        <h3>八、数据文件说明</h3>
        <ul>
        <li><b>NovelHelper.ini</b>：全局配置、监控参数与图谱节点位置</li>
        <li><b>entities.json / factions.json / relationships.json / workspace.json</b>：关键词与关系数据</li>
        <li><b>structures/</b>：势力架构数据</li>
        <li><b>.frequency.json</b>：词频扫描与称谓检测结果</li>
        <li><b>user_stopwords.json</b>：用户停用词与正则规则</li>
        <li><b>.chapter_index_cache.json</b>：章节索引、字数统计与小说标签</li>
        <li>建议定期备份 <code>.novel_structure/</code> 与 <code>NovelHelper.ini</code></li>
        </ul>

        <hr>

        <h3>九、操作提示</h3>
        <ul>
        <li>底部红色按钮「保存并退出」会安全停止线程并关闭程序</li>
        <li>切换小说目录后各标签页会自动刷新数据</li>
        <li>图谱与势力画布均支持滚轮缩放和拖拽平移</li>
        <li>遇到异常可查看 <code>log/</code> 目录下的日志文件</li>
        </ul>

        <hr>

        <p style='text-align:center; color:{t.get("text_secondary", "#6C757D")}; font-size:{int(fs*0.85)}px;'>
        {language_manager.tr('app_title')} — 祝您写作顺利
        </p>
        """

        # 为 h3 章节注入锚点，并生成左侧目录
        sections = []
        counter = [0]

        def _add_anchor(match):
            counter[0] += 1
            sections.append(match.group(1))
            return f'<h3 id="sec{counter[0]}">{match.group(1)}</h3>'

        html_content = re.sub(r'<h3>(.*?)</h3>', _add_anchor, html_content)
        self.help_text.setHtml(html_content)

        if hasattr(self, '_toc'):
            self._toc.blockSignals(True)
            self._toc.clear()
            for idx, title in enumerate(sections, 1):
                item = QListWidgetItem(title)
                item.setData(Qt.UserRole, f'sec{idx}')
                self._toc.addItem(item)
            self._toc.blockSignals(False)

    def refresh_help(self):
        """刷新帮助内容（当语言或配置改变时调用）"""
        self._render_help_html()
