import { useState } from 'react';
import type { FormEvent } from 'react';
import { useFieldArray, useForm, useWatch } from 'react-hook-form';
import { api, ApiFailure, json, message, post } from '../api';
import { kindLabel } from '../contracts';
import type { PracticeInput, RevisionView } from '../contracts';

type DraftTask = { kind: 'numeric' | 'short' | 'choice' | 'open'; prompt: string; points: number;
  answer: string; tolerance: string; accepted: string; options: string; correct_option_id: string; rubric: string };
type Draft = { title: string; instructions: string; variant_size: number; material_id: string; tasks: DraftTask[] };
const emptyTask: DraftTask = { kind: 'numeric', prompt: '', points: 2, answer: '', tolerance: '0',
  accepted: '', options: '', correct_option_id: '', rubric: '' };
const taskTypes = { numeric: 'Число', short: 'Короткий текст', choice: 'Один вариант', open: 'Открытый ответ' } as const;

function taskPayload(task: DraftTask): PracticeInput['tasks'][number] {
  const { prompt, points } = task;
  if (task.kind === 'numeric') return { kind: task.kind, prompt, points, answer: task.answer, tolerance: task.tolerance };
  if (task.kind === 'short') return { kind: task.kind, prompt, points, accepted: task.accepted.split('\n').map(s => s.trim()).filter(Boolean) };
  if (task.kind === 'choice') return { kind: task.kind, prompt, points,
    options: task.options.split('\n').map(s => s.trim()).filter(Boolean).map((label, i) => ({ id: String(i + 1), label })),
    correct_option_id: task.correct_option_id };
  return { kind: 'open', prompt, points, rubric: task.rubric };
}

export function Materials({ revisions, reload }: { revisions: RevisionView[]; reload: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const { register, control, handleSubmit, reset, setError: fieldError } = useForm<Draft>({ defaultValues: {
    title: '', instructions: '', variant_size: 1, material_id: '', tasks: [{ ...emptyTask }],
  } });
  const { fields, append, remove } = useFieldArray({ control, name: 'tasks' });
  const tasks = useWatch({ control, name: 'tasks' });
  const existing = (kind: RevisionView['kind']) => Array.from(new Map(revisions.filter(r => r.kind === kind)
    .map(r => [r.material_id, r])).values());
  const lectures = revisions.filter(r => r.kind === 'lecture' && r.state === 'published')
    .filter((r, i, all) => all.findIndex(other => other.material_id === r.material_id) === i);

  async function run(fn: () => Promise<unknown>, success: string) {
    setBusy(true); setError(''); setNotice('');
    try { await fn(); await reload(); setNotice(success); }
    catch (e) {
      const field = e instanceof ApiFailure ? e.fields.find(f => f.path.includes('tasks')) : undefined;
      if (field) fieldError('root', { message: 'Проверьте параметры задания.' });
      const path = field?.path.filter(part => part !== 'body').join(' / ');
      setError(`${message(e)}${path ? ` Поле: ${path}.` : ''}`);
    }
    finally { setBusy(false); }
  }
  async function uploadLecture(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const form = e.currentTarget; const data = new FormData(form);
    if (!data.get('material_id')) data.delete('material_id');
    await run(async () => { await api('/teacher/materials/lectures', { method: 'POST', body: data }); form.reset(); }, 'Черновик лекции создан');
  }
  async function uploadPractice(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const form = e.currentTarget; const file = new FormData(form).get('file');
    if (!(file instanceof File)) return;
    await run(async () => {
      if (file.size > 1024 * 1024) throw new ApiFailure(413, 'FILE_TOO_LARGE', 'Файл больше 1 МиБ');
      let payload: unknown;
      try { payload = JSON.parse(await file.text()); }
      catch { throw new ApiFailure(422, 'BAD_JSON', 'Файл не является корректным JSON'); }
      await api('/teacher/materials/practices', json('POST', payload)); form.reset();
    }, 'Черновик практической создан');
  }
  const create = handleSubmit(draft => run(async () => {
    const body: PracticeInput = { title: draft.title, instructions: draft.instructions,
      variant_size: draft.variant_size, tasks: draft.tasks.map(taskPayload),
      material_id: draft.material_id ? Number(draft.material_id) : null };
    await api('/teacher/materials/practices', json('POST', body)); reset();
  }, 'Черновик практической создан'));

  return <section className="stack">
    <div className="columns">
      <form className="sheet stack" onSubmit={uploadLecture}><h2>Загрузить лекцию</h2>
        <label>Название лекции<input required name="title" maxLength={4000} /></label>
        <label>Редакция лекции<select name="material_id"><option value="">Новая лекция</option>
          {existing('lecture').map(r => <option key={r.id} value={r.material_id}>Новая редакция: {r.title}</option>)}
        </select></label>
        <label>Файл лекции (HTML или Markdown)<input required type="file" name="file" accept=".html,.htm,.md,.markdown,text/html,text/markdown" /></label>
        <button disabled={busy}>Загрузить лекцию</button>
      </form>
      <form className="sheet stack" onSubmit={uploadPractice}><h2>Загрузить банк задач</h2>
        <label>Файл практической (JSON)<input required type="file" name="file" accept=".json,application/json" /></label>
        <button disabled={busy}>Загрузить практическую</button>
      </form>
    </div>
    <details className="sheet"><summary>Создать практическую вручную</summary>
      <form className="stack editor" onSubmit={create}>
        <label>Название практической<input required {...register('title')} /></label>
        <label>Редакция практической<select {...register('material_id')}><option value="">Новая практическая</option>
          {existing('practice').map(r => <option key={r.id} value={r.material_id}>Новая редакция: {r.title}</option>)}
        </select></label>
        <label>Инструкция<textarea required {...register('instructions')} /></label>
        <label>Заданий на ученика<input required type="number" min="1" max={fields.length} {...register('variant_size', { valueAsNumber: true })} /></label>
        {fields.map((field, index) => <fieldset className="stack" key={field.id}><legend>Задание {index + 1}</legend>
          <label>Тип ответа<select {...register(`tasks.${index}.kind`)}>
            {Object.entries(taskTypes).map(([v, label]) => <option key={v} value={v}>{label}</option>)}</select></label>
          <label>Условие<textarea required {...register(`tasks.${index}.prompt`)} /></label>
          <label>Баллы<input required type="number" min="1" max="1000" {...register(`tasks.${index}.points`, { valueAsNumber: true })} /></label>
          {tasks?.[index]?.kind === 'numeric' && <div className="columns">
            <label>Правильное число<input required {...register(`tasks.${index}.answer`)} /></label>
            <label>Допуск<input required {...register(`tasks.${index}.tolerance`)} /></label>
          </div>}
          {tasks?.[index]?.kind === 'short' && <label>Допустимые ответы, по одному на строку<textarea required {...register(`tasks.${index}.accepted`)} /></label>}
          {tasks?.[index]?.kind === 'choice' && <>
            <label>Варианты ответа, по одному на строку<textarea required {...register(`tasks.${index}.options`)} /></label>
            <label>Номер правильного варианта<input required inputMode="numeric" {...register(`tasks.${index}.correct_option_id`)} /></label>
          </>}
          {tasks?.[index]?.kind === 'open' && <label>Критерии проверки<textarea required {...register(`tasks.${index}.rubric`)} /></label>}
          <button type="button" className="secondary" disabled={fields.length === 1 || busy} onClick={() => remove(index)}>Удалить задание</button>
        </fieldset>)}
        <div className="toolbar"><button type="button" className="secondary" disabled={busy || fields.length >= 100}
          onClick={() => append({ ...emptyTask })}>Добавить задание</button><button disabled={busy}>Создать черновик</button></div>
      </form>
    </details>
    {notice && <p role="status">{notice}</p>}
    {error && <p className="error" role="alert">{error}</p>}
    <h2>Каталог</h2>
    {revisions.length === 0 ? <p>Пока материалов нет.</p> : <ul className="catalog">{revisions.map(rev => <li key={rev.id}>
      <div><strong>{rev.title}</strong><p className="meta">{kindLabel[rev.kind]} / редакция {rev.number} / ID материала: {rev.material_id}</p>
        {rev.kind === 'practice' && revisions.find(r => r.material_id === rev.material_id)?.id === rev.id &&
          <label>Лекция для этой практической
            <select disabled={busy} value={rev.lecture_material_id ?? ''} onChange={event => {
              const next = event.target.value;
              void run(() => api(`/teacher/materials/${rev.material_id}/lecture`, json('PUT', {
                lecture_material_id: next ? Number(next) : null,
              })), 'Связь обновлена для новых занятий');
            }}>
              <option value="">Без лекции</option>
              {lectures.map(r => <option key={r.material_id} value={r.material_id}>{r.title}</option>)}
            </select>
          </label>}
      </div>
      {rev.state === 'published' ? <span className="tag held">Опубликовано</span> : <button disabled={busy}
        onClick={() => void run(() => api(`/teacher/revisions/${rev.id}/publish`, post), 'Материал опубликован')}>Опубликовать</button>}
    </li>)}</ul>}
  </section>;
}
