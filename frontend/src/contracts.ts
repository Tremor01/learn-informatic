export type {
  GroupView, ImportView, PracticeInput, ReportView, ReviewItem, RevisionView, RunView, StartRun,
  PlanningView, StudentSessionView, StudentView, StudentLogin, LectureWork, PracticeWork,
} from './generated/types.gen';

import type { LectureWork, PracticeWork } from './generated/types.gen';

export type Work = LectureWork | PracticeWork;
export const statusLabel = {
  not_started: 'Не начинал', in_progress: 'В процессе', read: 'Ознакомился',
  pending_review: 'Ожидает проверки', graded: 'Проверено',
} as const;
export const kindLabel = { lecture: 'Лекция', practice: 'Практическая' } as const;

export function date(value: string | null | undefined) {
  return value ? new Date(value).toLocaleString('ru-RU', { dateStyle: 'medium', timeStyle: 'short' }) : '—';
}
