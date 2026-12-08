"""势力数据服务。

统一封装势力结构、成员与模板的读取，UI 不直接访问 KeywordManager。
"""

from ..models.keyword_manager import KeywordManager


class FactionService:
    def load_structure(self, faction_name):
        return KeywordManager.load_faction_structure(faction_name)

    def save_structure(self, faction_name, structure):
        return KeywordManager.save_faction_structure(faction_name, structure)

    def load_keywords(self):
        return KeywordManager.load_keywords()

    def get_members(self, faction_name):
        return KeywordManager.get_faction_members(faction_name)

    def load_templates(self):
        return KeywordManager.load_faction_templates()

    def save_templates(self, templates):
        return KeywordManager.save_faction_templates(templates)

    def get_template(self, template_id):
        return KeywordManager.get_template_by_id(template_id)

    def get_factions_without_structure(self):
        return KeywordManager.get_factions_without_structure()


faction_service = FactionService()
