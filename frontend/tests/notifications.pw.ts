import { test, expect, type Page } from "@playwright/test";
import { syntheticAddress } from "./session";
async function login(page: Page, email: string) {
  await page.setExtraHTTPHeaders({
    "X-Forwarded-For": syntheticAddress(test.info()),
  });
  await page.goto("/");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill("Synthetic-Only-583!");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("navigation")).toBeVisible();
}
async function csrf(page: Page) {
  return (await (await page.request.get("/api/v1/auth/csrf")).json()).csrfToken;
}
async function post(page: Page, path: string, data: unknown = {}) {
  return page.request.post("/api/v1/" + path, {
    headers: { "X-CSRFToken": await csrf(page) },
    data,
  });
}
async function capture(page: Page) {
  await expect(
    page.getByRole("status", { name: "Загрузка", exact: true }),
  ).toHaveCount(0);
  for (const width of [320, 390, 810, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await expect
      .poll(() =>
        page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      )
      .toBe(true);
    await page.screenshot({
      path: test.info().outputPath(`notifications-${width}.png`),
      fullPage: true,
    });
  }
}
test("real approval and publication produce one permitted notice each, reads reduce bell, stale open is neutral", async ({
  page,
  browser,
}) => {
  await login(page, "notify-coach@example.test");
  const pc = await browser.newContext();
  const parent = await pc.newPage();
  await login(parent, "notify-parent@example.test");
  await parent.goto("/parent/access");
  await parent
    .getByLabel("Имя или фамилия тренера", { exact: true })
    .fill("Notify");
  await parent
    .getByRole("button", { name: "Найти тренера", exact: true })
    .click();
  await parent
    .getByRole("button", { name: "Выбрать тренера", exact: true })
    .click();
  await parent
    .getByLabel("Сообщение тренеру", { exact: true })
    .fill("Synthetic contact");
  await parent
    .getByRole("button", { name: "Отправить запрос", exact: true })
    .click();
  await expect(
    parent.getByText("Ожидает решения", { exact: true }),
  ).toBeVisible();
  await page.goto("/coach/access");
  const request = page.locator("section.card").filter({
    has: page.getByRole("heading", {
      name: "Запрос: Notify Parent",
      exact: true,
    }),
  });
  const select = request.getByLabel("Проверенный представитель и ребёнок", {
    exact: true,
  });
  const proof = await select
    .locator("option")
    .filter({ hasText: "notify-parent@example.test" })
    .getAttribute("value");
  await select.selectOption(proof!);
  await request
    .getByRole("button", { name: "Одобрить доступ", exact: true })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(request.getByText("Одобрено", { exact: true })).toBeVisible();
  await parent.goto("/parent/notifications");
  await expect(
    parent.getByRole("link", {
      name: "Уведомления: непрочитанных 1",
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    parent.getByRole("listitem").filter({ hasText: "Запрос доступа одобрен" }),
  ).toHaveCount(1);
  await parent
    .getByRole("button", { name: "Отметить прочитанным", exact: true })
    .click();
  await expect(
    parent.getByRole("link", {
      name: "Уведомления: непрочитанных 0",
      exact: true,
    }),
  ).toBeVisible();
  const grants = await (await parent.request.get("/api/v1/me/children")).json();
  expect(grants.count).toBe(1);
  const g = grants.results[0];
  const records = await (
    await page.request.get(
      `/api/v1/players/${g.player_id}/assessments?team_id=${g.team_id}`,
    )
  ).json();
  const draft = records.results[0];
  expect(draft.status).toBe("draft");
  expect((await post(page, `assessments/${draft.id}/publish`)).status()).toBe(
    200,
  );
  expect((await post(page, `assessments/${draft.id}/publish`)).status()).toBe(
    409,
  );
  await parent.reload();
  await expect(
    parent.getByRole("link", {
      name: "Уведомления: непрочитанных 1",
      exact: true,
    }),
  ).toBeVisible();
  const publication = parent
    .getByRole("listitem")
    .filter({ hasText: "Опубликовано оценивание" });
  await expect(publication).toHaveCount(1);
  await expect(
    parent.getByText("Notify child Synthetic", { exact: true }),
  ).toHaveCount(0);
  await capture(parent);
  const old = await publication
    .getByRole("link", { name: "Открыть уведомление", exact: true })
    .getAttribute("href");
  await publication
    .getByRole("link", { name: "Открыть уведомление", exact: true })
    .click();
  await expect(parent).toHaveURL(
    new RegExp(`/assessments/${draft.id}\\?team_id=`),
  );
  await expect(
    parent.getByRole("listitem").filter({ hasText: "Synthetic passing" }),
  ).toContainText("80");
  await expect(
    parent.getByRole("link", { name: "Исправить", exact: true }),
  ).toHaveCount(0);
  const payload = await (
    await parent.request.get("/api/v1/notifications?role=parent")
  ).json();
  expect(
    payload.results.filter(
      (n: { type: string }) => n.type === "assessment_published",
    ),
  ).toHaveLength(1);
  expect(JSON.stringify(payload)).not.toContain("Notify child");
  expect(JSON.stringify(payload)).not.toContain("token=");
  // Keep the same SPA and its warmed assessment state for the second click.
  await parent
    .getByRole("link", { name: "Уведомления: непрочитанных 1", exact: true })
    .click();
  await expect(publication).toHaveCount(1);
  expect(
    (
      await post(page, `parent-access/${g.id}/revoke`, {
        reason: "Synthetic revocation",
      })
    ).status(),
  ).toBe(200);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const resolver = /\/api\/v1\/notifications\/[^/]+\/open\?role=parent$/;
  let requested = false;
  await parent.route(resolver, async (route) => {
    requested = true;
    await gate;
    await route.continue();
  });
  await publication
    .getByRole("link", { name: "Открыть уведомление", exact: true })
    .click();
  await expect.poll(() => requested).toBe(true);
  await expect(parent).toHaveURL(new RegExp(old! + "$"));
  await expect(
    parent.getByText("Synthetic passing", { exact: true }),
  ).toHaveCount(0);
  await expect(
    parent.getByText("Notify child Synthetic", { exact: true }),
  ).toHaveCount(0);
  release();
  await expect(
    parent.getByRole("heading", {
      name: "Объект больше недоступен",
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    parent.getByText("Notify child Synthetic", { exact: true }),
  ).toHaveCount(0);
  await expect(
    parent.getByRole("img", { name: "Фото футболиста", exact: true }),
  ).toHaveCount(0);
  expect(
    (
      await parent.request.get(
        `/api/v1/parent/players/${g.player_id}?team_id=${g.team_id}`,
      )
    ).status(),
  ).toBe(403);
  await parent.goto("/parent/notifications");
  await expect(
    parent.getByRole("listitem").filter({ hasText: "Опубликовано оценивание" }),
  ).toHaveCount(0);
  await expect(
    parent
      .getByRole("listitem")
      .filter({ hasText: "Доступ к карточке прекращён" }),
  ).toHaveCount(1);
  await parent
    .getByRole("button", { name: "Отметить все прочитанными", exact: true })
    .click();
  await expect(
    parent.getByRole("link", {
      name: "Уведомления: непрочитанных 0",
      exact: true,
    }),
  ).toBeVisible();
  await pc.close();
});
test("real invitation/cancellation opens only safe status, notification empty error retry and read-all", async ({
  page,
  browser,
}) => {
  await login(page, "notify-coach@example.test");
  const pc = await browser.newContext();
  const parent = await pc.newPage();
  await login(parent, "notify-invite@example.test");
  const route = /\/api\/v1\/notifications\?role=parent$/;
  await parent.route(route, (r) => r.abort());
  await parent.goto("/parent/notifications");
  await expect(parent.getByRole("alert").first()).toContainText(
    "Нет соединения",
  );
  await parent.unroute(route);
  await parent.getByRole("button", { name: "Повторить", exact: true }).click();
  await expect(
    parent.getByText("Уведомлений пока нет.", { exact: true }),
  ).toBeVisible();
  const teams = await (await page.request.get("/api/v1/teams")).json();
  const team = teams.results.find(
    (t: { name: string }) => t.name === "FE09 team",
  );
  const roster = await (
    await page.request.get(`/api/v1/teams/${team.id}/players`)
  ).json();
  const player = roster.results[0];
  const evidence = await (
    await page.request.get(
      `/api/v1/access-evidence?team_id=${team.id}&player_id=${player.player_id}`,
    )
  ).json();
  const proof = evidence.results.find(
    (e: { contact: string }) => e.contact === "notify-invite@example.test",
  );
  const create = await post(page, "player-invitations", {
    evidence_id: proof.id,
  });
  expect(create.status()).toBe(201);
  const invitation = await create.json();
  await parent.reload();
  await expect(
    parent
      .getByRole("listitem")
      .filter({ hasText: "Новое приглашение представителю" }),
  ).toHaveCount(1);
  await parent
    .getByRole("link", { name: "Открыть уведомление", exact: true })
    .click();
  await expect(
    parent.getByRole("heading", {
      name: "Статус приглашения представителю",
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    parent.getByText("Ожидает принятия", { exact: true }),
  ).toBeVisible();
  await expect(
    parent.getByText("Notify child Synthetic", { exact: true }),
  ).toHaveCount(0);
  expect(
    (await post(page, `player-invitations/${invitation.id}/cancel`)).status(),
  ).toBe(200);
  await parent.goto("/parent/notifications");
  const cancelled = parent
    .getByRole("listitem")
    .filter({ hasText: "Приглашение представителя отменено" });
  await expect(cancelled).toHaveCount(1);
  await cancelled
    .getByRole("link", { name: "Открыть уведомление", exact: true })
    .click();
  await expect(parent.getByText("Отменено", { exact: true })).toBeVisible();
  expect(
    (
      await post(parent, "player-invitations/accept", {
        token: invitation.token,
      })
    ).status(),
  ).toBe(409);
  expect(
    (await (await parent.request.get("/api/v1/me/children")).json()).count,
  ).toBe(0);
  await parent.goto("/parent/notifications");
  await parent
    .getByRole("button", { name: "Отметить все прочитанными", exact: true })
    .click();
  await expect(
    parent.getByRole("link", {
      name: "Уведомления: непрочитанных 0",
      exact: true,
    }),
  ).toBeVisible();
  await pc.close();
});
