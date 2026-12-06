"""扫描建议抽取器（纯规则，无 Qt / 无文件写入）。

在词频扫描逐章读取正文时同步喂入，产出可一键采纳的关联建议：
- 无名角色（神秘白衣人 / 黑衣人 / 白发老者）
- 势力归属（人物 → 势力）
- 职位 / 身份
- 身份揭示与别名合并（神秘白衣人原来叫林晚晴）
- 人物关系（师徒 / 血缘 / 敌对 / 道侣 / 好友）
- 久未出场提醒

设计原则：只做内存累计与置信度评估，不读写任何文件，便于脱离 GUI 单独验证。
"""

import hashlib
import logging
import re
from collections import defaultdict

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 词表
# ---------------------------------------------------------------------------

APPEARANCE_WORDS = [
    '神秘', '蒙面', '白衣', '黑衣', '青衣', '灰衣', '红衣', '紫衣', '黄衣',
    '白袍', '黑袍', '青袍', '血袍', '斗笠', '面具', '面纱', '斗篷', '兜帽',
    '白发', '银发', '独臂', '跛脚', '刀疤', '疤脸', '铁面', '鬼面',
]

PERSON_NOUNS = [
    '男子', '女子', '青年', '少年', '少女', '老者', '老妪', '身影',
    '修士', '刺客', '杀手', '剑客', '刀客', '道人', '僧人', '人',
]

# 单数职位：架构中应建 office（cardinality=single）
SINGLE_OFFICES = {
    '宗主', '掌门', '门主', '教主', '帮主', '盟主', '阁主', '楼主', '殿主',
    '堂主', '舵主', '首领', '大当家', '二当家', '族长', '家主', '统领',
    '将军', '掌柜', '夫人', '大小姐', '少爷',
}

# 复数编制：架构中应建 body（members 列表）
PLURAL_ROLES = {
    '长老', '护法', '供奉', '执事', '管事', '弟子', '核心弟子', '内门弟子',
    '外门弟子', '亲传弟子', '大弟子', '杀手', '刺客', '剑客', '刀客',
    '护卫', '暗卫', '影卫', '死士', '成员',
}

ROLE_WORDS = sorted(SINGLE_OFFICES | PLURAL_ROLES, key=len, reverse=True)

FACTION_SUFFIXES = [
    '山庄', '世家', '家族', '宗', '门', '派', '教', '盟', '会', '帮',
    '阁', '殿', '楼', '堂', '宫', '府', '寨', '寺', '观',
]

FACTION_STOPWORDS = {
    '内门', '外门', '大门', '后门', '前门', '入门', '关门', '开门',
    '旁门', '邪门', '冷门', '热门', '专门', '部门', '油门', '车门',
    '房门', '掌门', '一门', '两门', '三门',
}

# 明显不是势力名的通用词，命中即丢弃
FACTION_BAD_WORDS = {
    '宗门', '本宗', '该宗', '此宗', '灭门', '满门', '名门', '豪门', '寒门',
    '将门', '佛门', '空门', '沙门', '山门', '师门', '同门', '出门', '进门',
    '回门', '登门', '过门', '串门', '对门', '临门', '破门', '应门', '叫门',
    '闭门', '把门', '守门', '看门', '敲门', '推门', '砸门', '踹门',
    '帮助', '帮忙', '帮衬', '帮腔', '帮派', '帮会',
    '教书', '教学', '教训', '教师', '教授', '教堂', '教众', '教中',
    '会议', '会长', '会员', '会见', '机会', '社会', '大会', '小会',
    '盟友', '盟约', '宗旨', '宗教', '宗族', '宗亲', '宗祠',
    '派来', '派出', '派遣', '派系', '气派', '派头',
    '内阁', '阁下', '阁楼', '宫殿', '大殿', '金殿',
    '城楼', '酒楼', '青楼', '一楼', '二楼', '食堂', '课堂', '大堂',
    '厅堂', '祠堂', '皇宫', '行宫', '冷宫', '地宫',
    '官府', '府邸', '知府', '山寨', '寨子', '寺庙',
    '观看', '观察', '参观', '观点', '观念', '可观', '道观',
}

# 势力名后缀之前不应出现的虚词 / 动词 / 时间词
FACTION_BAD_CHARS = set(
    '的了是在不有无这那他她它我你们每日子午後后去来奉似本该此其当如已'
    '将把被让给和与跟从向对为以于之所谓'
)

MEMBER_VERBS = {
    '加入', '投靠', '拜入', '效忠', '归顺', '隶属', '归属', '听命',
    '受雇', '来自', '出自', '门下', '麾下',
}

# 势力名中常见的切割词，用于从"他加入了青云宗"里截出"青云宗"
FACTION_SPLIT_WORDS = [
    '加入', '投靠', '拜入', '效忠', '隶属', '归属', '听命于', '受雇于',
    '来自', '出自', '门下', '麾下', '的', '是', '为', '在', '于', '向',
    '被', '把', '将', '与', '和', '跟', '从', '那', '这', '了', '便',
    '就', '也', '都', '个', '位', '名',
]

FACTION_CONTEXT_WORDS = {
    '加入', '投靠', '拜入', '效忠', '隶属', '归属', '听命', '受雇',
    '来自', '出自', '成员', '弟子', '杀手', '刺客', '长老', '护法',
    '供奉', '执事', '堂主', '阁主', '首领', '门下', '麾下',
}

MEMBER_SUFFIX_RE = re.compile(
    r'的(?:' + '|'.join(ROLE_WORDS + ['人']) + r')'
)

REVEAL_WORDS = [
    '原来', '竟然', '居然', '其实', '正是', '就是', '本名', '真名', '原名',
    '真实身份', '化名', '又名', '人称', '号称', '代号', '身份是', '身份竟是',
]

RELATION_MAP = {
    '师父': 'mentorship', '师傅': 'mentorship', '徒弟': 'mentorship', '弟子': 'mentorship',
    '父亲': 'family', '母亲': 'family', '儿子': 'family', '女儿': 'family',
    '哥哥': 'family', '弟弟': 'family', '姐姐': 'family', '妹妹': 'family',
    '妻子': 'romance', '丈夫': 'romance', '道侣': 'romance', '夫妻': 'romance',
    '好友': 'friendship', '挚友': 'friendship', '结拜兄弟': 'friendship', '结拜姐妹': 'friendship',
    '仇人': 'hostility', '宿敌': 'hostility', '死敌': 'hostility',
}

ROLE_RELATION_WORDS = sorted(RELATION_MAP.keys(), key=len, reverse=True)

# 整体短路触发词：不含这些词的句子直接跳过，避免每句都跑 trie 与正则
TRIGGER_WORDS = (
    set(APPEARANCE_WORDS) | FACTION_CONTEXT_WORDS | set(ROLE_WORDS)
    | set(REVEAL_WORDS) | set(ROLE_RELATION_WORDS)
)

# 常见姓氏（含复姓），用于从揭示句里提取真名
SURNAMES = set(
    '赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜'
    '戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐'
    '费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平'
    '黄和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝'
    '董梁杜阮蓝闵席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊'
    '胡凌霍虞万支柯昝管卢莫经房裘缪干解应宗丁宣邓郁单杭洪包诸左石崔'
    '吉钮龚程嵇邢滑裴陆荣翁荀羊於惠甄曲家封芮羿储靳汲邴糜松井段富巫'
    '乌焦巴弓牧隗山谷车侯宓蓬全郗班仰秋仲伊宫宁仇栾暴甘钭厉戎祖武符'
    '刘景詹束龙叶幸司韶郜黎蓟薄印宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔'
    '阴胥能苍双闻莘党翟谭贡劳逄姬申扶堵冉宰郦雍却璩桑桂濮牛寿通边扈'
    '燕冀郏浦尚农温别庄晏柴瞿阎充慕连茹习宦艾鱼容向古易慎戈廖庾终暨'
    '居衡步都耿满弘匡国文寇广禄阙东欧殳沃利蔚越夔隆师巩厍聂晁勾敖融'
    '冷訾辛阚那简饶空曾毋沙乜养鞠须丰巢关蒯相查后荆红游竺权逯盖益桓'
    '公欧阳司马上官诸葛东方南宫西门北冥独孤慕容令狐皇甫尉迟公孙长孙'
)

# 人名中不应出现的字（虚词 / 动作 / 代词）
NAME_BAD_CHARS = set(
    '的了是在说道缓走看站坐笑怒冷淡轻沉低高大不也就便才又还正已将被让给'
    '和与跟从向对把无有没这那他她它我你们着过很太更最都只但而或者如'
    '一两个位名回出进上下来去到起成做为被使却再才刚将'
)

SENTENCE_SPLIT_RE = re.compile(r'[。！？!?；;\n…]+')
MAX_SENTENCES_PER_CHAPTER = 1200
MAX_SENTENCE_LEN = 300
MAX_SUGGESTIONS = 200
MAX_EVIDENCE = 5

UNNAMED_RE = re.compile(
    r'(?:(?:' + '|'.join(sorted(APPEARANCE_WORDS, key=len, reverse=True)) + r'))+'
    r'(?:的)?'
    r'(?:' + '|'.join(sorted(PERSON_NOUNS, key=len, reverse=True)) + r')'
)

FACTION_RE = re.compile(
    r'[\u4e00-\u9fff]{1,8}(?:' + '|'.join(sorted(FACTION_SUFFIXES, key=len, reverse=True)) + r')'
)

FAMILY_A_RE = re.compile(
    r'(.{2,12}?)(?:是|为)(.{2,12}?)的(' + '|'.join(ROLE_RELATION_WORDS) + r')'
)
FAMILY_B_RE = re.compile(
    r'(.{2,12}?)的(' + '|'.join(ROLE_RELATION_WORDS) + r')(?:是|为|叫|名叫)(.{2,12})'
)
MENTOR_A_RE = re.compile(r'(.{2,12}?)(?:拜|认)(.{2,12}?)为师')
MENTOR_B_RE = re.compile(r'(.{2,12}?)收(.{2,12}?)为徒')
ROMANCE_RE = re.compile(
    r'(.{2,12}?)(?:与|和)(.{2,12}?)(?:结为|成为)(道侣|夫妻|好友|挚友|结拜兄弟|结拜姐妹)'
)
HOSTILE_RE = re.compile(r'(.{2,12}?)(追杀|背叛|暗算|憎恨|仇恨)(.{2,12})')


def _build_trie(names):
    """构建简单前缀树，用于单遍最长匹配已知实体名。"""
    root = {}
    for name in names:
        if not name:
            continue
        node = root
        for ch in name:
            node = node.setdefault(ch, {})
        node[''] = name
    return root


def _find_names(trie, text):
    """返回 [(surface, start, end)]，同一位置取最长匹配。"""
    found = []
    i = 0
    length = len(text)
    while i < length:
        node = trie
        j = i
        last = None
        while j < length and text[j] in node:
            node = node[text[j]]
            j += 1
            if '' in node:
                last = (node[''], i, j)
        if last:
            found.append(last)
            i = last[2]
        else:
            i += 1
    return found


class SuggestionExtractor:
    """逐章累计事实，最终输出扫描建议。"""

    HIGH = 0.75
    MID = 0.55

    def __init__(self, known_chars=(), known_factions=(), known_others=(),
                 alias_map=None, rejected=(), dismissed=()):
        self._alias_map = dict(alias_map or {})
        self._known_chars = set(known_chars) | set(self._alias_map.keys())
        self._known_factions = set(known_factions)
        self._known_others = set(known_others)
        self._rejected = set(rejected)
        self._dismissed = set(dismissed)
        self._trie = _build_trie(self._known_chars | self._known_factions)
        self._facts = {}
        self._unnamed_variants = defaultdict(lambda: defaultdict(int))
        self._unnamed_signature = {}
        self.reminder_clear = []

    # ------------------------------------------------------------------
    # 输入
    # ------------------------------------------------------------------
    def feed(self, chapter_idx, content, chapter_title=''):
        sentences = self._split_sentences(content)
        for sentence in sentences:
            try:
                self._scan_sentence(int(chapter_idx), chapter_title, sentence)
            except Exception as exc:  # 单句失败不影响整体扫描
                logger.debug(f"抽取句子失败: {exc}")

    @staticmethod
    def _split_sentences(content):
        result = []
        for part in SENTENCE_SPLIT_RE.split(content or ''):
            part = part.strip()
            if not part:
                continue
            if len(part) > MAX_SENTENCE_LEN:
                result.extend(p.strip() for p in re.split(r'[，,]', part) if p.strip())
            else:
                result.append(part)
            if len(result) >= MAX_SENTENCES_PER_CHAPTER:
                break
        return result

    # ------------------------------------------------------------------
    # 单句识别
    # ------------------------------------------------------------------
    def _scan_sentence(self, chapter, title, sentence):
        if not any(word in sentence for word in TRIGGER_WORDS):
            return
        chars = self._find_characters(sentence)
        factions = self._find_factions(sentence)

        self._scan_unnamed(chapter, title, sentence)
        if factions:
            self._scan_belonging(chapter, title, sentence, chars, factions)
        self._scan_role(chapter, title, sentence, chars)
        if any(w in sentence for w in REVEAL_WORDS):
            self._scan_reveal(chapter, title, sentence, chars)
        if any(w in sentence for w in ROLE_RELATION_WORDS):
            self._scan_relation(chapter, title, sentence, chars)

    def _find_characters(self, sentence):
        """返回句中人物实体 [(name, start, end, kind)]，kind=char/unnamed。"""
        result = []
        taken = []
        for surface, start, end in _find_names(self._trie, sentence):
            canonical = self._alias_map.get(surface, surface)
            if canonical in self._known_factions:
                continue
            result.append((canonical, start, end, 'char'))
            taken.append((start, end))
        for match in UNNAMED_RE.finditer(sentence):
            start, end = match.span()
            if any(s < end and start < e for s, e in taken):
                continue
            text = match.group(0)
            if self._resolve_alias(text) in self._known_chars:
                continue
            result.append((text, start, end, 'unnamed'))
        result.sort(key=lambda item: item[1])
        return result

    def _find_factions(self, sentence):
        """返回句中势力 [(name, start, end, is_known)]。"""
        result = []
        for surface, start, end in _find_names(self._trie, sentence):
            if surface in self._known_factions:
                result.append((surface, start, end, True))
        for match in FACTION_RE.finditer(sentence):
            raw = match.group(0)
            start, end = match.span()
            cleaned = self._clean_faction(raw)
            if not cleaned:
                continue
            if any(s < end and start < e for _name, s, e, _known in result):
                continue
            if cleaned in self._known_factions:
                continue
            if cleaned in self._known_others or cleaned in ROLE_WORDS:
                continue
            if cleaned in FACTION_STOPWORDS:
                continue
            if not self._is_plausible_faction(cleaned):
                continue
            if len(cleaned) < 2 or len(cleaned) > 6:
                continue
            result.append((cleaned, start + raw.rfind(cleaned), start + raw.rfind(cleaned) + len(cleaned), False))
        result.sort(key=lambda item: item[1])
        return result

    @staticmethod
    def _clean_faction(raw):
        raw = raw.strip()
        if not raw:
            return ''
        idx = 0
        for word in FACTION_SPLIT_WORDS:
            pos = raw.rfind(word)
            if pos >= 0:
                idx = max(idx, pos + len(word))
        candidate = raw[idx:]
        if not candidate or len(candidate) < 2 or len(candidate) > 6:
            return ''
        if not any(candidate.endswith(suffix) for suffix in FACTION_SUFFIXES):
            return ''
        return candidate

    def _is_plausible_faction(self, name):
        """过滤"拜谢宗门""每日午后去帮"这类被误认为势力的片段。"""
        if not name or len(name) < 2 or len(name) > 5:
            return False
        if any(word in name for word in FACTION_BAD_WORDS):
            return False
        if any(known and known in name for known in self._known_chars):
            return False
        suffix = next((item for item in sorted(FACTION_SUFFIXES, key=len, reverse=True)
                       if name.endswith(item)), '')
        stem = name[:-len(suffix)] if suffix else name
        if not stem:
            return False
        if any(ch in FACTION_BAD_CHARS for ch in stem):
            return False
        return True

    # ------------------------------------------------------------------
    # 无名角色
    # ------------------------------------------------------------------
    def _scan_unnamed(self, chapter, title, sentence):
        for match in UNNAMED_RE.finditer(sentence):
            text = match.group(0)
            if text in self._known_chars or text in self._known_factions:
                continue
            if text in self._rejected:
                continue
            appearance = ''.join(w for w in APPEARANCE_WORDS if w in text)
            if not appearance:
                continue
            noun = next((n for n in sorted(PERSON_NOUNS, key=len, reverse=True) if text.endswith(n)), '人')
            core = appearance.replace('神秘', '').replace('蒙面', '') or appearance
            signature = f"{core}|{noun}"
            self._unnamed_variants[signature][text] += 1
            self._unnamed_signature.setdefault(signature, appearance)
            self._add(
                'new_character', signature, '',
                {
                    'name': text,
                    'variants': [text],
                    'appearance': self._unnamed_signature[signature],
                    'is_unnamed': True,
                    'signature': signature,
                    'faction_hint': '',
                    'role_hint': '',
                },
                confidence=0.45, chapter=chapter, title=title, sentence=sentence,
            )

    # ------------------------------------------------------------------
    # 势力归属
    # ------------------------------------------------------------------
    def _scan_belonging(self, chapter, title, sentence, chars, factions):
        if not chars:
            return
        if not (any(w in sentence for w in FACTION_CONTEXT_WORDS) or MEMBER_SUFFIX_RE.search(sentence)):
            return
        for faction, f_start, f_end, is_known in factions:
            best = None
            for char in chars:
                c_start, c_end = char[1], char[2]
                if c_end <= f_start:
                    gap = f_start - c_end
                elif f_end <= c_start:
                    gap = c_start - f_end
                else:
                    gap = 0
                if gap > 30:
                    continue
                if best is None or gap < best[0]:
                    best = (gap, char)
            if best is None:
                continue
            char = best[1]
            c_name, c_start, c_end = char[0], char[1], char[2]
            if c_name in self._known_others:
                continue
            if not self._belong_context_ok(sentence, c_start, c_end, f_start, f_end):
                continue
            mid = self._between(sentence, c_start, c_end, f_start, f_end)
            role = self._role_in(mid)
            if not role:
                role = self._nearest_role(sentence, c_start, c_end)
            confidence = 0.85 if is_known else 0.75
            self._add(
                'belongs_to', c_name, faction,
                {
                    'character': c_name,
                    'faction': faction,
                    'role': role,
                    'create_faction': not is_known,
                    'is_unnamed': char[3] == 'unnamed',
                },
                confidence=confidence, chapter=chapter, title=title, sentence=sentence,
            )

    @staticmethod
    def _between(sentence, c_start, c_end, f_start, f_end):
        if c_end <= f_start:
            return sentence[c_end:f_start]
        if f_end <= c_start:
            return sentence[f_end:c_start]
        return sentence

    def _belong_context_ok(self, sentence, c_start, c_end, f_start, f_end):
        """要求人物与势力之间存在明确的归属语义，避免同句共现即误绑。"""
        mid = self._between(sentence, c_start, c_end, f_start, f_end)
        if self._role_in(mid):
            return True
        if any(verb in mid for verb in MEMBER_VERBS):
            return True
        after_faction = sentence[f_end:f_end + 8]
        if re.match(
            r'^[，,]?\s*(?:的|是|为|乃)?\s*(?:' + '|'.join(ROLE_WORDS) + r')',
            after_faction,
        ):
            return True
        before_char = sentence[max(0, c_start - 6):c_start]
        if re.search(
            r'(?:的|为|是|作为|身为|加入|投靠|拜入|效忠|隶属|归属)$',
            before_char,
        ):
            return True
        return False

    @staticmethod
    def _role_in(text):
        for word in ROLE_WORDS:
            if word in text:
                return word
        return ''

    @staticmethod
    def _nearest_role(sentence, start, end):
        best = None
        for word in ROLE_WORDS:
            pos = sentence.find(word)
            while pos >= 0:
                if end <= pos:
                    gap = pos - end
                elif pos + len(word) <= start:
                    gap = start - (pos + len(word))
                else:
                    gap = 0
                if gap <= 15 and (best is None or gap < best[0]):
                    best = (gap, word)
                pos = sentence.find(word, pos + 1)
        return best[1] if best else ''

    # ------------------------------------------------------------------
    # 职位 / 身份
    # ------------------------------------------------------------------
    def _scan_role(self, chapter, title, sentence, chars):
        if not chars:
            return
        if not any(word in sentence for word in ROLE_WORDS):
            return
        for word in ROLE_WORDS:
            pos = sentence.find(word)
            while pos >= 0:
                nearest = None
                for char in chars:
                    c_start, c_end = char[1], char[2]
                    if c_end <= pos:
                        gap = pos - c_end
                    elif pos + len(word) <= c_start:
                        gap = c_start - (pos + len(word))
                    else:
                        gap = 0
                    if gap <= 15 and (nearest is None or gap < nearest[0]):
                        nearest = (gap, char)
                if nearest:
                    char = nearest[1]
                    if not self._role_context_ok(sentence, char[1], char[2], pos, word):
                        pos = sentence.find(word, pos + 1)
                        continue
                    self._add(
                        'role', char[0], word,
                        {'character': char[0], 'role': word, 'faction': ''},
                        confidence=0.6, chapter=chapter, title=title, sentence=sentence,
                    )
                pos = sentence.find(word, pos + 1)

    @staticmethod
    def _role_context_ok(sentence, c_start, c_end, pos, word):
        """只有明确同位或系动词句式才把职位绑定到人物。"""
        if c_end <= pos:
            mid = sentence[c_end:pos]
            if re.fullmatch(r'[\s，,、：:="@“”‘’\'\-—…]*', mid):
                return True
            return bool(re.search(
                r'(?:是|为|乃|成为|担任|出任|升任|作为|身为|晋升为|正式成为)\s*$',
                mid,
            )) and len(mid) <= 8
        if pos + len(word) <= c_start:
            mid = sentence[pos + len(word):c_start]
            return bool(re.fullmatch(r'[\s，,、：:="@“”‘’\'\-—…是为乃]*', mid))
        return False

    # ------------------------------------------------------------------
    # 身份揭示 / 别名
    # ------------------------------------------------------------------
    def _scan_reveal(self, chapter, title, sentence, chars):
        reveal_positions = []
        for word in REVEAL_WORDS:
            pos = sentence.find(word)
            while pos >= 0:
                reveal_positions.append((pos, word))
                pos = sentence.find(word, pos + 1)
        reveal_positions.sort()

        for pos, word in reveal_positions:
            tail = sentence[pos + len(word):pos + len(word) + 12]
            head = sentence[max(0, pos - 16):pos]
            canonical = self._extract_name(tail)
            if not canonical:
                canonical = self._extract_name(head)
            if not canonical:
                continue
            alias = self._nearest_unnamed_or_alias(sentence, pos, canonical)
            if not alias or alias == canonical:
                continue
            self._add(
                'reveal_merge', alias, canonical,
                {
                    'alias': alias,
                    'canonical': canonical,
                    'kind': 'reveal',
                    'create_canonical': canonical not in self._known_chars,
                },
                confidence=0.85 if canonical in self._known_chars else 0.8,
                chapter=chapter, title=title, sentence=sentence,
            )
            return

    def _nearest_unnamed_or_alias(self, sentence, pos, canonical):
        candidates = []
        for match in UNNAMED_RE.finditer(sentence):
            if match.group(0) == canonical:
                continue
            candidates.append((abs(match.start() - pos), match.group(0)))
        for name in self._known_chars:
            if name == canonical or name not in sentence:
                continue
            if self._alias_map.get(name, name) != name:
                candidates.append((abs(sentence.find(name) - pos), name))
        if not candidates:
            return ''
        candidates.sort()
        return candidates[0][1]

    def _extract_name(self, segment, exclude=()):
        """从片段里提取真名：优先已知实体名，其次常见姓氏 + 2-4 字。"""
        segment = segment.strip()
        if not segment:
            return ''
        for name in sorted(self._known_chars, key=len, reverse=True):
            if name and name not in exclude and name in segment:
                return self._alias_map.get(name, name)
        for offset in range(0, min(6, len(segment))):
            for size in (3, 2, 4):
                candidate = segment[offset:offset + size]
                if len(candidate) < 2:
                    continue
                if candidate[0] not in SURNAMES:
                    continue
                if any(ch in NAME_BAD_CHARS for ch in candidate[1:]):
                    continue
                if candidate in exclude or candidate in ROLE_WORDS:
                    continue
                return candidate
        return ''

    # ------------------------------------------------------------------
    # 人物关系
    # ------------------------------------------------------------------
    def _scan_relation(self, chapter, title, sentence, chars):
        if len(chars) < 2:
            return
        for regex, rel_type in (
            (FAMILY_A_RE, None), (FAMILY_B_RE, None),
            (MENTOR_A_RE, 'mentorship'), (MENTOR_B_RE, 'mentorship'),
            (ROMANCE_RE, None), (HOSTILE_RE, 'hostility'),
        ):
            for match in regex.finditer(sentence):
                groups = match.groups()
                if rel_type is None:
                    rel_word = next((group for group in groups if group in RELATION_MAP), '')
                    mapped = RELATION_MAP.get(rel_word, 'related_to')
                else:
                    rel_word = ''
                    mapped = rel_type
                if regex is FAMILY_B_RE:
                    # A 的师父是 B → 师父(B) 指向 徒弟(A)
                    source_seg, target_seg = groups[2], groups[0]
                elif regex is HOSTILE_RE:
                    source_seg, target_seg = groups[0], groups[2]
                else:
                    source_seg, target_seg = groups[0], groups[1]
                source = self._extract_name(source_seg)
                target = self._extract_name(target_seg)
                if not source or not target or source == target:
                    continue
                self._add(
                    'relation', source, target,
                    {
                        'source': source,
                        'target': target,
                        'rel_type': mapped,
                        'role': rel_word,
                        'description': match.group(0).strip(),
                    },
                    confidence=0.65, chapter=chapter, title=title, sentence=sentence,
                )
                break

    # ------------------------------------------------------------------
    # 事实累计
    # ------------------------------------------------------------------
    def _resolve_alias(self, name):
        seen = set()
        current = name
        while current in self._alias_map and current not in seen:
            seen.add(current)
            current = self._alias_map[current]
        return current

    def _add(self, stype, subject, obj, payload, confidence, chapter, title, sentence):
        subject = (subject or '').strip()
        obj = (obj or '').strip()
        if not subject or subject in self._rejected:
            return
        if obj and obj in self._rejected:
            return
        key = '|'.join([
            stype, subject, obj, str(payload.get('rel_type', '')),
            str(payload.get('role', '')),
        ])
        fingerprint = hashlib.md5(key.encode('utf-8')).hexdigest()[:12]
        if fingerprint in self._dismissed:
            return
        item = self._facts.get(fingerprint)
        evidence = {
            'chapter': chapter,
            'chapter_title': title or f'第{chapter}章',
            'sentence': sentence[:120],
        }
        if item is None:
            item = {
                'id': fingerprint,
                'type': stype,
                'subject': subject,
                'object': obj,
                'payload': dict(payload),
                'confidence': confidence,
                'evidence': [evidence],
                'chapters': [chapter],
                'occurrences': 1,
            }
            self._facts[fingerprint] = item
            return
        item['occurrences'] += 1
        item['confidence'] = max(item['confidence'], confidence)
        if chapter not in item['chapters']:
            item['chapters'].append(chapter)
        if len(item['evidence']) < MAX_EVIDENCE:
            if not any(e['chapter'] == chapter and e['sentence'] == evidence['sentence'] for e in item['evidence']):
                item['evidence'].append(evidence)

    # ------------------------------------------------------------------
    # 最终化
    # ------------------------------------------------------------------
    def finalize(self, freq, keywords, stale_gap=3, min_occ=3):
        self._apply_variant_names()
        suggestions = list(self._facts.values())

        suggestions = self._merge_reveal_with_unnamed(suggestions)
        suggestions = self._merge_role_into_belongs(suggestions)
        suggestions = self._mark_conflicts(suggestions)
        suggestions = self._append_forgotten(suggestions, freq, keywords, stale_gap, min_occ)

        for item in suggestions:
            item['chapters'] = sorted(item['chapters'])
            item['first_chapter'] = item['chapters'][0] if item['chapters'] else 0
            item['last_chapter'] = item['chapters'][-1] if item['chapters'] else 0
            if item.get('level') == 'conflict':
                pass
            elif item['confidence'] >= self.HIGH:
                item['level'] = 'high'
            elif item['confidence'] >= self.MID:
                item['level'] = 'medium'
            else:
                item['level'] = 'low'
            item.pop('status', None)
        suggestions.sort(key=lambda item: (item['level'] != 'high', -item['confidence'], item['type']))
        return suggestions[:MAX_SUGGESTIONS]

    def _apply_variant_names(self):
        """同一外观签名下取出现最多的变体作为展示名，并合并事实。"""
        for signature, variants in self._unnamed_variants.items():
            display = max(variants.items(), key=lambda kv: (kv[1], len(kv[0])))[0]
            for fingerprint, item in list(self._facts.items()):
                if item['type'] != 'new_character':
                    continue
                if item['payload'].get('signature') != signature:
                    continue
                item['payload']['name'] = display
                item['payload']['variants'] = sorted(variants.keys())
                item['subject'] = display

    @staticmethod
    def _merge_reveal_with_unnamed(suggestions):
        reveal_aliases = {item['payload'].get('alias') for item in suggestions
                          if item['type'] == 'reveal_merge'}
        result = []
        for item in suggestions:
            if item['type'] == 'new_character':
                names = {item['subject'], item['payload'].get('name')}
                names |= set(item['payload'].get('variants') or [])
                if names & reveal_aliases:
                    continue
            result.append(item)
        return result

    @staticmethod
    def _merge_role_into_belongs(suggestions):
        # 同一人物 + 势力的多条归属合并，优先保留带职位的
        best = {}
        others = []
        for item in suggestions:
            if item['type'] != 'belongs_to':
                others.append(item)
                continue
            key = (item['payload'].get('character'), item['payload'].get('faction'))
            current = best.get(key)
            if current is None or (not current['payload'].get('role')
                                   and item['payload'].get('role')):
                best[key] = item

        by_character = defaultdict(list)
        for (character, _faction), item in best.items():
            by_character[character].append(item)

        result = []
        for item in others:
            if item['type'] == 'role':
                character = item['payload'].get('character')
                candidates = by_character.get(character) or []
                if len(candidates) == 1:
                    if not candidates[0]['payload'].get('role'):
                        candidates[0]['payload']['role'] = item['payload'].get('role', '')
                    continue
            result.append(item)
        return list(best.values()) + result

    @staticmethod
    def _mark_conflicts(suggestions):
        alias_targets = defaultdict(list)
        for item in suggestions:
            if item['type'] == 'reveal_merge':
                alias_targets[item['payload'].get('alias')].append(item)
        for alias, items in alias_targets.items():
            if len(items) <= 1:
                continue
            items.sort(key=lambda it: it['confidence'], reverse=True)
            for item in items[1:]:
                item['level'] = 'conflict'
                item['note'] = '同名指向多个真名，请人工确认'
        return suggestions

    def _append_forgotten(self, suggestions, freq, keywords, stale_gap, min_occ):
        words = (freq or {}).get('words', {})
        total_chapters = (freq or {}).get('total_chapters', 0) or len(
            next(iter(words.values()), {}).get('chapter_distribution', []))
        if total_chapters <= 0:
            return suggestions
        for kw in keywords or []:
            if kw.get('type') != 'character':
                continue
            name = kw.get('name', '')
            if not name:
                continue
            names = [name] + list(kw.get('aliases') or [])
            names += [alias for alias, target in self._alias_map.items() if target == name]
            dist = [0] * total_chapters
            total = 0
            for candidate in set(names):
                info = words.get(candidate)
                if not isinstance(info, dict):
                    continue
                for idx, count in enumerate(info.get('chapter_distribution') or []):
                    if idx < total_chapters:
                        dist[idx] += count
                        total += count
            if total < min_occ:
                continue
            last_seen = max((i + 1 for i, count in enumerate(dist) if count > 0), default=0)
            reminder = kw.get('reminder') or {}
            if reminder.get('active'):
                if last_seen <= int(reminder.get('last_seen_chapter', 0) or 0):
                    continue
                self.reminder_clear.append(name)
                continue
            gap = total_chapters - last_seen
            if gap < stale_gap:
                continue
            tail = dist[-stale_gap:] if stale_gap > 0 else []
            if tail and any(tail):
                continue
            suggestions.append({
                'id': hashlib.md5(f'forgotten|{name}|{last_seen}'.encode('utf-8')).hexdigest()[:12],
                'type': 'forgotten',
                'subject': name,
                'object': '',
                'payload': {
                    'character': name,
                    'last_seen_chapter': last_seen,
                    'gap': gap,
                    'total_occurrences': total,
                },
                'confidence': 0.9 if gap >= stale_gap * 2 else 0.75,
                'evidence': [],
                'chapters': [last_seen] if last_seen else [],
                'occurrences': total,
            })
        return suggestions
