from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import now
from app.models import Group, Material, Run, Student


@pytest.mark.parametrize('client', [{'auto_create_demo_student': True}], indirect=True)
def test_startup_creates_demo_and_teacher_can_get_its_code(client):
    client.post('/api/teacher/login', json={'username': 'test-teacher', 'password': 'test-password'}).raise_for_status()
    groups = client.get('/api/teacher/groups').raise_for_status().json()
    group = next(group for group in groups if group['code'] == 'DEMO-PREVIEW')
    planning = client.get(f"/api/teacher/groups/{group['id']}/planning").raise_for_status().json()
    demo = next(item for item in planning if item['title'] == 'Демо: знакомство с практической')
    assert demo['status'] == 'active'
    assert client.post('/api/student/login', json={'group_code': group['code'], 'last_name': 'Иванов',
        'first_name': 'Иван', 'code': demo['active']['code']}).status_code == 200


def test_demo_creates_a_reusable_student_with_a_working_code(client):
    from app.demo_student import prepare_demo

    engine = client.app.state.engine
    with Session(engine) as db, db.begin():
        first = prepare_demo(db)
    with Session(engine) as db, db.begin():
        assert prepare_demo(db) == first
        for model in (Group, Student, Run):
            assert db.scalar(select(func.count()).select_from(model)) == 1
        assert db.scalar(select(func.count()).select_from(Material)) == 2
    assert client.post('/api/student/login', json={**first.credentials.model_dump(),
                                                  'code': first.run.code}).status_code == 200
    work = client.post('/api/student/work/open').raise_for_status().json()
    assert work['kind'] == 'practice' and work['max_points'] == 8 and len(work['tasks']) == 4
    assert work['lecture']['title'] == 'Демо: данные и компьютер'
    with Session(engine) as db, db.begin():
        run = db.get(Run, first.run.id)
        run.expires_at = now(db) - timedelta(seconds=1)
        run.opened_at = run.expires_at - timedelta(hours=2)
    with Session(engine) as db, db.begin():
        reopened = prepare_demo(db)
    assert reopened.run.code != first.run.code
    client.post('/api/student/login', json={**reopened.credentials.model_dump(),
        'code': reopened.run.code}).raise_for_status()
    resumed = client.post('/api/student/work/open').raise_for_status().json()
    assert resumed['started_at'] == work['started_at'] and resumed['tasks'] == work['tasks']
