import { syntheticAddress } from "./session";
import { test, expect, type Page } from "@playwright/test";
import { decodeQrScreenshot } from "./qr-decode";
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
async function access(page: Page) {
  await page.goto("/coach/teams");
  await page
    .locator(".card")
    .filter({
      has: page.getByRole("heading", { name: "FE07 team", exact: true }),
    })
    .getByRole("link", { name: "Открыть состав", exact: true })
    .click();
  await page
    .getByRole("listitem")
    .filter({ hasText: "Access child Synthetic" })
    .getByRole("link", { name: "Открыть", exact: true })
    .click();
  await page
    .getByRole("link", {
      name: "Управлять доступом представителей",
      exact: true,
    })
    .click();
  await expect(
    page.getByRole("heading", { name: "Доступ представителей", exact: true }),
  ).toBeVisible();
}
async function confirm(page: Page) {
  await page
    .getByRole("dialog")
    .last()
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
}
async function screenshots(page: Page, prefix: string) {
  await expect(
    page.getByRole("status", { name: "Загрузка", exact: true }),
  ).toHaveCount(0);
  for (const width of [320, 390, 810, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: test.info().outputPath(`${prefix}-${width}.png`),
      fullPage: true,
    });
  }
}
test("real adult search request proof approval then private card/photo revoke and safe history", async ({
  page,
  browser,
}) => {
  const parentContext = await browser.newContext();
  const parent = await parentContext.newPage();
  await login(parent, "access-parent@example.test");
  await parent.goto("/parent/access");
  await parent
    .getByLabel("Имя или фамилия тренера", { exact: true })
    .fill("Hidden other child");
  await parent
    .getByRole("button", { name: "Найти тренера", exact: true })
    .click();
  await expect(parent.getByText("Здесь пока нет данных.")).toBeVisible();
  await parent
    .getByLabel("Имя или фамилия тренера", { exact: true })
    .fill("Access");
  await parent
    .getByRole("button", { name: "Найти тренера", exact: true })
    .click();
  await parent
    .getByRole("button", { name: "Выбрать тренера", exact: true })
    .click();
  await parent
    .getByLabel("Сообщение тренеру", { exact: true })
    .fill("Synthetic contact without child PII");
  await parent
    .getByRole("button", { name: "Отправить запрос", exact: true })
    .dblclick();
  await expect(
    parent.getByText("Ожидает решения", { exact: true }),
  ).toBeVisible();
  await screenshots(parent, "parent-request");
  await login(page, "access-coach@example.test");
  await page.goto("/coach/access");
  const request = page.locator("section.card").filter({
    has: page.getByRole("heading", {
      name: "Запрос: Test User",
      exact: true,
    }),
  });
  await expect(
    request.getByText("Synthetic contact without child PII"),
  ).toBeVisible();
  const proof = request.getByLabel("Проверенный представитель и ребёнок", {
    exact: true,
  });
  const proofId = await proof
    .locator("option")
    .filter({ hasText: "Access child Synthetic" })
    .getAttribute("value");
  await proof.selectOption(proofId!);
  await screenshots(page, "coach-request");
  await request
    .getByRole("button", { name: "Одобрить доступ", exact: true })
    .click();
  await confirm(page);
  await expect(request.getByText("Одобрено", { exact: true })).toBeVisible();
  await parent.goto("/parent/children");
  await parent
    .getByRole("link", { name: "Открыть карточку", exact: true })
    .click();
  const oldUrl = parent.url();
  await expect(
    parent.getByRole("heading", {
      name: "Access child Synthetic",
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    parent.getByRole("img", { name: "Фото футболиста", exact: true }),
  ).toBeVisible();
  await expect(
    parent.getByRole("link", { name: "Редактировать данные", exact: true }),
  ).toHaveCount(0);
  const grants = await (await parent.request.get("/api/v1/me/children")).json();
  expect(grants.count).toBe(1);
  const card = await (
    await parent.request.get(
      `/api/v1/parent/players/${grants.results[0].player_id}?team_id=${grants.results[0].team_id}`,
    )
  ).json();
  const asset = card.photo_id;
  expect(asset).toBeTruthy();
  const blob = await parent
    .getByRole("img", { name: "Фото футболиста", exact: true })
    .getAttribute("src");
  await parent.evaluate(() => {
    const state = window as typeof window & { revokedUrls: string[] };
    state.revokedUrls = [];
    const original = URL.revokeObjectURL.bind(URL);
    URL.revokeObjectURL = (url: string) => {
      state.revokedUrls.push(url);
      original(url);
    };
  });
  await access(page);
  await screenshots(page, "child-access");
  await page
    .getByRole("button", { name: "Отозвать доступ", exact: true })
    .click();
  await page
    .getByLabel("Причина прекращения доступа", { exact: true })
    .fill("Synthetic authority review");
  await page
    .getByRole("button", {
      name: "Подтвердить прекращение доступа",
      exact: true,
    })
    .click();
  await confirm(page);
  await expect(
    page.getByText("Отозван · Выдан", { exact: false }),
  ).toBeVisible();
  await parent
    .getByRole("button", { name: "Проверить актуальный доступ", exact: true })
    .click();
  await expect(
    parent.getByRole("heading", {
      name: "Access child Synthetic",
      exact: true,
    }),
  ).toHaveCount(0);
  await expect(
    parent.getByRole("img", { name: "Фото футболиста", exact: true }),
  ).toHaveCount(0);
  expect(
    await parent.evaluate(
      () => (window as typeof window & { revokedUrls: string[] }).revokedUrls,
    ),
  ).toContain(blob);
  await parent.reload();
  await expect(parent.getByRole("alert").first()).toContainText(
    "Доступ недоступен",
  );
  await expect(
    parent.getByRole("img", { name: "Фото футболиста" }),
  ).toHaveCount(0);
  expect(
    (await parent.request.get(`/api/v1/parent/media/${asset}`)).status(),
  ).toBe(403);
  expect(
    (
      await parent.request.get(
        oldUrl.replace(/.*\/parent\/children\//, "/api/v1/parent/players/"),
      )
    ).status(),
  ).toBe(403);
  await parent.goto("/parent/access");
  await expect(parent.getByText("Одобрено", { exact: true })).toBeVisible();
  await expect(
    parent.getByText("Synthetic authority review", { exact: false }),
  ).toBeVisible();
  await parentContext.close();
});
test("actual raster QR decodes into fragment URL accepted after login once, no storage or external token", async ({
  page,
  browser,
}) => {
  await login(page, "access-coach@example.test");
  await access(page);
  const select = page.getByLabel("Проверенный представитель и ребёнок", {
    exact: true,
  });
  const value = await select
    .locator("option")
    .filter({ hasText: "access-invite@example.test" })
    .getAttribute("value");
  await select.selectOption(value!);
  await page
    .getByRole("button", {
      name: "Создать одноразовое приглашение",
      exact: true,
    })
    .click();
  const link = await page
    .getByLabel("Одноразовая ссылка", { exact: true })
    .inputValue();
  const svg = page.getByRole("img", {
    name: "QR одноразового приглашения",
    exact: true,
  });
  await expect(svg).toBeVisible();
  const size = Number(await svg.getAttribute("data-size"));
  const decoded = decodeQrScreenshot(await svg.screenshot(), size);
  expect(decoded).toBe(link);
  const token = new URL(decoded).hash.slice(7);
  expect(token.length).toBeGreaterThan(30);
  expect(decoded).not.toContain("Access child");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Закрыть", exact: true })
    .click();
  await expect(
    page.getByLabel("Одноразовая ссылка", { exact: true }),
  ).toHaveCount(0);
  const rc = await browser.newContext();
  const parent = await rc.newPage();
  const transmitted: string[] = [];
  parent.on("request", (r) => {
    if (r.url().includes(token) || r.postData()?.includes(token))
      transmitted.push(r.url());
  });
  await parent.goto(decoded);
  await expect(parent).toHaveURL(/\/parent-invitations$/);
  await parent
    .getByLabel("Email", { exact: true })
    .fill("access-invite@example.test");
  await parent
    .getByLabel("Пароль", { exact: true })
    .fill("Synthetic-Only-583!");
  await parent.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(
    parent.getByRole("button", { name: "Принять приглашение", exact: true }),
  ).toBeVisible();
  expect(
    await parent.evaluate(() => JSON.stringify([localStorage, sessionStorage])),
  ).not.toContain(token);
  await parent
    .getByRole("button", { name: "Принять приглашение", exact: true })
    .click();
  await expect(
    parent.getByRole("heading", {
      name: "Access child Synthetic",
      exact: true,
    }),
  ).toBeVisible();
  expect(transmitted).toEqual([
    "http://127.0.0.1:4173/api/v1/player-invitations/accept",
  ]);
  await parent.goto(decoded);
  await parent
    .getByRole("button", { name: "Принять приглашение", exact: true })
    .click();
  await expect(parent.getByRole("alert").first()).toContainText(
    "Данные изменились",
  );
  await expect(
    parent.getByRole("button", { name: "Принять приглашение", exact: true }),
  ).toHaveCount(0);
  await rc.close();
});

test("accepted assessment-only invitation opens permitted published history without profile or media", async ({
  page,
  browser,
}) => {
  await login(page, "access-coach@example.test");
  await access(page);
  const proof = await page
    .getByLabel("Проверенный представитель и ребёнок", { exact: true })
    .locator("option")
    .filter({ hasText: "access-scope@example.test" })
    .getAttribute("value");
  const csrf = (await (await page.request.get("/api/v1/auth/csrf")).json())
    .csrfToken;
  const issued = await page.request.post("/api/v1/player-invitations", {
    headers: { "X-CSRFToken": csrf },
    data: { evidence_id: proof },
  });
  expect(issued.status()).toBe(201);
  const invitation = await issued.json();
  const rc = await browser.newContext();
  const parent = await rc.newPage();
  await login(parent, "access-scope@example.test");
  await parent.goto(`/parent-invitations#token=${invitation.token}`);
  await parent
    .getByRole("button", { name: "Принять приглашение", exact: true })
    .click();
  await expect(parent).toHaveURL(
    /children\/[0-9a-f-]{36}\/assessments\?team_id=/,
  );
  await expect(
    parent.getByRole("heading", { name: "Опубликованные оценки", exact: true }),
  ).toBeVisible();
  await expect(parent.getByRole("table").first()).toBeVisible();
  const grants = await (await parent.request.get("/api/v1/me/children")).json();
  expect(grants.count).toBe(1);
  expect(grants.results[0].effective_scope).toEqual(["assessments"]);
  expect(
    (
      await parent.request.get(
        `/api/v1/parent/players/${grants.results[0].player_id}?team_id=${grants.results[0].team_id}`,
      )
    ).status(),
  ).toBe(403);
  await expect(
    parent.getByRole("img", { name: "Фото футболиста", exact: true }),
  ).toHaveCount(0);
  await expect(
    parent.getByRole("link", { name: "Редактировать данные", exact: true }),
  ).toHaveCount(0);
  await rc.close();
});
