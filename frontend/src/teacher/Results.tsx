import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api, json, message } from '../api';
import { date, statusLabel } from '../contracts';
import type { ReportView, ReviewItem, RevisionView } from '../contracts';

export function Results({ group, revisions }: { group: string; revisions: RevisionView[] }) {
  const [revision, setRevision] = useState('');
  const [report, setReport] = useState<ReportView>();
  const [review, setReview] = useState<ReviewItem[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const query = `group_id=${group}&revision_id=${revision}`;
  async function load() {
    const [stats, items] = await Promise.all([
      api<ReportView>(`/teacher/reports?${query}`), api<ReviewItem[]>(`/teacher/review?${query}`),
    ]);
    setReport(stats); setReview(items);
  }
  useEffect(() => {
    let current = true;
    if (revision) void Promise.all([api<ReportView>(`/teacher/reports?${query}`), api<ReviewItem[]>(`/teacher/review?${query}`)])
      .then(([stats, items]) => { if (current) { setReport(stats); setReview(items); } })
      .catch(e => { if (current) setError(message(e)); });
    return () => { current = false; };
  }, [revision, query]);

  async function grade(e: FormEvent<HTMLFormElement>, item: ReviewItem) {
    e.preventDefault(); setBusy(true); setError('');
    const form = new FormData(e.currentTarget);
    try {
      await api(`/teacher/review/${revision}/${item.student_id}/${item.task_id}`, json('PUT', {
        score: Number(form.get('score')), feedback: form.get('feedback'),
      })); await load();
    } catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }

  return <section className="stack"><h2>Статистика по материалу</h2>
    <label className="group-selector">Материал и редакция<select value={revision} disabled={busy} onChange={e => {
      setRevision(e.target.value); setReport(undefined); setReview([]); setError('');
    }}><option value="">Выберите материал</option>{revisions.filter(r => r.state === 'published').map(r =>
      <option key={r.id} value={r.id}>{r.title} / редакция {r.number}</option>)}</select></label>
    {error && <p className="error" role="alert">{error}</p>}
    {report && <div className="table-wrap"><table><caption>{report.title} / редакция {report.revision_number}</caption>
      <thead><tr><th>Ученик</th><th>Статус</th><th>Начало</th><th>Завершение / сдача</th><th>Баллы</th></tr></thead>
      <tbody>{report.rows.map(r => <tr key={r.student_id}><th>{r.student_name}</th><td>{statusLabel[r.status]}</td>
        <td>{date(r.started_at)}</td><td>{date(r.read_at ?? r.submitted_at)}</td>
        <td>{r.max_points == null ? '—' : `${r.earned_points ?? '—'} / ${r.max_points}${r.status === 'pending_review' ? ' (предв.)' : ''}`}</td></tr>)}</tbody>
    </table></div>}
    {review.length > 0 && <><h2>Открытые ответы на проверку</h2>{review.map(item =>
      <form className="sheet stack" key={`${item.student_id}:${item.task_id}`} onSubmit={e => void grade(e, item)}>
        <strong>{item.student_name}</strong><p className="multiline">{item.prompt}</p>
        <p className="multiline"><strong>Критерии: </strong>{item.rubric}</p>
        <blockquote className="multiline">{item.value}</blockquote>
        <label>Баллы (максимум {item.points})<input name="score" type="number" min={0} max={item.points} step={1} required /></label>
        <label>Комментарий<textarea name="feedback" maxLength={4000} /></label>
        <button disabled={busy}>Сохранить оценку</button>
      </form>)}</>}
  </section>;
}
