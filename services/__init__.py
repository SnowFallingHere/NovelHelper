"""服务层模块

提供业务逻辑服务，与 UI 解耦。
"""

from .chapter_service import ChapterService
from .project_service import ProjectService
from .faction_service import FactionService

__all__ = [
    'ChapterService',
    'ProjectService',
    'FactionService',
]
