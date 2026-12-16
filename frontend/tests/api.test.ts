import { afterEach, expect, test, vi } from "vitest";
import { api, ApiError, forgetCsrf } from "../src/shared/api";
afterEach(() => {
  vi.unstubAllGlobals();
  forgetCsrf();
});
test("safe transport never caches credentials and sends CSRF for mutations", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ csrfToken: "test" })))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetcher);
  await api("auth/logout", { method: "POST" });
  expect(fetcher.mock.calls[1][1]).toMatchObject({
    cache: "no-store",
    credentials: "same-origin",
    headers: { "X-CSRFToken": "test" },
  });
});
test.each([401, 403, 404, 409, 429, 500])(
  "HTTP %i is actionable and preserves field errors",
  async (status) => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response(
            JSON.stringify({ field_errors: { email: ["Ошибка email"] } }),
            { status, headers: { "Retry-After": "60" } },
          ),
        ),
    );
    await expect(api("me")).rejects.toMatchObject({
      status,
      fields: { email: ["Ошибка email"] },
      retryAfter: "60",
    });
  },
);
test("network failure has retry message and offline mutation never sends", async () => {
  const fetcher = vi.fn().mockRejectedValue(new TypeError("network"));
  vi.stubGlobal("fetch", fetcher);
  await expect(api("me")).rejects.toBeInstanceOf(ApiError);
  vi.stubGlobal("navigator", { onLine: false });
  fetcher.mockClear();
  await expect(api("teams", { method: "POST" })).rejects.toMatchObject({
    status: 0,
  });
  expect(fetcher).not.toHaveBeenCalled();
});
