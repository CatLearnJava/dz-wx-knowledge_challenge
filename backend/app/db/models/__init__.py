"""SQLAlchemy ORM 模型聚合导出。

导入本包即把全部业务表注册到 Base.metadata；新增模型文件后在此追加导入，
以便 metadata 烟测、未来的 Alembic 迁移与 create_all 工具能发现完整集合。
"""

from app.db.base import Base
from app.db.models.admin import AdminUser
from app.db.models.image import ImageGenerationLog
from app.db.models.knowledge import KbDocument
from app.db.models.quiz import AnswerRecord, QuizSession, Report
from app.db.models.task import QuizTask
from app.db.models.user import User

__all__ = [
    "Base",
    "User",
    "AdminUser",
    "QuizSession",
    "AnswerRecord",
    "Report",
    "QuizTask",
    "KbDocument",
    "ImageGenerationLog",
]
