export class ApiFailure extends Error {
  constructor(readonly status: number, readonly code: string, message: string,
              readonly fields: { path: (string | number)[]; code: string; line?: number }[] = []) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { ...init, credentials: 'same-origin', cache: 'no-store' });
  } catch {
    throw new ApiFailure(0, 'NETWORK', 'Связь с сервером прервалась. Попробуйте ещё раз.');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiFailure(response.status, body?.error?.code ?? 'HTTP_ERROR',
      body?.error?.message ?? (response.status === 413 ? 'Файл или запрос слишком большой.' : 'Запрос не выполнен.'),
      body?.error?.details?.fields ?? []);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const post: RequestInit = { method: 'POST' };

export function json(method: string, body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
}

export function message(error: unknown): string {
  return error instanceof ApiFailure ? error.message : 'Не удалось обработать данные. Проверьте их и повторите.';
}
