from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, computed_field, model_validator

from .markup import practice_html

RecordId = Annotated[int, Field(strict=True, gt=0)]
RosterText = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=100)]
Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=4000)]
ResponseText = Annotated[str, StringConstraints(strict=True, max_length=4000)]
LessonCode = Annotated[str, StringConstraints(strict=True, min_length=6, max_length=6, pattern=r'^[0-9]{6}$')]
DecimalText = Annotated[str, StringConstraints(strict=True, strip_whitespace=True,
    pattern=r'^[+-]?([0-9]{1,18}([.,][0-9]{1,9})?|[.,][0-9]{1,9})$')]
Kind = Literal['lecture', 'practice']
TaskKind = Literal['numeric', 'short', 'choice', 'open']
Status = Literal['not_started', 'in_progress', 'read', 'pending_review', 'graded']


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)


class TeacherLogin(InputModel):
    username: RosterText
    password: Annotated[SecretStr, Field(min_length=1, max_length=1024)]


class StudentName(InputModel):
    last_name: RosterText
    first_name: RosterText


class RosterRow(StudentName):
    group_code: RosterText


class StudentLogin(RosterRow):
    code: LessonCode


class GroupView(BaseModel):
    id: int
    code: str


class StudentView(BaseModel):
    id: int
    last_name: str
    first_name: str


class ImportView(BaseModel):
    inserted: int
    skipped: int
    duplicate_lines: list[int]


class LectureInput(InputModel):
    title: Text
    material_id: RecordId | None = None


class TaskBase(InputModel):
    prompt: Text
    points: Annotated[int, Field(strict=True, gt=0, le=1000)]


class NumericTask(TaskBase):
    kind: Literal['numeric']
    answer: DecimalText
    tolerance: DecimalText

    @model_validator(mode='after')
    def valid_tolerance(self) -> Self:
        if Decimal(self.tolerance.replace(',', '.')) < 0:
            raise ValueError('Допуск не может быть отрицательным')
        return self


class ShortTask(TaskBase):
    kind: Literal['short']
    accepted: Annotated[list[Text], Field(min_length=1, max_length=100)]


class Option(InputModel):
    id: Text
    label: Text


class ChoiceTask(TaskBase):
    kind: Literal['choice']
    options: Annotated[list[Option], Field(min_length=2, max_length=20)]
    correct_option_id: Text

    @model_validator(mode='after')
    def valid_options(self) -> Self:
        ids = {option.id for option in self.options}
        if len(ids) != len(self.options) or self.correct_option_id not in ids:
            raise ValueError('Нужны уникальные ID и существующий правильный вариант')
        return self


class OpenTask(TaskBase):
    kind: Literal['open']
    rubric: Text


TaskInput = Annotated[NumericTask | ShortTask | ChoiceTask | OpenTask, Field(discriminator='kind')]


class PracticeInput(LectureInput):
    instructions: Text
    variant_size: Annotated[int, Field(strict=True, ge=1, le=100)]
    open_task_count: Annotated[int, Field(strict=True, ge=0, le=100)] | None = None
    tasks: Annotated[list[TaskInput], Field(min_length=1, max_length=100)]

    @model_validator(mode='after')
    def valid_size(self) -> Self:
        if self.variant_size > len(self.tasks):
            raise ValueError('Размер варианта больше банка заданий')
        if self.open_task_count is not None:
            manual = sum(task.kind == 'open' for task in self.tasks)
            automatic = self.variant_size - self.open_task_count
            if self.open_task_count > manual or not 0 <= automatic <= len(self.tasks) - manual:
                raise ValueError('Недостаточно открытых или автоматически проверяемых заданий для варианта')
        return self


class RevisionView(BaseModel):
    id: int
    material_id: int
    number: int
    title: str
    state: Literal['draft', 'published']
    kind: Kind
    lecture_material_id: int | None = None


class LectureLink(InputModel):
    lecture_material_id: RecordId | None


class StartRun(InputModel):
    group_id: RecordId
    material_id: RecordId
    revision_id: RecordId
    mode: Literal['first', 'repeat']
    expected_history_version: RecordId | None
    request_id: UUID


class RunView(BaseModel):
    id: int
    group_id: int
    material_id: int
    revision_id: int
    opened_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    joined_count: int
    code: str | None


class PlanningView(BaseModel):
    material_id: int
    title: str
    kind: Kind
    status: Literal['never', 'active', 'held']
    history_version: int | None
    active: RunView | None
    last_ended: RunView | None
    revisions: list[RevisionView]
    lecture_title: str | None = None
    is_paired_lecture: bool = False


class StudentSessionView(BaseModel):
    student_id: int
    group_code: str
    display_name: str
    run_id: int
    material_title: str
    kind: Kind
    revision_id: int
    expires_at: datetime


class AnswerInput(InputModel):
    task_id: RecordId
    value: ResponseText


class AnswersInput(InputModel):
    answers: Annotated[list[AnswerInput], Field(max_length=100)]

    @model_validator(mode='after')
    def unique_tasks(self) -> Self:
        if len({answer.task_id for answer in self.answers}) != len(self.answers):
            raise ValueError('Ответ на каждое задание должен встречаться один раз')
        return self


class ManualGrade(InputModel):
    expected_value: ResponseText | None = None
    score: Annotated[int, Field(strict=True, ge=0)]
    feedback: ResponseText


class TaskPrompt(BaseModel):
    prompt: str

    @computed_field
    @property
    def prompt_html(self) -> str:
        return practice_html(self.prompt)


class PublicTask(TaskPrompt):
    id: int
    kind: TaskKind
    points: int
    options: list[Option] | None = None


class PublicAnswer(BaseModel):
    task_id: int
    value: str
    score: int | None
    feedback: str | None


class ProgressView(BaseModel):
    status: Status
    started_at: datetime | None
    read_at: datetime | None
    submitted_at: datetime | None
    graded_at: datetime | None
    earned_points: int | None
    current_points: int | None
    max_points: int | None


class LectureWork(ProgressView):
    kind: Literal['lecture']
    title: str
    lecture_html: str


class LinkedLecture(BaseModel):
    revision_id: int
    title: str
    lecture_html: str
    read_at: datetime | None


class PracticeWork(ProgressView):
    kind: Literal['practice']
    title: str
    instructions: str
    tasks: list[PublicTask]
    answers: list[PublicAnswer]
    lecture: LinkedLecture | None = None

    @computed_field
    @property
    def instructions_html(self) -> str:
        return practice_html(self.instructions)


WorkView = Annotated[LectureWork | PracticeWork, Field(discriminator='kind')]


class ReportRow(ProgressView):
    student_id: int
    student_name: str


class ReportView(BaseModel):
    group_id: int
    revision_id: int
    revision_number: int
    title: str
    rows: list[ReportRow]


class ReviewItem(TaskPrompt):
    student_id: int
    student_name: str
    task_id: int
    rubric: str
    points: int
    value: str

    @computed_field
    @property
    def rubric_html(self) -> str:
        return practice_html(self.rubric)
