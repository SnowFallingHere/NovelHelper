"""关键词扫描器：正文扫描、章节索引、词频统计。

只负责读取小说正文并生成统计数据，不直接写关键词业务文件。
"""

import json
import logging
import os
import re
from datetime import datetime

from ..core.config_manager import ConfigManager
from ..core.file_manager import (
    ensure_novel_config_dir,
    file_manager,
    get_novel_config_dir,
    get_novel_dir,
    get_resource_dir,
)
from .keyword_repository import keyword_repository

try:
    import jieba
except ImportError:
    jieba = None

logger = logging.getLogger(__name__)


class KeywordScanner:
    """正文扫描与词频统计。"""

    _chapter_index_cache = None
    _chapter_index_mtime = None

    @staticmethod
    def scan_novel_for_keyword(keyword_name):
        """扫描小说目录，找到关键词出现的章节"""
        novel_dir = get_novel_dir()
        if not os.path.exists(novel_dir):
            return []

        result = []
        try:
            for root, dirs, files in os.walk(novel_dir):
                for file in sorted(files):
                    if file.endswith('.txt') and not file.startswith('.'):
                        file_path = os.path.join(root, file)
                        try:
                            with open(file_path, 'r', encoding='utf-8') as f:
                                content = f.read()
                                if keyword_name in content:
                                    count = content.count(keyword_name)
                                    result.append({
                                        'file': file,
                                        'path': file_path,
                                        'count': count,
                                        'dir': os.path.basename(root),
                                        'chapter_num': file_manager.get_chapter_number(file)
                                    })
                        except Exception as e:
                            logger.debug(f"读取文件 {file_path} 失败: {e}")
                            continue
        except Exception as e:
            logger.error(f"扫描小说失败: {e}")
        return result

    @staticmethod
    def build_chapter_index():
        """构建倒排索引：关键词→章节列表"""
        novel_dir = get_novel_dir()
        if not os.path.exists(novel_dir):
            return {}

        index = {}
        keywords = keyword_repository.load_keywords()
        for vol in sorted(os.listdir(novel_dir)):
            vol_path = os.path.join(novel_dir, vol)
            if not os.path.isdir(vol_path):
                continue
            for fname in sorted(os.listdir(vol_path)):
                fpath = os.path.join(vol_path, fname)
                if not os.path.isfile(fpath) or not fname.endswith('.txt'):
                    continue
                try:
                    with open(fpath, 'r', encoding='utf-8', errors='ignore') as f:
                        content = f.read()
                    for kw in keywords:
                        kw_name = kw.get('name')
                        if kw_name and kw_name in content:
                            if kw_name not in index:
                                index[kw_name] = []
                            index[kw_name].append({
                                'dir': vol, 'file': fname, 'path': fpath,
                                'count': content.count(kw_name)
                            })
                except Exception:
                    pass
        return index

    @staticmethod
    def scan_chapters_for_adventure(adventure_name, keywords):
        chapters = {}
        cache = KeywordScanner.build_chapter_index()
        for kw in keywords:
            kw_name = kw.get('name')
            if not kw_name:
                continue
            kw_adventures = kw.get('adventures', [])
            if adventure_name in kw_adventures or adventure_name in kw_name:
                if kw_name in cache:
                    for r in cache[kw_name]:
                        chapter_key = f"{r['dir']}/{r['file']}"
                        if chapter_key not in chapters:
                            chapters[chapter_key] = {'file': r['file'], 'dir': r['dir'], 'path': r['path'], 'count': 0}
                        chapters[chapter_key]['count'] += r['count']
        return sorted(chapters.values(), key=lambda x: x['count'], reverse=True)

    @staticmethod
    def load_stopwords():
        stopwords_path = os.path.join(get_resource_dir(), 'res', 'stopwords.json')
        try:
            with open(stopwords_path, 'r', encoding='utf-8') as f:
                return set(json.load(f))
        except Exception:
            logger.warning(f"停用词文件加载失败: {stopwords_path}")
            return set()

    @staticmethod
    def detect_stale_words(freq, stale_ratio=3.0, stale_gap=3):
        total_ch = freq.get("total_chapters", 0)
        if total_ch < 5:
            return
        words = freq.get("words", {})
        split_idx = max(1, total_ch // 3)
        min_occ = ConfigManager.get_int('Frequency', 'min_occurrences', fallback=3)
        for w, info in words.items():
            dist = info.get("chapter_distribution", [])
            if not dist or len(dist) < 3:
                continue
            front_count = sum(dist[:split_idx])
            back_count = sum(dist[split_idx:])
            is_stale = False
            if front_count >= min_occ and back_count <= 1 and front_count / max(1, back_count) >= stale_ratio:
                is_stale = True
            if len(dist) >= stale_gap and all(v == 0 for v in dist[-stale_gap:]) and info.get("total_occurrences", 0) >= min_occ:
                is_stale = True
            info["is_stale"] = is_stale

    @staticmethod
    def suggest_keyword_type(name):
        """按后缀规则给出关键词类型建议（势力/地点/物品/技能消歧）。

        避免把"藏宝阁"等建筑误加为势力：建筑后缀优先判为地点。
        """
        if not name:
            return 'character'
        n = name.strip()
        faction_suffixes = ('宗', '门', '派', '教', '盟', '会', '帮', '庭')
        location_suffixes = ('山', '峰', '涧', '谷', '城', '村', '镇', '湖', '海', '河',
                             '江', '洞', '府', '阁', '楼', '塔', '库', '堂', '院', '岛',
                             '林', '原', '渊', '崖', '台', '斋', '轩', '居', '坊', '馆',
                             '庄', '殿', '秘境', '禁地')
        item_suffixes = ('剑', '刀', '枪', '戟', '鼎', '丹', '珠', '镜', '琴', '书',
                         '卷', '图', '符', '玉', '甲', '弓', '戒', '镯', '瓶', '炉',
                         '匣', '盒', '链', '环', '钗', '簪', '袍', '甲胄')
        skill_suffixes = ('诀', '功', '法', '术', '式', '步', '掌', '拳', '指', '阵',
                          '剑法', '身法', '心法', '剑诀', '刀法', '指法')
        if n.endswith(faction_suffixes):
            return 'faction'
        if n.endswith(location_suffixes):
            return 'location'
        if n.endswith(skill_suffixes):
            return 'skill'
        if n.endswith(item_suffixes):
            return 'item'
        return 'character'

    @staticmethod
    def scan_frequency(novel_dir, min_len=2, min_occ=3, with_suggestions=True):
        ensure_novel_config_dir()
        freq_file_path = os.path.join(get_novel_config_dir(), ".frequency.json")
        existing = {}
        if os.path.exists(freq_file_path):
            try:
                with open(freq_file_path, 'r', encoding='utf-8') as f:
                    existing = json.load(f)
            except Exception:
                pass

        freq = {"scan_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "total_chapters": 0, "words": {}}

        use_stopwords = ConfigManager.get_int('Frequency', 'filter_stopwords', fallback=1) == 1
        use_keywords_only = ConfigManager.get_int('Frequency', 'keywords_only', fallback=0) == 1
        stopwords = set()
        if use_stopwords:
            stopwords = KeywordScanner.load_stopwords()
            user_sw_path = os.path.join(get_novel_config_dir(), "user_stopwords.json")
            if os.path.exists(user_sw_path):
                try:
                    with open(user_sw_path, 'r', encoding='utf-8') as f:
                        user_words = json.load(f)
                    # 兼容 dict 格式 {"stopwords": [...]} 与旧版纯 list 格式
                    if isinstance(user_words, dict):
                        stopwords.update(user_words.get("stopwords", []))
                    elif isinstance(user_words, list):
                        stopwords.update(user_words)
                except Exception:
                    pass

        keywords_list = keyword_repository.load_keywords()
        kw_name_set = None
        if use_keywords_only:
            kw_name_set = set(kw.get('name', '') for kw in keywords_list)

        # ---- 扫描建议抽取器：纯规则，在逐章读正文时同步累计，避免重复 IO ----
        extractor = None
        if with_suggestions:
            try:
                from .suggestion_extractor import SuggestionExtractor
                known_chars = set()
                known_factions = set()
                known_others = set()
                for kw in keywords_list:
                    kw_type = kw.get('type', '')
                    kw_name = kw.get('name', '')
                    if not kw_name:
                        continue
                    if kw_type == 'character':
                        known_chars.add(kw_name)
                        known_chars.update(kw.get('aliases') or [])
                    elif kw_type == 'faction':
                        known_factions.add(kw_name)
                    elif kw_type in ('location', 'item', 'skill', 'relationship', 'custom'):
                        known_others.add(kw_name)
                known_chars.update((existing.get('is_replace') or {}).keys())
                extractor = SuggestionExtractor(
                    known_chars=known_chars,
                    known_factions=known_factions,
                    known_others=known_others,
                    alias_map=existing.get('is_replace') or {},
                    rejected=existing.get('rejected_words') or [],
                    dismissed=existing.get('dismissed_suggestions') or [],
                )
            except Exception as e:
                logger.error(f"初始化扫描建议抽取器失败: {e}")
                extractor = None
        if jieba:
            # 实体名/别名注册进 jieba 自定义词典，保证"石主角""林晚晴"等专名整体切分
            for kw in keywords_list:
                kw_name = (kw.get('name') or '').strip()
                if kw_name and len(kw_name) >= min_len:
                    jieba.add_word(kw_name, freq=10 ** 7)
            for alias in (existing.get('is_replace') or {}):
                alias_name = (alias or '').strip()
                if alias_name and len(alias_name) >= min_len:
                    jieba.add_word(alias_name, freq=10 ** 7)

        volumes = sorted([f for f in os.listdir(novel_dir) if os.path.isdir(os.path.join(novel_dir, f)) and file_manager.is_numeric_volume_folder(f)])
        ch_idx = 0
        for vol in volumes:
            vol_path = os.path.join(novel_dir, vol)
            chapters = sorted([f for f in os.listdir(vol_path) if f.endswith('.txt')])
            for ch in chapters:
                ch_idx += 1
                ch_path = os.path.join(vol_path, ch)
                try:
                    with open(ch_path, 'r', encoding='utf-8') as f:
                        content = f.read()
                    if extractor is not None:
                        extractor.feed(ch_idx, content, ch)
                    if jieba:
                        words = [w.strip() for w in jieba.cut(content) if len(w.strip()) >= min_len]
                    else:
                        words = re.findall(r'[\u4e00-\u9fff\w]{%d,}' % min_len, content)

                    filtered = []
                    for w in words:
                        w = w.strip()
                        if not w or w.isdigit() or re.match(r'^[\W_]+$', w):
                            continue
                        if use_stopwords and w in stopwords:
                            continue
                        if use_keywords_only and kw_name_set and w not in kw_name_set:
                            continue
                        filtered.append(w)

                    wc = {}
                    for w in filtered:
                        wc[w] = wc.get(w, 0) + 1
                    for w, c in wc.items():
                        if w not in freq["words"]:
                            freq["words"][w] = {"chapters": {}, "total_occurrences": 0, "type": "?", "status": "active", "chapter_distribution": [], "is_stale": False}
                        if "chapter_distribution" not in freq["words"][w]:
                            freq["words"][w]["chapter_distribution"] = []
                        freq["words"][w]["chapters"][str(ch_idx)] = c
                        freq["words"][w]["total_occurrences"] += c
                except Exception:
                    pass

        freq["total_chapters"] = ch_idx

        # 全书阈值过滤：min_occ 为全书总出现次数（而非单章）。
        freq["words"] = {w: info for w, info in freq["words"].items()
                         if info.get("total_occurrences", 0) >= min_occ}

        for w in freq["words"]:
            dist = freq["words"][w].get("chapter_distribution", [])
            if not dist:
                total_chapters = freq["total_chapters"]
                dist = [0] * total_chapters
                chapters_dict = freq["words"][w].get("chapters", {})
                for ch_str, count in chapters_dict.items():
                    try:
                        ci = int(ch_str)
                        if 0 <= ci - 1 < total_chapters:
                            dist[ci - 1] = count
                    except ValueError:
                        pass
                freq["words"][w]["chapter_distribution"] = dist

        if keywords_list:
            kw_name_map = {kw.get('name', ''): kw.get('type', '?') for kw in keywords_list}
            for w, info in freq["words"].items():
                if w in kw_name_map:
                    info["type"] = kw_name_map[w]

        stale_ratio = ConfigManager.get_float('Frequency', 'stale_ratio', fallback=3.0)
        stale_gap = ConfigManager.get_int('Frequency', 'stale_gap', fallback=3)
        KeywordScanner.detect_stale_words(freq, stale_ratio, stale_gap)

        # ---- 增量合并：日期历史 / 回收桶保留 / 消失词断点询问 ----
        today = datetime.now().strftime("%Y-%m-%d")
        old_words = existing.get("words", {})

        # 1) 回收桶跨扫描保留
        freq["rejected_words"] = existing.get("rejected_words", [])

        # 2) 每个词条累积 {日期: 累计出现次数} 历史，并检测日期断点（骤降）
        for w, info in freq["words"].items():
            old_info = old_words.get(w, {})
            hist = dict(old_info.get("history", {})) if isinstance(old_info.get("history"), dict) else {}
            hist[today] = hist.get(today, 0) + info.get("total_occurrences", 0)
            info["history"] = hist
            prev_dates = sorted(d for d in hist if d != today)
            if prev_dates:
                prev_total = hist[prev_dates[-1]]
                cur = info.get("total_occurrences", 0)
                if prev_total >= max(min_occ * 2, 4) and cur <= max(1, int(prev_total * 0.3)):
                    info["forgotten_candidate"] = True

        # 3) 此前有统计、本次消失（低于阈值或不再出现）的词 → 标记 faded
        for w, old_info in old_words.items():
            if w in freq["words"]:
                continue
            if not isinstance(old_info, dict) or old_info.get("total_occurrences", 0) < max(min_occ, 3):
                continue
            faded = dict(old_info)
            hist = dict(old_info.get("history", {})) if isinstance(old_info.get("history"), dict) else {}
            hist[today] = hist.get(today, 0)
            faded["history"] = hist
            faded["status"] = "faded"
            faded["is_stale"] = True
            faded["forgotten_candidate"] = True
            dist = faded.get("chapter_distribution", [])
            if isinstance(dist, list) and len(dist) < freq["total_chapters"]:
                faded["chapter_distribution"] = dist + [0] * (freq["total_chapters"] - len(dist))
            freq["words"][w] = faded

        # 4) 扫描历史（保留最近 50 次）
        scan_history = existing.get("scan_history", [])
        scan_history.append({
            "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "total_chapters": freq["total_chapters"],
            "word_count": len(freq["words"]),
            "total_occurrences": sum(i.get("total_occurrences", 0) for i in freq["words"].values() if isinstance(i, dict)),
        })
        freq["scan_history"] = scan_history[-50:]

        freq["is_replace"] = existing.get("is_replace", {})
        freq["dismissed_suggestions"] = existing.get("dismissed_suggestions", [])

        # ---- 扫描建议：新人物 / 势力归属 / 职位 / 真名揭示 / 关系 / 遗忘提醒 ----
        freq["suggestions"] = []
        freq["reminder_updates"] = {"clear": []}
        if extractor is not None:
            try:
                stale_gap = ConfigManager.get_int('Frequency', 'stale_gap', fallback=3)
                suggest_min_occ = ConfigManager.get_int('Frequency', 'min_occurrences', fallback=min_occ)
                freq["suggestions"] = extractor.finalize(
                    freq, keywords_list, stale_gap=stale_gap, min_occ=suggest_min_occ)
                freq["reminder_updates"] = {"clear": list(extractor.reminder_clear)}
                logger.info(f"扫描建议生成: {len(freq['suggestions'])} 条")
            except Exception as e:
                logger.error(f"扫描建议生成失败: {e}")

        logger.info(f"频度扫描完成: {ch_idx}章, {len(freq['words'])}词条")
        return freq


keyword_scanner = KeywordScanner()
