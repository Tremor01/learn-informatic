from collections import defaultdict

from fastapi import APIRouter, Request
from sqlalchemy import select

from .auth import require_teacher
from .db import DB, now
from .errors import ApiError, missing
from .grading import summary, update_previous_scores
from .models import Answer, Assignment, Group, Material, Progress, Revision, Run, Student, Task
from .roster import display_name
from .student import assigned_tasks, saved_answers
from .validation import ManualGrade, ReportRow, ReportView, ReviewItem

router = APIRouter(prefix='/api/teacher', tags=['reports'])


@router.get('/reports', response_model=ReportView)
def report(group_id: int, revision_id: int, request: Request, db: DB):
    require_teacher(db, request)
    rev = db.get(Revision, revision_id)
    if rev is None or db.get(Group, group_id) is None:
        raise missing()
    return group_reports(db, group_id, [rev])[0]


@router.get('/journal', response_model=list[ReportView])
def journal(group_id: int, request: Request, db: DB):
    require_teacher(db, request)
    if db.get(Group, group_id) is None:
        raise missing()
    held = select(Run.revision_id).where(Run.group_id == group_id)
    revisions = db.scalars(select(Revision).join(Material)
        .where(Revision.id.in_(held), Material.kind == 'practice').order_by(Revision.id)).all()
    return group_reports(db, group_id, revisions)


def group_reports(db, group_id, revisions):
    if not revisions:
        return []
    ids = [r.id for r in revisions]
    students = db.scalars(select(Student).where(Student.group_id == group_id)
                          .order_by(Student.last_key, Student.first_key, Student.id)).all()
    tasks = {t.id: t for t in db.execute(select(Task.id, Task.points).where(Task.revision_id.in_(ids)))}

    def by_student(model):
        return db.scalars(select(model).join(Student, Student.id == model.student_id)
                          .where(Student.group_id == group_id, model.revision_id.in_(ids)))

    assignments = {(a.revision_id, a.student_id): a.task_ids for a in by_student(Assignment)}
    progress = {(p.revision_id, p.student_id): p for p in by_student(Progress)}
    answers = defaultdict(list)
    for a in db.execute(select(Answer.revision_id, Answer.student_id, Answer.score)
                        .join(Student, Student.id == Answer.student_id)
                        .where(Student.group_id == group_id, Answer.revision_id.in_(ids))):
        answers[a.revision_id, a.student_id].append(a)

    def row(revision_id, student):
        key = revision_id, student.id
        variant = [tasks[i] for i in assignments.get(key, [])]
        return dict(student_id=student.id, student_name=display_name(student),
                    **summary(progress.get(key), variant, answers[key], teacher=True))

    return [dict(group_id=group_id, revision_id=r.id, revision_number=r.number, title=r.title,
                 rows=[row(r.id, s) for s in students]) for r in revisions]


@router.get('/review', response_model=list[ReviewItem])
def review(group_id: int, revision_id: int, request: Request, db: DB):
    require_teacher(db, request)
    rows = db.execute(select(Answer, Student, Task).select_from(Answer)
        .join(Student, Student.id == Answer.student_id).join(Task, Task.id == Answer.task_id)
        .join(Progress, (Progress.revision_id == Answer.revision_id) & (Progress.student_id == Answer.student_id))
        .where(Student.group_id == group_id, Answer.revision_id == revision_id, Progress.submitted_at.is_not(None),
               Task.kind == 'open', Answer.score.is_(None)).order_by(Student.last_key, Student.id, Task.position))
    return [dict(student_id=s.id, student_name=display_name(s), task_id=t.id, prompt=t.prompt,
                 rubric=t.rubric, points=t.points, value=a.value) for a, s, t in rows]


@router.put('/review/{revision_id}/{student_id}/{task_id}', response_model=ReportRow)
def grade(revision_id: int, student_id: int, task_id: int, body: ManualGrade, request: Request, db: DB):
    with db.begin():
        require_teacher(db, request)
        progress = db.get(Progress, (revision_id, student_id), with_for_update=True)
        if progress is None or not progress.submitted_at:
            raise missing()
        tasks = assigned_tasks(db, revision_id, student_id)
        task = next((t for t in tasks if t.id == task_id and t.kind == 'open'), None)
        answers = saved_answers(db, revision_id, student_id)
        answer = next((a for a in answers if a.task_id == task_id), None)
        if task is None or answer is None:
            raise missing()
        if body.expected_value is not None and answer.value != body.expected_value:
            raise ApiError(409, 'ANSWER_CHANGED', 'Ученик изменил ответ. Проверьте новую версию.')
        if body.score > task.points:
            raise ApiError(422, 'SCORE_TOO_HIGH', 'Балл превышает максимум задания')
        answer.score, answer.feedback = body.score, body.feedback
        if progress.pending_scores:
            update_previous_scores(progress, answers)
        if progress.graded_at is None and all(a.score is not None for a in answers):
            progress.graded_at = now(db)
        return dict(student_id=student_id, student_name=display_name(db.get(Student, student_id)),
                    **summary(progress, tasks, answers, teacher=True))
