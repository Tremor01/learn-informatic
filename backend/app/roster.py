import csv
import unicodedata
from io import StringIO

from fastapi import APIRouter, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .auth import require_teacher
from .db import DB, lock
from .errors import ApiError, invalid_fields, missing
from .models import Group, Student
from .validation import GroupView, ImportView, RosterRow, StudentName, StudentView

router = APIRouter(prefix='/api/teacher', tags=['roster'])
MAX_UPLOAD = 1024 * 1024
HEADER = ['group_code', 'last_name', 'first_name']


def key(value: str, *, name=False) -> str:
    value = ' '.join(unicodedata.normalize('NFKC', value).split()).casefold()
    return value.replace('ё', 'е') if name else value


def display_name(student: Student) -> str:
    return f'{student.last_name} {student.first_name}'


def upload_text(file: UploadFile) -> str:
    raw = file.file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise ApiError(413, 'FILE_TOO_LARGE', 'Файл больше 1 МиБ')
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ApiError(422, 'BAD_ENCODING', 'Сохраните файл в UTF-8') from None


def parse_roster(text):
    reader = csv.DictReader(StringIO(text, newline=''), strict=True)
    rows, errors = [], []
    try:
        if reader.fieldnames != HEADER:
            raise ApiError(422, 'CSV_HEADER', 'Нужны колонки group_code,last_name,first_name')
        for row in reader:
            if None in row or any('\x00' in v for v in row.values() if isinstance(v, str)):
                errors.append({'line': reader.line_num, 'path': [], 'code': 'invalid_cells'})
                continue
            try:
                rows.append((reader.line_num, RosterRow.model_validate(row)))
            except ValidationError as exc:
                errors.extend({**err, 'line': reader.line_num} for err in invalid_fields(exc))
    except csv.Error:
        errors.append({'line': reader.line_num, 'path': [], 'code': 'invalid_csv'})
    if errors:
        raise ApiError(422, 'VALIDATION_ERROR', 'Исправьте ошибки CSV', {'fields': errors})
    return rows


@router.post('/roster/import', response_model=ImportView)
def import_roster(file: UploadFile, request: Request, db: DB):
    duplicate_lines = []
    with db.begin():
        require_teacher(db, request)
        rows = parse_roster(upload_text(file))
        lock(db, 70421502)
        for line, row in rows:
            group_key = key(row.group_code)
            group = db.scalar(select(Group).where(Group.code_key == group_key))
            if group is None:
                group = Group(code=row.group_code, code_key=group_key)
                db.add(group)
                db.flush()
            first, last = key(row.first_name, name=True), key(row.last_name, name=True)
            exists = db.scalar(select(Student.id).where(Student.group_id == group.id,
                                                       Student.first_key == first, Student.last_key == last))
            if exists:
                duplicate_lines.append(line)
            else:
                db.add(Student(group_id=group.id, first_name=row.first_name, last_name=row.last_name,
                               first_key=first, last_key=last))
    return ImportView(inserted=len(rows) - len(duplicate_lines), skipped=len(duplicate_lines),
                      duplicate_lines=duplicate_lines)


@router.get('/groups', response_model=list[GroupView])
def groups(request: Request, db: DB):
    require_teacher(db, request)
    return db.scalars(select(Group).order_by(Group.code_key)).all()


@router.get('/groups/{group_id}/students', response_model=list[StudentView])
def students(group_id: int, request: Request, db: DB):
    require_teacher(db, request)
    if db.get(Group, group_id) is None:
        raise missing()
    return db.scalars(select(Student).where(Student.group_id == group_id)
                      .order_by(Student.last_key, Student.first_key, Student.id)).all()


@router.patch('/students/{student_id}', response_model=StudentView)
def edit_student(student_id: int, body: StudentName, request: Request, db: DB):
    try:
        with db.begin():
            require_teacher(db, request)
            lock(db, 70421502)
            student = db.get(Student, student_id)
            if student is None:
                raise missing()
            student.first_name, student.last_name = body.first_name, body.last_name
            student.first_key, student.last_key = key(body.first_name, name=True), key(body.last_name, name=True)
    except IntegrityError:
        raise ApiError(409, 'NAME_CONFLICT', 'В группе уже есть ученик с таким именем') from None
    return student
