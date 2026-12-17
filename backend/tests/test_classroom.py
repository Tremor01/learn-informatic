from uuid import uuid4

def test_teacher_requires_configured_username_and_password(client):
    endpoint = '/api/teacher/login'
    for data in ({'username': 'teacher', 'password': 'test-password'},
                 {'username': 'test-teacher', 'password': 'wrong-password'}):
        response = client.post(endpoint, json=data)
        assert response.status_code == 401
        assert response.json()['error']['code'] == 'LOGIN_REJECTED'
        assert client.get('/api/teacher/me').status_code == 401
    assert client.post(endpoint, json={'password': 'test-password'}).status_code == 422
    assert client.post(endpoint, json={'username': 'test-teacher', 'password': 'test-password'}).status_code == 204


def test_classroom_flow(client):
    def exercise():
        assert client.get('/api/health').json() == {'status': 'ok'}
        assert client.post('/api/teacher/login', json={'username': 'test-teacher', 'password': 'test-password'}).is_success
        csv = b'group_code,last_name,first_name\n101,One,A\n101,Two,B\n102,Three,C\n'
        url = '/api/teacher/roster/import'
        assert client.post(url, files={'file': ('list.csv', csv)}).json()['inserted'] == 3
        assert client.post(url, files={'file': ('list.csv', csv)}).json()['skipped'] == 3
        groups = client.get('/api/teacher/groups').json()
        revision = client.post('/api/teacher/materials/practices', json={
            'title': 'Mixed', 'instructions': 'Answer', 'variant_size': 2,
            'tasks': [{'kind': 'numeric', 'prompt': '1 + 1', 'points': 2, 'answer': '2', 'tolerance': '0'},
                      {'kind': 'open', 'prompt': 'Explain', 'points': 3, 'rubric': 'Explain reasoning'},
                      {'kind': 'short', 'prompt': 'Say yes', 'points': 2, 'accepted': ['yes']}],
        }).json()
        assert client.post(f"/api/teacher/revisions/{revision['id']}/publish").is_success
        url = '/api/teacher/runs'
        first = dict(group_id=groups[0]['id'], revision_id=revision['id'], material_id=revision['material_id'],
                     mode='first', expected_history_version=None, request_id=str(uuid4()))
        run = client.post(url, json=first).json()
        login = dict(code=run['code'], group_code='101', first_name='a', last_name='one')
        assert client.post('/api/student/login', json={**login, 'last_name': 'oen'}).status_code == 401
        assert client.post('/api/student/login', json=login).is_success
        work = client.post('/api/student/work/open').json()
        tasks = work['tasks']
        assert len(tasks) == 2 and 'rubric' not in str(tasks) and 'grading_key' not in str(tasks)
        values = {'numeric': '2', 'open': 'Reason', 'short': 'yes'}
        answers = {'answers': [{'task_id': t['id'], 'value': values[t['kind']]} for t in tasks]}
        assert client.put('/api/student/work/draft', json=answers).is_success
        assert client.post(f"{url}/{run['id']}/close").is_success
        assert client.post('/api/student/work/submit', json=answers).status_code == 403
        planning = f"/api/teacher/groups/{groups[0]['id']}/planning"
        assert client.get(planning).json()[0]['status'] == 'held'
        assert client.get(f"/api/teacher/groups/{groups[1]['id']}/planning").json()[0]['status'] == 'never'
        repeat = {**first, 'mode': 'repeat', 'expected_history_version': run['id'], 'request_id': str(uuid4())}
        again = client.post(url, json=repeat).json()
        assert again['code'] != run['code']
        assert client.post('/api/student/login', json={**login, 'code': again['code']}).is_success
        stale = client.put('/api/student/work/draft', json=answers, headers={
            'X-Classroom-Context': f"{run['id']}:{work_student_id(client)}",
        })
        assert stale.status_code == 409 and stale.json()['error']['code'] == 'SESSION_CHANGED'
        assert client.post('/api/student/work/open').json()['answers'][0]['value'] == answers['answers'][0]['value']
        assert client.post('/api/student/work/submit', json=answers).json()['status'] == 'pending_review'
        query = {'group_id': groups[0]['id'], 'revision_id': revision['id']}
        item = client.get('/api/teacher/review', params=query).json()[0]
        grade = f"/api/teacher/review/{revision['id']}/{item['student_id']}/{item['task_id']}"
        assert client.put(grade, json={'score': 3, 'feedback': 'OK'}).is_success
        answers['answers'][0]['value'] = '0'
        retry = client.post('/api/student/work/submit', json=answers)
        assert retry.is_success
        assert retry.json()['earned_points'] == 5
        assert retry.json()['answers'][1]['feedback'] == 'OK'
        assert client.put('/api/student/work/draft', json=answers).status_code == 409
        answers['answers'][1]['value'] = 'Changed'
        assert client.post('/api/student/work/submit', json=answers).json()['status'] == 'pending_review'
        assert client.put(grade, json={'score': 3, 'feedback': '', 'expected_value': 'Reason'}).status_code == 409
        journal = client.get('/api/teacher/journal', params={'group_id': groups[0]['id']}).json()
        assert journal[0]['rows'][0]['earned_points'] == 5
        assert journal[0]['rows'][0]['current_points'] == 0
        assert client.post(f"{url}/{again['id']}/close").is_success
        assert client.post(url, json=repeat).json()['id'] == again['id']
        assert client.post(url, json={**repeat, 'request_id': str(uuid4())}).status_code == 409
        item = client.get('/api/teacher/review', params=query).json()[0]
        assert item['value'] == 'Changed'
        assert client.put(f"/api/teacher/review/{revision['id']}/{item['student_id']}/{item['task_id']}",
                          json={'score': 3, 'feedback': ''}).is_success
        rows = client.get('/api/teacher/reports', params=query).json()['rows']
        assert [(r['status'], r['earned_points']) for r in rows] == [('graded', 5), ('not_started', None)]
    exercise()


def work_student_id(client):
    return client.get('/api/student/me').json()['student_id']


def test_lecture_upload_and_revision(client):
    assert client.post('/api/teacher/login', json={'username': 'test-teacher', 'password': 'test-password'}).is_success
    file = {'file': ('lesson.html', b'<h2>Topic</h2><p onclick="bad()">Text</p><script>hidden</script>')}
    route = '/api/teacher/materials/lectures'
    result = client.post(route, data={'title': 'First'}, files=file)
    assert result.status_code == 200, result.json()
    first = result.json()
    result = client.post(route, data={'title': 'Second', 'material_id': str(first['material_id'])}, files=file)
    assert result.status_code == 200, result.json()
    assert result.json()['number'] == 2


def test_markdown_lecture_preserves_code_and_sanitizes_html(client):
    from sqlalchemy.orm import Session
    from app.models import Revision

    client.post('/api/teacher/login', json={'username': 'test-teacher', 'password': 'test-password'}).raise_for_status()
    source = b'## Example\n\n**Check** `x < y`\n\n<script>bad()</script>\n\n| A | B |\n|---|---|\n|1|2|'
    rev = client.post('/api/teacher/materials/lectures', data={'title': 'Markdown'},
                      files={'file': ('lesson.md', source)}).raise_for_status().json()
    with Session(client.app.state.engine) as db:
        html = db.get(Revision, rev['id']).lecture_html
        assert '<h2>Example</h2>' in html and '<strong>Check</strong>' in html
        assert '<code>x &lt; y</code>' in html and '<table>' in html and 'bad()' not in html
