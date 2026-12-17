from datetime import timedelta

from fastapi import APIRouter, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .auth import COOKIE, STUDENT_COOKIE, issue_token, limit, token_from
from .classrooms import active
from .db import DB, lock, now
from .errors import ApiError
from .grading import auto_score, summary, update_previous_scores, valid_value
from .models import Answer, Assignment, Group, Material, Progress, Revision, Run, RunMember, Student, StudentSession, Task
from .roster import display_name, key
from .validation import AnswersInput, StudentLogin, StudentSessionView, WorkView

router = APIRouter(prefix='/api/student', tags=['student'])


def no_session():
    return ApiError(401, 'NO_SESSION', 'Войдите на занятие')


def closed():
    return ApiError(403, 'SESSION_CLOSED', 'Занятие завершено')


def session_view(db, student, run):
    rev = db.get(Revision, run.revision_id)
    return StudentSessionView(student_id=student.id, group_code=db.get(Group, run.group_id).code,
        display_name=display_name(student), run_id=run.id, material_title=rev.title,
        kind=db.get(Material, run.material_id).kind, revision_id=rev.id, expires_at=run.expires_at)


def student_context(db, request, *, write=False):
    digest = token_from(request, STUDENT_COOKIE)
    session = db.get(StudentSession, digest)
    if session is None:
        raise no_session()
    run = db.get(Run, session.run_id, with_for_update=write)
    if write:
        session = db.get(StudentSession, digest, populate_existing=True)
        if session is None:
            raise no_session()
    stamp = now(db)
    if session.expires_at <= stamp or not active(run, stamp):
        raise closed()
    context = request.headers.get('x-classroom-context')
    if context is not None and context != f'{run.id}:{session.student_id}':
        raise ApiError(409, 'SESSION_CHANGED', 'Сессия изменена в другой вкладке. Войдите снова.')
    return session.student_id, run, stamp


@router.post('/login', response_model=StudentSessionView)
def login(body: StudentLogin, request: Request, response: Response, db: DB):
    group_key = key(body.group_code)
    limit(request, ('student_ip', request.client.host if request.client else '-', 120),
          ('student_group', group_key, 300))
    rejected = ApiError(401, 'LOGIN_REJECTED', 'Проверьте код, группу и имя. При опечатке обратитесь к преподавателю')
    with db.begin():
        # Serialize exchanges of the same browser token before locking a run.
        old = token_from(request, STUDENT_COOKIE)
        if request.cookies.get(STUDENT_COOKIE):
            lock(db, int(old[:15], 16))
        stamp = now(db)
        run = db.scalar(select(Run).join(Group, Group.id == Run.group_id).where(
            Group.code_key == group_key, Run.code == body.code, Run.closed_at.is_(None), Run.expires_at > stamp,
        ).with_for_update(of=Run))
        stamp = now(db)
        if run is None or not active(run, stamp):
            raise rejected
        row = db.execute(select(Student, RunMember).join(RunMember, Student.id == RunMember.student_id).where(
            RunMember.run_id == run.id, Student.first_key == key(body.first_name, name=True),
            Student.last_key == key(body.last_name, name=True),
        )).one_or_none()
        if row is None:
            raise rejected
        student, member = row
        if member.first_login_at is None:
            member.first_login_at = stamp
        db.execute(delete(StudentSession).where(StudentSession.token_hash == old))
        token, digest = issue_token()
        db.add(StudentSession(token_hash=digest, student_id=student.id, run_id=run.id, expires_at=run.expires_at))
        result = session_view(db, student, run)
        max_age = max(1, int((run.expires_at - stamp) / timedelta(seconds=1)))
    response.set_cookie(STUDENT_COOKIE, token, max_age=max_age, **COOKIE)
    return result


@router.get('/me', response_model=StudentSessionView)
def me(request: Request, db: DB):
    student_id, run, _ = student_context(db, request)
    return session_view(db, db.get(Student, student_id), run)


@router.post('/logout', status_code=204)
def logout(request: Request, response: Response, db: DB):
    with db.begin():
        db.execute(delete(StudentSession).where(StudentSession.token_hash == token_from(request, STUDENT_COOKIE)))
    response.delete_cookie(STUDENT_COOKIE, **COOKIE)


def assigned_tasks(db, revision_id, student_id):
    assignment = db.get(Assignment, (revision_id, student_id))
    if assignment is None:
        return []
    return list(db.scalars(select(Task).where(Task.revision_id == revision_id, Task.id.in_(assignment.task_ids))
                           .order_by(Task.position)))


def saved_answers(db, revision_id, student_id):
    return list(db.scalars(select(Answer).where(Answer.revision_id == revision_id, Answer.student_id == student_id)
                           .order_by(Answer.task_id)))


def get_progress(db, rev, student_id, stamp):
    progress = db.get(Progress, (rev.id, student_id), with_for_update=True)
    if progress is None:
        insert = pg_insert if db.get_bind().dialect.name == 'postgresql' else sqlite_insert
        db.execute(insert(Progress).values(revision_id=rev.id, student_id=student_id, started_at=stamp)
                   .on_conflict_do_nothing(index_elements=['revision_id', 'student_id']))
        progress = db.get(Progress, (rev.id, student_id), with_for_update=True)
    return progress


def work(db, request, action, body=None):
    with db.begin():
        student_id, run, stamp = student_context(db, request, write=True)
        rev = db.get(Revision, run.revision_id)
        kind = db.get(Material, run.material_id).kind
        progress = get_progress(db, rev, student_id, stamp)
        if kind == 'lecture':
            if action == 'read' and progress.read_at is None:
                progress.read_at = stamp
            elif action not in {'read', 'open'}:
                raise ApiError(409, 'WRONG_MATERIAL', 'Это лекция, а не практическая')
            return dict(kind=kind, title=rev.title, lecture_html=rev.lecture_html, **summary(progress, [], []))
        lecture = None
        if run.lecture_revision_id is not None:
            linked = db.get(Revision, run.lecture_revision_id)
            if action == 'read':
                lecture_progress = get_progress(db, linked, student_id, stamp)
                if lecture_progress.read_at is None:
                    lecture_progress.read_at = stamp
            else:
                lecture_progress = db.get(Progress, (linked.id, student_id))
            lecture = dict(revision_id=linked.id, title=linked.title, lecture_html=linked.lecture_html,
                           read_at=lecture_progress.read_at if lecture_progress else None)
        elif action == 'read':
            raise ApiError(409, 'WRONG_MATERIAL', 'К этой практической не прикреплена лекция')
        tasks = assigned_tasks(db, rev.id, student_id)
        answers = saved_answers(db, rev.id, student_id)
        if action in {'draft', 'submit'}:
            if progress.submitted_at and action == 'draft':
                raise ApiError(409, 'ALREADY_SUBMITTED', 'Работа уже сдана')
            values = {a.task_id: a.value for a in body.answers}
            ids = {task.id for task in tasks}
            if not values.keys() <= ids:
                raise ApiError(422, 'FOREIGN_TASK', 'В ответах есть задание из другого варианта')
            if action == 'submit':
                for task in tasks:
                    if not valid_value(task, values.get(task.id, '')):
                        raise ApiError(422, 'BAD_ANSWER', 'Проверьте заполнение и формат ответа', {'task_id': task.id})
            if progress.submitted_at:
                update_previous_scores(progress, answers, replacement=values)
            existing = {a.task_id: a for a in answers}
            for task_id in existing.keys() - values.keys():
                db.delete(existing[task_id])
            tasks_by_id = {task.id: task for task in tasks}
            answers = []
            for task_id, value in sorted(values.items()):
                answer = existing.get(task_id)
                if answer is None:
                    answer = Answer(revision_id=rev.id, student_id=student_id, task_id=task_id)
                    db.add(answer)
                if not progress.submitted_at or answer.value != value:
                    answer.value = value
                    answer.feedback = None
                    answer.score = auto_score(tasks_by_id[task_id], value) if action == 'submit' else None
                answers.append(answer)
            if action == 'submit':
                progress.submitted_at = stamp
                progress.graded_at = stamp if all(a.score is not None for a in answers) else None
        return dict(kind=kind, title=rev.title, instructions=rev.instructions, lecture=lecture,
                    tasks=[dict(id=t.id, kind=t.kind, prompt=t.prompt, points=t.points, options=t.options) for t in tasks],
                    answers=[dict(task_id=a.task_id, value=a.value, score=a.score, feedback=a.feedback) for a in answers],
                    **summary(progress, tasks, answers))


@router.post('/work/open', response_model=WorkView)
def open_work(request: Request, db: DB):
    return work(db, request, 'open')


@router.post('/work/read', response_model=WorkView)
def read_work(request: Request, db: DB):
    return work(db, request, 'read')


@router.put('/work/draft', response_model=WorkView)
def save_draft(body: AnswersInput, request: Request, db: DB):
    return work(db, request, 'draft', body)


@router.post('/work/submit', response_model=WorkView)
def submit(body: AnswersInput, request: Request, db: DB):
    return work(db, request, 'submit', body)
