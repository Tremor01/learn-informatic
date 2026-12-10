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


class SeedItem(InputModel):
    key: str
    kind: Kind
    title: str
    file: str
    source: str


class CourseTopic(InputModel):
    code: str
    title: str
    sections: Annotated[list[tuple[str, str]], Field(min_length=3)]
    example: tuple[str, str]
    numeric: list[tuple[str, str]] = []
    short: list[tuple[str, str]] = []
    choice: list[tuple[str, str, str, str]] = []
    open: Annotated[list[tuple[str, str]], Field(min_length=1)]


def read_curriculum():
    path = SEED / 'curriculum.json'
    topics = TypeAdapter(list[CourseTopic]).validate_json(path.read_bytes())
    expected = ['intro', *(f'1-{i}' for i in range(5, 10)), *(f'2-{i}' for i in range(1, 7)),
                *(f'3-{i}' for i in range(1, 11))]
    if [topic.code for topic in topics] != expected:
        raise ValueError('Нарушена последовательность тем учебной программы')
    for topic in topics:
        title = topic.title
        question, answer = map(escape, topic.example)
        html = ''.join(f'<section><h2>{escape(heading)}</h2><p>{escape(text)}</p></section>'
                       for heading, text in topic.sections)
        html += f'<details><summary>{question}</summary><p>{answer}</p></details>'
        tasks = [dict(kind='open', prompt=q, rubric=a, points=2) for q, a in topic.open]
        tasks += [dict(kind='numeric', prompt=q, answer=a, tolerance='0', points=2) for q, a in topic.numeric]
        tasks += [dict(kind='short', prompt=q, accepted=[a], points=2) for q, a in topic.short]
        for q, a, b, c in topic.choice:
            offset = len(tasks) % 3
            labels = (a, b, c)
            options = [dict(id=str(i), label=text) for i, text in enumerate(labels[offset:] + labels[:offset], 1)]
            tasks.append(dict(kind='choice', prompt=q, options=options,
                              correct_option_id=str((-offset) % 3 + 1), points=2))
        practice = PracticeInput.model_validate(dict(title=f'{title} — практика', variant_size=4, tasks=tasks,
            instructions='Ответьте на четыре задания. За каждое — до 2 баллов, всего 8. '
                         'В открытом ответе объясните ход решения; используйте только учебные данные.'))
        if len({task.prompt for task in practice.tasks}) != len(tasks) or comb(len(tasks), 4) < 15:
            raise ValueError(f'Недостаточно разных вариантов для темы {topic.code}')
        for kind, body, content in [('lecture', LectureInput(title=title), html), ('practice', practice, None)]:
            yield SeedItem(key=f'{kind}-{topic.code}', kind=kind, title=body.title, file=path.name,
                           source='ОУД.Б.8 Информатика, тематический план'), body, content


def read_pack():
    manifest = TypeAdapter(Annotated[list[SeedItem], Field(min_length=18, max_length=18)])
    entries = manifest.validate_json((SEED / 'manifest.json').read_bytes())
    expected = {f'{kind}-{i:02}' for kind in ('lecture', 'practice') for i in range(1, 10)}
    if {entry.key for entry in entries} != expected:
        raise ValueError('Ожидаются девять лекций и девять практических')
    pack = []
    for entry in entries:
        path = (SEED / entry.file).resolve()
        if not path.is_relative_to(SEED):
            raise ValueError('Материал вне каталога seed')
        raw = path.read_bytes()
        if not raw or len(raw) > 1024 * 1024:
            raise ValueError(f'Некорректный размер: {entry.file}')
        if entry.kind == 'lecture':
            pack.append((entry, LectureInput(title=entry.title), raw.decode('utf-8-sig')))
        else:
            body = PracticeInput.model_validate_json(raw)
            if body.material_id is not None or entry.title != body.title or (
                comb(len({task.prompt for task in body.tasks}), body.variant_size) < 15
            ):
                raise ValueError(f'Некорректный стартовый банк: {entry.file}')
            pack.append((entry, body, None))
    return pack + list(read_curriculum())


def load_pack(db):
    pack = read_pack()
    lock(db, 70421503)
    existing = set(db.scalars(select(Material.seed_key).where(Material.seed_key.is_not(None))))
    count = 0
    for entry, payload, html in pack:
        if entry.key not in existing:
            revision = new_revision(db, entry.kind, payload, html, seed_key=entry.key)
            revision.state = 'published'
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
        print(f'Добавлено стартовых материалов: {added}')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
