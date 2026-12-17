from math import comb
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.grading import auto_score, valid_value
from app.materials import new_revision
from app.models import Assignment, Material, Revision, Task
from app.seed import load_pack
from app.validation import PracticeInput


def test_starter_pack_covers_the_entire_curriculum():
    from app.seed import read_pack

    pack = read_pack()
    lectures = [(item, html) for item, _, html in pack if item.kind == 'lecture']
    practices = [body for item, body, _ in pack if item.kind == 'practice']
    assert len(lectures) == len(practices) == 31
    assert {item.key for item, _ in lectures} >= {'lecture-intro', 'lecture-1-5', 'lecture-3-10'}
    for _, html in lectures:
        assert 'Чему научимся' in html and 'Типичная ошибка' in html and html.count('<details>') >= 2
        assert all(tag not in html for tag in ('<script', '<button', '<form', '<input', '${'))
    for body in practices:
        assert body.variant_size == 6 and 12 <= len({task.prompt for task in body.tasks}) <= 16
        assert body.open_task_count in (1, 2)
        manual = sum(task.kind == 'open' for task in body.tasks)
        assert comb(manual, body.open_task_count) * comb(len(body.tasks) - manual, 6 - body.open_task_count) >= 15


def test_render_keeps_course_formulas_and_sql_intact():
    from bs4 import BeautifulSoup
    from app.markup import practice_html
    from app.seed import read_pack

    for entry, bank, _ in read_pack():
        if entry.kind == 'practice':
            for task in bank.tasks:
                rendered = BeautifulSoup(practice_html(task.prompt), 'html.parser')
                assert rendered.get_text().strip() == task.prompt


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
            assert all(len(variant) == 6 and sum(points[tid] for tid in variant) == 12 for variant in variants)
            manual_ids = {t.id for t in tasks if t.kind == 'open'}
            counts = {len(set(variant) & manual_ids) for variant in variants}
            assert counts in ({1}, {2})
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
        'При A=1 и B=0 вычислите A → B (0 или 1).': '0',
    }
    done = client.post('/api/student/work/submit', json={'answers': [
        {'task_id': t['id'], 'value': answers['open'] if t['kind'] == 'open' else
            next(o['id'] for o in t['options'] if o['label'] == 'A и B равны') if t['kind'] == 'choice' else
            correct_by_prompt[t['prompt']]}
        for t in work['tasks']]}).raise_for_status().json()
    assert (done['status'], done['earned_points'], done['max_points']) == ('pending_review', None, 12)
    params = {'group_id': group['id'], 'revision_id': bank['id']}
    row = client.get('/api/teacher/reports', params=params).raise_for_status().json()['rows'][0]
    assert row['earned_points'] == 8
    # A later manual grade also counts for the same written answer in the better attempt.
    retry = [{'task_id': a['task_id'], 'value': a['value']} for a in done['answers']]
    next(a for a in retry if a['value'] == '8')['value'] = '7'
    client.post('/api/student/work/submit', json={'answers': retry}).raise_for_status()
    item = client.get('/api/teacher/review', params=params).raise_for_status().json()[0]
    grade = client.put(f"/api/teacher/review/{bank['id']}/{item['student_id']}/{item['task_id']}",
                       json={'score': 2, 'feedback': ''}).raise_for_status().json()
    assert (grade['status'], grade['earned_points'], grade['max_points']) == ('graded', 10, 12)
    assert grade['current_points'] == 8


def test_upgrade_keeps_legacy_submission_and_publishes_only_one_new_revision(client):
    engine = client.app.state.engine
    with Session(engine) as db, db.begin():
        legacy = new_revision(db, 'practice', PracticeInput.model_validate({
            'title': 'Прежний банк', 'instructions': 'Решите четыре задания', 'variant_size': 4,
            'tasks': [{'kind': 'numeric', 'prompt': f'{i} + 1', 'answer': str(i + 1), 'tolerance': '0', 'points': 2}
                      for i in range(4)],
        }), seed_key='practice-01')
        legacy.state = 'published'
        material_id, revision_id = legacy.material_id, legacy.id
    client.post('/api/teacher/login', json={'username': 'test-teacher', 'password': 'test-password'}).raise_for_status()
    client.post('/api/teacher/roster/import', files={'file': ('class.csv', b'group_code,last_name,first_name\nG,One,A\n')}).raise_for_status()
    group_id = client.get('/api/teacher/groups').json()[0]['id']
    run = client.post('/api/teacher/runs', json={'group_id': group_id, 'revision_id': revision_id,
        'material_id': material_id, 'mode': 'first', 'expected_history_version': None,
        'request_id': str(uuid4())}).raise_for_status().json()
    client.post('/api/student/login', json={'code': run['code'], 'group_code': 'G',
        'last_name': 'One', 'first_name': 'A'}).raise_for_status()
    old_work = client.post('/api/student/work/open').raise_for_status().json()
    client.post('/api/student/work/submit', json={'answers': [
        {'task_id': task['id'], 'value': str(i + 1)} for i, task in enumerate(old_work['tasks'])]}).raise_for_status()

    with Session(engine) as db, db.begin():
        assert load_pack(db) == 62
        assert load_pack(db) == 0
        versions = db.scalars(select(Revision).where(Revision.material_id == material_id)
                              .order_by(Revision.number)).all()
        assert [(v.number, v.variant_size, v.state) for v in versions] == [(1, 4, 'published'), (2, 6, 'published')]
        new_id = versions[1].id
    still_open = client.post('/api/student/work/open').raise_for_status().json()
    assert (still_open['status'], still_open['earned_points'], still_open['max_points']) == ('graded', 8, 8)
    assert still_open['tasks'] == old_work['tasks']
    client.post(f"/api/teacher/runs/{run['id']}/close").raise_for_status()
    repeat = client.post('/api/teacher/runs', json={'group_id': group_id, 'revision_id': new_id,
        'material_id': material_id, 'mode': 'repeat', 'expected_history_version': run['id'],
        'request_id': str(uuid4())}).raise_for_status().json()
    client.post('/api/student/login', json={'code': repeat['code'], 'group_code': 'G',
        'last_name': 'One', 'first_name': 'A'}).raise_for_status()
    new_work = client.post('/api/student/work/open').raise_for_status().json()
    assert (new_work['status'], new_work['earned_points'], new_work['max_points']) == ('in_progress', None, 12)
    assert len(new_work['tasks']) == 6 and new_work['lecture'] is not None
