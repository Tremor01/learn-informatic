from html import escape
from math import comb
from pathlib import Path
from typing import Annotated

from pydantic import Field, TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import engine_for, lock
from .materials import new_revision
from .models import Material, PracticeLecture
from .settings import Settings
from .validation import InputModel, Kind, LectureInput, PracticeInput

SEED = Path(__file__).resolve().parents[1] / 'seed'
COURSE_RELEASE = 2


class SeedItem(InputModel):
    key: str
    kind: Kind
    title: str
    file: str
    source: str


class TaskSource(InputModel):
    numeric: list[tuple[str, str]] = []
    short: list[tuple[str, str]] = []
    choice: list[tuple[str, str, str, str]] = []
    open: list[tuple[str, str]] = []


class CourseTopic(TaskSource):
    code: str
    title: str
    sections: Annotated[list[tuple[str, str]], Field(min_length=3)]
    example: tuple[str, str]


class CourseUpdate(TaskSource):
    code: str
    goal: str
    sections: Annotated[list[tuple[str, str]], Field(min_length=3)]
    pitfalls: str
    checks: Annotated[list[tuple[str, str]], Field(min_length=2)]
    open_task_count: Annotated[int, Field(ge=1, le=2)]
    code_example: str | None = None


def lesson_html(update, original_example=None):
    def text(value):
        return escape(value).replace('\n', '<br>')

    sections = [('Чему научимся', update.goal), *update.sections]
    blocks = [f'<section><h2>{escape(heading)}</h2><p>{text(content)}</p></section>' for heading, content in sections]
    if update.code_example:
        blocks.append(f'<section><h2>Пример кода</h2><pre><code>{escape(update.code_example)}</code></pre></section>')
    blocks.append(f'<section><h2>Типичная ошибка</h2><p>{text(update.pitfalls)}</p></section>')
    checks = [*update.checks, original_example] if original_example and original_example not in update.checks else update.checks
    answers = (f'<details><summary>{escape(question)}</summary><p>{text(answer)}</p></details>'
               for question, answer in checks)
    return ''.join(blocks) + '<section><h2>Проверьте себя</h2>' + ''.join(answers) + '</section>'


def tasks_from(source, offset=0):
    tasks = [dict(kind='open', prompt=q, rubric=a, points=2) for q, a in source.open]
    tasks += [dict(kind='numeric', prompt=q, answer=a, tolerance='0', points=2) for q, a in source.numeric]
    tasks += [dict(kind='short', prompt=q, accepted=[a], points=2) for q, a in source.short]
    for q, *labels in source.choice:
        shift = (offset + len(tasks)) % 3
        options = [dict(id=str(i), label=text) for i, text in enumerate(labels[shift:] + labels[:shift], 1)]
        tasks.append(dict(kind='choice', prompt=q, options=options, correct_option_id=str((-shift) % 3 + 1), points=2))
    return tasks


def expanded_practice(title, tasks, update):
    body = PracticeInput.model_validate(dict(title=title, variant_size=6, open_task_count=update.open_task_count,
        tasks=[*tasks, *tasks_from(update, offset=len(tasks))],
        instructions=f'Ответьте на шесть заданий. За каждое — до 2 баллов, всего 12. '
                     f'Заданий с ручной проверкой: {update.open_task_count}. '
                     'В открытом ответе объясните ход решения; используйте только учебные данные.'))
    manual = sum(task.kind == 'open' for task in body.tasks)
    capacity = comb(manual, update.open_task_count) * comb(len(body.tasks) - manual, 6 - update.open_task_count)
    if len({task.prompt for task in body.tasks}) != len(body.tasks) or not 12 <= len(body.tasks) <= 16 or capacity < 15:
        raise ValueError(f'Некорректный банк из обновлённого курса: {update.code}')
    return body


def read_curriculum(updates):
    path = SEED / 'curriculum.json'
    topics = TypeAdapter(list[CourseTopic]).validate_json(path.read_bytes())
    expected = ['intro', *(f'1-{i}' for i in range(5, 10)), *(f'2-{i}' for i in range(1, 7)),
                *(f'3-{i}' for i in range(1, 11))]
    if [topic.code for topic in topics] != expected:
        raise ValueError('Нарушена последовательность тем учебной программы')
    for topic in topics:
        title = topic.title
        update = updates.pop(topic.code)
        html = lesson_html(update, topic.example)
        practice = expanded_practice(f'{title} — практика', tasks_from(topic), update)
        for kind, body, content in [('lecture', LectureInput(title=title), html), ('practice', practice, None)]:
            yield SeedItem(key=f'{kind}-{topic.code}', kind=kind, title=body.title, file=path.name,
                           source='ОУД.Б.8 Информатика, тематический план'), body, content


def read_pack():
    changes = [topic for section in ('foundations', 'tools', 'modeling') for topic in
               TypeAdapter(list[CourseUpdate]).validate_json((SEED / 'course_updates' / f'{section}.json').read_bytes())]
    updates = {topic.code: topic for topic in changes}
    if len(updates) != len(changes):
        raise ValueError('Повторяются темы обновлённого курса')
    manifest = TypeAdapter(Annotated[list[SeedItem], Field(min_length=18, max_length=18)])
    entries = manifest.validate_json((SEED / 'manifest.json').read_bytes())
    expected = {f'{kind}-{i:02}' for kind in ('lecture', 'practice') for i in range(1, 10)}
    if {entry.key for entry in entries} != expected:
        raise ValueError('Ожидаются девять лекций и девять практических')
    pack, used = [], set()
    for entry in entries:
        topic_code = entry.key.split('-', 1)[1]
        update = updates[topic_code]
        used.add(topic_code)
        path = (SEED / entry.file).resolve()
        if not path.is_relative_to(SEED):
            raise ValueError('Материал вне каталога seed')
        raw = path.read_bytes()
        if not raw or len(raw) > 1024 * 1024:
            raise ValueError(f'Некорректный размер: {entry.file}')
        if entry.kind == 'lecture':
            pack.append((entry, LectureInput(title=entry.title), lesson_html(update)))
        else:
            body = PracticeInput.model_validate_json(raw)
            if body.material_id is not None or entry.title != body.title or (
                comb(len({task.prompt for task in body.tasks}), body.variant_size) < 15
            ):
                raise ValueError(f'Некорректный стартовый банк: {entry.file}')
            pack.append((entry, expanded_practice(body.title, body.tasks, update), None))
    for code in used:
        del updates[code]
    pack.extend(read_curriculum(updates))
    if updates:
        raise ValueError('В обновлённом курсе обнаружены темы вне программы')
    return pack


def load_pack(db):
    pack = read_pack()
    lock(db, 70421503)
    existing = {item.seed_key: item for item in db.scalars(select(Material).where(Material.seed_key.is_not(None)))}
    count = 0
    for entry, payload, html in pack:
        material = existing.get(entry.key)
        if material is not None and (material.seed_release or 0) >= COURSE_RELEASE:
            continue
        if material is not None:
            payload = payload.model_copy(update={'material_id': material.id})
        revision = new_revision(db, entry.kind, payload, html, seed_key=entry.key)
        revision.state = 'published'
        db.get(Material, revision.material_id).seed_release = COURSE_RELEASE
        count += 1
    materials = dict(db.execute(select(Material.seed_key, Material.id).where(Material.seed_key.is_not(None))).tuples().all())
    configured = set(db.scalars(select(PracticeLecture.practice_id)))
    for item, _, _ in pack:
        if item.kind == 'practice' and (practice_id := materials[item.key]) not in configured:
            lecture_id = materials[item.key.replace('practice-', 'lecture-', 1)]
            db.add(PracticeLecture(practice_id=practice_id, lecture_id=lecture_id))
    return count


def main():
    engine = engine_for(Settings().database_url)
    try:
        with Session(engine) as db, db.begin():
            added = load_pack(db)
        print(f'Опубликовано редакций учебного курса: {added}')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
