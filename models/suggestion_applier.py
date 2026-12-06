"""扫描建议的事务写入器。

把用户勾选的扫描建议一次性写入实体库（entities/factions/workspace）、
势力架构 v2（structures/*.json）和 .frequency.json。

特点：
- 先在内存中完成全部变更，再统一提交；
- 每个目标文件只备份一次，失败按备份回滚；
- 应用前检查实体/关系/职位是否已存在，保证幂等；
- 职位已被他人占用时返回 conflict，绝不覆盖。
"""

import json
import logging
import os
import shutil
from datetime import datetime

from ..core.file_manager import SafeFileOperation, get_novel_config_dir
from .keyword_manager import KeywordManager
from .suggestion_extractor import SINGLE_OFFICES

logger = logging.getLogger(__name__)

JSON_KWARGS = {'ensure_ascii': False, 'indent': 2}


def _read_json(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            return json.load(handle)
    except Exception:
        return default


def _write_json_payload(obj):
    return json.dumps(obj, **JSON_KWARGS)


def _empty_structure(name):
    root_id = 'faction_root_01'
    return {
        'schema': 'faction_structure/v2',
        'faction': name,
        'root': root_id,
        'nodes': {
            root_id: {'kind': 'faction', 'name': name, 'parent': None, 'children': []},
        },
        'cross_links': [],
        'rules': [],
        'metadata': {'created_by': 'scan_suggestion'},
    }


class SuggestionApplier:
    """把扫描建议落到数据文件。"""

    @classmethod
    def apply(cls, freq_path=None, selected_ids=None, dismissed_ids=(), backup=True):
        """应用建议。

        Args:
            freq_path: .frequency.json 路径，默认取当前小说配置目录。
            selected_ids: 采纳的建议 id 集合。
            dismissed_ids: 用户忽略的建议 id 集合，会持久化到 dismissed_suggestions。
            backup: 是否备份（默认 True）。

        Returns:
            dict: ok / applied / skipped / conflicts / already_applied / rolled_back / backup_dir / errors
        """
        selected = set(selected_ids or [])
        dismissed = set(dismissed_ids or [])
        freq_path = freq_path or os.path.join(get_novel_config_dir(), '.frequency.json')

        summary = {
            'ok': True,
            'applied': [],
            'skipped': [],
            'conflicts': [],
            'already_applied': [],
            'rolled_back': False,
            'backup_dir': None,
            'errors': [],
        }

        freq = _read_json(freq_path, {})
        all_suggestions = freq.get('suggestions') or []
        by_id = {item.get('id'): item for item in all_suggestions if isinstance(item, dict)}

        chosen = [by_id[sid] for sid in selected if sid in by_id]
        chosen.sort(key=cls._apply_order)

        keywords = KeywordManager.load_keywords()
        structures = {}
        touched_structures = set()

        alias_map = cls._build_alias_map(chosen)
        if cls._has_alias_cycle(alias_map):
            summary['ok'] = False
            summary['errors'].append('别名映射存在循环，已中止')
            return summary

        try:
            for suggestion in chosen:
                stype = suggestion.get('type')
                try:
                    if stype == 'reveal_merge':
                        cls._apply_reveal(
                            keywords, structures, touched_structures, freq,
                            suggestion, alias_map, summary)
                    elif stype == 'new_character':
                        cls._apply_new_character(keywords, suggestion, alias_map, summary)
                    elif stype == 'belongs_to':
                        cls._apply_belongs(
                            keywords, structures, touched_structures,
                            suggestion, alias_map, summary)
                    elif stype == 'role':
                        cls._apply_role(
                            keywords, structures, touched_structures,
                            suggestion, alias_map, summary)
                    elif stype == 'relation':
                        cls._apply_relation(keywords, suggestion, alias_map, summary)
                    elif stype == 'forgotten':
                        cls._apply_forgotten(keywords, freq, suggestion, summary)
                    else:
                        summary['skipped'].append({'id': suggestion.get('id'),
                                                   'reason': f'未知建议类型 {stype}'})
                except Exception as exc:
                    logger.exception(f"应用扫描建议失败 [{suggestion.get('id')}]")
                    summary['skipped'].append({'id': suggestion.get('id'), 'reason': str(exc)})

            # 回写 faction.members 摘要
            cls._sync_faction_members(keywords, structures, touched_structures)

            # 结构校验
            for name in list(touched_structures):
                structure = structures.get(name)
                if not structure:
                    continue
                ok, errors = KeywordManager._validate_faction_structure(structure)
                if not ok:
                    summary['ok'] = False
                    summary['errors'].append(f"架构校验失败 [{name}]: {'; '.join(errors)}")
                    return summary

            # 更新 freq：移除已处理建议，记录忽略项
            cls._update_freq(freq, selected, dismissed)

            # 提交
            class_tx = cls._commit(
                keywords, structures, touched_structures, freq, freq_path, backup)
            summary['ok'] = summary['ok'] and class_tx['ok']
            summary['backup_dir'] = class_tx['backup_dir']
            summary['rolled_back'] = class_tx['rolled_back']
            summary['errors'].extend(class_tx['errors'])
            return summary
        except Exception as exc:
            logger.exception("应用扫描建议时发生未预期异常")
            summary['ok'] = False
            summary['errors'].append(str(exc))
            return summary

    # ------------------------------------------------------------------
    # 顺序与别名
    # ------------------------------------------------------------------
    @staticmethod
    def _apply_order(suggestion):
        order = {
            'reveal_merge': 0,
            'new_character': 1,
            'belongs_to': 2,
            'role': 3,
            'relation': 4,
            'forgotten': 5,
        }
        return order.get(suggestion.get('type'), 9)

    @staticmethod
    def _build_alias_map(suggestions):
        alias_map = {}
        for item in suggestions:
            if item.get('type') != 'reveal_merge':
                continue
            payload = item.get('payload') or {}
            alias = (payload.get('alias') or '').strip()
            canonical = (payload.get('canonical') or '').strip()
            if alias and canonical and alias != canonical:
                alias_map.setdefault(alias, canonical)
        return alias_map

    @staticmethod
    def _resolve_alias(alias_map, name):
        seen = set()
        current = name
        while current in alias_map and current not in seen:
            seen.add(current)
            current = alias_map[current]
        return current

    @staticmethod
    def _has_alias_cycle(alias_map):
        for start in alias_map:
            seen = set()
            current = start
            while current in alias_map:
                if current in seen:
                    return True
                seen.add(current)
                current = alias_map[current]
        return False

    @classmethod
    def _canonical(cls, alias_map, name):
        if not name:
            return name
        return cls._resolve_alias(alias_map, name)

    # ------------------------------------------------------------------
    # 各类建议
    # ------------------------------------------------------------------
    @classmethod
    def _apply_reveal(cls, keywords, structures, touched, freq,
                      suggestion, alias_map, summary):
        payload = suggestion.get('payload') or {}
        alias = (payload.get('alias') or '').strip()
        canonical = (payload.get('canonical') or '').strip()
        if not alias or not canonical or alias == canonical:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '别名或真名为空'})
            return
        status = cls._merge_in_keywords(keywords, alias, canonical)
        cls._merge_in_structures(structures, touched, alias, canonical)
        cls._merge_freq(freq, alias, canonical)
        summary['applied' if status != 'already' else 'already_applied'].append(
            {'id': suggestion.get('id'), 'detail': f'{alias} → {canonical}'})

    @classmethod
    def _apply_new_character(cls, keywords, suggestion, alias_map, summary):
        payload = suggestion.get('payload') or {}
        name = cls._canonical(alias_map, (payload.get('name') or '').strip())
        if not name:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '人物名为空'})
            return
        existing = next((kw for kw in keywords if kw.get('name') == name), None)
        if existing is not None:
            summary['already_applied'].append({'id': suggestion.get('id'), 'detail': name})
            return
        variants = [v for v in (payload.get('variants') or []) if v and v != name]
        keywords.append({
            'name': name,
            'type': 'character',
            'description': '扫描自动发现的未具名角色（身份待揭示）',
            'personality': '',
            'relationships': [],
            'is_unnamed': bool(payload.get('is_unnamed')),
            'appearance': payload.get('appearance') or '',
            'aliases': variants,
            'first_chapter': suggestion.get('first_chapter') or 0,
        })
        summary['applied'].append({'id': suggestion.get('id'), 'detail': name})

    @classmethod
    def _apply_belongs(cls, keywords, structures, touched, suggestion, alias_map, summary):
        payload = suggestion.get('payload') or {}
        character = cls._canonical(alias_map, (payload.get('character') or '').strip())
        faction = (payload.get('faction') or '').strip()
        if not character:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '人物为空'})
            return
        if not faction:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '势力为空'})
            return
        if character == faction:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '人物与势力同名'})
            return
        role = (payload.get('role') or '').strip()

        char_kw = cls._ensure_character(keywords, character, payload)
        if char_kw is None:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '人物创建失败'})
            return

        if payload.get('create_faction') or not cls._faction_exists(keywords, faction):
            cls._ensure_faction(keywords, structures, touched, faction)

        description = f'{faction}的{role}' if role else f'隶属{faction}'
        had_relationship = cls._has_relationship(char_kw, faction, 'belongs_to', role)
        if not had_relationship:
            char_kw.setdefault('relationships', []).append({
                'target': faction,
                'type': 'belongs_to',
                'role': role,
                'description': description,
            })

        bind_result = cls._bind_in_structure(
            structures, touched, faction, character, role)
        detail = f'{character} → {faction}' + (f' / {role}' if role else '')
        if bind_result == 'conflict':
            summary['conflicts'].append({
                'id': suggestion.get('id'),
                'detail': f'{character} 无法担任 {faction} 的 {role or "成员"}（职位已被占用）',
            })
        elif not had_relationship or bind_result == 'applied':
            summary['applied'].append({'id': suggestion.get('id'), 'detail': detail})
        else:
            summary['already_applied'].append({'id': suggestion.get('id'), 'detail': detail})

    @classmethod
    def _apply_role(cls, keywords, structures, touched, suggestion, alias_map, summary):
        payload = suggestion.get('payload') or {}
        character = cls._canonical(alias_map, (payload.get('character') or '').strip())
        role = (payload.get('role') or '').strip()
        if not character or not role:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '人物或职位为空'})
            return
        char_kw = next((kw for kw in keywords if kw.get('name') == character), None)
        if char_kw is None:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '人物不存在'})
            return

        faction = (payload.get('faction') or '').strip()
        if not faction:
            belongs = [rel for rel in char_kw.get('relationships', [])
                       if rel.get('type') == 'belongs_to' and rel.get('target')]
            if len(belongs) == 1:
                faction = belongs[0]['target']
                if not belongs[0].get('role'):
                    belongs[0]['role'] = role
            else:
                candidates = list(dict.fromkeys(
                    rel.get('target') for rel in char_kw.get('relationships', [])
                    if cls._faction_exists(keywords, rel.get('target'))))
                if len(candidates) == 1:
                    faction = candidates[0]
        if not faction:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '缺少所属势力'})
            return
        if not cls._faction_exists(keywords, faction):
            cls._ensure_faction(keywords, structures, touched, faction)
        result = cls._bind_in_structure(structures, touched, faction, character, role)
        detail = f'{character} → {faction} / {role}'
        if result == 'conflict':
            summary['conflicts'].append({
                'id': suggestion.get('id'),
                'detail': f'{character} 无法担任 {faction} 的 {role}（职位已被占用）',
            })
        elif result == 'already':
            summary['already_applied'].append({'id': suggestion.get('id'), 'detail': detail})
        else:
            summary['applied'].append({'id': suggestion.get('id'), 'detail': detail})

    @classmethod
    def _apply_relation(cls, keywords, suggestion, alias_map, summary):
        payload = suggestion.get('payload') or {}
        source = cls._canonical(alias_map, (payload.get('source') or '').strip())
        target = cls._canonical(alias_map, (payload.get('target') or '').strip())
        rel_type = (payload.get('rel_type') or 'related_to').strip()
        if not source or not target or source == target:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '关系两端无效'})
            return
        source_kw = next((kw for kw in keywords if kw.get('name') == source), None)
        target_kw = next((kw for kw in keywords if kw.get('name') == target), None)
        if source_kw is None or target_kw is None:
            summary['skipped'].append({'id': suggestion.get('id'),
                                       'reason': '关系两端尚未入库'})
            return
        if cls._has_relationship(source_kw, target, rel_type, payload.get('role', '')):
            summary['already_applied'].append({'id': suggestion.get('id'),
                                               'detail': f'{source} → {target}'})
            return
        source_kw.setdefault('relationships', []).append({
            'target': target,
            'type': rel_type,
            'role': payload.get('role') or '',
            'description': payload.get('description') or '',
        })
        summary['applied'].append({'id': suggestion.get('id'),
                                   'detail': f'{source} → {target} ({rel_type})'})

    @classmethod
    def _apply_forgotten(cls, keywords, freq, suggestion, summary):
        payload = suggestion.get('payload') or {}
        name = (payload.get('character') or '').strip()
        if not name:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '人物为空'})
            return
        char_kw = next((kw for kw in keywords if kw.get('name') == name), None)
        if char_kw is None:
            summary['skipped'].append({'id': suggestion.get('id'), 'reason': '人物不存在'})
            return
        char_kw['reminder'] = {
            'active': True,
            'last_seen_chapter': payload.get('last_seen_chapter') or 0,
            'gap': payload.get('gap') or 0,
            'total_occurrences': payload.get('total_occurrences') or 0,
            'flagged_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'source': 'scan_forgotten',
        }
        word = (freq.get('words') or {}).get(name)
        if isinstance(word, dict):
            word['reminder_active'] = True
            word.pop('forgotten_candidate', None)
        summary['applied'].append({'id': suggestion.get('id'), 'detail': name})

    # ------------------------------------------------------------------
    # 实体操作
    # ------------------------------------------------------------------
    @staticmethod
    def _ensure_character(keywords, name, payload):
        existing = next((kw for kw in keywords if kw.get('name') == name), None)
        if existing is not None:
            if existing.get('type') != 'character':
                return None
            return existing
        char_kw = {
            'name': name,
            'type': 'character',
            'description': '扫描自动发现的未具名角色（身份待揭示）'
            if payload.get('is_unnamed') else '扫描自动创建',
            'personality': '',
            'relationships': [],
            'is_unnamed': bool(payload.get('is_unnamed')),
            'aliases': [],
        }
        keywords.append(char_kw)
        return char_kw

    @staticmethod
    def _faction_exists(keywords, name):
        return any(kw.get('name') == name and kw.get('type') == 'faction'
                   for kw in keywords)

    @staticmethod
    def _ensure_faction(keywords, structures, touched, name):
        if not SuggestionApplier._faction_exists(keywords, name):
            keywords.append({
                'name': name,
                'type': 'faction',
                'description': '扫描自动创建的势力',
                'members': [],
                'relationships': [],
            })
        path = KeywordManager._structure_path(name)
        if name not in structures:
            structure = _read_json(path, {})
            if not isinstance(structure, dict) or not structure.get('nodes'):
                structure = _empty_structure(name)
            structures[name] = structure
        touched.add(name)

    @staticmethod
    def _has_relationship(kw, target, rel_type, role=''):
        for rel in kw.get('relationships', []):
            if rel.get('target') != target:
                continue
            if rel.get('type') != rel_type:
                continue
            if rel_type == 'belongs_to' and (rel.get('role') or '') != (role or ''):
                continue
            return True
        return False

    @staticmethod
    def _merge_in_keywords(keywords, alias, canonical):
        alias_kw = next((kw for kw in keywords if kw.get('name') == alias), None)
        canonical_kw = next((kw for kw in keywords if kw.get('name') == canonical), None)
        status = 'applied'
        if canonical_kw is None:
            if alias_kw is not None:
                canonical_kw = alias_kw
                canonical_kw['name'] = canonical
                aliases = list(canonical_kw.get('aliases') or [])
                if alias not in aliases:
                    aliases.append(alias)
                canonical_kw['aliases'] = aliases
                canonical_kw['is_unnamed'] = False
                keywords.remove(alias_kw)
                keywords.append(canonical_kw)
            else:
                canonical_kw = {
                    'name': canonical,
                    'type': 'character',
                    'description': '扫描自动发现（由未具名角色揭示）',
                    'personality': '',
                    'relationships': [],
                    'aliases': [alias],
                    'is_unnamed': False,
                }
                keywords.append(canonical_kw)
        else:
            if alias_kw is not None and alias_kw is not canonical_kw:
                aliases = list(canonical_kw.get('aliases') or [])
                if alias not in aliases:
                    aliases.append(alias)
                for extra in alias_kw.get('aliases') or []:
                    if extra not in aliases and extra != canonical:
                        aliases.append(extra)
                canonical_kw['aliases'] = aliases
                if not canonical_kw.get('description') and alias_kw.get('description'):
                    canonical_kw['description'] = alias_kw['description']
                for rel in alias_kw.get('relationships') or []:
                    target = rel.get('target')
                    if not SuggestionApplier._has_relationship(
                            canonical_kw, target, rel.get('type'), rel.get('role', '')):
                        canonical_kw.setdefault('relationships', []).append(rel)
                keywords.remove(alias_kw)
                status = 'applied'
            else:
                status = 'already'

        # 所有指向旧名的关系重定向并去重
        for kw in keywords:
            rels = kw.get('relationships')
            if not rels:
                continue
            seen = set()
            cleaned = []
            for rel in rels:
                if rel.get('target') == alias:
                    rel = dict(rel)
                    rel['target'] = canonical
                key = (rel.get('target'), rel.get('type'), rel.get('role', ''))
                if key in seen:
                    continue
                seen.add(key)
                cleaned.append(rel)
            kw['relationships'] = cleaned
        return status

    @staticmethod
    def _merge_in_structures(structures, touched, alias, canonical):
        for name, structure in structures.items():
            changed = False
            for node in (structure.get('nodes') or {}).values():
                if node.get('holder') == alias:
                    node['holder'] = canonical
                    changed = True
                members = node.get('members')
                if isinstance(members, list) and alias in members:
                    replaced = [canonical if item == alias else item for item in members]
                    deduped = list(dict.fromkeys(replaced))
                    node['members'] = deduped
                    changed = True
                if node.get('name') == alias:
                    node['name'] = canonical
                    changed = True
            if changed:
                touched.add(name)

    @staticmethod
    def _merge_freq(freq, alias, canonical):
        is_replace = freq.setdefault('is_replace', {})
        is_replace[alias] = canonical
        for key, value in list(is_replace.items()):
            if value == alias:
                is_replace[key] = canonical
        word = (freq.get('words') or {}).get(alias)
        if isinstance(word, dict):
            word['merged_into'] = canonical

    @staticmethod
    def _bind_in_structure(structures, touched, faction, character, role):
        """把人物挂到势力架构：优先空 office，其次 body，最后新建。"""
        structure = structures.get(faction)
        if structure is None:
            path = KeywordManager._structure_path(faction)
            structure = _read_json(path, {})
            if not isinstance(structure, dict) or not structure.get('nodes'):
                structure = _empty_structure(faction)
            structures[faction] = structure
        touched.add(faction)

        nodes = structure.setdefault('nodes', {})
        root_id = structure.get('root')
        if root_id not in nodes:
            root_id = next((nid for nid, node in nodes.items()
                            if node.get('kind') == 'faction'), None)
            if root_id is None:
                root_id = 'faction_root_01'
                nodes[root_id] = {'kind': 'faction', 'name': faction,
                                  'parent': None, 'children': []}
            structure['root'] = root_id
        root = nodes[root_id]
        root.setdefault('children', [])

        # 已在该架构中
        for node in nodes.values():
            if node.get('holder') == character:
                return 'already'
            if character in (node.get('members') or []):
                return 'already'

        if role:
            matches = [nid for nid, node in nodes.items()
                       if node.get('kind') == 'office' and node.get('name') == role]
            if not matches:
                matches = [nid for nid, node in nodes.items()
                           if node.get('kind') == 'office'
                           and role in (node.get('name') or '')]
            free = [nid for nid in matches if not nodes[nid].get('holder')]
            if matches and not free:
                return 'conflict'
            if free:
                nodes[free[0]]['holder'] = character
                return 'applied'

            if role in SINGLE_OFFICES:
                node_id = SuggestionApplier._new_node_id(nodes, 'office')
                nodes[node_id] = {
                    'kind': 'office',
                    'name': role,
                    'parent': root_id,
                    'children': [],
                    'cardinality': 'single',
                    'holder': character,
                }
                root['children'].append(node_id)
                return 'applied'

        body_name = role or '成员'
        body_id = next((nid for nid, node in nodes.items()
                        if node.get('kind') == 'body'
                        and node.get('name') == body_name), None)
        if body_id is None:
            body_id = next((nid for nid, node in nodes.items()
                            if node.get('kind') == 'body'
                            and role and role in (node.get('name') or '')), None)
        if body_id is None:
            body_id = SuggestionApplier._new_node_id(nodes, 'body')
            nodes[body_id] = {
                'kind': 'body',
                'name': body_name,
                'parent': root_id,
                'children': [],
                'cardinality': 'plural',
                'members': [character],
            }
            root['children'].append(body_id)
            return 'applied'
        members = nodes[body_id].setdefault('members', [])
        if character in members:
            return 'already'
        members.append(character)
        return 'applied'

    @staticmethod
    def _new_node_id(nodes, prefix):
        index = 1
        while f'{prefix}_scan_{index:02d}' in nodes:
            index += 1
        return f'{prefix}_scan_{index:02d}'

    @staticmethod
    def _sync_faction_members(keywords, structures, touched):
        for name in touched:
            structure = structures.get(name)
            if not structure:
                continue
            members = []
            for node in (structure.get('nodes') or {}).values():
                if node.get('kind') == 'office' and node.get('holder'):
                    members.append(node['holder'])
                for member in node.get('members') or []:
                    members.append(member)
            members = list(dict.fromkeys(members))
            keyword = next((kw for kw in keywords
                            if kw.get('name') == name and kw.get('type') == 'faction'), None)
            if keyword is not None:
                keyword['members'] = members
                keyword.pop('structure', None)

    # ------------------------------------------------------------------
    # 提交流程
    # ------------------------------------------------------------------
    @staticmethod
    def _update_freq(freq, selected, dismissed):
        remaining = []
        for item in freq.get('suggestions') or []:
            sid = item.get('id')
            if sid in selected or sid in dismissed:
                continue
            remaining.append(item)
        freq['suggestions'] = remaining
        dismissed_list = list(freq.get('dismissed_suggestions') or [])
        for sid in list(dismissed) + list(selected):
            if sid and sid not in dismissed_list:
                dismissed_list.append(sid)
        freq['dismissed_suggestions'] = dismissed_list[-1000:]

    @classmethod
    def _commit(cls, keywords, structures, touched, freq, freq_path, backup):
        result = {'ok': True, 'backup_dir': None, 'rolled_back': False, 'errors': []}
        targets = {}

        # 关键词拆分文件与旧格式
        for path, data in KeywordManager.build_split_payload(keywords).items():
            targets[path] = data
        targets[KeywordManager.get_config_path()] = {'keywords': keywords}

        # 架构文件
        for name in touched:
            structure = structures.get(name)
            if structure is None:
                continue
            targets[KeywordManager._structure_path(name)] = structure

        # 频度文件
        if freq:
            targets[freq_path] = freq

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')[:-3]
        tx_dir = os.path.join(os.path.dirname(freq_path), '.nh_backups',
                              f'apply_{timestamp}')
        created_files = []
        if backup:
            try:
                os.makedirs(tx_dir, exist_ok=True)
                result['backup_dir'] = tx_dir
            except Exception as exc:
                logger.warning(f"创建事务备份目录失败: {exc}")
                tx_dir = None

        for path in targets:
            if os.path.exists(path):
                if tx_dir:
                    SafeFileOperation.create_backup(
                        path, backup_dir=tx_dir, auto_rename=False)
            else:
                created_files.append(path)

        written = []
        try:
            for path, data in targets.items():
                ok, error = SafeFileOperation.safe_write(
                    path, _write_json_payload(data), backup=False)
                if not ok:
                    raise RuntimeError(f"{path}: {error}")
                written.append(path)
            return result
        except Exception as exc:
            logger.exception("写入扫描建议失败，开始回滚")
            result['ok'] = False
            result['rolled_back'] = True
            result['errors'].append(str(exc))
            for path in written:
                backup_path = os.path.join(tx_dir, os.path.basename(path) + '.bak') if tx_dir else None
                if backup_path and os.path.exists(backup_path):
                    try:
                        shutil.copy2(backup_path, path)
                    except Exception as rollback_error:
                        logger.error(f"回滚失败 [{path}]: {rollback_error}")
                        result['errors'].append(f'回滚失败 {path}: {rollback_error}')
                elif path in created_files and os.path.exists(path):
                    try:
                        os.remove(path)
                    except Exception as remove_error:
                        logger.error(f"删除新建文件失败 [{path}]: {remove_error}")
            return result
