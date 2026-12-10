import secrets
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Request
from sqlalchemy import func, select

from .auth import require_teacher
from .db import DB, lock, now
from .errors import ApiError, missing
from .materials import latest_published, revision_view
from .models import Group, Material, PracticeLecture, Revision, Run, RunMember, Student
from .validation import PlanningView, RunView, StartRun
from .variants import reserve_assignments

router = APIRouter(prefix='/api/teacher', tags=['classrooms'])


def end_time(run):
    return min(run.expires_at, run.closed_at or run.expires_at)


def active(run, stamp):
    return stamp < end_time(run)


def pair(group_id, material_id):
    return select(Run).where(Run.group_id == group_id, Run.material_id == material_id).order_by(Run.id.desc())


def view(db, run, stamp):
    is_open = active(run, stamp)
    count = db.scalar(select(func.count(RunMember.first_login_at)).where(RunMember.run_id == run.id))
    return RunView(id=run.id, group_id=run.group_id, material_id=run.material_id, revision_id=run.revision_id,
                   opened_at=run.opened_at, expires_at=run.expires_at,
                   ended_at=None if is_open else end_time(run), code=run.code if is_open else None, joined_count=count)


def open_run(db, body):
    lock(db, 70421501)
    replay = db.scalar(select(Run).where(Run.request_id == body.request_id))
    if replay is not None:
        if (replay.group_id, replay.material_id, replay.revision_id, replay.start_mode,
            replay.expected_history_version) != (body.group_id, body.material_id, body.revision_id,
                                                 body.mode, body.expected_history_version):
            raise ApiError(409, 'REQUEST_CONFLICT', 'Запрос уже использован для другого запуска')
        return view(db, replay, now(db))
    group, rev = db.get(Group, body.group_id), db.get(Revision, body.revision_id)
    if group is None or rev is None or rev.material_id != body.material_id or rev.state != 'published':
        raise missing()
    previous = db.scalar(pair(group.id, rev.material_id).limit(1).with_for_update())
    if previous and active(previous, now(db)):
        raise ApiError(409, 'RUN_ACTIVE', 'Занятие уже идёт', {'run_id': previous.id})
    expected_mode = 'repeat' if previous else 'first'
    if body.mode != expected_mode or body.expected_history_version != (previous.id if previous else None):
        raise ApiError(409, 'HISTORY_CHANGED', 'История изменилась. Подтвердите запуск снова')
    student_ids = list(db.scalars(select(Student.id).where(Student.group_id == group.id)))
    material = db.get(Material, rev.material_id)
    lecture_revision_id = None
    if material.kind == 'practice':
        reserve_assignments(db, rev, student_ids)
        link = db.get(PracticeLecture, material.id)
        if link is not None and link.lecture_id is not None:
            lecture_revision = latest_published(db, link.lecture_id)
            if lecture_revision is None:
                raise ApiError(409, 'NO_PUBLISHED_LECTURE', 'У прикреплённой лекции нет опубликованной редакции')
            lecture_revision_id = lecture_revision.id
    stamp = now(db)
    reserved = set(db.scalars(select(Run.code).where(Run.expires_at > stamp, Run.closed_at.is_(None))))
    if previous:
        reserved.add(previous.code)
    if len(reserved) >= 1_000_000:
        raise ApiError(503, 'NO_FREE_CODES', 'Нет свободных кодов')
    while (code := f'{secrets.randbelow(1_000_000):06d}') in reserved:
        pass
    run = Run(group_id=group.id, material_id=rev.material_id, revision_id=rev.id, code=code,
              opened_at=stamp, expires_at=stamp + timedelta(hours=2), request_id=body.request_id,
              start_mode=body.mode, expected_history_version=body.expected_history_version,
              lecture_revision_id=lecture_revision_id)
    db.add(run)
    db.flush()
    db.add_all(RunMember(run_id=run.id, student_id=sid) for sid in student_ids)
    return view(db, run, stamp)


@router.post('/runs', response_model=RunView)
def start(body: StartRun, request: Request, db: DB):
    with db.begin():
        require_teacher(db, request)
        return open_run(db, body)


@router.post('/runs/{run_id}/close', response_model=RunView)
def close(run_id: int, request: Request, db: DB):
    with db.begin():
        require_teacher(db, request)
        run = db.get(Run, run_id, with_for_update=True)
        if run is None:
            raise missing()
        stamp = now(db)
        if active(run, stamp):
            run.closed_at = stamp
        return view(db, run, stamp)


@router.get('/groups/{group_id}/planning', response_model=list[PlanningView])
def planning(group_id: int, request: Request, db: DB):
    require_teacher(db, request)
    if db.get(Group, group_id) is None:
        raise missing()
    revisions = defaultdict(list)
    histories = defaultdict(list)
    stamp = now(db)
    for rev, kind in db.execute(select(Revision, Material.kind).join(Material).where(Revision.state == 'published')
                                .order_by(Revision.material_id, Revision.number.desc())):
        revisions[rev.material_id].append(revision_view(rev, kind))
    for run in db.scalars(select(Run).where(Run.group_id == group_id).order_by(Run.id.desc())):
        histories[run.material_id].append(run)
    links = {link.practice_id: link.lecture_id for link in db.scalars(select(PracticeLecture))
             if link.practice_id in revisions and link.lecture_id in revisions}
    paired_lectures = set(links.values())
    result = []
    for material_id, versions in revisions.items():
        runs = histories[material_id]
        latest = runs[0] if runs else None
        current = latest if latest and active(latest, stamp) else None
        ended = next((r for r in runs if not active(r, stamp)), None)
        linked_id = links.get(material_id)
        if current:
            pinned = db.get(Revision, current.lecture_revision_id) if current.lecture_revision_id else None
            lecture_title = pinned.title if pinned else None
        else:
            lecture_title = revisions[linked_id][0].title if linked_id else None
        result.append(PlanningView(material_id=material_id, title=versions[0].title, kind=versions[0].kind,
            status='active' if current else 'held' if latest else 'never', history_version=latest.id if latest else None,
            active=view(db, current, stamp) if current else None, last_ended=view(db, ended, stamp) if ended else None,
            revisions=versions, lecture_title=lecture_title, is_paired_lecture=material_id in paired_lectures))
    return result


@router.get('/groups/{group_id}/materials/{material_id}/runs', response_model=list[RunView])
def history(group_id: int, material_id: int, request: Request, db: DB):
    require_teacher(db, request)
    stamp = now(db)
    return [view(db, run, stamp) for run in db.scalars(pair(group_id, material_id))]
