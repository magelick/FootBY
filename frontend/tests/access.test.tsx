import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClientProvider, onlineManager } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app/App";
import { createQueryClient } from "../src/app/query-client";
import { forgetCsrf } from "../src/shared/api";
const secret = "synthetic-secret-not-for-storage-or-cache";
const user = {
  id: "synthetic-parent",
  first_name: "Parent",
  last_name: "Synthetic",
  email: "parent@example.test",
  roles: ["parent"],
  role_context: "parent",
  status: "active",
};
const clients: ReturnType<typeof createQueryClient>[] = [];
beforeEach(() => {
  onlineManager.setOnline(true);
  forgetCsrf();
  vi.stubGlobal("navigator", { onLine: true });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url.endsWith("/me")
        ? Response.json(user)
        : url.endsWith("/auth/csrf")
          ? Response.json({ csrfToken: "synthetic" })
          : Response.json(
              { code: "conflict", field_errors: {} },
              { status: 409 },
            ),
    ),
  );
});
afterEach(() => {
  cleanup();
  clients.splice(0).forEach((c) => c.clear());
  vi.unstubAllGlobals();
});
function mount() {
  const qc = createQueryClient();
  clients.push(qc);
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/parent-invitations#token=" + secret]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return qc;
}
test("invitation secret is absent from actual App query/mutation caches and cleared after failed consume", async () => {
  const qc = mount();
  fireEvent.click(
    await screen.findByRole("button", {
      name: "Принять приглашение",
    }),
  );
  await screen.findByText(/Секрет очищен/);
  expect(
    screen.queryByRole("button", { name: "Принять приглашение" }),
  ).not.toBeInTheDocument();
  await waitFor(() => expect(qc.getMutationCache().getAll()).toHaveLength(0));
  expect(
    JSON.stringify(
      qc
        .getQueryCache()
        .getAll()
        .map((q) => q.state.data),
    ),
  ).not.toContain(secret);
  expect(JSON.stringify([localStorage, sessionStorage])).not.toContain(secret);
});
test("actual App clears the in-memory invitation on offline and does not restore it after reconnect", async () => {
  mount();
  await screen.findByRole("button", {
    name: "Принять приглашение",
  });
  fireEvent(window, new Event("offline"));
  await screen.findByRole("heading", { name: "Нет подключения" });
  fireEvent(window, new Event("online"));
  await screen.findByText(/Секрет очищен/);
  expect(
    screen.queryByRole("button", { name: "Принять приглашение" }),
  ).not.toBeInTheDocument();
});

test("opening an invitation while already offline never captures its token for reconnect", async () => {
  vi.stubGlobal("navigator", { onLine: false });
  mount();
  await screen.findByRole("heading", { name: "Нет подключения" });
  vi.stubGlobal("navigator", { onLine: true });
  fireEvent(window, new Event("online"));
  await screen.findByText(/Секрет очищен/);
  expect(
    screen.queryByRole("button", { name: "Принять приглашение" }),
  ).not.toBeInTheDocument();
});
