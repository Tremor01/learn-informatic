from math import comb
from pathlib import Path
from typing import Annotated

from pydantic import Field, TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import engine_for, lock
from .materials import new_revision
from .models import Material
from .settings import Settings
from .validation import InputModel, Kind, LectureInput, PracticeInput

SEED = Path(__file__).resolve().parents[1] / 'seed'


class SeedItem(InputModel):
    key: str
    kind: Kind
    title: str
    file: str
    source: str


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
    return pack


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
