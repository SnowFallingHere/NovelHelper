# P0 缺陷修复 + 死功能恢复 实施计划

## Summary

修复前期全量代码阅读中确认的 8 类确定性缺陷（崩溃、功能失效、数据格式冲突、断链信号、错误路径），并恢复被 `setVisible(False)` 永久隐藏的神经图搜索功能。**不含**架构重构、死代码清理、性能优化（P1/P2 范围，用户已确认排除）。

## Current State Analysis（已核实的问题清单）

| # | 位置 | 问题 | 严重性 |
|---|---|---|---|
| 1 | [monitor_tab.py#L370](file:///e:/.novel_saver/NovelHelper/tabs/monitor_tab.py#L370) | 自动摘要用 `mode=2`，会重命名**所有**卷目录，与 `MonitorThread.process_new_volume_folder` 自己的重命名逻辑冲突（重复打 `[old_X]/[new_X]` 标签） | 高（破坏性） |
| 2 | [monitor_tab.py#L394](file:///e:/.novel_saver/NovelHelper/tabs/monitor_tab.py#L394) | `for old, new in rename_results:` 按 2 元组解包，但 [summary_generator.py#L132-L145](file:///e:/.novel_saver/NovelHelper/models/summary_generator.py#L132-L145) 写入 4 元组 → 完成回调必抛 `ValueError` | 高（崩溃） |
| 3 | [network_graph.py#L2466-L2478](file:///e:/.novel_saver/NovelHelper/ui/network_graph.py#L2466-L2478) | 边右键菜单代码嵌在 `if event.button() == Qt.RightButton and node_item is not None:` 分支内 → 永远不可达 | 高（功能失效） |
| 4 | [network_graph.py#L1186 与 L1228](file:///e:/.novel_saver/NovelHelper/ui/network_graph.py#L1186-L1245) | `LegendOverlay.refresh` 定义两次，第一个是死代码；`apply_style`（L1213）依赖第二个定义的 `_last_type_colors` 缓存 | 中 |
| 5 | [keyword_tab.py#L1329](file:///e:/.novel_saver/NovelHelper/tabs/keyword_tab.py#L1329) | `.frequency.json` JSON 解析失败时 `data` 未绑定 → `UnboundLocalError` | 高（崩溃） |
| 6 | [keyword_tab.py#L1958-L1968](file:///e:/.novel_saver/NovelHelper/tabs/keyword_tab.py#L1958-L1968) | 节点右键"修改类别"的 `type_map` 用 `event`/`organization`，真实类型是 `adventure`/`faction` → 改类型写入错误值且无法回显 | 高（数据损坏） |
| 7 | user_stopwords.json 三方格式冲突 | [create_tab.py#L874-L877](file:///e:/.novel_saver/NovelHelper/tabs/create_tab.py#L874-L877) 写 dict 模板 `{"stopwords": [], "regex_patterns": []}`；[keyword_tab.py#L1718-L1734](file:///e:/.novel_saver/NovelHelper/tabs/keyword_tab.py#L1718-L1734) 按 list 读写（dict 时 `.append` 崩溃）；[keyword_manager.py#L1684-L1685](file:///e:/.novel_saver/NovelHelper/models/keyword_manager.py#L1684-L1685) 只认 list（dict 被静默忽略，停用词功能失效） | 高（崩溃+失效） |
| 8 | [stats_tab.py#L246](file:///e:/.novel_saver/NovelHelper/tabs/stats_tab.py#L246)、[writing_dashboard.py#L460,L463](file:///e:/.novel_saver/NovelHelper/widgets/writing_dashboard.py#L460) | `from core.chapter_index_cache import ...` 顶层绝对导入，与包内 `..core` 风格冲突，被 except 吞掉时静默失效 | 中 |
| 9 | [faction_editor.py#L663-L668](file:///e:/.novel_saver/NovelHelper/ui/faction_editor.py#L663-L668) | `_load_faction_tree_node` 用 `dirname(__file__)×3 + 'novel'` 拼路径（实际得到 `e:\.novel_saver\novel\...`），回退目录硬编码"我欲封神" | 高（功能失效） |
| 10 | [main_window.py#L241-L242](file:///e:/.novel_saver/NovelHelper/main_window.py#L241-L242) | `ConfigTab.brightness_sort_config_changed`（[config_tab.py#L1592](file:///e:/.novel_saver/NovelHelper/tabs/config_tab.py#L1592) 发射）主窗口未连接 → 亮度排序开关配置不生效；且 [keyword_tab.py](file:///e:/.novel_saver/NovelHelper/tabs/keyword_tab.py) 只有 `update_glow_config`(L2374)/`update_size_sort_config`(L2379)，缺 brightness 版本 | 中 |
| 11 | [keyword_tab.py#L1773, L1802](file:///e:/.novel_saver/NovelHelper/tabs/keyword_tab.py#L1773) | 神经图视图的 `search_bar` 被强制 `setVisible(False)`，`_on_graph_search`(L1926) 完整实现却永远无法触达 | 中（死功能） |
| 12 | [network_graph.py#L1750 附近](file:///e:/.novel_saver/NovelHelper/ui/network_graph.py#L1750) | `_load_cached_properties` 直接 `return None`（死代码），但 `_cache_node_properties` 仍逐节点向 INI `Graph` 段写 `node_cache_*` 键（用户 INI 中已积累 60+ 条垃圾键），只写不读 | 低（性能+膨胀） |
| 13 | [README.md#L34](file:///e:/.novel_saver/NovelHelper/README.md#L34) | 声明 Python 3.10+，实际 [network_graph.py#L1194-L1241](file:///e:/.novel_saver/NovelHelper/ui/network_graph.py#L1194-L1241) 使用 PEP 701 f-string 嵌套同种引号（8 处），需 3.12+（`__pycache__` 亦为 cpython-312） | 低（文档） |

## Proposed Changes

### A. 监控自动摘要链路（问题 #1、#2）

**文件**: [tabs/monitor_tab.py](file:///e:/.novel_saver/NovelHelper/tabs/monitor_tab.py)

- **A1（L370）**: `SummaryWorker(novel_dir, 2, min_content_length)` → `SummaryWorker(novel_dir, 1, min_content_length)`。
  - 理由：新卷重命名已由 `MonitorThread.process_new_volume_folder`（monitor_controller.py:143）完成；`mode=2` 会对全书所有卷再次重命名，两次改名互相覆盖。`mode=1` 仅统计合并，消除破坏性冲突。全卷合并到根目录 `{书名}.txt` 的行为保留（日志文案"自动运行Summary合并"表明这是作者意图）。
- **A2（L389-L395）** `_on_auto_summary_finished`: 改为 4 元组解包并显示错误：
  ```python
  for kind, old, new, err in rename_results:
      if err:
          self.log_info.append(f"  [ERR] 重命名失败: {old}: {err}")
      else:
          self.log_info.append(f"  重命名: {old} -> {new}")
  ```

### B. 神经图右键与重复定义（问题 #3、#4、#12）

**文件**: [ui/network_graph.py](file:///e:/.novel_saver/NovelHelper/ui/network_graph.py)

- **B1（L2466-L2478）**: 外层条件 `if event.button() == Qt.RightButton and node_item is not None:` 改为 `if event.button() == Qt.RightButton:`；节点分支内部加 `if node_item is not None and hasattr(self, '_on_node_right_click') and self._on_node_right_click:` 守卫；边检查保持原位（命中边 item 时 node_item 必为 None，互不干扰）。
- **B2（L1186-L1201）**: 删除第一个 `LegendOverlay.refresh` 定义（不含 `_last_type_colors` 缓存版本），保留 L1228 版本（`apply_style` 依赖其 `_last_type_colors/_last_groups`）。
- **B3（L1750 附近）**: 移除 `_cache_node_properties` 的全部调用点与 `_load_cached_properties` 死方法（实施时先 Grep 确认调用点；只停写新键，不清理用户 INI 中已存在的 `node_cache_*` 键，避免动用户数据）。

### C. keyword_tab 修复（问题 #5、#6、#7、#11）

**文件**: [tabs/keyword_tab.py](file:///e:/.novel_saver/NovelHelper/tabs/keyword_tab.py)

- **C1（L1329）**: 在 L1313 `html = ""` 前加 `data = None`；L1329 改为 `self._freq_data = data`。
- **C2（L1958-L1968）**: `type_map` 中 `'event': '事件'` → `'adventure': '事件'`、`'organization': '组织'` → `'faction': '组织'`；并将 `action.setCheckable(True)` 提到循环内所有 action 上（L1979-1988 重构为：先 setCheckable，匹配项再 setChecked+加粗）。
- **C3（L1773、L1802）**: `render_neural_view` 与 `_render_neural_view_lazy` 中 `self.search_bar.setVisible(False)` → `setVisible(True)`。其他视图（L626-633、L721-728、L1283-1290、L2730-2732）保持隐藏不动。
- **C4（L1718-L1734）** `_handle_freq_recycle_add_stopwords`: 统一为 dict 格式（与 create_tab 模板一致）：
  ```python
  existing = {"stopwords": [], "regex_patterns": []}
  if os.path.exists(sw_file):
      try:
          loaded = json.load(f)
          if isinstance(loaded, dict):
              existing["stopwords"] = list(loaded.get("stopwords", []))
              existing["regex_patterns"] = list(loaded.get("regex_patterns", []))
          elif isinstance(loaded, list):   # 兼容旧 list 格式
              existing["stopwords"] = loaded
      except Exception:
          pass
  # 追加后写回 dict 格式（保留 regex_patterns）
  ```
- **C5（models/keyword_manager.py#L1684-L1685）**: 扫描时兼容两种格式：
  ```python
  if isinstance(user_words, list):
      stopwords.update(user_words)
  elif isinstance(user_words, dict):
      stopwords.update(user_words.get("stopwords", []))
  ```

### D. 配置信号断链（问题 #10）

**文件**: [main_window.py](file:///e:/.novel_saver/NovelHelper/main_window.py) + [tabs/keyword_tab.py](file:///e:/.novel_saver/NovelHelper/tabs/keyword_tab.py)

- **D1（main_window.py L241 后）**: `tab.brightness_sort_config_changed.connect(self._on_brightness_sort_config_changed)`；新增处理方法（仿照 `_on_glow_config_changed` L328-330）：
  ```python
  def _on_brightness_sort_config_changed(self, enabled):
      if 'keyword' in self._tab_instances:
          self._tab_instances['keyword'].update_brightness_sort_config(enabled)
  ```
- **D2（keyword_tab.py，L2379 `update_size_sort_config` 之后）**: 新增方法（镜像 `update_glow_config` 的实现方式，实施时以其实际转发目标为准）：
  ```python
  def update_brightness_sort_config(self, enabled):
      if self.network_graph_view:
          self.network_graph_view.update_brightness_sort_enabled(enabled)
  ```
  实施前 Grep 确认 `NetworkGraphView.update_brightness_sort_enabled` 存在（code_reference.md 有记录）。

### E. 导入与路径错误（问题 #8、#9）

- **E1（stats_tab.py#L246）**: `from core.chapter_index_cache import ChapterIndexCache` → `from ..core.chapter_index_cache import ChapterIndexCache`。
- **E2（writing_dashboard.py#L460、L463）**: `from core.chapter_index_cache import ...` / `from core.frequency_data_cache import ...` → `from ..core...` 相对导入。
- **E3（faction_editor.py#L663-L668）**: `_load_faction_tree_node` 路径改为：
  ```python
  from ..core.file_manager import get_novel_dir   # 文件顶部已有顶层导入风格，需统一为相对导入
  novel_dir = get_novel_dir()
  if not novel_dir or not os.path.exists(novel_dir):
      logger.warning("未设置小说目录，跳过势力树节点数据加载")
      self._faction_tree_data = self._create_default_faction_tree()
      self._canvas.load_faction_tree_data(self._faction_tree_data)
      return
  data_file = os.path.join(novel_dir, '.novel_structure', 'factiontree_node.json')
  ```
  删除硬编码 `'novel'` 拼接与 `'我欲封神'` 回退。注意：faction_editor.py 现用顶层导入 `from models.keyword_manager import KeywordManager`（L47），本次只**新增**相对导入 `from ..core.file_manager import get_novel_dir`，不改动既有导入风格（统一命名空间属 P1，明确不做）。

### F. 文档同步（问题 #13）

- **F1（README.md L34）**: `Python 3.10+` → `Python 3.12+`（PEP 701 f-string 为既成事实，运行环境 cpython-3.12）。不改写 network_graph.py 的 8 处 f-string——既然声明 3.12+，重写无收益。

## Assumptions & Decisions

1. **范围**：仅 P0 缺陷修复 + 死功能恢复；P1（架构收口/导入统一/死代码清理）、P2（工程化/性能）明确不做。
2. **死功能处置**：恢复启用搜索栏（用户已确认）；`_layout_save_btn`/`_isolated_btn`/`_export_png_btn` 在神经图视图本已可见（L1775-1778），无需改动。
3. **自动摘要保留全卷合并行为**（mode 2→1 只去掉重命名），因为新卷重命名由 MonitorThread 负责。
4. **user_stopwords.json 权威格式** = dict `{"stopwords": [...], "regex_patterns": [...]}`（与 create_tab 模板一致）；读取兼容旧 list 格式；**不迁移**用户已有文件，读取时自动归一。
5. **不清理**用户 INI 中已存在的 `node_cache_*` 键（只停止新写入）。
6. 不引入任何新依赖、不新建文件（除本计划文档）；所有修改均为现有文件的小幅编辑。

## Verification

1. **语法检查**：`python -m py_compile` 逐个校验被改文件（monitor_tab.py、network_graph.py、keyword_tab.py、keyword_manager.py、main_window.py、stats_tab.py、writing_dashboard.py、faction_editor.py）。
2. **导入冒烟**：`python -c "import sys; sys.path.insert(0,'..'); import novelhelper.main_window"`（或直接 `python NovelHelper.py` 启动验证无 ImportError）。
3. **功能验证清单**（启动 GUI 后人工核对）：
   - 关键词管理 → 神经图：搜索栏可见，输入节点名回车可定位/查路径（`_on_graph_search`）；
   - 神经图：右键**边**弹出关系菜单（改关系/描述/删除）；右键**节点**弹出修改菜单，"类别"子菜单显示 人物/…/事件/组织 且当前类型加粗勾选；改成"事件"后 `entities.json`/`workspace.json` 中 type 为 `adventure`；
   - 图例浮层正常显示（refresh 不再被覆盖定义影响）；
   - 配置页 → 网络图 → 开关"亮度排序"→ 保存并应用 → 图节点亮度随连接数排序变化（信号已接通）；
   - 频度视图 → 回收桶 → "加入停用词"：不再崩溃；`user_stopwords.json` 写为 dict 格式；重新扫描后停用词生效（`keyword_manager` 兼容读取）；
   - 频度文件损坏场景：手工把 `.frequency.json` 改为非法 JSON → 打开频度页显示"频度文件损坏"提示而非崩溃；
   - 监控页：模拟新卷后自动 Summary 完成，日志按 `重命名: old -> new` / `[ERR]` 正确显示 4 元组；
   - 势力编辑器：打开任意势力，`factiontree_node.json` 从**配置的小说目录** `.novel_structure/` 读写（日志/文件位置确认），不再依赖 `e:\.novel_saver\novel`；
   - 统计页：仪表板正常出数（相对导入修复后 ChapterIndexCache 生效，无 except 静默吞错——可临时在 except 处加日志确认）。
4. **回归确认**：改动不触碰 `.frequency.json`/`entities.json` 等数据文件的既有结构；除 user_stopwords 读取归一外无数据迁移。
