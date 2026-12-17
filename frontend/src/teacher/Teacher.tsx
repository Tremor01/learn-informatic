import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiFailure, json, message, post } from '../api';
import type { GroupView, RevisionView } from '../contracts';
import { Roster } from './Roster';
import { Materials } from './Materials';
import { Planning } from './Planning';
import { Results } from './Results';

const tabs = ['Занятия', 'Группы', 'Материалы', 'Статистика'] as const;
type Tab = typeof tabs[number];

export function Teacher() {
  const [signed, setSigned] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    api('/teacher/me').then(() => setSigned(true)).catch(e => {
      if (!(e instanceof ApiFailure && e.status === 401)) setError(message(e));
    }).finally(() => setBusy(false));
  }, []);
  async function login(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setError('');
    try { await api('/teacher/login', json('POST', Object.fromEntries(new FormData(e.currentTarget)))); setSigned(true); }
    catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }
  async function logout() {
    try { await api('/teacher/logout', post); setSigned(false); }
    catch (e) { setError(message(e)); }
  }
  return <>
    {error && <p className="error" role="alert">{error}</p>}
    {signed ? <Dashboard onLogout={() => void logout()} onExpired={() => { setSigned(false); setError('Войдите снова.'); }} /> :
      <div className="compact stack"><h1>Вход преподавателя</h1>
        <form className="sheet stack" onSubmit={login}>
          <label>Логин преподавателя<input name="username" autoComplete="username" maxLength={100} required /></label>
          <label>Пароль преподавателя<input name="password" type="password" autoComplete="current-password" required /></label>
          <button disabled={busy}>Войти</button>
        </form></div>}
  </>;
}

function Dashboard({ onLogout, onExpired }: { onLogout: () => void; onExpired: () => void }) {
  const [tab, setTab] = useState<Tab>('Занятия');
  const [groups, setGroups] = useState<GroupView[]>([]);
  const [revisions, setRevisions] = useState<RevisionView[]>([]);
  const [group, setGroup] = useState('');
  const [lesson, setLesson] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  function fail(err: unknown) {
    if (err instanceof ApiFailure && err.code === 'NO_SESSION') onExpired();
    else setError(message(err));
  }
  async function reload() {
    setError('');
    try {
      const [nextGroups, nextRevisions] = await Promise.all([
        api<GroupView[]>('/teacher/groups'), api<RevisionView[]>('/teacher/materials'),
      ]);
      setGroups(nextGroups); setRevisions(nextRevisions);
    } catch (e) { fail(e); }
    finally { setLoading(false); }
  }
  useEffect(() => { void reload(); }, []);

  return <div className="stack">
    <div className="toolbar"><h1>Журнал занятий</h1><button className="secondary" onClick={onLogout}>Выйти</button></div>
    <nav className="tabs" aria-label="Разделы преподавателя">
      {tabs.map(name => <button key={name} aria-current={tab === name ? 'page' : undefined}
        onClick={() => { setTab(name); setLesson(''); setError(''); }}>{name}</button>)}
    </nav>
    {error && <p className="error" role="alert">{error}</p>}
    {loading ? <p>Загружаем журнал…</p> : <>
      {tab !== 'Материалы' && <label className="group-selector">Группа<select value={group} onChange={e => { setGroup(e.target.value); setLesson(''); }}>
        <option value="">Выберите группу</option>{groups.map(g => <option key={g.id} value={g.id}>{g.code}</option>)}
      </select></label>}
      {tab === 'Занятия' && (group ? <Planning key={group} groupId={Number(group)} groupCode={groups.find(g => g.id === Number(group))?.code ?? group}
        onResults={id => { setLesson(String(id)); setTab('Статистика'); }} /> :
        <p>{groups.length ? 'Выберите группу, чтобы увидеть занятия и историю.' : 'Сначала импортируйте список в разделе «Группы».'}</p>)}
      {tab === 'Группы' && <Roster group={group} reload={reload} />}
      {tab === 'Материалы' && <Materials revisions={revisions} reload={reload} />}
      {tab === 'Статистика' && (group ? <Results key={group} group={group} revisions={revisions} initial={lesson} /> : <p>Выберите группу.</p>)}
    </>}
  </div>;
}
