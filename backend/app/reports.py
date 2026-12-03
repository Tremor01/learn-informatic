from collections import defaultdict

from fastapi import APIRouter, Request
from sqlalchemy import select

from .auth import require_teacher
from .db import DB, now
from .errors import ApiError, missing
from .grading import summary
from .models import Answer, Assignment, Group, Progress, Revision, Student, Task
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
    tasks = {t.id: t for t in db.scalars(select(Task).where(Task.revision_id == rev.id))}
    answers = defaultdict(list)
    for a in db.scalars(select(Answer).join(Student, Student.id == Answer.student_id)
                        .where(Student.group_id == group_id, Answer.revision_id == rev.id)):
        answers[a.student_id].append(a)
    rows = db.execute(select(Student, Progress, Assignment)
        .outerjoin(Progress, (Progress.student_id == Student.id) & (Progress.revision_id == rev.id))
        .outerjoin(Assignment, (Assignment.student_id == Student.id) & (Assignment.revision_id == rev.id))
        .where(Student.group_id == group_id).order_by(Student.last_key, Student.first_key, Student.id))
    return dict(group_id=group_id, revision_id=rev.id, revision_number=rev.number, title=rev.title, rows=[
        dict(student_id=s.id, student_name=display_name(s), **summary(
            p, [tasks[i] for i in a.task_ids] if a else [], answers[s.id], teacher=True)) for s, p, a in rows])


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
        if body.score > task.points:
            raise ApiError(422, 'SCORE_TOO_HIGH', 'Балл превышает максимум задания')
        answer.score, answer.feedback = body.score, body.feedback
        if progress.graded_at is None and all(a.score is not None for a in answers):
            progress.graded_at = now(db)
        return dict(student_id=student_id, student_name=display_name(db.get(Student, student_id)),
                    **summary(progress, tasks, answers, teacher=True))
