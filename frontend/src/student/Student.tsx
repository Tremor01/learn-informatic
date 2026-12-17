import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiFailure, json, message, post } from '../api';
import type { StudentSessionView, Work } from '../contracts';
import { kindLabel } from '../contracts';

function bound(session: StudentSessionView, init: RequestInit): RequestInit {
  const headers = new Headers(init.headers);
  headers.set('X-Classroom-Context', `${session.run_id}:${session.student_id}`);
  return { ...init, headers };
}

export function Student() {
  const [session, setSession] = useState<StudentSessionView | null>(null);
  const [work, setWork] = useState<Work | null>(null);
  const [section, setSection] = useState<'lecture' | 'practice'>('lecture');
  const [values, setValues] = useState<Record<number, string>>({});
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(true);
  const [editing, setEditing] = useState(false);

  const clear = useCallback(() => { setSession(null); setWork(null); setValues({}); setNotice(''); }, []);
  const fail = useCallback((err: unknown, initial = false) => {
    if (err instanceof ApiFailure && ['SESSION_CLOSED', 'NO_SESSION', 'SESSION_CHANGED'].includes(err.code)) {
      clear();
      if (initial && err.code === 'NO_SESSION') return;
    }
    setError(message(err));
  }, [clear]);
  const open = useCallback(async (next: StudentSessionView) => {
    const data = await api<Work>('/student/work/open', bound(next, post));
    setValues(data.kind === 'practice' ? Object.fromEntries(data.answers.map(a => [a.task_id, a.value])) : {});
    setSection(data.kind === 'lecture' || data.lecture ? 'lecture' : 'practice');
    setSession(next); setWork(data); setEditing(false);
  }, []);

  useEffect(() => {
    let current = true;
    api<StudentSessionView>('/student/me').then(next => { if (current) return open(next); })
      .catch(e => current && fail(e, true)).finally(() => current && setBusy(false));
    return () => { current = false; };
  }, [open, fail]);

  useEffect(() => {
    if (!session) return;
    const verify = () => api<StudentSessionView>('/student/me').then(next => {
      if (next.run_id !== session.run_id || next.student_id !== session.student_id) {
        clear(); setError('Сессия изменена в другой вкладке. Войдите снова.');
      }
    }).catch(e => fail(e));
    const onPageShow = (event: PageTransitionEvent) => { if (event.persisted) void verify(); };
    const id = window.setInterval(verify, 15_000);
    window.addEventListener('pageshow', onPageShow);
    return () => { window.clearInterval(id); window.removeEventListener('pageshow', onPageShow); };
  }, [session, clear, fail]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('');
    try { await open(await api<StudentSessionView>('/student/login', json('POST', Object.fromEntries(new FormData(event.currentTarget))))); }
    catch (e) { fail(e); }
    finally { setBusy(false); }
  }

  async function action(name: 'read' | 'draft' | 'submit' | 'refresh') {
    if (busy || !session) return;
    if (name === 'submit' && !window.confirm('Сдать работу? В журнал пойдёт лучший результат.')) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const answers = work?.kind === 'practice' ? work.tasks.map(t => ({ task_id: t.id, value: values[t.id] ?? '' })) : [];
      const next = await api<Work>(`/student/work/${name === 'refresh' ? 'open' : name}`,
        bound(session, name === 'draft' ? json('PUT', { answers }) : name === 'submit' ? json('POST', { answers }) : post));
      setWork(next);
      if (name === 'submit' || name === 'refresh') {
        setEditing(false);
        if (next.kind === 'practice') setValues(Object.fromEntries(next.answers.map(a => [a.task_id, a.value])));
      }
      if (name === 'draft') setNotice('Черновик сохранён');
    } catch (e) { fail(e); }
    finally { setBusy(false); }
  }

  async function logout() {
    setBusy(true);
    try { await api('/student/logout', post); clear(); setError(''); }
    catch (e) { fail(e); }
    finally { setBusy(false); }
  }

  if (!work || !session) return <div className="entry">
    <section className="chalk"><p className="chalk-note">Информатика / занятие</p><h1>Войти на занятие</h1>
      <p>Введите код с доски и своё имя так, как оно записано в списке группы.</p></section>
    <form className="sheet stack" onSubmit={login}>
      <label>Код занятия<input name="code" className="code-input" inputMode="numeric" maxLength={6} pattern="[0-9]{6}" autoComplete="off" required /></label>
      <label>Номер группы<input name="group_code" maxLength={100} autoComplete="off" required /></label>
      <div className="columns">
        <label>Фамилия<input name="last_name" maxLength={100} autoComplete="off" required /></label>
        <label>Имя<input name="first_name" maxLength={100} autoComplete="off" required /></label>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <button disabled={busy}>Войти на занятие</button>
    </form>
  </div>;

  const readonly = !!work.submitted_at && !editing;
  const lecture = work.kind === 'lecture' ? work : work.lecture;
  return <section className="stack">
    <div className="toolbar"><span>{session.display_name} <strong> / {session.group_code}</strong></span>
      <button className="secondary" disabled={busy} onClick={() => void logout()}>Выйти</button></div>
    <header className="chalk small"><p>{work.kind === 'practice' && lecture ? 'Лекция и практика' : kindLabel[work.kind]}</p>
      <h1>{section === 'lecture' && lecture ? lecture.title : work.title}</h1></header>
    {work.kind === 'practice' && lecture && <nav className="tabs" aria-label="Разделы занятия">
      <button aria-pressed={section === 'lecture'} onClick={() => setSection('lecture')}>Лекция</button>
      <button aria-pressed={section === 'practice'} onClick={() => setSection('practice')}>Практика</button>
    </nav>}
    {error && <p role="alert" className="error">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {section === 'lecture' && lecture ? <>
      <article className="sheet lecture content" dangerouslySetInnerHTML={{ __html: lecture.lecture_html }} />
      {lecture.read_at ? <p role="status">Лекция отмечена как прочитанная</p> :
        <button disabled={busy} onClick={() => void action('read')}>Ознакомился</button>}
      {work.kind === 'practice' && <button className="secondary" onClick={() => setSection('practice')}>Перейти к практике</button>}
    </> : work.kind === 'practice' && <>
      <div className="content" dangerouslySetInnerHTML={{ __html: work.instructions_html }} />
      {readonly && <div className="toolbar" role="status">
        {work.status === 'pending_review' && <>Работа сдана. Ожидает проверки.
          <button className="secondary" disabled={busy} onClick={() => void action('refresh')}>Обновить результат</button></>}
        {work.earned_points != null && <strong>Лучший результат: {work.earned_points} из {work.max_points}</strong>}
        {work.current_points != null && work.current_points !== work.earned_points && <span>Последняя сдача: {work.current_points}</span>}
        <button disabled={busy} onClick={() => setEditing(true)}>Изменить ответы</button>
      </div>}
      {editing && <p>Измените ответы и сдайте работу повторно до конца занятия. Лучший результат сохранится.</p>}
      {work.tasks.map((task, i) => <fieldset className="sheet task" key={task.id} disabled={busy || readonly}>
        <legend>Задание {i + 1} <span>{task.points} б.</span></legend>
        <div className="content" id={`prompt-${task.id}`} dangerouslySetInnerHTML={{ __html: task.prompt_html }} />
        {task.kind === 'choice' ? task.options?.map(option => <label className="radio" key={option.id}>
          <input type="radio" name={`task-${task.id}`} checked={values[task.id] === option.id}
            onChange={() => setValues({ ...values, [task.id]: option.id })} />{option.label}</label>) :
          <label>Ответ{task.kind === 'open' ? <textarea maxLength={4000} value={values[task.id] ?? ''}
            onChange={e => setValues({ ...values, [task.id]: e.target.value })} /> :
            <input maxLength={4000} inputMode={task.kind === 'numeric' ? 'decimal' : 'text'}
              value={values[task.id] ?? ''} onChange={e => setValues({ ...values, [task.id]: e.target.value })} />}</label>}
        {!editing && work.answers.find(a => a.task_id === task.id)?.feedback && <p className="multiline">
          {work.answers.find(a => a.task_id === task.id)?.feedback}</p>}
      </fieldset>)}
      {!readonly && <div className="toolbar">
        {editing ? <button className="secondary" disabled={busy} onClick={() => void action('refresh')}>Отменить изменения</button> :
          <button className="secondary" disabled={busy} onClick={() => void action('draft')}>Сохранить черновик</button>}
        <button disabled={busy} onClick={() => void action('submit')}>{editing ? 'Сдать повторно' : 'Сдать работу'}</button>
      </div>}
    </>}
  </section>;
}
