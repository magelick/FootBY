import { afterEach, expect, test, vi } from 'vitest';
import { apiRequest, ApiError } from '../src/api/client';

afterEach(() => vi.unstubAllGlobals());

test('mutations use cookie session, no-store and fresh CSRF; 204 has no JSON', async () => {
  const fetcher = vi.fn().mockResolvedValueOnce(Response.json({ csrfToken: 'synthetic' })).mockResolvedValueOnce(new Response(null, { status: 204 }));
  vi.stubGlobal('fetch', fetcher);
  expect(await apiRequest('/auth/logout', { method: 'POST' })).toBeUndefined();
  const [url, options] = fetcher.mock.calls[1];
  expect(url).toBe('/api/v1/auth/logout');
  expect(options.headers.get('X-CSRFToken')).toBe('synthetic');
  expect(options.credentials).toBe('same-origin');
  expect(options.cache).toBe('no-store');
});

test.each([[400, 'validation'], [401, 'authentication'], [403, 'forbidden'], [404, 'missing'], [409, 'conflict'], [429, 'rate-limit'], [500, 'server']])('HTTP %i is handled by contract', async (status, kind) => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ code: 'synthetic', message: 'Отказ', field_errors: { name: ['Ошибка'] } }, { status: Number(status), headers: { 'Retry-After': '60' } })));
  await expect(apiRequest('/me')).rejects.toMatchObject({ status, kind, fieldErrors: { name: ['Ошибка'] }, retryAfter: 60 });
});

test('network and non-JSON failures remain safe', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('private network detail')));
  await expect(apiRequest('/me')).rejects.toMatchObject({ kind: 'network', message: 'Не удалось подключиться. Повторите запрос.' });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>proxy failure</html>', { status: 502 })));
  await expect(apiRequest('/me')).rejects.toBeInstanceOf(ApiError);
});

test('external and traversal paths are rejected before fetch', async () => {
  const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher);
  for (const path of ['https://example.test', '//evil.test', '/../secret']) await expect(apiRequest(path)).rejects.toBeInstanceOf(TypeError);
  expect(fetcher).not.toHaveBeenCalled();
});
