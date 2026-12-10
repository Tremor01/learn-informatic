from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Material
from app.seed import load_pack


def test_one_code_serves_a_linked_lecture_and_practice_until_closing(client):
    with Session(client.app.state.engine) as db, db.begin():
        load_pack(db)
    client.post('/api/teacher/login', json={'username': 'test-teacher', 'password': 'test-password'}).raise_for_status()
    client.post('/api/teacher/roster/import', files={'file': ('group.csv', b'group_code,last_name,first_name\nG,One,A\n')}).raise_for_status()
    group_id = client.get('/api/teacher/groups').json()[0]['id']
    with Session(client.app.state.engine) as db:
        ids = dict(db.execute(select(Material.seed_key, Material.id)).tuples().all())
    plan = client.get(f'/api/teacher/groups/{group_id}/planning').raise_for_status().json()
    practice = next(row for row in plan if row['material_id'] == ids['practice-1-5'])
    assert practice['lecture_title'] == 'Комбинаторика, множества и логика'
    assert next(row for row in plan if row['material_id'] == ids['lecture-1-5'])['is_paired_lecture']
    run = client.post('/api/teacher/runs', json={'group_id': group_id, 'material_id': practice['material_id'],
        'revision_id': practice['revisions'][0]['id'], 'mode': 'first', 'expected_history_version': None,
        'request_id': str(uuid4())}).raise_for_status().json()
    client.post('/api/student/login', json={'group_code': 'G', 'last_name': 'One', 'first_name': 'A',
        'code': run['code']}).raise_for_status()
    work = client.post('/api/student/work/open').raise_for_status().json()
    assert work['kind'] == 'practice' and len(work['tasks']) == 4
    assert work['lecture']['read_at'] is None
    assert 'По закону де Моргана' in work['lecture']['lecture_html']
    # Changing the catalogue while the session is active does not alter what students see.
    link_url = f"/api/teacher/materials/{practice['material_id']}/lecture"
    assert client.put(link_url, json={'lecture_material_id': None}).status_code == 204
    with Session(client.app.state.engine) as db, db.begin():
        assert load_pack(db) == 0
    catalog = client.get('/api/teacher/materials').json()
    assert next(row for row in catalog if row['id'] == practice['revisions'][0]['id'])['lecture_material_id'] is None
    assignment = {'answers': [{'task_id': work['tasks'][0]['id'], 'value': 'Черновик'}]}
    client.put('/api/student/work/draft', json=assignment).raise_for_status()
    marked = client.post('/api/student/work/read').raise_for_status().json()
    assert marked['lecture']['read_at'] and 'По закону де Моргана' in marked['lecture']['lecture_html']
    assert marked['answers'][0]['value'] == 'Черновик'
    report = client.get('/api/teacher/reports', params={'group_id': group_id,
        'revision_id': marked['lecture']['revision_id']}).raise_for_status().json()
    assert report['rows'][0]['status'] == 'read'
    client.post(f"/api/teacher/runs/{run['id']}/close").raise_for_status()
    assert client.post('/api/student/work/open').status_code == 403
