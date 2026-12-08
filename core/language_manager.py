import os
import json
import logging

from .config_manager import ConfigManager
from .file_manager import get_resource_dir

logger = logging.getLogger(__name__)


class LanguageManager:
    def __init__(self):
        self._current_lang = None
        self._available_languages = []
        self._json_translations = {}
        self.load_translations_from_json()

    def load_translations_from_json(self):
        trans_dir = os.path.join(get_resource_dir(), 'translations')
        if not os.path.isdir(trans_dir):
            return
        for fname in os.listdir(trans_dir):
            if not fname.endswith('.json'):
                continue
            lang = fname.replace('.json', '')
            fpath = os.path.join(trans_dir, fname)
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if lang in data:
                    self._json_translations[lang] = data[lang]
                logger.info(f"加载翻译文件: {fname}")
            except Exception as e:
                logger.warning(f"加载翻译文件失败 {fname}: {e}")

    def load_available_languages(self):
        self._available_languages = sorted(self._json_translations.keys())
        return self._available_languages

    def get_current_language(self):
        if self._current_lang is None:
            self._current_lang = ConfigManager.get('Language', 'current', fallback='zh_CN')
        return self._current_lang

    def set_current_language(self, lang_code):
        self._current_lang = lang_code
        ConfigManager.set('Language', 'current', lang_code)

    def get_available_languages(self):
        if not self._available_languages:
            self.load_available_languages()
        return self._available_languages

    def get_translation(self, key):
        current_lang = self.get_current_language()
        translations = self._json_translations.get(current_lang, {})
        if key in translations:
            return translations[key]
        logger.warning(f"翻译缺失: [{current_lang}] {key}")
        return key

    def validate_translations(self):
        all_keys = set()
        for trans in self._json_translations.values():
            all_keys.update(trans.keys())

        missing = {}
        for lang, trans in self._json_translations.items():
            lang_missing = [key for key in all_keys if key not in trans]
            if lang_missing:
                missing[lang] = lang_missing

        if missing:
            for lang, keys in missing.items():
                logger.warning(
                    f"语言 {lang} 缺失 {len(keys)} 个翻译: "
                    f"{', '.join(keys[:5])}{'...' if len(keys) > 5 else ''}"
                )
        return missing

    def tr(self, key):
        return self.get_translation(key)


language_manager = LanguageManager()
