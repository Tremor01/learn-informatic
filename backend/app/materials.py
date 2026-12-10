from typing import Annotated

import nh3
from fastapi import APIRouter, Form, Request, UploadFile
from sqlalchemy import func, select

from .auth import require_teacher
from .db import DB, lock
from .errors import ApiError, missing
from .models import Material, PracticeLecture, Revision, Task
from .roster import upload_text
from .validation import LectureInput, LectureLink, PracticeInput, RevisionView

router = APIRouter(prefix='/api/teacher', tags=['materials'])
cleaner = nh3.Cleaner(tags={
    'article', 'section', 'div', 'span', 'h1', 'h2', 'h3', 'h4', 'p', 'br', 'hr', 'strong',
    'em', 'b', 'i', 'sub', 'sup', 'ul', 'ol', 'li', 'blockquote', 'code', 'pre', 'table',
    'thead', 'tbody', 'tr', 'th', 'td', 'details', 'summary',
}, clean_content_tags={'title', 'script', 'style', 'form', 'iframe', 'object', 'template', 'button', 'input'},
    attributes={})


def revision_view(revision, kind, lecture_material_id=None):
    return RevisionView(id=revision.id, material_id=revision.material_id, number=revision.number,
                        title=revision.title, state=revision.state, kind=kind, lecture_material_id=lecture_material_id)


def latest_published(db, material_id):
    return db.scalar(select(Revision).where(Revision.material_id == material_id, Revision.state == 'published')
                     .order_by(Revision.number.desc()).limit(1))


@router.put('/materials/{material_id}/lecture', status_code=204)
def set_lecture_link(material_id: int, body: LectureLink, request: Request, db: DB):
    with db.begin():
        require_teacher(db, request)
        lock(db, 70421503)
        practice = db.get(Material, material_id)
        if practice is None or practice.kind != 'practice':
            raise missing()
        lecture_id = body.lecture_material_id
        if lecture_id is not None:
            lecture = db.get(Material, lecture_id)
            if lecture is None or lecture.kind != 'lecture' or latest_published(db, lecture_id) is None:
                raise ApiError(422, 'NO_PUBLISHED_LECTURE', 'Выберите опубликованную лекцию')
        link = db.get(PracticeLecture, material_id)
        if link is None:
            db.add(PracticeLecture(practice_id=material_id, lecture_id=lecture_id))
        else:
            link.lecture_id = lecture_id


def new_revision(db, kind, body, html=None, seed_key=None):
    if body.material_id is None:
        material = Material(kind=kind, seed_key=seed_key)
        db.add(material)
        db.flush()
    else:
        material = db.get(Material, body.material_id, with_for_update=True)
        if material is None or material.kind != kind:
            raise missing()
    number = db.scalar(select(func.max(Revision.number)).where(Revision.material_id == material.id)) or 0
    rev = Revision(material_id=material.id, number=number + 1, title=body.title, state='draft')
    if kind == 'lecture':
        rev.lecture_html = cleaner.clean(html)
        if not nh3.clean_text(rev.lecture_html, tags=set()).strip():
            raise ApiError(422, 'EMPTY_LECTURE', 'В лекции нет текста для отображения')
    else:
        rev.instructions, rev.variant_size = body.instructions, body.variant_size
        rev.open_task_count = body.open_task_count
    db.add(rev)
    db.flush()
    if kind == 'practice':
        for i, task in enumerate(body.tasks, 1):
            data = task.model_dump(mode='json', exclude={'kind', 'prompt', 'points'})
            options, rubric = data.pop('options', None), data.pop('rubric', None)
            db.add(Task(revision_id=rev.id, position=i, kind=task.kind, prompt=task.prompt, points=task.points,
                        options=options, rubric=rubric, grading_key=data))
    return rev


@router.post('/materials/lectures', response_model=RevisionView)
def lecture(title: Annotated[str, Form()], file: UploadFile, request: Request, db: DB,
            material_id: Annotated[int | None, Form(gt=0)] = None):
    with db.begin():
        require_teacher(db, request)
        meta = LectureInput(title=title, material_id=material_id)
        return revision_view(new_revision(db, 'lecture', meta, upload_text(file)), 'lecture')


@router.post('/materials/practices', response_model=RevisionView)
def practice(body: PracticeInput, request: Request, db: DB):
    with db.begin():
        require_teacher(db, request)
        return revision_view(new_revision(db, 'practice', body), 'practice')


@router.post('/revisions/{revision_id}/publish', response_model=RevisionView)
def publish(revision_id: int, request: Request, db: DB):
    with db.begin():
        require_teacher(db, request)
        rev = db.get(Revision, revision_id, with_for_update=True)
        if rev is None:
            raise missing()
        rev.state = 'published'
        return revision_view(rev, db.get(Material, rev.material_id).kind)


@router.get('/materials', response_model=list[RevisionView])
def materials(request: Request, db: DB):
    require_teacher(db, request)
    return [revision_view(rev, kind, lecture_id) for rev, kind, lecture_id in db.execute(
        select(Revision, Material.kind, PracticeLecture.lecture_id).select_from(Revision)
        .join(Material, Revision.material_id == Material.id)
        .outerjoin(PracticeLecture, PracticeLecture.practice_id == Material.id)
        .order_by(Revision.material_id, Revision.number.desc()))]
