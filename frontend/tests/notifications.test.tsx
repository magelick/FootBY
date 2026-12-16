import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import {
  Link,
  MemoryRouter,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/app/query-client";
import { NotificationOpen } from "../src/features/notifications";
import { usePrivateData } from "../src/shared/queries";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function PrivateAssessment() {
  const query = usePrivateData<{ comment: string }>(
    "parent",
    "parent/assessments/private?team_id=team",
  );
  return <p>{query.data?.comment}</p>;
}
function Location() {
  return <output aria-label="Current route">{useLocation().pathname}</output>;
}
test("repeat SPA notification opening waits for fresh permission despite warmed target and private caches", async () => {
  let revoked = false;
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  const target = "/parent/children/child/assessments/private";
  const fetcher = vi.fn(async (input: string) => {
    if (input.includes("/notifications/notice/open"))
      return revoked ? pending : Response.json({ target });
    if (input.includes("/parent/assessments/private"))
      return revoked
        ? new Promise<Response>(() => {})
        : Response.json({ comment: "Previously loaded private assessment" });
    throw new Error("Unexpected request: " + input);
  });
  vi.stubGlobal("fetch", fetcher);
  const qc = createQueryClient();
  // Retain both caches to exercise the resolver independently of GC timing.
  qc.setDefaultOptions({
    queries: { retry: false, gcTime: Infinity, staleTime: Infinity },
  });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/parent/notifications/notice"]}>
        <Location />
        <Link to="/parent/notifications">Centre</Link>
        <Link to="/parent/notifications/notice">Open again</Link>
        <Routes>
          <Route
            path="/parent/notifications/:notificationId"
            element={<NotificationOpen role="parent" />}
          />
          <Route path={target} element={<PrivateAssessment />} />
          <Route path="/parent/notifications" element={<h1>Centre</h1>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByText("Previously loaded private assessment");
  fireEvent.click(screen.getByRole("link", { name: "Centre" }));
  await screen.findByRole("heading", { name: "Centre" });
  qc.setQueryData(
    ["parent", "notifications/notice/open?role=parent", "single"],
    { target },
  );
  expect(
    qc.getQueryData([
      "parent",
      "parent/assessments/private?team_id=team",
      "single",
    ]),
  ).toBeTruthy();
  revoked = true;
  fireEvent.click(screen.getByRole("link", { name: "Open again" }));
  await waitFor(() =>
    expect(
      fetcher.mock.calls.filter(([url]) =>
        url.includes("/notifications/notice/open"),
      ),
    ).toHaveLength(2),
  );
  expect(screen.getByLabelText("Current route")).toHaveTextContent(
    "/parent/notifications/notice",
  );
  expect(
    screen.queryByText("Previously loaded private assessment"),
  ).not.toBeInTheDocument();
  await act(async () =>
    finish(Response.json({ code: "not_found" }, { status: 404 })),
  );
  await screen.findByRole("heading", { name: "Объект больше недоступен" });
  expect(screen.getByLabelText("Current route")).toHaveTextContent(
    "/parent/notifications/notice",
  );
  expect(
    screen.queryByText("Previously loaded private assessment"),
  ).not.toBeInTheDocument();
  expect(
    qc
      .getQueriesData({ predicate: (q) => q.queryKey[0] !== "session" })
      .every(([, data]) => data === undefined),
  ).toBe(true);
  qc.clear();
});
