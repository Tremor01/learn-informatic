from math import comb
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.grading import auto_score, valid_value
from app.models import Assignment, Material, Task
from app.seed import load_pack


def test_starter_pack_covers_the_entire_curriculum():
    from app.seed import read_pack

    pack = read_pack()
    lectures = [(item, html) for item, _, html in pack if item.kind == 'lecture']
    practices = [body for item, body, _ in pack if item.kind == 'practice']
    assert len(lectures) == len(practices) == 31
    assert {item.key for item, _ in lectures} >= {'lecture-intro', 'lecture-1-5', 'lecture-3-10'}
    for _, html in lectures:
        assert '<h2' in html and '<details' in html
        assert all(tag not in html for tag in ('<script', '<button', '<form', '<input', '${'))
    for body in practices:
        assert comb(len({task.prompt for task in body.tasks}), body.variant_size) >= 15


def test_starter_pack_reserves_15_unique_variants_across_groups(client):
    with Session(client.app.state.engine) as db, db.begin():
        assert load_pack(db) == 62
        assert load_pack(db) == 0
        assert len(list(db.scalars(select(Material)))) == 62
    client.post('/api/teacher/login', json={'username': 'test-teacher', 'password': 'test-password'}).raise_for_status()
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
        with Session(client.app.state.engine) as db:
            tasks = list(db.scalars(select(Task).where(Task.revision_id == practice['id'])))
            assert {task.points for task in tasks} == {2}
            points = {task.id: task.points for task in tasks}
            assert all(sum(points[tid] for tid in variant) == 8 for variant in variants)
            for task in tasks:
                if task.kind == 'open':
                    assert task.rubric and auto_score(task, 'Обоснование') is None
                    continue
                if task.kind == 'choice':
                    correct = [task.grading_key['correct_option_id']]
                    wrong = next(option['id'] for option in task.options if option['id'] not in correct)
                elif task.kind == 'numeric':
                    answer = task.grading_key['answer']
                    correct = [answer, answer.replace('.', ',')]
                    wrong = str(Decimal(answer.replace(',', '.')) + 1)
                else:
                    correct = task.grading_key['accepted']
                    wrong = 'Заведомо неверный ответ'
                assert valid_value(task, wrong) and auto_score(task, wrong) == 0, task.prompt
                for answer in correct:
                    assert valid_value(task, answer) and auto_score(task, answer) == 2, task.prompt


def test_new_bank_counts_correct_wrong_and_manual_answers_in_report(client):
    with Session(client.app.state.engine) as db, db.begin():
        load_pack(db)
    client.post('/api/teacher/login', json={'username': 'test-teacher', 'password': 'test-password'}).raise_for_status()
    client.post('/api/teacher/roster/import', files={'file': ('class.csv', b'group_code,last_name,first_name\nG,One,A\n')}).raise_for_status()
    group = client.get('/api/teacher/groups').json()[0]
    bank = next(m for m in client.get('/api/teacher/materials').json()
                if m['title'] == 'Комбинаторика, множества и логика — практика')
    run = client.post('/api/teacher/runs', json={'group_id': group['id'], 'revision_id': bank['id'],
        'material_id': bank['material_id'], 'mode': 'first', 'expected_history_version': None,
        'request_id': str(uuid4())}).raise_for_status().json()
    client.post('/api/student/login', json={'code': run['code'], 'group_code': 'G',
        'last_name': 'One', 'first_name': 'A'}).raise_for_status()
    work = client.post('/api/student/work/open').raise_for_status().json()
    answers = {'open': '(C и D) или R; при C=0 и R=0 доступ закрыт.'}
    correct_by_prompt = {
        'Сколько строк у полной таблицы истинности для 3 переменных?': '8',
        'Из 4 сотрудников выбирают двоих без учёта порядка. Сколько пар?': '6',
        'В A 9 элементов, в B 7, в пересечении 3. Сколько в объединении?': '14',  # deliberately wrong: 13
    }
    done = client.post('/api/student/work/submit', json={'answers': [
        {'task_id': t['id'], 'value': answers['open'] if t['kind'] == 'open' else correct_by_prompt[t['prompt']]}
        for t in work['tasks']]}).raise_for_status().json()
    assert (done['status'], done['earned_points'], done['max_points']) == ('pending_review', None, 8)
    params = {'group_id': group['id'], 'revision_id': bank['id']}
    row = client.get('/api/teacher/reports', params=params).raise_for_status().json()['rows'][0]
    assert row['earned_points'] == 4
    item = client.get('/api/teacher/review', params=params).raise_for_status().json()[0]
    grade = client.put(f"/api/teacher/review/{bank['id']}/{item['student_id']}/{item['task_id']}",
                       json={'score': 2, 'feedback': ''}).raise_for_status().json()
    assert (grade['status'], grade['earned_points'], grade['max_points']) == ('graded', 6, 8)
