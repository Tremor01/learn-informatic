import { useEffect, useRef, useState } from 'react';
import { api, ApiFailure, json, message, post } from '../api';
import { date, kindLabel } from '../contracts';
import type { PlanningView, RunView, StartRun } from '../contracts';

const labels = { never: 'Ещё не проводилось', active: 'Идёт сейчас', held: 'Уже проводилось' } as const;

export function Planning({ groupId, groupCode, onResults }: { groupId: number; groupCode: string; onResults: (id: number) => void }) {
  const [items, setItems] = useState<PlanningView[]>([]);
  const [selected, setSelected] = useState<Record<number, number>>({});
  const [history, setHistory] = useState<Record<number, RunView[]>>({});
  const [repeat, setRepeat] = useState<StartRun | null>(null);
  const [retry, setRetry] = useState<StartRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [showStandalone, setShowStandalone] = useState(false);
  const [error, setError] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const last = useRef<number | null>(null);

  async function load() { setItems(await api<PlanningView[]>(`/teacher/groups/${groupId}/planning`)); }
  useEffect(() => {
    let active = true;
    function refresh() {
      api<PlanningView[]>(`/teacher/groups/${groupId}/planning`).then(data => { if (active) setItems(data); })
        .catch(e => { if (active) setError(message(e)); });
    }
    refresh();
    const timer = window.setInterval(refresh, 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, [groupId]);
  useEffect(() => {
    if (repeat && !dialog.current?.open) dialog.current?.showModal();
    if (!repeat && dialog.current?.open) dialog.current.close();
  }, [repeat]);

  function prepare(item: PlanningView): StartRun {
    return { group_id: groupId, material_id: item.material_id,
      revision_id: selected[item.material_id] ?? item.revisions[0].id,
      mode: item.status === 'never' ? 'first' : 'repeat', expected_history_version: item.history_version,
      request_id: crypto.randomUUID() };
  }
  async function launch(body: StartRun) {
    setBusy(true); setError('');
    try {
      await api<RunView>('/teacher/runs', json('POST', body)); setRepeat(null); setRetry(null); await load();
    } catch (e) {
      setError(message(e));
      if (e instanceof ApiFailure && (e.status === 0 || e.status >= 500)) setRetry(body);
      else { setRepeat(null); setRetry(null); await load().catch(() => undefined); }
    } finally { setBusy(false); }
  }
  async function close(run: RunView) {
    setBusy(true); setError('');
    try { await api(`/teacher/runs/${run.id}/close`, post); setHistory({}); await load(); }
    catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  async function showHistory(id: number) {
    try {
      const rows = await api<RunView[]>(`/teacher/groups/${groupId}/materials/${id}/runs`);
      setHistory(current => ({ ...current, [id]: rows }));
    } catch (e) { setError(message(e)); }
  }

  const hiddenLectures = items.some(item => item.is_paired_lecture && !item.active);
  const visible = items.filter(item => showStandalone || !item.is_paired_lecture || item.active);
  return <section className="stack">
    {!repeat && error && <p className="error" role="alert">{error}</p>}
    {!repeat && retry && <button className="secondary" disabled={busy} onClick={() => void launch(retry)}>Повторить запрос запуска</button>}
    {!items.length && <p>Здесь появятся опубликованные лекции и практические.</p>}
    {hiddenLectures && <button className="secondary" aria-pressed={showStandalone} onClick={() => setShowStandalone(!showStandalone)}>
      {showStandalone ? 'Скрыть отдельные запуски лекций' : 'Показать отдельные запуски лекций'}</button>}
    {visible.map(item => <article className="run-row" key={item.material_id}>
      <div><p className="meta">{item.lecture_title ? 'Лекция и практика' : kindLabel[item.kind]} <span className={`tag ${item.status}`}>{labels[item.status]}</span></p>
        <h2>{item.title}</h2>
        {item.lecture_title && <p>Лекция: {item.lecture_title}</p>}
        {item.last_ended && <p>Последнее проведение: {date(item.last_ended.opened_at)}. {item.last_ended.joined_count ?
          `Вошли: ${item.last_ended.joined_count}` : 'Никто не вошёл'}.</p>}
        {item.active && <p>Код занятия: <strong data-testid="lesson-code" className="lesson-code">{item.active.code}</strong>
          <span className="meta"> Действует до {date(item.active.expires_at)}</span></p>}
      </div>
      <div className="stack run-actions">
        {item.active && <button onClick={() => onResults(item.active!.revision_id)}>Результаты занятия</button>}
        {!item.active && <label>Редакция<select value={selected[item.material_id] ?? item.revisions[0].id}
          onChange={e => setSelected({ ...selected, [item.material_id]: Number(e.target.value) })}>
          {item.revisions.map(rev => <option key={rev.id} value={rev.id}>Редакция {rev.number}</option>)}</select></label>}
        {item.active ? <button className="secondary" disabled={busy} onClick={() => void close(item.active!)}>Завершить занятие</button> :
          item.status === 'never' ? <button disabled={busy} onClick={() => void launch(prepare(item))}>Начать занятие</button> :
          <button disabled={busy} onClick={e => { opener.current = e.currentTarget; last.current = item.last_ended?.revision_id ?? null;
            setError(''); setRepeat(prepare(item)); }}>Провести повторно</button>}
        {item.status !== 'never' && <button className="secondary" onClick={() => void showHistory(item.material_id)}>История</button>}
      </div>
      {history[item.material_id] && <ul className="history">{history[item.material_id].map(run =>
        <li key={run.id}>{date(run.opened_at)} — {run.ended_at ? 'завершено' : 'идёт сейчас'}. {run.joined_count ?
          `Вошли: ${run.joined_count}` : 'Никто не вошёл'}.</li>)}</ul>}
    </article>)}
    <dialog ref={dialog} onClose={() => { setRepeat(null); opener.current?.focus(); }}
      onCancel={event => { if (busy) event.preventDefault(); }} aria-labelledby="repeat-title">
      {repeat && <div className="stack"><h2 id="repeat-title">Провести занятие повторно?</h2>
        <p>Группа {groupCode}. Редакция {items.find(i => i.material_id === repeat.material_id)?.revisions.find(v => v.id === repeat.revision_id)?.number}.</p>
        <p>{last.current === repeat.revision_id ? 'Варианты, черновики и результаты этой редакции сохранятся.' :
          'Доступ откроется к выбранной редакции. Данные других редакций не переносятся.'}</p>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="toolbar"><button className="secondary" autoFocus disabled={busy} onClick={() => setRepeat(null)}>Отмена</button>
          <button disabled={busy} onClick={() => void launch(repeat)}>Подтвердить повтор</button></div>
      </div>}
    </dialog>
  </section>;
}
