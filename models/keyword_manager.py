import os
import json
import re
import logging
from collections import defaultdict
from ..core.config_manager import ConfigManager
from ..core.file_manager import file_manager, get_novel_dir, get_novel_config_dir, ensure_novel_config_dir, get_base_dir, get_resource_dir
try:
    import jieba
except ImportError:
    jieba = None

logger = logging.getLogger(__name__)

class KeywordManager:
    """关键词管理器 - 支持拆分存储"""
    
    KEYWORD_TYPES = {
        'foreshadowing': {'color': '#ff6b6b', 'label': '伏笔'},
        'character': {'color': '#4ecdc4', 'label': '人物'},
        'skill': {'color': '#ffe66d', 'label': '技能'},
        'location': {'color': '#95e1d3', 'label': '地点'},
        'item': {'color': '#dda0dd', 'label': '物品'},
        'relationship': {'color': '#87ceeb', 'label': '关系'},
        'custom': {'color': '#c0c0c0', 'label': '自定义'}
    }

    ENTITY_TYPES = {'character', 'skill', 'location', 'item'}
    FACTION_FIELDS = {'structure', 'template', 'roles'}

    @staticmethod
    def _get_data_dir():
        ensure_novel_config_dir()
        return get_novel_config_dir()

    @staticmethod
    def _get_split_paths():
        d = KeywordManager._get_data_dir()
        return {
            'entities':       os.path.join(d, 'entities.json'),
            'relationships':  os.path.join(d, 'relationships.json'),
            'factions':       os.path.join(d, 'factions.json'),
            'workspace':      os.path.join(d, 'workspace.json'),
        }

    @staticmethod
    def _has_split_files():
        paths = KeywordManager._get_split_paths()
        return os.path.exists(paths['entities'])

    @staticmethod
    def _load_from_split():
        paths = KeywordManager._get_split_paths()
        entities = []
        relationships = []
        import json
        try:
            if os.path.exists(paths['entities']):
                with open(paths['entities'], 'r', encoding='utf-8') as f:
                    entities = json.load(f)
            if os.path.exists(paths['relationships']):
                with open(paths['relationships'], 'r', encoding='utf-8') as f:
                    relationships = json.load(f)
            if os.path.exists(paths['factions']):
                with open(paths['factions'], 'r', encoding='utf-8') as f:
                    factions = json.load(f)
                    entities.extend(factions)
            if os.path.exists(paths['workspace']):
                with open(paths['workspace'], 'r', encoding='utf-8') as f:
                    workspace = json.load(f)
                    if isinstance(workspace, list):
                        entities.extend(workspace)
                    elif isinstance(workspace, dict) and 'keywords' in workspace:
                        entities.extend(workspace['keywords'])
            for kw in entities:
                if 'related' in kw and 'relationships' not in kw:
                    kw['relationships'] = [
                        {'target': t, 'type': 'related_to', 'description': ''}
                        for t in kw.pop('related')
                    ]
            return entities
        except Exception as e:
            logger.error(f"从拆分文件加载失败: {e}")
            return []

    @staticmethod
    def build_split_payload(keywords):
        """把关键词列表拆成四个文件的内容，返回 {路径: 数据}。

        只做纯数据组装，不写盘，供 _save_split 与扫描建议事务写入共用。
        """
        paths = KeywordManager._get_split_paths()
        entities = []
        relationships = []
        factions = []
        workspace = []

        for kw in keywords:
            kw_type = kw.get('type', 'custom')
            if kw_type in KeywordManager.ENTITY_TYPES:
                entities.append(kw)
            elif kw_type == 'faction':
                factions.append(kw)
            else:
                workspace.append(kw)

        for kw in keywords:
            for rel in kw.get('relationships', []):
                if isinstance(rel, dict):
                    relationships.append({
                        'source': kw.get('name', ''),
                        'source_type': kw.get('type', ''),
                        'target': rel.get('target', ''),
                        'type': rel.get('type', ''),
                        'description': rel.get('description', '')
                    })

        return {
            paths['entities']: entities,
            paths['relationships']: relationships,
            paths['factions']: factions,
            paths['workspace']: workspace,
        }

    @staticmethod
    def _save_split(keywords):
        import json
        ok = True
        for path, data in KeywordManager.build_split_payload(keywords).items():
            try:
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.error(f"保存 {os.path.basename(path)} 失败: {e}")
                ok = False
        return ok

    @staticmethod
    def load_keywords():
        """从拆分文件加载关键词"""
        if KeywordManager._has_split_files():
            return KeywordManager._load_from_split()
        return []
    
    @staticmethod
    def scan_novel_for_keyword(keyword_name):
        """扫描小说目录，找到关键词出现的章节"""
        novel_dir = get_novel_dir()
        if not os.path.exists(novel_dir):
            return []
        
        result = []
        try:
            # 遍历小说目录
            for root, dirs, files in os.walk(novel_dir):
                # 优先找符合卷名格式的目录
                for file in sorted(files):
                    if file.endswith('.txt') and not file.startswith('.'):
                        file_path = os.path.join(root, file)
                        try:
                            with open(file_path, 'r', encoding='utf-8') as f:
                                content = f.read()
                                if keyword_name in content:
                                    # 统计出现次数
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
    
    _chapter_index_cache = None
    _chapter_index_mtime = None
    
    @staticmethod
    def _build_chapter_index():
        """构建倒排索引：关键词→章节列表，带缓存"""
        novel_dir = get_novel_dir()
        if not os.path.exists(novel_dir):
            return {}
        
        index = {}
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
                    for kw in KeywordManager.load_keywords():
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
        cache = KeywordManager._build_chapter_index()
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
    def save_keywords(keywords):
        """保存关键词配置到拆分文件"""
        return KeywordManager._save_split(keywords)

    # ---------- 组织架构 v2（schema: faction_structure/v2）----------

    @staticmethod
    def _structure_dir():
        d = os.path.join(KeywordManager._get_data_dir(), 'structures')
        os.makedirs(d, exist_ok=True)
        return d

    @staticmethod
    def _structure_path(faction_name):
        safe = "".join(c for c in str(faction_name) if c not in '/\\:*?"<>|').strip() or 'faction'
        return os.path.join(KeywordManager._structure_dir(), f"{safe}.json")

    @staticmethod
    def load_faction_structure(faction_name):
        """读取 v2 架构实例（structures/<名>.json）；不存在返回 {}，势力不存在返回 None"""
        try:
            keywords = KeywordManager.load_keywords()
            faction_kw = next(
                (kw for kw in keywords if kw.get('type') == 'faction' and kw.get('name') == faction_name),
                None
            )
            if faction_kw is None:
                logger.warning(f"未找到组织: {faction_name}")
                return None
            path = KeywordManager._structure_path(faction_name)
            if not os.path.exists(path):
                return {}
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if not isinstance(data, dict) or data.get('schema') != 'faction_structure/v2':
                logger.error(f"架构文件 schema 异常 [{faction_name}]")
                return {}
            return data
        except Exception as e:
            logger.error(f"加载组织架构失败 [{faction_name}]: {e}")
            return {}

    @staticmethod
    def save_faction_structure(faction_name, structure):
        """写入 v2 架构实例到 structures/<名>.json，并同步 factions.json 的 members 摘要"""
        try:
            from datetime import datetime
            structure = dict(structure)
            structure.setdefault('schema', 'faction_structure/v2')
            structure['faction'] = faction_name
            structure['updated_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ok, errors = KeywordManager._validate_faction_structure(structure)
            if not ok:
                logger.error(f"架构校验未通过 [{faction_name}]: {errors}")
                return False
            path = KeywordManager._structure_path(faction_name)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(structure, f, ensure_ascii=False, indent=2)

            members = []
            for node in structure.get('nodes', {}).values():
                if node.get('kind') == 'office' and node.get('holder'):
                    members.append(node['holder'])
                for m in node.get('members') or []:
                    members.append(m)
            keywords = KeywordManager.load_keywords()
            for kw in keywords:
                if kw.get('type') == 'faction' and kw.get('name') == faction_name:
                    kw['members'] = members
                    kw.pop('structure', None)  # v2 起架构不再存 factions.json
                    break
            KeywordManager.save_keywords(keywords)
            return True
        except Exception as e:
            logger.error(f"保存组织架构失败 [{faction_name}]: {e}")
            return False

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
            dict: {
                'name': str,
                'gender': 'male'|'female'|'unknown',  # 从keywords获取或默认unknown
                'spouse': None|dict,  # 配偶节点（递归调用）
                'children': [dict],   # 子女列表（递归调用）
                'parents': [dict],     # 父母列表
                'generation': int,     # 代际（根=0）
                'metadata': {...}      # 其他信息
            }
            或 None（如果root_name不存在）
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
            tree_node = {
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
            return tree_node
        except Exception as e:
            logger.error(f"构建族谱树失败 [{root_name}]: {e}")
            return None

    @staticmethod
    def _validate_faction_structure(structure):
        """
        v2 架构校验。
        Returns:
            tuple: (is_valid: bool, errors: list[str])  # "警告:" 前缀不视为致命
        """
        errors = []
        if not isinstance(structure, dict):
            return False, ['structure 必须为字典类型']
        nodes = structure.get('nodes', {})
        if not isinstance(nodes, dict) or not nodes:
            return False, ['nodes 必须为非空字典']

        valid_kinds = {'faction', 'org', 'office', 'body', 'person'}

        roots = [nid for nid, n in nodes.items() if n.get('kind') == 'faction']
        if len(roots) != 1:
            errors.append(f"应有且仅有 1 个 faction 根节点，实际 {len(roots)}")

        for nid, node in nodes.items():
            kind = node.get('kind')
            if kind not in valid_kinds:
                errors.append(f"节点 '{nid}' kind 非法: {kind}")
            for c in node.get('children') or []:
                if c not in nodes:
                    errors.append(f"'{nid}' 引用不存在的子节点: {c}")
            if kind == 'office':
                h = node.get('holder')
                if h is not None and not isinstance(h, str):
                    errors.append(f"office '{nid}' holder 必须为字符串或 null")
            if kind == 'body':
                ms = node.get('members')
                if ms is not None and not isinstance(ms, list):
                    errors.append(f"body '{nid}' members 必须为列表或 null")

        # 环检测 + 根可达性
        if roots:
            visited = set()
            stack = [(roots[0], [roots[0]])]
            while stack:
                nid, path = stack.pop()
                if nid in path[:-1]:
                    errors.append(f"检测到循环引用: {' → '.join(path[path.index(nid):] + [nid])}")
                    continue
                if nid in visited:
                    continue
                visited.add(nid)
                for c in nodes[nid].get('children') or []:
                    if c in nodes:
                        stack.append((c, path + [c]))
            orphans = set(nodes.keys()) - visited
            for o in sorted(orphans):
                errors.append(f"警告: 节点 '{o}' 不从根可达（悬空）")

        for i, link in enumerate(structure.get('cross_links') or []):
            if link.get('from') not in nodes:
                errors.append(f"cross_links[{i}] from 不存在: {link.get('from')}")
            if link.get('to') not in nodes:
                errors.append(f"cross_links[{i}] to 不存在: {link.get('to')}")

        is_valid = len([e for e in errors if not e.startswith('警告')]) == 0
        return is_valid, errors

    @staticmethod
    def get_templates_file_path():
        """
        获取架构模板文件的路径
        
        Returns:
            str: faction_templates.json的完整路径
        """
        import os
        return os.path.join(get_base_dir(), 'data', 'faction_templates.json')

    @staticmethod
    def load_faction_templates():
        """
        加载所有架构模板（预设 + 用户自定义）
        
        Returns:
            dict: 模板字典 {template_id: template_data}
                  若文件不存在则返回仅包含预设模板的默认字典
        """
        templates_path = KeywordManager.get_templates_file_path()
        default_templates = {
            "sect": {
                "id": "sect",
                "name": "宗门架构",
                "name_en": "Sect Structure",
                "supports_genealogy": False,
                "levels": [
                    {"id": "leader", "label": "宗主/掌门", "max": 1, "required": True},
                    {"id": "elder", "label": "长老", "max": None, "required": False},
                    {"id": "core_disciple", "label": "核心弟子", "max": 10, "required": False},
                    {"id": "disciple", "label": "弟子", "max": None, "required": False},
                    {"id": "outer_disciple", "label": "外门弟子", "max": None, "required": False}
                ]
            },
            "family": {
                "id": "family",
                "name": "家族架构",
                "name_en": "Family Structure",
                "supports_genealogy": True,
                "levels": [
                    {"id": "patriarch", "label": "族长", "max": 1, "required": True},
                    {"id": "matriarch", "label": "主母/族母", "max": 1, "required": False},
                    {"id": "elder", "label": "宗老", "max": None, "required": False},
                    {"id": "core_member", "label": "核心成员", "max": 20, "required": False},
                    {"id": "member", "label": "族人", "max": None, "required": False}
                ]
            },
            "western_council": {
                "id": "western_council",
                "name": "西方宪议",
                "name_en": "Western Council",
                "supports_genealogy": False,
                "levels": [
                    {"id": "chairman", "label": "议长/首长", "max": 1, "required": True},
                    {"id": "senator", "label": "议员", "max": None, "required": False},
                    {"id": "advisor", "label": "顾问", "max": 20, "required": False},
                    {"id": "staff", "label": "职员", "max": None, "required": False}
                ]
            },
            "campus": {
                "id": "campus",
                "name": "校园架构",
                "name_en": "Campus Structure",
                "supports_genealogy": False,
                "levels": [
                    {"id": "principal", "label": "院长/校长", "max": 1, "required": True},
                    {"id": "vice_principal", "label": "副院长/副校长", "max": 3, "required": False},
                    {"id": "dean", "label": "主任/系主任", "max": 10, "required": False},
                    {"id": "teacher", "label": "教师", "max": None, "required": False},
                    {"id": "student", "label": "学生", "max": None, "required": False}
                ]
            },
            "bandit": {
                "id": "bandit",
                "name": "山寨架构",
                "name_en": "Bandit Gang",
                "supports_genealogy": False,
                "levels": [
                    {"id": "chief", "label": "大当家", "max": 1, "required": True},
                    {"id": "second_chief", "label": "二当家", "max": 2, "required": False},
                    {"id": "elite", "label": "精英", "max": 20, "required": False},
                    {"id": "follower", "label": "喽啰", "max": None, "required": False}
                ]
            }
        }
        
        if not os.path.exists(templates_path):
            # 打包运行时首次启动，用户目录尚无模板文件，回退读取随包资源
            bundled_path = os.path.join(get_resource_dir(), 'data', 'faction_templates.json')
            if os.path.exists(bundled_path):
                templates_path = bundled_path
            else:
                logger.warning(f"模板文件不存在，使用内置默认模板: {templates_path}")
                return default_templates
        
        try:
            with open(templates_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            templates = data.get('templates', {})
            if not templates:
                logger.warning(f"模板文件为空，使用内置默认模板")
                return default_templates
            logger.info(f"成功加载 {len(templates)} 个架构模板")
            return templates
        except Exception as e:
            logger.error(f"加载架构模板失败: {e}，使用内置默认模板")
            return default_templates

    @staticmethod
    def save_faction_templates(templates):
        """
        保存架构模板（包含用户新增的自定义模板）
        
        Args:
            templates: 完整的模板字典 {template_id: template_data}
    
        Returns:
            bool: 是否成功保存
        """
        try:
            templates_path = KeywordManager.get_templates_file_path()
            data = {
                "_meta": {
                    "version": "1.0",
                    "description": "组织职能架构模板定义",
                    "created_at": "2026-01-15"
                },
                "templates": templates
            }
            
            import os
            dir_path = os.path.dirname(templates_path)
            if not os.path.exists(dir_path):
                os.makedirs(dir_path, exist_ok=True)
            
            with open(templates_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            logger.info(f"架构模板已保存到 {templates_path}，共 {len(templates)} 个模板")
            return True
        except Exception as e:
            logger.error(f"保存架构模板失败: {e}")
            return False

    @staticmethod
    def get_template_by_id(template_id):
        """
        获取单个模板定义

        Args:
            template_id: 模板ID（如'sect', 'family'等）

        Returns:
            dict: 模板数据，若不存在返回None
        """
        try:
            templates = KeywordManager.load_faction_templates()
            return templates.get(template_id)
        except Exception as e:
            logger.error(f"获取模板失败 [{template_id}]: {e}")
            return None


    @staticmethod
    def get_factions_without_structure():
        """
        获取所有缺少structure字段的faction词条列表（只读，不修改数据）

        用于：
        - UI上显示"有X个组织需要初始化架构"的提示
        - 让用户决定是否执行迁移

        Returns:
            list: [
                {
                    'name': str,       # 组织名称
                    'description': str # 组织描述（如果有）
                },
                ...
            ]
            若所有组织都有structure则返回空列表[]
        """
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
            KeywordManager._rename_in_structures(old_name, new_name)
        except Exception as e:
            logger.error(f"同步势力架构改名失败: {e}")
        return ok

    @staticmethod
    def _rename_in_structures(old_name, new_name):
        from ..core.file_manager import SafeFileOperation
        directory = KeywordManager._structure_dir()
        for filename in os.listdir(directory):
            if not filename.endswith('.json'):
                continue
            path = os.path.join(directory, filename)
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            except Exception:
                continue
            changed = False
            for node in (data.get('nodes') or {}).values():
                if node.get('holder') == old_name:
                    node['holder'] = new_name
                    changed = True
                members = node.get('members')
                if isinstance(members, list) and old_name in members:
                    node['members'] = list(dict.fromkeys(
                        new_name if member == old_name else member for member in members))
                    changed = True
                if node.get('name') == old_name:
                    node['name'] = new_name
                    changed = True
            if changed:
                SafeFileOperation.safe_write(
                    path, json.dumps(data, ensure_ascii=False, indent=2), backup=True)
    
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
    
    
    @staticmethod
    def _load_stopwords():
        stopwords_path = os.path.join(get_resource_dir(), 'res', 'stopwords.json')
        try:
            with open(stopwords_path, 'r', encoding='utf-8') as f:
                return set(json.load(f))
        except Exception:
            logger.warning(f"停用词文件加载失败: {stopwords_path}")
            return set()
    
    @staticmethod
    def _detect_stale_words(freq, stale_ratio=3.0, stale_gap=3):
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
        from datetime import datetime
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
            stopwords = KeywordManager._load_stopwords()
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
        
        keywords_list = KeywordManager.load_keywords()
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
            # 实体名/别名注册进 jieba 自定义词典，保证"石主角""林晚晴"等专名整体切分，
            # 使词频统计与神经图实体一一对应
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
        # 修复"每章仅出现1-2次的势力名被整词丢弃，导致统计与神经图对不上"的问题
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
        KeywordManager._detect_stale_words(freq, stale_ratio, stale_gap)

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

        # 3) 此前有统计、本次消失（低于阈值或不再出现）的词 → 标记 faded，供"是否遗忘"询问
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

        # 4) 扫描历史（供日期维度统计查看，保留最近 50 次）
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

keyword_manager = KeywordManager()
