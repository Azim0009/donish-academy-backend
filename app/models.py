"""Все таблицы в одном месте — чтобы Alembic их видел.

Когда появляется новый модуль с models.py, его импорт добавляется сюда.
"""

from app.core.database import Base
from app.modules.audit.models import AuditLog
from app.modules.branches.models import Branch
from app.modules.groups.models import Group
from app.modules.learning.models import CourseModule, Lesson, LessonDraft, LessonProgress, ModuleDraft, Track
from app.modules.live.models import LiveSession
from app.modules.requests.models import CrossRequest
from app.modules.assessment.models import ExtraExam, Submission, WeekScore
from app.modules.payments.models import Payment
from app.modules.reminders.models import ReminderSent
from app.modules.leads.models import Lead, LeadNote
from app.modules.notifications.models import Notification
from app.modules.tasks.models import Task, TaskComment
from app.modules.accounting.models import AccountantReport, ExpenseEntry, InventoryCheck, InventoryItem
from app.modules.reports.models import BranchReport
from app.modules.contracts.models import Contract, ContractTemplate
from app.modules.settings.models import PlatformSettings
from app.modules.ai.models import AiQuestion
from app.modules.partners.models import Partner, PartnerCourse, PartnerLesson, PartnerModule, PartnerStudent
from app.modules.users.models import User, UserRole

__all__ = [
    "AuditLog",
    "Base",
    "Branch",
    "CourseModule",
    "CrossRequest",
    "ExtraExam",
    "Payment",
    "ReminderSent",
    "Lead",
    "LeadNote",
    "Notification",
    "Task",
    "AccountantReport",
    "BranchReport",
    "Contract",
    "ContractTemplate",
    "PlatformSettings",
    "AiQuestion",
    "Partner",
    "PartnerCourse",
    "PartnerLesson",
    "PartnerModule",
    "PartnerStudent",
    "ExpenseEntry",
    "InventoryCheck",
    "InventoryItem",
    "TaskComment",
    "Submission",
    "WeekScore",
    "Group",
    "Lesson",
    "LessonProgress",
    "LiveSession",
    "Track",
    "User",
    "UserRole",
]
