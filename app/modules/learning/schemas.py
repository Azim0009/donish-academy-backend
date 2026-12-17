"""Схемы обучения — как Track, TrackModule, Lesson в models.ts фронтенда."""

import re
import uuid

from pydantic import Field, field_validator

from app.core.responses import CamelModel
from app.modules.users.schemas import check_no_html

URL_RE = re.compile(r"^https?://\S+$")


# ---------- Части урока ----------
class CodeFiles(CamelModel):
    html: str = ""
    css: str = ""
    js: str = ""


class ExerciseData(CamelModel):
    """Домашнее задание урока. Подробные правила (типы, проверка) — в задаче 4.2."""

    id: str | None = None
    type: str = Field("code", pattern="^(code|design_upload|terminal|quiz_only)$")
    title: str = Field("", max_length=150)
    description: str = Field("", max_length=5000)
    criteria: list[str] = []
    starter_code: CodeFiles = CodeFiles()
    solution_code: CodeFiles | None = None


class QuizQuestion(CamelModel):
    id: str | None = None
    type: str = Field("single_choice", pattern="^(single_choice|multiple_choice|short_answer)$")
    question: str = Field("", max_length=1000)
    options: list[str] = []
    correct_answer_index: int | None = None


# ---------- Ответы ----------
class TrackProgress(CamelModel):
    completed_modules: int
    total_modules: int
    percent: int


class TrackOut(CamelModel):
    id: uuid.UUID
    title: str
    description: str
    icon: str
    is_active: bool
    modules_count: int
    lessons_count: int
    # ученики курса появятся вместе с группами (задача 4.4)
    students_count: int = 0
    stack: list[str]
    # прогресс ученика — задача 4.3
    progress: TrackProgress | None = None


class LessonSummary(CamelModel):
    id: uuid.UUID
    title: str
    order: int
    duration_minutes: int
    status: str = "not_started"
    has_video: bool
    has_exercise: bool
    quiz_count: int


class ModuleOut(CamelModel):
    id: uuid.UUID
    track_id: uuid.UUID
    title: str
    description: str
    order: int
    is_locked: bool = False
    status: str = "in_progress"
    lessons_count: int
    completed_lessons: int = 0
    lessons: list[LessonSummary]


class LessonOut(CamelModel):
    id: uuid.UUID
    module_id: uuid.UUID
    module_title: str
    track_id: uuid.UUID
    title: str
    order: int
    theory_content: str
    video_url: str
    # запись и онлайн-урок группы — задача 4.5
    recording_url: str = ""
    live_session: dict | None = None
    example_code: CodeFiles
    duration_minutes: int
    xp_reward: int
    status: str = "not_started"
    exercise: ExerciseData
    quiz: list[QuizQuestion]
    next_lesson_id: uuid.UUID | None
    # последняя отправка домашки этим учеником (только для ученика), иначе null
    my_submission: "MySubmissionOut | None" = None
    # для ментора: правки на проверке у директора (None — правок нет)
    review_status: str | None = None
    review_comment: str = ""
    # это новый урок-черновик ментора (ещё не принят директором)
    is_draft: bool = False


class MySubmissionOut(CamelModel):
    status: str  # pending | passed | failed
    feedback: str | None = None
    attempt: int
    code: CodeFiles


class TrackModulesOut(CamelModel):
    track: TrackOut
    modules: list[ModuleOut]


class ModuleWithTrackOut(CamelModel):
    module: ModuleOut
    track: TrackOut


class BranchStudents(CamelModel):
    id: uuid.UUID
    name: str
    students: int


class NetworkTrackOut(TrackOut):
    """Курс в разделе SuperAdmin: в каких филиалах идёт (заполнится с группами)."""

    branches: list[BranchStudents] = []


# ---------- Запросы ----------
class TrackCreateIn(CamelModel):
    title: str = Field(min_length=2, max_length=120)
    description: str = Field("", max_length=500)

    no_html = field_validator("title", "description")(check_no_html)


class TrackActiveIn(CamelModel):
    is_active: bool


class ModuleCreateIn(CamelModel):
    title: str = Field(min_length=2, max_length=150)
    description: str = Field("", max_length=500)

    no_html = field_validator("title", "description")(check_no_html)


class ReorderIn(CamelModel):
    """Новый порядок модулей: список id сверху вниз."""

    order: list[uuid.UUID] = Field(min_length=1)


class LessonCreateIn(CamelModel):
    title: str = Field(min_length=2, max_length=150)
    duration_minutes: int = Field(120, ge=10, le=600)

    no_html = field_validator("title")(check_no_html)


class LessonUpdateIn(CamelModel):
    """PUT /director/lessons/{id}. Фронтенд шлёт весь урок — берём только то, что можно менять."""

    title: str = Field(min_length=2, max_length=150)
    duration_minutes: int = Field(120, ge=10, le=600)
    theory_content: str = Field("", max_length=50_000)
    video_url: str = ""
    example_code: CodeFiles = CodeFiles()
    exercise: ExerciseData | None = None
    quiz: list[QuizQuestion] = Field(default_factory=list, max_length=50)

    no_html = field_validator("title")(check_no_html)

    @field_validator("video_url")
    @classmethod
    def check_url(cls, value: str) -> str:
        value = value.strip()
        if value and not URL_RE.match(value):
            raise ValueError("Ссылка должна начинаться с http:// или https://")
        return value


# ---------- Проверка теста (задача 4.2) ----------
class QuizAnswersIn(CamelModel):
    """Ответы ученика: { "id вопроса": номер выбранного варианта }."""

    answers: dict[str, int]


class QuizResultOut(CamelModel):
    score: int
    total: int
    passed: bool
    # по каждому вопросу: ответил верно или нет
    right: dict[str, bool]
    # сами правильные варианты — только когда тест сдан (иначе ученик подсмотрит ключ и пересдаст)
    correct: dict[str, int] = {}


# ---------- Прогресс (задача 4.3) ----------
class CurrentLesson(CamelModel):
    id: uuid.UUID
    title: str
    module_title: str


class ActivityDay(CamelModel):
    date: str
    count: int


class ProgressOut(CamelModel):
    """GET /progress/me — как Progress в models.ts."""

    user_id: uuid.UUID
    track_id: uuid.UUID | None
    xp_earned: int
    level: int
    xp_for_next_level: int
    xp_in_level: int
    completed_lessons: int
    total_lessons: int
    streak_days: int
    quiz_average: int
    activity_calendar: list[ActivityDay]
    current_lesson: CurrentLesson | None


class CompleteOut(CamelModel):
    xp_earned: int


LessonOut.model_rebuild()


# ---------- Конструктор ментора: курс + его черновики (этап C) ----------
class BuilderLessonOut(CamelModel):
    id: uuid.UUID
    # lesson — принятый урок; draft — новый урок ментора (ученики не видят)
    kind: str
    title: str
    order: int
    # approved — принят; draft / pending / returned — состояние черновика или правки
    status: str
    # у принятого урока есть правки, которые ждут проверки
    has_changes: bool = False
    comment: str = ""


class BuilderModuleOut(CamelModel):
    id: uuid.UUID
    kind: str  # module — принятый модуль; draft — новый модуль ментора
    title: str
    description: str
    order: int
    status: str
    comment: str = ""
    lessons: list[BuilderLessonOut]


class BuilderTrackOut(CamelModel):
    id: uuid.UUID
    title: str
    # директор дал доступ «может создавать уроки»
    can_create: bool
    # сколько черновиков ментор ещё не отправил / сколько ждёт проверки
    to_send: int
    pending: int
    modules: list[BuilderModuleOut]


class SubmitOut(CamelModel):
    sent: int


# ---------- Проверка директором (этап D) ----------
class ReviewItemOut(CamelModel):
    id: uuid.UUID  # id черновика урока
    # new — новый урок; edit — правка принятого урока
    kind: str
    title: str
    author_name: str
    lesson_id: uuid.UUID | None = None


class ReviewModuleOut(CamelModel):
    id: uuid.UUID  # id модуля или черновика модуля
    kind: str  # module — принятый; draft — новый модуль ментора
    title: str
    order: int
    author_name: str = ""
    items: list[ReviewItemOut]


class ReviewTrackOut(CamelModel):
    id: uuid.UUID
    title: str
    modules: list[ReviewModuleOut]


class ReviewLessonOut(CamelModel):
    """Урок на проверке: что прислал ментор и что сейчас видят ученики (для правки)."""

    draft: LessonOut
    current: LessonOut | None = None


class ReturnIn(CamelModel):
    comment: str = Field(min_length=3, max_length=2000)
