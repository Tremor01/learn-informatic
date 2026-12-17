from uuid import UUID

from sqlalchemy import (
    JSON, CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint, Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, Stamp


class Group(Base):
    __tablename__ = 'groups'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str]
    code_key: Mapped[str] = mapped_column(unique=True)


class Student(Base):
    __tablename__ = 'student'
    __table_args__ = (UniqueConstraint('group_id', 'last_key', 'first_key'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey('groups.id'))
    first_name: Mapped[str]
    last_name: Mapped[str]
    first_key: Mapped[str]
    last_key: Mapped[str]


class TeacherSession(Base):
    __tablename__ = 'teacher_session'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[Stamp]


class LoginBucket(Base):
    __tablename__ = 'login_bucket'
    scope: Mapped[str] = mapped_column(primary_key=True)
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_start: Mapped[Stamp] = mapped_column(primary_key=True, index=True)
    count: Mapped[int]


class Material(Base):
    __tablename__ = 'material'
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    seed_key: Mapped[str | None] = mapped_column(unique=True)
    seed_release: Mapped[int | None]


class PracticeLecture(Base):
    __tablename__ = 'practice_lecture'
    practice_id: Mapped[int] = mapped_column(ForeignKey('material.id'), primary_key=True)
    lecture_id: Mapped[int | None] = mapped_column(ForeignKey('material.id'))


class Revision(Base):
    __tablename__ = 'revision'
    __table_args__ = (UniqueConstraint('material_id', 'number'), UniqueConstraint('id', 'material_id'))
    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = mapped_column(ForeignKey('material.id'))
    number: Mapped[int]
    title: Mapped[str]
    state: Mapped[str] = mapped_column(default='draft')
    lecture_html: Mapped[str | None]
    instructions: Mapped[str | None]
    variant_size: Mapped[int | None]
    open_task_count: Mapped[int | None]


class Task(Base):
    __tablename__ = 'task'
    __table_args__ = (UniqueConstraint('revision_id', 'position'), CheckConstraint('points > 0'))
    id: Mapped[int] = mapped_column(primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey('revision.id'))
    position: Mapped[int]
    kind: Mapped[str]
    prompt: Mapped[str]
    points: Mapped[int]
    options: Mapped[list | None] = mapped_column(JSON)
    grading_key: Mapped[dict] = mapped_column(JSON)
    rubric: Mapped[str | None]


class Assignment(Base):
    __tablename__ = 'assignment'
    __table_args__ = (UniqueConstraint('revision_id', 'signature'),)
    revision_id: Mapped[int] = mapped_column(ForeignKey('revision.id'), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('student.id'), primary_key=True)
    task_ids: Mapped[list[int]] = mapped_column(JSON)
    signature: Mapped[str]


class Run(Base):
    __tablename__ = 'classroom_run'
    __table_args__ = (
        ForeignKeyConstraint(['revision_id', 'material_id'], ['revision.id', 'revision.material_id']),
        CheckConstraint('expires_at > opened_at'),
        Index('ix_run_pair', 'group_id', 'material_id', 'id'), Index('ix_run_code', 'code', 'expires_at'),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey('groups.id'))
    material_id: Mapped[int]
    revision_id: Mapped[int]
    lecture_revision_id: Mapped[int | None] = mapped_column(ForeignKey('revision.id'))
    code: Mapped[str] = mapped_column(String(6))
    opened_at: Mapped[Stamp]
    expires_at: Mapped[Stamp]
    closed_at: Mapped[Stamp | None]
    request_id: Mapped[UUID] = mapped_column(Uuid, unique=True)
    start_mode: Mapped[str]
    expected_history_version: Mapped[int | None]


class RunMember(Base):
    __tablename__ = 'run_member'
    run_id: Mapped[int] = mapped_column(ForeignKey('classroom_run.id'), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('student.id'), primary_key=True)
    first_login_at: Mapped[Stamp | None]


class StudentSession(Base):
    __tablename__ = 'student_session'
    __table_args__ = (ForeignKeyConstraint(['run_id', 'student_id'], ['run_member.run_id', 'run_member.student_id']),)
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[int]
    student_id: Mapped[int]
    expires_at: Mapped[Stamp]


class Progress(Base):
    __tablename__ = 'progress'
    revision_id: Mapped[int] = mapped_column(ForeignKey('revision.id'), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('student.id'), primary_key=True)
    started_at: Mapped[Stamp]
    read_at: Mapped[Stamp | None]
    submitted_at: Mapped[Stamp | None]
    graded_at: Mapped[Stamp | None]
    previous_best: Mapped[int | None]
    pending_scores: Mapped[list | None] = mapped_column(JSON)


class Answer(Base):
    __tablename__ = 'answer'
    __table_args__ = (
        ForeignKeyConstraint(['revision_id', 'student_id'], ['progress.revision_id', 'progress.student_id']),
        CheckConstraint('score >= 0'),
    )
    revision_id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey('task.id'), primary_key=True)
    value: Mapped[str]
    score: Mapped[int | None]
    feedback: Mapped[str | None]
