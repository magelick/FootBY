import { MemoryRouter, Routes, Route } from "react-router-dom";
import { AssessmentPage } from "../src/features/assessments";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/app/query-client";
import { usePrivateData } from "../src/shared/queries";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function Probe() {
  const q = usePrivateData<{ name: string }>("parent", "synthetic-private");
  if (q.isPending) return <p>Loading</p>;
  if (q.error) return <p role="alert">Denied</p>;
  return <p>{q.data?.name}</p>;
}
test("denied query keeps visible error after private cache purge instead of returning to endless loading", async () => {
  let denied = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      denied
        ? Response.json(
            { code: "forbidden", field_errors: {} },
            { status: 403 },
          )
        : Response.json({ name: "Synthetic private data" }),
    ),
  );
  const qc = createQueryClient();
  render(
    <QueryClientProvider client={qc}>
      <Probe />
    </QueryClientProvider>,
  );
  await screen.findByText("Synthetic private data");
  denied = true;
  await act(async () => {
    await qc.invalidateQueries({ queryKey: ["parent"] });
  });
  await screen.findByRole("alert");
  await waitFor(() =>
    expect(screen.queryByText("Loading")).not.toBeInTheDocument(),
  );
  expect(screen.queryByText("Synthetic private data")).not.toBeInTheDocument();
  expect(
    qc
      .getQueryCache()
      .getAll()
      .filter((q) => q.queryKey[0] !== "session")
      .every((q) => q.state.data === undefined),
  ).toBe(true);
});

test("assessment denial is visible while parallel methodology request is still pending", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input) =>
      String(input).includes("methodologies")
        ? new Promise<Response>(() => {})
        : Response.json(
            { code: "forbidden", field_errors: {} },
            { status: 403 },
          ),
    ),
  );
  const qc = createQueryClient();
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter
        initialEntries={[
          "/parent/children/child/assessments/record?team_id=team",
        ]}
      >
        <Routes>
          <Route
            path="/parent/children/:playerId/assessments/:assessmentId"
            element={<AssessmentPage role="parent" />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByRole("alert");
  expect(screen.queryByText("Загрузка…")).not.toBeInTheDocument();
});

test("parent assessment retry never requests a disabled coach card", async () => {
  const fetcher = vi.fn(async (input) =>
    String(input).includes("methodologies")
      ? Response.json({ results: [], next: null, count: 0 })
      : Response.json({ code: "forbidden", field_errors: {} }, { status: 403 }),
  );
  vi.stubGlobal("fetch", fetcher);
  const qc = createQueryClient();
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter
        initialEntries={[
          "/parent/children/child/assessments/record?team_id=team",
        ]}
      >
        <Routes>
          <Route
            path="/parent/children/:playerId/assessments/:assessmentId"
            element={<AssessmentPage role="parent" />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByRole("alert");
  fireEvent.click(screen.getByRole("button", { name: "Повторить" }));
  await waitFor(() =>
    expect(
      fetcher.mock.calls.filter(([url]) =>
        String(url).includes("parent/assessments/record"),
      ).length,
    ).toBeGreaterThan(1),
  );
  expect(
    fetcher.mock.calls.some(([url]) => String(url).includes("/teams/")),
  ).toBe(false);
});
test("new assessment retry never fetches a disabled undefined record", async () => {
  const fetcher = vi.fn(async (input) =>
    String(input).includes("/teams/")
      ? Response.json({ id: "child", team_id: "team", can_assess: true })
      : Response.json({ code: "server", field_errors: {} }, { status: 500 }),
  );
  vi.stubGlobal("fetch", fetcher);
  const qc = createQueryClient();
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter
        initialEntries={["/coach/teams/team/players/child/assessments/new"]}
      >
        <Routes>
          <Route
            path="/coach/teams/:teamId/players/:playerId/assessments/new"
            element={<AssessmentPage mode="new" />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByRole("alert");
  fireEvent.click(screen.getByRole("button", { name: "Повторить" }));
  await waitFor(() =>
    expect(
      fetcher.mock.calls.filter(([url]) =>
        String(url).includes("methodologies"),
      ).length,
    ).toBeGreaterThan(1),
  );
  expect(
    fetcher.mock.calls.some(([url]) =>
      String(url).includes("assessments/undefined"),
    ),
  ).toBe(false);
});
