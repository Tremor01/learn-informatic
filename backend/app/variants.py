from itertools import chain, combinations, islice
from math import comb, lcm

from sqlalchemy import select

from .errors import ApiError
from .models import Assignment, Task


def balanced_sets(automatic, manual, auto_count, open_count):
    # Rotate through the bank first so neighbouring students don't all start with the same core tasks.
    def window(ids, begin, count):
        return [ids[(begin + offset) % len(ids)] for offset in range(count)]

    staggered = (tuple(sorted(window(automatic, n, auto_count) + window(manual, n, open_count)))
                 for n in range(lcm(max(1, len(automatic)), max(1, len(manual)))))
    exhaustive = (tuple(sorted(auto + written)) for auto in combinations(automatic, auto_count)
                  for written in combinations(manual, open_count))
    yield from chain(staggered, exhaustive)


def reserve_assignments(db, revision, student_ids):
    assigned = list(db.scalars(select(Assignment).where(Assignment.revision_id == revision.id)))
    known = {item.student_id for item in assigned}
    pending = sorted(set(student_ids) - known)
    if not pending:
        return
    tasks = db.execute(select(Task.id, Task.kind).where(Task.revision_id == revision.id).order_by(Task.id)).all()
    used = {tuple(item.task_ids) for item in assigned}
    size = revision.variant_size
    if revision.open_task_count is None:
        candidates = combinations((task_id for task_id, _ in tasks), size)
        capacity = comb(len(tasks), size)
    else:
        automatic = [task_id for task_id, kind in tasks if kind != 'open']
        manual = [task_id for task_id, kind in tasks if kind == 'open']
        open_count = revision.open_task_count
        auto_count = size - open_count
        candidates = balanced_sets(automatic, manual, auto_count, open_count)
        capacity = comb(len(automatic), auto_count) * comb(len(manual), open_count)
    available = capacity - len(used)
    if available < len(pending):
        raise ApiError(409, 'BANK_CAPACITY', 'Не хватает уникальных вариантов',
                       {'available': available, 'needed': len(pending)})
    def free():
        for variant in candidates:
            if variant not in used:
                used.add(variant)
                yield variant

    for student_id, variant in zip(pending, islice(free(), len(pending)), strict=True):
        db.add(Assignment(revision_id=revision.id, student_id=student_id, task_ids=list(variant),
                          signature=','.join(map(str, variant))))
