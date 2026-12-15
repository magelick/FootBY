import { createQueryClient } from "../src/app/query-client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  cleanup,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import {
  QueryClient,
  QueryClientProvider,
  onlineManager,
} from "@tanstack/react-query";
import { App } from "../src/app/App";
import { useContext } from "../src/app/context";
import { api, forgetCsrf } from "../src/shared/api";
const user = {
  id: "synthetic-user",
  first_name: "Test",
  last_name: "User",
  email: "synthetic@example.test",
  status: "active",
  roles: ["coach", "parent"],
};
const clients: QueryClient[] = [];
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
function mount(path = "/coach/teams") {
  const client = createQueryClient();
  client.setDefaultOptions({
    ...client.getDefaultOptions(),
    queries: { ...client.getDefaultOptions().queries, gcTime: Infinity },
  });
  clients.push(client);
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}
beforeEach(() => {
  onlineManager.setOnline(true);
  forgetCsrf();
  useContext.getState().setRole("coach");
  vi.stubGlobal("navigator", { onLine: true });
});
afterEach(() => {
  cleanup();
  clients.splice(0).forEach((c) => c.clear());
  vi.unstubAllGlobals();
});
function transport() {
  let revoked = false;
  const fetcher = vi.fn(async (input: string) => {
    if (input.endsWith("/me")) return json(user);
    if (input.endsWith("/auth/csrf")) return json({ csrfToken: "synthetic" });
    if (input.endsWith("/teams"))
      return revoked
        ? json({}, 403)
        : json([{ id: "private-team", name: "Private loaded team" }]);
    if (input.endsWith("/auth/logout"))
      return new Response(null, { status: 204 });
    if (input.endsWith("/me/role-context")) return json({ role: "parent" });
    if (input.endsWith("/me/children")) return json({ results: [] });
    throw new Error("Unexpected request: " + input);
  });
  vi.stubGlobal("fetch", fetcher);
  return {
    revoke: () => {
      revoked = true;
    },
    fetcher,
  };
}
test("revoked response purges already loaded data and every private Query entry", async () => {
  const server = transport();
  const client = mount();
  await screen.findByText("Private loaded team");
  client.setQueryData(["coach", "previous-child"], {
    name: "Previous private child",
  });
  server.revoke();
  await client.invalidateQueries({ queryKey: ["coach", "teams"] });
  await screen.findByText("Доступ недоступен или отозван.");
  expect(screen.queryByText("Private loaded team")).not.toBeInTheDocument();
  await waitFor(() => {
    expect(client.getQueryData(["coach", "teams", "single"])).toBeUndefined();
    expect(
      client
        .getQueriesData({ predicate: (q) => q.queryKey[0] !== "session" })
        .every(([, data]) => data === undefined),
    ).toBe(true);
    expect(client.getQueryData(["coach", "previous-child"])).toBeUndefined();
  });
});
test("switching role purges dormant queries belonging to the previous context", async () => {
  transport();
  const client = mount();
  await screen.findByText("Private loaded team");
  client.setQueryData(["coach", "previous-child"], {
    name: "Previous private child",
  });
  fireEvent.click(screen.getByRole("link", { name: "Настройки" }));
  fireEvent.change(screen.getByLabelText("Рабочее пространство"), {
    target: { value: "parent" },
  });
  await screen.findByRole("link", { name: "Ребёнок" });
  expect(client.getQueryData(["coach", "previous-child"])).toBeUndefined();
  expect(screen.queryByText("Private loaded team")).not.toBeInTheDocument();
  expect(client.getQueryData(["session"])).toMatchObject({ id: user.id });
});
test("offline removes private entries and user details while displaying only the shell", async () => {
  transport();
  const client = mount();
  await screen.findByText("Private loaded team");
  client.setQueryData(["coach", "previous-child"], {
    name: "Previous private child",
  });
  fireEvent(window, new Event("offline"));
  await screen.findByRole("heading", { name: "Нет подключения" });
  expect(screen.queryByText("Private loaded team")).not.toBeInTheDocument();
  expect(client.getQueryData(["coach", "previous-child"])).toBeUndefined();
  expect(client.getQueryData(["session"])).toBeNull();
});
test("logout removes dormant private data and account identity", async () => {
  transport();
  const client = mount();
  await screen.findByText("Private loaded team");
  client.setQueryData(["coach", "previous-child"], {
    name: "Previous private child",
  });
  fireEvent.click(screen.getByRole("link", { name: "Настройки" }));
  fireEvent.click(screen.getByRole("button", { name: "Выйти" }));
  fireEvent.click(await screen.findByRole("button", { name: "Подтвердить" }));
  await screen.findByRole("heading", { name: "Вход в кабинет" });
  expect(client.getQueryData(["coach", "previous-child"])).toBeUndefined();
  expect(client.getQueryData(["session"])).toBeNull();
});
test("real form locks pending submit, sends one POST and renders API field errors", async () => {
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  const fetcher = vi.fn((input: string) =>
    input.endsWith("/auth/login")
      ? pending
      : Promise.resolve(
          input.endsWith("/auth/csrf")
            ? json({ csrfToken: "synthetic" })
            : json({}, 403),
        ),
  );
  vi.stubGlobal("fetch", fetcher);
  mount("/login");
  await screen.findByRole("heading", { name: "Вход в кабинет" });
  fireEvent.change(screen.getByLabelText("Email", { exact: true }), {
    target: { value: "synthetic@example.test" },
  });
  fireEvent.change(screen.getByLabelText("Пароль", { exact: true }), {
    target: { value: "Synthetic-Only-583!" },
  });
  const submit = screen.getByRole("button", { name: "Войти" });
  fireEvent.click(submit);
  await waitFor(() => expect(submit).toBeDisabled());
  fireEvent.click(submit);
  await waitFor(() =>
    expect(
      fetcher.mock.calls.filter(([url]) => url.endsWith("/auth/login")),
    ).toHaveLength(1),
  );
  finish(json({ field_errors: { email: ["Сервер отклонил email"] } }, 400));
  await screen.findByText("Сервер отклонил email");
  expect(submit).not.toBeDisabled();
});
test("pending list has a loading state distinct from empty data", async () => {
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string) =>
      input.endsWith("/teams") ? pending : Promise.resolve(json(user)),
    ),
  );
  mount();
  await screen.findByRole("navigation");
  expect(screen.getByRole("status")).toHaveTextContent("Загрузка");
  expect(screen.queryByText("Здесь пока нет данных.")).not.toBeInTheDocument();
  finish(json([]));
  await screen.findByText("Здесь пока нет данных.");
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
});

test("team queries preserve typed data across list and dashboard navigation", async () => {
  const team = {
    id: "private-team",
    name: "Private loaded team",
    role: "primary",
    status: "active",
    player_count: 0,
    birth_year: 2014,
    age_category: "",
    city: "",
    description: "",
    logo: "",
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) =>
      input.endsWith("/me")
        ? json(user)
        : input.endsWith("/teams")
          ? json({ count: 1, next: null, previous: null, results: [team] })
          : input.endsWith("/dashboard")
            ? json({ teams: 1, players: 0, pending_requests: 0, latest: [] })
            : json({}, 404),
    ),
  );
  mount("/coach");
  await screen.findByLabelText("Выбранная команда");
  fireEvent.click(screen.getByRole("link", { name: "Команды" }));
  await screen.findByRole("heading", { name: "Мои команды" });
  fireEvent.click(screen.getByRole("link", { name: "Главная" }));
  expect(await screen.findByLabelText("Выбранная команда")).toHaveValue(
    "private-team",
  );
  await screen.findByRole("heading", { name: "Последние оценки" });
});

test("offline mutations fail immediately and are never queued for reconnection", async () => {
  const client = createQueryClient();
  clients.push(client);
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  vi.stubGlobal("navigator", { onLine: false });
  onlineManager.setOnline(false);
  const mutation = client.getMutationCache().build(client, {
    mutationFn: () => api("auth/logout", { method: "POST" }),
  });
  await expect(mutation.execute(undefined)).rejects.toMatchObject({
    status: 0,
  });
  expect(mutation.state.isPaused).toBe(false);
  onlineManager.setOnline(true);
  await Promise.resolve();
  expect(fetcher).not.toHaveBeenCalled();
});
