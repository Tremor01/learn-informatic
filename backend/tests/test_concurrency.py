from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.classrooms import open_run
from app.db import now
from app.errors import ApiError
from app.models import Assignment, Run
from app.validation import StartRun


def test_parallel_openings_share_capacity_and_expired_run_can_repeat(client, postgres_url):
    if not postgres_url:
        pytest.skip('advisory locks and concurrent connections require PostgreSQL')
    client.post('/api/teacher/login', json={'username': 'test-teacher', 'password': 'test-password'}).raise_for_status()
    roster = b'group_code,last_name,first_name\n01,One,Student\n02,Two,Student\n03,Three,Student\n'
    client.post('/api/teacher/roster/import', files={'file': ('roster.csv', roster)}).raise_for_status()
    first, second, third = client.get('/api/teacher/groups').json()
    revision = client.post('/api/teacher/materials/practices', json={
        'title': 'Two variants', 'instructions': 'Answer', 'variant_size': 1,
        'tasks': [{'kind': 'short', 'prompt': answer, 'points': 2, 'accepted': [answer]} for answer in ['a', 'b']],
    }).json()
    client.post(f"/api/teacher/revisions/{revision['id']}/publish").raise_for_status()
    engine = client.app.state.engine
    gate = Barrier(3)

    def body(group):
        return dict(group_id=group['id'], revision_id=revision['id'], material_id=revision['material_id'],
                    mode='first', expected_history_version=None, request_id=str(uuid4()))

    def launch(group):
        gate.wait(timeout=10)
        try:
            with Session(engine) as db, db.begin():
                return open_run(db, StartRun.model_validate(body(group)))
        except ApiError as error:
            return error.body['error']['code']

    with ThreadPoolExecutor(max_workers=3) as executor:
        outcomes = list(executor.map(launch, [first, first, second]))
    assert outcomes.count('RUN_ACTIVE') == 1
    opened = next(item for item in outcomes if item != 'RUN_ACTIVE' and item.group_id == first['id'])
    with Session(engine) as db, db.begin():
        assert len({tuple(a) for a in db.scalars(select(Assignment.task_ids))}) == 2
        assert len(list(db.scalars(select(Run)))) == 2
        run = db.get(Run, opened.id)
        run.expires_at = now(db) - timedelta(seconds=1)
        run.opened_at = run.expires_at - timedelta(hours=2)
    r = client.post('/api/teacher/runs', json=body(third))
    assert r.status_code == 409 and r.json()['error']['code'] == 'BANK_CAPACITY'
    r = client.post('/api/teacher/runs', json={**body(first), 'mode': 'repeat', 'expected_history_version': opened.id})
    assert r.status_code == 200 and r.json()['code'] != opened.code
