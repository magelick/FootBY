export type FieldErrors = Record<string, string[]>;
export type FailureKind = 'validation' | 'authentication' | 'forbidden' | 'missing' | 'conflict' | 'rate-limit' | 'server' | 'network';

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly fieldErrors: FieldErrors = {},
    readonly retryAfter: number | null = null,
  ) { super(message); }

  get kind(): FailureKind {
    return ({ 0: 'network', 400: 'validation', 401: 'authentication', 403: 'forbidden', 404: 'missing', 409: 'conflict', 429: 'rate-limit' } as Record<number, FailureKind>)[this.status] ?? 'server';
  }
}

/** Cookie session + CSRF contract. Never persists private API data or tokens. */
export async function apiRequest<T>(resource: string, init: RequestInit = {}): Promise<T> {
  if (!/^\/[a-zA-Z0-9][a-zA-Z0-9/?.=&_%+-]*$/.test(resource) || resource.includes('..')) {
    throw new TypeError('Expected a relative API resource');
  }
  const headers = new Headers(init.headers);
  const method = (init.method ?? 'GET').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const csrf = await apiRequest<{ csrfToken: string }>('/auth/csrf');
    headers.set('X-CSRFToken', csrf.csrfToken);
  }
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  let response: Response;
  try {
    response = await fetch('/api/v1' + resource, { ...init, method, headers, credentials: 'same-origin', cache: 'no-store', redirect: 'error' });
  } catch {
    throw new ApiError(0, 'network_error', 'Не удалось подключиться. Повторите запрос.');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const fields: FieldErrors = {};
    if (body?.field_errors && typeof body.field_errors === 'object') {
      for (const [key, value] of Object.entries(body.field_errors)) {
        if (Array.isArray(value) && value.every(item => typeof item === 'string')) fields[key] = value;
      }
    }
    const retry = response.headers.get('Retry-After');
    throw new ApiError(response.status, typeof body?.code === 'string' ? body.code : 'request_failed',
      typeof body?.message === 'string' ? body.message : 'Запрос не выполнен', fields,
      retry && /^\d+$/.test(retry) ? Number(retry) : null);
  }
  return response.status === 204 ? undefined as T : response.json();
}
