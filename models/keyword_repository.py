"""关键词持久化仓库。

负责拆分文件、势力架构文件、架构模板文件的读写；不做扫描与业务规则。
"""

import json
import logging
import os
from datetime import datetime

from ..core.file_manager import (
    SafeFileOperation,
    ensure_novel_config_dir,
    get_base_dir,
    get_novel_config_dir,
    get_resource_dir,
)

logger = logging.getLogger(__name__)


class KeywordRepository:
    """关键词数据持久化。"""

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

    # ---------- 拆分文件 ----------

    @staticmethod
    def _get_data_dir():
        ensure_novel_config_dir()
        return get_novel_config_dir()

    @staticmethod
    def _get_split_paths():
        d = KeywordRepository._get_data_dir()
        return {
            'entities':       os.path.join(d, 'entities.json'),
            'relationships':  os.path.join(d, 'relationships.json'),
            'factions':       os.path.join(d, 'factions.json'),
            'workspace':      os.path.join(d, 'workspace.json'),
        }

    @staticmethod
    def _has_split_files():
        paths = KeywordRepository._get_split_paths()
        return os.path.exists(paths['entities'])

    @staticmethod
    def _load_from_split():
        paths = KeywordRepository._get_split_paths()
        entities = []
        relationships = []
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

        只做纯数据组装，不写盘。
        """
        paths = KeywordRepository._get_split_paths()
        entities = []
        relationships = []
        factions = []
        workspace = []

        for kw in keywords:
            kw_type = kw.get('type', 'custom')
            if kw_type in KeywordRepository.ENTITY_TYPES:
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
        ok = True
        for path, data in KeywordRepository.build_split_payload(keywords).items():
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
        if KeywordRepository._has_split_files():
            return KeywordRepository._load_from_split()
        return []

    @staticmethod
    def save_keywords(keywords):
        """保存关键词配置到拆分文件"""
        return KeywordRepository._save_split(keywords)

    # ---------- 势力架构文件 ----------

    @staticmethod
    def structure_dir():
        d = os.path.join(KeywordRepository._get_data_dir(), 'structures')
        os.makedirs(d, exist_ok=True)
        return d

    @staticmethod
    def structure_path(faction_name):
        safe = "".join(c for c in str(faction_name) if c not in '/\\:*?"<>|').strip() or 'faction'
        return os.path.join(KeywordRepository.structure_dir(), f"{safe}.json")

    @staticmethod
    def load_faction_structure(faction_name):
        """读取 v2 架构实例（structures/<名>.json）；不存在返回 {}，势力不存在返回 None"""
        try:
            keywords = KeywordRepository.load_keywords()
            faction_kw = next(
                (kw for kw in keywords if kw.get('type') == 'faction' and kw.get('name') == faction_name),
                None
            )
            if faction_kw is None:
                logger.warning(f"未找到组织: {faction_name}")
                return None
            path = KeywordRepository.structure_path(faction_name)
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
            structure = dict(structure)
            structure.setdefault('schema', 'faction_structure/v2')
            structure['faction'] = faction_name
            structure['updated_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ok, errors = KeywordRepository.validate_faction_structure(structure)
            if not ok:
                logger.error(f"架构校验未通过 [{faction_name}]: {errors}")
                return False
            path = KeywordRepository.structure_path(faction_name)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(structure, f, ensure_ascii=False, indent=2)

            members = []
            for node in structure.get('nodes', {}).values():
                if node.get('kind') == 'office' and node.get('holder'):
                    members.append(node['holder'])
                for m in node.get('members') or []:
                    members.append(m)
            keywords = KeywordRepository.load_keywords()
            for kw in keywords:
                if kw.get('type') == 'faction' and kw.get('name') == faction_name:
                    kw['members'] = members
                    kw.pop('structure', None)  # v2 起架构不再存 factions.json
                    break
            KeywordRepository.save_keywords(keywords)
            return True
        except Exception as e:
            logger.error(f"保存组织架构失败 [{faction_name}]: {e}")
            return False

    @staticmethod
    def validate_faction_structure(structure):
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
    def rename_in_structures(old_name, new_name):
        """把架构文件中的人物引用从旧名改为新名。"""
        directory = KeywordRepository.structure_dir()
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

    # ---------- 架构模板文件 ----------

    @staticmethod
    def templates_file_path():
        """获取架构模板文件的路径"""
        return os.path.join(get_base_dir(), 'data', 'faction_templates.json')

    @staticmethod
    def load_faction_templates():
        """加载所有架构模板（预设 + 用户自定义）"""
        templates_path = KeywordRepository.templates_file_path()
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
                logger.warning("模板文件为空，使用内置默认模板")
                return default_templates
            logger.info(f"成功加载 {len(templates)} 个架构模板")
            return templates
        except Exception as e:
            logger.error(f"加载架构模板失败: {e}，使用内置默认模板")
            return default_templates

    @staticmethod
    def save_faction_templates(templates):
        """保存架构模板（包含用户新增的自定义模板）"""
        try:
            templates_path = KeywordRepository.templates_file_path()
            data = {
                "_meta": {
                    "version": "1.0",
                    "description": "组织职能架构模板定义",
                    "created_at": "2026-01-15"
                },
                "templates": templates
            }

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
        """获取单个模板定义"""
        try:
            templates = KeywordRepository.load_faction_templates()
            return templates.get(template_id)
        except Exception as e:
            logger.error(f"获取模板失败 [{template_id}]: {e}")
            return None


keyword_repository = KeywordRepository()
