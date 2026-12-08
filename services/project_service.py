"""小说项目初始化与文件创建服务。

集中处理项目目录、默认 JSON 模板、卷目录和章节文件的创建，
避免 Tab 直接操作文件系统。
"""

import json
import os


class ProjectService:
    def __init__(self, base_dir):
        self.base_dir = os.path.abspath(base_dir)

    def ensure_project_dirs(self):
        paths = [
            os.path.join(self.base_dir, '.novel_structure'),
            os.path.join(self.base_dir, 'output', 'volume_divide'),
            os.path.join(self.base_dir, 'output', 'all_volume'),
        ]
        for path in paths:
            os.makedirs(path, exist_ok=True)
        return paths

    def default_templates(self):
        return {
            'entities.json': [
                {"name": "示例人物", "type": "character", "description": "这是一个示例人物", "personality": "勇敢、正直", "relationships": [{"target": "示例势力", "type": "belongs_to", "description": "成员"}]},
                {"name": "示例技能", "type": "skill", "description": "这是一个示例技能"},
                {"name": "示例地点", "type": "location", "description": "这是一个示例地点", "region": "东部大陆"},
                {"name": "示例物品", "type": "item", "description": "这是一个示例物品"}
            ],
            'factions.json': [
                {"name": "示例势力", "type": "faction", "description": "这是一个势力描述", "leader": "族长名字", "members": ["示例人物"], "headquarters": "示例地点"}
            ],
            'relationships.json': [
                {"name": "示例关系", "type": "relationship", "description": "这是一个关系描述", "source": "示例人物", "target": "示例势力", "relation_type": "belongs_to"}
            ],
            'workspace.json': {
                "notes": [],
                "foreshadowing": [],
                "adventure": [],
                "custom": [],
                "time_point": [],
                "timeline": []
            },
            'user_stopwords.json': {
                "stopwords": [],
                "regex_patterns": []
            },
            '.frequency.json': {
                "frequencies": {},
                "is_replace": {},
                "last_scan": ""
            },
            '.chapter_index_cache.json': {
                "version": "1.0",
                "last_update": "",
                "novel_tags": ["奇怪", "神人"],
                "volumes": {},
                "stats": {
                    "total_volumes": 0,
                    "total_chapters": 0,
                    "total_words": 0,
                    "scan_time": 0
                }
            }
        }

    def create_default_templates(self):
        config_dir = os.path.join(self.base_dir, '.novel_structure')
        os.makedirs(config_dir, exist_ok=True)
        created = []
        errors = []
        for filename, content in self.default_templates().items():
            try:
                self.write_json(os.path.join(config_dir, filename), content)
                created.append(filename)
            except Exception as e:
                errors.append((filename, e))
        return created, errors

    def ensure_volume_dir(self, volume_name):
        path = os.path.join(self.base_dir, volume_name)
        existed = os.path.isdir(path)
        os.makedirs(path, exist_ok=True)
        return path, not existed

    def create_chapter_file(self, volume_dir, filename, content=""):
        os.makedirs(volume_dir, exist_ok=True)
        path = os.path.join(volume_dir, filename)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
        return path

    def ensure_output_dirs(self):
        all_volume_dir = os.path.join(self.base_dir, 'output', 'all_volume')
        volume_divide_dir = os.path.join(self.base_dir, 'output', 'volume_divide')
        os.makedirs(all_volume_dir, exist_ok=True)
        os.makedirs(volume_divide_dir, exist_ok=True)
        return all_volume_dir, volume_divide_dir

    @staticmethod
    def read_json(path, default=None):
        if not os.path.exists(path):
            return default
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return default

    @staticmethod
    def write_json(path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
