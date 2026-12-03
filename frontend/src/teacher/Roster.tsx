import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiFailure, json, message } from '../api';
import type { ImportView, StudentView } from '../contracts';

export function Roster({ group, reload }: { group: string; reload: () => Promise<void> }) {
  const [students, setStudents] = useState<StudentView[]>([]);
  const [info, setInfo] = useState<ImportView>();
  const [error, setError] = useState('');
  const [lines, setLines] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);

  async function load(id: string) {
    setStudents(id ? await api<StudentView[]>(`/teacher/groups/${id}/students`) : []);
  }
  useEffect(() => { setStudents([]); void load(group).catch(e => setError(message(e))); }, [group]);

  async function upload(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setInfo(undefined); setError(''); setLines([]); setBusy(true);
    try {
      setInfo(await api<ImportView>('/teacher/roster/import', { method: 'POST', body: new FormData(e.currentTarget) }));
      await Promise.all([reload(), load(group)]);
    } catch (e) {
      setError(message(e));
      if (e instanceof ApiFailure) setLines([...new Set(e.fields.flatMap(f => f.line ? [f.line] : []))]);
    } finally { setBusy(false); }
  }
  async function edit(e: FormEvent<HTMLFormElement>, id: number) {
    e.preventDefault(); setError(''); setBusy(true);
    try { await api(`/teacher/students/${id}`, json('PATCH', Object.fromEntries(new FormData(e.currentTarget)))); await load(group); }
    catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }

  return <section className="stack">
    <form className="sheet stack compact" onSubmit={upload}><h2>Импорт группы</h2>
      <p>Колонки CSV: <code>group_code,last_name,first_name</code>. Кодировка UTF-8.</p>
      <label>Список учеников (CSV)<input type="file" name="file" accept=".csv,text/csv" required /></label>
      <button disabled={busy}>Импортировать список</button>
    </form>
    {info && <p role="status"><span>Добавлено: {info.inserted}</span>. Пропущено: {info.skipped}.
      {info.duplicate_lines.length > 0 && ` Строки с повторами: ${info.duplicate_lines.join(', ')}.`}</p>}
    {error && <p role="alert" className="error">{error}{lines.length > 0 && ` Строки: ${lines.join(', ')}.`}</p>}
    {students.length > 0 && <div className="stack"><h2>Список учеников</h2>{students.map(s =>
      <form className="inline-form" key={`${s.id}-${s.last_name}-${s.first_name}`} onSubmit={e => void edit(e, s.id)}>
        <label>Фамилия<input name="last_name" defaultValue={s.last_name} maxLength={100} required /></label>
        <label>Имя<input name="first_name" defaultValue={s.first_name} maxLength={100} required /></label>
        <button className="secondary" disabled={busy}>Сохранить имя</button>
      </form>)}</div>}
  </section>;
}
