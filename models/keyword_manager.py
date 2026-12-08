"""关键词管理器（Facade）。

对外保持既有静态/实例 API；持久化交给 KeywordRepository，扫描交给 KeywordScanner。
"""

import json
import logging
import os

from ..core.file_manager import get_novel_config_dir, get_resource_dir
from .keyword_repository import KeywordRepository, keyword_repository
from .keyword_scanner import KeywordScanner, keyword_scanner

logger = logging.getLogger(__name__)


class KeywordManager:
    """关键词管理器 - 兼容旧入口，内部委托 Repository / Scanner。"""

    KEYWORD_TYPES = KeywordRepository.KEYWORD_TYPES
    ENTITY_TYPES = KeywordRepository.ENTITY_TYPES
    FACTION_FIELDS = KeywordRepository.FACTION_FIELDS

    # ---------- 持久化（委托 Repository）----------

    @staticmethod
    def _get_data_dir():
        return keyword_repository._get_data_dir()

    @staticmethod
    def _get_split_paths():
        return keyword_repository._get_split_paths()

    @staticmethod
    def _has_split_files():
        return keyword_repository._has_split_files()

    @staticmethod
    def _load_from_split():
        return keyword_repository._load_from_split()

    @staticmethod
    def build_split_payload(keywords):
        return keyword_repository.build_split_payload(keywords)

    @staticmethod
    def _save_split(keywords):
        return keyword_repository._save_split(keywords)

    @staticmethod
    def load_keywords():
        """从拆分文件加载关键词"""
        return keyword_repository.load_keywords()

    @staticmethod
    def save_keywords(keywords):
        """保存关键词配置到拆分文件"""
        return keyword_repository.save_keywords(keywords)

    # ---------- 势力架构（委托 Repository + 领域查询）----------

    @staticmethod
    def _structure_dir():
        return keyword_repository.structure_dir()

    @staticmethod
    def _structure_path(faction_name):
        return keyword_repository.structure_path(faction_name)

    @staticmethod
    def load_faction_structure(faction_name):
        """读取 v2 架构实例（structures/<名>.json）；不存在返回 {}，势力不存在返回 None"""
        return keyword_repository.load_faction_structure(faction_name)

    @staticmethod
    def save_faction_structure(faction_name, structure):
        """写入 v2 架构实例，并同步 factions.json 的 members 摘要"""
        return keyword_repository.save_faction_structure(faction_name, structure)

    @staticmethod
    def _validate_faction_structure(structure):
        """v2 架构校验，返回 (is_valid, errors)"""
        return keyword_repository.validate_faction_structure(structure)

    @staticmethod
    def _node_depth(nodes, nid):
        d = 0
        cur = nid
        seen = set()
        while cur and cur not in seen:
            seen.add(cur)
            node = nodes.get(cur)
            if not node:
                break
            cur = node.get('parent')
            if cur:
                d += 1
        return d

    @staticmethod
    def get_faction_members(faction_name):
        """v2: office.holder + body.members → [{name, node_id, title, kind, level}]"""
        try:
            st = KeywordManager.load_faction_structure(faction_name)
            if not st:
                return []
            nodes = st.get('nodes', {})
            out = []
            for nid, node in nodes.items():
                kind = node.get('kind')
                title = node.get('name', nid)
                depth = KeywordManager._node_depth(nodes, nid)
                if kind == 'office' and node.get('holder'):
                    out.append({'name': node['holder'], 'node_id': nid, 'title': title,
                                'kind': 'office', 'level': depth})
                elif kind == 'body':
                    for m in node.get('members') or []:
                        out.append({'name': m, 'node_id': nid, 'title': title,
                                    'kind': 'body', 'level': depth})
            out.sort(key=lambda x: x['level'])
            return out
        except Exception as e:
            logger.error(f"获取组织成员失败 [{faction_name}]: {e}")
            return []

    @staticmethod
    def _recipes_file_path():
        """v2 配方库路径（与旧 levels 模板文件分离）"""
        return os.path.join(get_resource_dir(), 'data', 'faction_recipes.json')

    @staticmethod
    def expand_faction_template(template_name, params=None, parent=None):
        """从 faction_recipes.json 展开配方子树。
        返回 (nodes: {node_id: node}, root_ids: list[str])。
        注意：若 parent 不为 None，调用方需自行把 root_ids 追加到 parent 节点的 children。"""
        params = params or {}
        tpl_path = KeywordManager._recipes_file_path()
        if not os.path.exists(tpl_path):
            logger.error(f"模板库不存在: {tpl_path}")
            return {}
        try:
            with open(tpl_path, 'r', encoding='utf-8') as f:
                lib = json.load(f)
        except Exception as e:
            logger.error(f"读取模板库失败: {e}")
            return {}
        spec = lib.get('templates', {}).get(template_name)
        if not spec:
            logger.error(f"未知模板: {template_name}")
            return {}

        def _fmt(v):
            if isinstance(v, str):
                for k, p in params.items():
                    v = v.replace('{' + k + '}', str(p))
            return v

        nodes = {}
        seq = {'i': 0}

        def _expand(spec_node, parent_id):
            seq['i'] += 1
            base = _fmt(spec_node.get('id_base', 'node'))
            nid = f"{base}_{seq['i']:02d}"
            node = {
                'kind': spec_node.get('kind', 'org'),
                'name': _fmt(spec_node.get('name', '')),
                'parent': parent_id,
                'children': [],
            }
            if spec_node.get('cardinality'):
                node['cardinality'] = spec_node['cardinality']
            if 'holder' in spec_node:
                node['holder'] = _fmt(spec_node['holder']) or None
            if 'type' in spec_node:
                node['type'] = _fmt(spec_node['type'])
            if 'authority' in spec_node:
                node['authority'] = [_fmt(a) for a in spec_node['authority']]
            if 'optional' in spec_node:
                node['optional'] = bool(spec_node['optional'])
            nodes[nid] = node
            if parent_id and parent_id in nodes:
                nodes[parent_id]['children'].append(nid)
            for child in spec_node.get('children', []) or []:
                _expand(child, nid)

        root_spec = spec.get('root', spec)
        specs = root_spec if isinstance(root_spec, list) else [root_spec]
        root_ids = []
        for s in specs:
            before = set(nodes.keys())
            _expand(s, parent)
            new_ids = [nid for nid, n in nodes.items()
                       if nid not in before and n.get('parent') == parent]
            root_ids.extend(new_ids)
        return nodes, root_ids

    @staticmethod
    def build_family_tree(root_name, faction_name=None, depth_limit=5, visited=None):
        """
        基于family关系构建多叉树字典

        Args:
            root_name: 根节点人物名称
            faction_name: 可选，限定特定组织内的成员
            depth_limit: 最大递归深度，防止无限循环

        Returns:
            dict 或 None（如果root_name不存在）
        """
        if visited is None:
            visited = set()
        if root_name in visited or depth_limit <= 0:
            return None
        visited.add(root_name)
        try:
            keywords = KeywordManager.load_keywords()
            root_kw = next((kw for kw in keywords if kw.get('name') == root_name), None)
            if root_kw is None:
                logger.warning(f"构建族谱树时未找到人物: {root_name}")
                return None
            gender = root_kw.get('gender', 'unknown')
            relationships = root_kw.get('relationships', [])
            spouse_node = None
            children_nodes = []
            parents_nodes = []
            faction_members = set()
            if faction_name:
                faction_structure = KeywordManager.load_faction_structure(faction_name)
                if faction_structure:
                    roles = faction_structure.get('roles', {})
                    for role_info in roles.values():
                        member = role_info.get('member')
                        if member:
                            faction_members.add(member)
            for rel in relationships:
                target_name = rel.get('target')
                rel_type = rel.get('type', '')
                if not target_name:
                    continue
                if faction_name and target_name not in faction_members:
                    continue
                # 接受更多家庭关系类型
                if rel_type == 'spouse' or rel_type == 'romance':
                    spouse_node = KeywordManager.build_family_tree(
                        target_name, faction_name, depth_limit - 1, visited.copy()
                    )
                elif rel_type in ('parent', 'father', 'mother', 'family'):
                    parent_node = KeywordManager.build_family_tree(
                        target_name, faction_name, depth_limit - 1, visited.copy()
                    )
                    if parent_node:
                        parents_nodes.append(parent_node)
                elif rel_type in ('child', 'son', 'daughter', 'family'):
                    child_node = KeywordManager.build_family_tree(
                        target_name, faction_name, depth_limit - 1, visited.copy()
                    )
                    if child_node:
                        children_nodes.append(child_node)
            return {
                'name': root_name,
                'gender': gender,
                'spouse': spouse_node,
                'children': children_nodes,
                'parents': parents_nodes,
                'generation': 0,
                'metadata': {
                    'description': root_kw.get('description', ''),
                    'personality': root_kw.get('personality', '')
                }
            }
        except Exception as e:
            logger.error(f"构建族谱树失败 [{root_name}]: {e}")
            return None

    # ---------- 架构模板（委托 Repository）----------

    @staticmethod
    def get_templates_file_path():
        """获取架构模板文件的路径"""
        return keyword_repository.templates_file_path()

    @staticmethod
    def load_faction_templates():
        """加载所有架构模板（预设 + 用户自定义）"""
        return keyword_repository.load_faction_templates()

    @staticmethod
    def save_faction_templates(templates):
        """保存架构模板（包含用户新增的自定义模板）"""
        return keyword_repository.save_faction_templates(templates)

    @staticmethod
    def get_template_by_id(template_id):
        """获取单个模板定义，若不存在返回 None"""
        return keyword_repository.get_template_by_id(template_id)

    @staticmethod
    def get_factions_without_structure():
        """获取所有缺少 structure 字段的 faction 词条列表（只读）"""
        try:
            keywords = KeywordManager.load_keywords()
            factions_without_structure = []
            for kw in keywords:
                if kw.get('type') == 'faction':
                    if not kw.get('structure'):
                        factions_without_structure.append({
                            'name': kw.get('name', '未知组织'),
                            'description': kw.get('description', '')
                        })
            logger.info(f"查询到 {len(factions_without_structure)} 个组织缺少structure字段")
            return factions_without_structure
        except Exception as e:
            logger.error(f"查询缺少structure的组织失败: {e}")
            return []

    # ---------- 关键词 CRUD ----------

    @staticmethod
    def add_relationship(from_name, to_name, rel_type, description):
        keywords = KeywordManager.load_keywords()
        from_kw = next((kw for kw in keywords if kw.get('name') == from_name), None)
        to_kw = next((kw for kw in keywords if kw.get('name') == to_name), None)
        if not from_kw:
            logger.error(f"未找到关键词: {from_name}")
            return False
        if not to_kw:
            logger.error(f"未找到关键词: {to_name}")
            return False
        if 'relationships' not in from_kw:
            from_kw['relationships'] = []
        for rel in from_kw['relationships']:
            if rel.get('target') == to_name:
                logger.info(f"关系已存在: {from_name} → {to_name}")
                return False
        from_kw['relationships'].append({
            'target': to_name,
            'type': rel_type,
            'description': description
        })
        return KeywordManager.save_keywords(keywords)

    @staticmethod
    def remove_relationship(from_name, to_name, rel_type):
        keywords = KeywordManager.load_keywords()
        from_kw = next((kw for kw in keywords if kw.get('name') == from_name), None)
        if not from_kw or 'relationships' not in from_kw:
            return False
        from_kw['relationships'] = [r for r in from_kw['relationships'] if not (r.get('target') == to_name and r.get('type') == rel_type)]
        return KeywordManager.save_keywords(keywords)

    @staticmethod
    def delete_keyword(name):
        keywords = KeywordManager.load_keywords()
        keywords = [kw for kw in keywords if kw.get('name') != name]
        for kw in keywords:
            if 'relationships' in kw:
                kw['relationships'] = [r for r in kw['relationships'] if r.get('target') != name]
        return KeywordManager.save_keywords(keywords)

    @staticmethod
    def rename_keyword(old_name, new_name):
        """重命名关键词，并同步别名映射与势力架构中的人物引用。"""
        old_name = (old_name or '').strip()
        new_name = (new_name or '').strip()
        if not old_name or not new_name or old_name == new_name:
            return True
        keywords = KeywordManager.load_keywords()
        for kw in keywords:
            if kw.get('name') == old_name:
                kw['name'] = new_name
            if 'relationships' in kw:
                for rel in kw['relationships']:
                    if rel.get('target') == old_name:
                        rel['target'] = new_name
        ok = KeywordManager.save_keywords(keywords)

        try:
            freq_path = os.path.join(get_novel_config_dir(), '.frequency.json')
            if os.path.exists(freq_path):
                with open(freq_path, 'r', encoding='utf-8') as f:
                    freq = json.load(f)
                is_replace = freq.setdefault('is_replace', {})
                is_replace[old_name] = new_name
                for key, value in list(is_replace.items()):
                    if value == old_name:
                        is_replace[key] = new_name
                with open(freq_path, 'w', encoding='utf-8') as f:
                    json.dump(freq, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"同步别名映射失败: {e}")

        try:
            keyword_repository.rename_in_structures(old_name, new_name)
        except Exception as e:
            logger.error(f"同步势力架构改名失败: {e}")
        return ok

    @staticmethod
    def _rename_in_structures(old_name, new_name):
        keyword_repository.rename_in_structures(old_name, new_name)

    @staticmethod
    def update_keyword(name, kw_type, description, color):
        keywords = KeywordManager.load_keywords()
        for kw in keywords:
            if kw.get('name') == name:
                if kw_type is not None:
                    kw['type'] = kw_type
                if description is not None:
                    kw['description'] = description
                if color is not None:
                    kw['color'] = color
                break
        return KeywordManager.save_keywords(keywords)

    # ---------- 扫描（委托 Scanner）----------

    @staticmethod
    def scan_novel_for_keyword(keyword_name):
        return keyword_scanner.scan_novel_for_keyword(keyword_name)

    @staticmethod
    def _build_chapter_index():
        return keyword_scanner.build_chapter_index()

    @staticmethod
    def scan_chapters_for_adventure(adventure_name, keywords):
        return keyword_scanner.scan_chapters_for_adventure(adventure_name, keywords)

    @staticmethod
    def _load_stopwords():
        return keyword_scanner.load_stopwords()

    @staticmethod
    def _detect_stale_words(freq, stale_ratio=3.0, stale_gap=3):
        keyword_scanner.detect_stale_words(freq, stale_ratio, stale_gap)

    @staticmethod
    def suggest_keyword_type(name):
        return keyword_scanner.suggest_keyword_type(name)

    @staticmethod
    def scan_frequency(novel_dir, min_len=2, min_occ=3, with_suggestions=True):
        return keyword_scanner.scan_frequency(
            novel_dir, min_len=min_len, min_occ=min_occ,
            with_suggestions=with_suggestions)


keyword_manager = KeywordManager()
