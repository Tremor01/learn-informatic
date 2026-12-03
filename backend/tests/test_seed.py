from math import comb
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assignment, Material
from app.seed import load_pack


def test_starter_pack_has_nine_lectures_and_nine_banks():
    from app.seed import read_pack

    pack = read_pack()
    lectures = [(item, html) for item, _, html in pack if item.kind == 'lecture']
    practices = [body for item, body, _ in pack if item.kind == 'practice']
    assert len(lectures) == len(practices) == 9
    for _, html in lectures:
        assert '<h2' in html and '<details' in html
        assert all(tag not in html for tag in ('<script', '<button', '<form', '<input', '${'))
    for body in practices:
        assert comb(len({task.prompt for task in body.tasks}), body.variant_size) >= 15


def test_starter_pack_reserves_15_unique_variants_across_groups(client):
    with Session(client.app.state.engine) as db, db.begin():
        assert load_pack(db) == 18
        assert load_pack(db) == 0
        assert len(list(db.scalars(select(Material)))) == 18
    client.post('/api/teacher/login', json={'password': 'test-password'}).raise_for_status()
    roster = 'group_code,last_name,first_name\n' + ''.join(f'{i // 8 + 1},Student {i},Alice\n' for i in range(15))
    client.post('/api/teacher/roster/import', files={'file': ('groups.csv', roster.encode())}).raise_for_status()
    groups = client.get('/api/teacher/groups').json()
    practices = [r for r in client.get('/api/teacher/materials').json() if r['kind'] == 'practice']
    for practice in practices:
        for group in groups:
            client.post('/api/teacher/runs', json={'group_id': group['id'], 'material_id': practice['material_id'],
                'revision_id': practice['id'], 'mode': 'first', 'expected_history_version': None,
                'request_id': str(uuid4())}).raise_for_status()
        with Session(client.app.state.engine) as db:
            variants = list(db.scalars(select(Assignment.task_ids).where(Assignment.revision_id == practice['id'])))
        assert len(variants) == len({tuple(sorted(tasks)) for tasks in variants}) == 15
