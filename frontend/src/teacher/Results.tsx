import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api, json, message } from '../api';
import { date, statusLabel } from '../contracts';
import type { ReportView, ReviewItem, RevisionView } from '../contracts';

type Row = ReportView['rows'][number];

function Score({ row, detailed = false }: { row: Row; detailed?: boolean }) {
  if (row.earned_points == null) return <td>{!detailed && row.status === 'in_progress' ? 'В процессе' : '—'}</td>;
  const pending = row.status === 'pending_review';
  const ratio = row.earned_points / (row.max_points || 1);
  return <td className={`score ${pending ? 'pending' : ratio >= .8 ? 'high' : ratio < .5 ? 'low' : ''}`}>
    <strong>{row.earned_points} / {row.max_points}</strong>
    {row.current_points !== row.earned_points && <small>Последняя: {row.current_points}</small>}
    {pending && !detailed && <small>На проверке</small>}
  </td>;
}

function Summary({ rows, lecture }: { rows: Row[]; lecture: boolean }) {
  const scores = rows.flatMap(r => r.earned_points == null ? [] : [r.earned_points]);
  const mean = scores.length ? (scores.reduce((a, b) => a + b, 0) / scores.length).toLocaleString('ru', { maximumFractionDigits: 1 }) : '—';
  return <div className="lesson-summary">
    <span>Приступили: <b>{rows.filter(r => r.started_at).length} из {rows.length}</b></span>
    {lecture ? <span>Прочитали: <b>{rows.filter(r => r.read_at).length}</b></span> : <>
      <span>Сдали: <b>{scores.length}</b></span>
      <span>На проверке: <b>{rows.filter(r => r.status === 'pending_review').length}</b></span>
      <span>Средний балл: <b>{mean}</b></span>
    </>}
  </div>;
}

export function Results({ group, revisions, initial }: { group: string; revisions: RevisionView[]; initial: string }) {
  const [revision, setRevision] = useState(initial);
  const [reports, setReports] = useState<ReportView[]>();
  const [student, setStudent] = useState('');
  const [title, setTitle] = useState('');
  const [status, setStatus] = useState('');
  const [sort, setSort] = useState('');
  const [updated, setUpdated] = useState('');
  const [loadError, setLoadError] = useState('');
  const [review, setReview] = useState<ReviewItem[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (busy) return;
    let current = true;
    let timer: number;
    const query = `group_id=${group}&revision_id=${revision}`;
    async function refresh() {
      try {
        const stats = revision ? [await api<ReportView>(`/teacher/reports?${query}`)] :
          await api<ReportView[]>(`/teacher/journal?group_id=${group}`);
        if (!current) return;
        setReports(stats); setUpdated(new Date().toLocaleTimeString('ru-RU'));
        if (revision) {
          const items = await api<ReviewItem[]>(`/teacher/review?${query}`);
          if (current) setReview(items);
        }
        if (current) setLoadError('');
      } catch (e) { if (current) setLoadError(message(e)); }
      finally { if (current) timer = window.setTimeout(refresh, 5000); }
    }
    void refresh();
    return () => { current = false; window.clearTimeout(timer); };
  }, [revision, group, busy]);

  function choose(id: string) {
    if (revision !== id) {
      setRevision(id); setReports(undefined); setReview([]); setUpdated(''); setLoadError('');
    }
    setError(''); setStatus('');
  }

  async function grade(e: FormEvent<HTMLFormElement>, item: ReviewItem) {
    e.preventDefault(); setBusy(true); setError('');
    const form = new FormData(e.currentTarget);
    try {
      await api(`/teacher/review/${revision}/${item.student_id}/${item.task_id}`, json('PUT', {
        score: Number(form.get('score')), feedback: form.get('feedback'), expected_value: item.value,
      }));
      setReview(items => items.filter(i => i !== item));
    } catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }

  const matches = (text: string, search: string) => text.toLowerCase().includes(search.trim().toLowerCase());
  const options = revisions.filter(r => r.state === 'published' && matches(r.title, title));
  const columns = (reports ?? []).filter(r => revision || matches(r.title, title));
  const report = revision ? columns[0] : undefined;
  const lecture = revisions.find(r => String(r.id) === revision)?.kind === 'lecture';
  // Reports in one response share the same ordered group roster.
  const rows = (columns[0]?.rows ?? []).map((row, i) => {
    const cells = columns.map(c => c.rows[i]);
    const scores = cells.flatMap(r => r.earned_points == null ? [] : [r.earned_points]);
    return { row, cells, total: scores.length ? scores.reduce((a, b) => a + b, 0) : null };
  }).filter(({ row, cells }) => matches(row.student_name, student) && (!status || cells.some(r => r.status === status)));
  if (sort) rows.sort((a, b) => a.total == null || b.total == null ? Number(a.total == null) - Number(b.total == null) :
    (a.total - b.total) * (sort === 'asc' ? 1 : -1));
  const pending = review.filter(item => matches(item.student_name, student) && (!status || status === 'pending_review'));

  return <section className="stack journal">
    <div className="toolbar"><h2>{report ? report.title : 'Журнал практических'}</h2>
      {updated && <span className="meta">Обновлено в {updated} · каждые 5 с</span>}</div>
    <div className="journal-filters">
      <label>Ученик<input type="search" placeholder="Фамилия или имя" value={student} onChange={e => setStudent(e.target.value)} /></label>
      <label>Поиск материала<input type="search" placeholder="Название работы" value={title} disabled={busy}
        onChange={e => { setTitle(e.target.value); if (revision) choose(''); }} /></label>
      <label className="material-filter">Материал и редакция<select value={revision} disabled={busy} onChange={e => choose(e.target.value)}>
        <option value="">Все практические группы</option>
        {(['practice', 'lecture'] as const).map(kind => <optgroup key={kind} label={kind === 'practice' ? 'Практические' : 'Лекции'}>
          {options.filter(r => r.kind === kind).map(r => <option key={r.id} value={r.id}>{r.title} / редакция {r.number}</option>)}
        </optgroup>)}
      </select></label>
      <label>Статус<select value={status} onChange={e => setStatus(e.target.value)}><option value="">Все статусы</option>
        {Object.entries(statusLabel).filter(([id]) => lecture ? !['pending_review', 'graded'].includes(id) : id !== 'read')
          .map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
      {!lecture && <label>Сортировка<select value={sort} onChange={e => setSort(e.target.value)}>
        <option value="">По фамилии</option><option value="desc">Сначала больше баллов</option><option value="asc">Сначала меньше баллов</option>
      </select></label>}
      <button className="secondary" disabled={busy} onClick={() => { choose(''); setStudent(''); setTitle(''); setSort(''); }}>Сбросить фильтры</button>
    </div>
    {loadError && <p className="error" role="alert">{loadError} Повторим запрос автоматически.</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {!reports && !loadError && <p>Загружаем результаты…</p>}
    {report && <Summary rows={report.rows} lecture={lecture} />}
    {reports && !rows.length && <p>{!reports.length && !title ? 'В этой группе ещё не проводили практических.' : 'Нет совпадений'}</p>}
    {!!rows.length && <div className="table-wrap"><table>
      <caption>{report ? `Редакция ${report.revision_number}` : 'Нажмите на название практической, чтобы проверить ответы.'}
        {!lecture && ' В зачёт идёт лучший балл. До проверки баллы предварительные.'}</caption>
      <thead><tr><th>Ученик</th>{report ? <><th>Статус</th><th>Начало</th><th>Завершение / сдача</th>{!lecture && <th>Баллы</th>}</> :
        <><th>Сумма</th>{columns.map(c => <th key={c.revision_id}><button className="column-title" onClick={() => choose(String(c.revision_id))}>
          {c.title} / ред. {c.revision_number}</button></th>)}</>}</tr></thead>
      <tbody>{rows.map(({row: r, cells, total}) => <tr key={r.student_id}><th scope="row">{r.student_name}</th>
        {report ? <><td>{statusLabel[r.status]}</td><td>{date(r.started_at)}</td><td>{date(r.read_at ?? r.submitted_at)}</td>
          {!lecture && <Score row={r} detailed />}</> : <><td>{total ?? '—'}</td>{cells.map((cell, i) => <Score key={columns[i].revision_id} row={cell} />)}</>}
      </tr>)}</tbody>
    </table></div>}
    {pending.length > 0 && <><h2>Открытые ответы на проверку</h2>{pending.map(item =>
      <form className="sheet stack" key={`${item.student_id}:${item.task_id}:${item.value}`} onSubmit={e => void grade(e, item)}>
        <strong>{item.student_name}</strong><div className="content" dangerouslySetInnerHTML={{ __html: item.prompt_html }} />
        <div><strong>Критерии:</strong><div className="content" dangerouslySetInnerHTML={{ __html: item.rubric_html }} /></div>
        <blockquote className="multiline">{item.value}</blockquote>
        <label>Баллы (максимум {item.points})<input name="score" type="number" min={0} max={item.points} step={1} required /></label>
        <label>Комментарий<textarea name="feedback" maxLength={4000} /></label>
        <button disabled={busy}>Сохранить оценку</button>
      </form>)}</>}
  </section>;
}
