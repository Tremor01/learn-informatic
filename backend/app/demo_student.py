from dataclasses import dataclass
from datetime import UTC
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from .classrooms import active, open_run, pair, view
from .db import engine_for, lock, now
from .errors import ApiError
from .materials import new_revision
from .models import Group, Material, PracticeLecture, Revision, RunMember, Student
from .roster import key
from .settings import Settings
from .validation import LectureInput, PracticeInput, RosterRow, RunView, StartRun

DEMO = RosterRow(group_code='DEMO-PREVIEW', last_name='Иванов', first_name='Иван')
MATERIAL_KEY = 'demo-student-preview'
LECTURE_KEY = 'demo-student-preview-lecture'
PRACTICE = PracticeInput.model_validate({
    'title': 'Демо: знакомство с практической',
    'instructions': 'Попробуйте сохранить черновик и сдать работу. В открытом задании баллы ставит преподаватель.',
    'variant_size': 4,
    'tasks': [
        {'kind': 'numeric', 'prompt': 'Сколько бит в одном байте?', 'points': 2, 'answer': '8', 'tolerance': '0'},
        {'kind': 'short', 'prompt': 'Как сокращённо называют оперативную память по-русски?', 'points': 2,
         'accepted': ['ОЗУ']},
        {'kind': 'choice', 'prompt': 'Какой компонент выполняет команды программы?', 'points': 2,
         'options': [{'id': 'a', 'label': 'Монитор'}, {'id': 'b', 'label': 'Процессор'}], 'correct_option_id': 'b'},
        {'kind': 'open', 'prompt': 'Почему важно сохранять документ перед выключением компьютера?', 'points': 2,
         'rubric': '1 балл за объяснение, что несохранённые данные могут исчезнуть из ОЗУ; '
                   '1 балл за объяснение, что сохранение записывает изменения на накопитель.'},
    ],
})


@dataclass(frozen=True)
class Demo:
    credentials: RosterRow
    title: str
    run: RunView


def prepare_demo(db: Session) -> Demo:
    # Share the roster lock with CSV imports and the run lock with the teacher UI.
    lock(db, 70421502)
    lock(db, 70421501)
    group_key = key(DEMO.group_code)
    first_key, last_key = key(DEMO.first_name, name=True), key(DEMO.last_name, name=True)
    group = db.scalar(select(Group).where(Group.code_key == group_key))
    if group is None:
        group = Group(code=DEMO.group_code, code_key=group_key)
        db.add(group)
        db.flush()
    students = list(db.scalars(select(Student).where(Student.group_id == group.id)))
    if any((s.first_key, s.last_key) != (first_key, last_key) for s in students):
        raise ApiError(409, 'DEMO_GROUP_IN_USE', f'Группа {DEMO.group_code} занята другими учениками')
    if students:
        student = students[0]
    else:
        student = Student(group_id=group.id, first_name=DEMO.first_name, last_name=DEMO.last_name,
                          first_key=first_key, last_key=last_key)
        db.add(student)
        db.flush()
    credentials = RosterRow(group_code=group.code, first_name=student.first_name, last_name=student.last_name)

    material = db.scalar(select(Material).where(Material.seed_key == MATERIAL_KEY))
    if material is None:
        revision = new_revision(db, 'practice', PRACTICE, seed_key=MATERIAL_KEY)
        revision.state = 'published'
    else:
        revision = db.scalar(select(Revision).where(Revision.material_id == material.id, Revision.state == 'published')
                             .order_by(Revision.number).limit(1))
        if revision is None:
            raise ApiError(409, 'DEMO_NOT_PUBLISHED', 'Не найдена опубликованная демопрактическая')

    lock(db, 70421503)
    if db.get(PracticeLecture, revision.material_id) is None:
        lecture_id = db.scalar(select(Material.id).where(Material.seed_key == LECTURE_KEY))
        if lecture_id is None:
            lecture = new_revision(db, 'lecture', LectureInput(title='Демо: данные и компьютер'),
                                    '<h2>Как компьютер работает с данными</h2>'
                                    '<p>Бит — минимальная единица данных; восемь бит составляют байт. '
                                    'Процессор выполняет команды, ОЗУ хранит рабочие данные. '
                                    'Чтобы изменения остались после выключения, сохраните документ на накопитель.</p>',
                                    seed_key=LECTURE_KEY)
            lecture.state = 'published'
            lecture_id = lecture.material_id
        db.add(PracticeLecture(practice_id=revision.material_id, lecture_id=lecture_id))

    previous = db.scalar(pair(group.id, revision.material_id).limit(1).with_for_update())
    stamp = now(db)
    if previous and active(previous, stamp):
        if db.get(RunMember, (previous.id, student.id)) is None:
            raise ApiError(409, 'DEMO_RUN_CONFLICT', 'Сначала завершите текущее демозанятие в журнале')
        title = db.get(Revision, previous.revision_id).title
        return Demo(credentials, title, view(db, previous, stamp))
    run = open_run(db, StartRun(group_id=group.id, material_id=revision.material_id, revision_id=revision.id,
                                mode='repeat' if previous else 'first',
                                expected_history_version=previous.id if previous else None, request_id=uuid4()))
    return Demo(credentials, revision.title, run)


def main():
    settings = Settings()
    engine = engine_for(settings.database_url)
    try:
        with Session(engine) as db, db.begin():
            demo = prepare_demo(db)
    except ApiError as exc:
        raise SystemExit(exc.body['error']['message']) from None
    finally:
        engine.dispose()
    print(f'Адрес: {settings.public_origin.rstrip("/")}/')
    print(f'Занятие: {demo.title}')
    print(f'Код занятия: {demo.run.code}')
    print(f'Группа: {demo.credentials.group_code}')
    print(f'Фамилия: {demo.credentials.last_name}')
    print(f'Имя: {demo.credentials.first_name}')
    print(f'Код действует до: {demo.run.expires_at.astimezone(UTC):%Y-%m-%d %H:%M UTC}')


if __name__ == '__main__':
    main()
