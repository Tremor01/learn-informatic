from itertools import combinations, islice
from math import comb

from sqlalchemy import select

from .errors import ApiError
from .models import Assignment, Task


def reserve_assignments(db, revision, student_ids):
    assigned = list(db.scalars(select(Assignment).where(Assignment.revision_id == revision.id)))
    known = {item.student_id for item in assigned}
    pending = sorted(set(student_ids) - known)
    if not pending:
        return
    ids = list(db.scalars(select(Task.id).where(Task.revision_id == revision.id).order_by(Task.id)))
    used = {tuple(item.task_ids) for item in assigned}
    size = revision.variant_size
    available = comb(len(ids), size) - len(used)
    if available < len(pending):
        raise ApiError(409, 'BANK_CAPACITY', 'Не хватает уникальных вариантов',
                       {'available': available, 'needed': len(pending)})
    free = (ids for ids in combinations(ids, size) if ids not in used)
    for student_id, variant in zip(pending, islice(free, len(pending)), strict=True):
        db.add(Assignment(revision_id=revision.id, student_id=student_id, task_ids=list(variant),
                          signature=','.join(map(str, variant))))
