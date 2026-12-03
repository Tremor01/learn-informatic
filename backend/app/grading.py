from decimal import Decimal

from pydantic import TypeAdapter, ValidationError

from .roster import key
from .validation import DecimalText

decimal_text = TypeAdapter(DecimalText)


def as_number(value):
    try:
        return Decimal(decimal_text.validate_python(value).replace(',', '.'))
    except ValidationError:
        return None


def valid_value(task, value):
    if not value.strip():
        return False
    if task.kind == 'numeric':
        return as_number(value) is not None
    if task.kind == 'choice':
        return value in {option['id'] for option in task.options}
    return True


def auto_score(task, value):
    if task.kind == 'open':
        return None
    grading_key = task.grading_key
    if task.kind == 'numeric':
        expected = as_number(grading_key['answer'])
        tolerance = as_number(grading_key['tolerance'])
        correct = abs(as_number(value) - expected) <= tolerance
    elif task.kind == 'short':
        correct = key(value) in {key(text) for text in grading_key['accepted']}
    else:
        correct = value == grading_key['correct_option_id']
    return task.points if correct else 0


def summary(progress, tasks, answers, *, teacher=False):
    started = progress.started_at if progress else None
    read = progress.read_at if progress else None
    submitted = progress.submitted_at if progress else None
    graded = progress.graded_at if progress else None
    status = ('graded' if graded else 'pending_review' if submitted else 'read' if read
              else 'in_progress' if started else 'not_started')
    return dict(status=status, started_at=started, read_at=read, submitted_at=submitted, graded_at=graded,
                earned_points=sum(a.score or 0 for a in answers) if graded or (teacher and submitted) else None,
                max_points=sum(t.points for t in tasks) if tasks else None)
