import { test, expect, type Page } from "@playwright/test";
import { syntheticAddress } from "./session";
async function login(page: Page, email = "privacy-parent@example.test") {
  await page.setExtraHTTPHeaders({
    "X-Forwarded-For": syntheticAddress(test.info()),
  });
  await page.goto("/");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill("Synthetic-Only-583!");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("navigation")).toBeVisible();
}
async function capture(page: Page, name: string) {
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
      path: test.info().outputPath(`${name}-${width}.png`),
      fullPage: true,
    });
  }
}
async function contextFor(page: Page, name: string) {
  const all = await (
    await page.request.get("/api/v1/parent/privacy-contexts")
  ).json();
  return all.results.find((x: { label: string }) => x.label.includes(name)) as {
    id: string;
    player_id: string;
    team_id: string;
  };
}
async function provide(page: Page) {
  await page
    .getByRole("button", {
      name: "Ознакомиться с документом · synthetic-fe08-v1",
      exact: true,
    })
    .click();
  const dialog = page.getByRole("dialog");
  await expect(
    dialog.getByRole("region", {
      name: "Текст информационного документа",
      exact: true,
    }),
  ).toContainText("Synthetic test-only operator text");
  await expect(
    dialog.getByRole("button", { name: "Предоставить согласие", exact: true }),
  ).toBeDisabled();
  await dialog.getByRole("checkbox").check();
  await dialog
    .getByRole("button", { name: "Предоставить согласие", exact: true })
    .dblclick();
  await expect(dialog).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "История согласий", exact: true }),
  ).toBeVisible();
}
async function csrf(page: Page) {
  return (await (await page.request.get("/api/v1/auth/csrf")).json()).csrfToken;
}
test("parent dashboard switches two permitted children and never opens third child or coach drafts", async ({
  page,
  browser,
}) => {
  await login(page);
  const select = page.getByLabel("Выберите разрешённого ребёнка", {
    exact: true,
  });
  await expect(select.locator("option")).toHaveCount(2);
  await select.selectOption({ label: "Privacy first Synthetic" });
  await expect(
    page.getByRole("heading", {
      name: "Последняя опубликованная оценка",
      exact: true,
    }),
  ).toBeVisible();
  await capture(page, "parent-home");
  await select.selectOption({ label: "Privacy second Synthetic" });
  await expect(
    page.getByRole("heading", {
      name: "Privacy second Synthetic",
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    page.getByText("Просмотр оценок не входит в текущий объём доступа."),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Privacy first Synthetic", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("heading", {
      name: "Последняя опубликованная оценка",
      exact: true,
    }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: "Новое оценивание", exact: true }),
  ).toHaveCount(0);
  const rc = await browser.newContext();
  const coach = await rc.newPage();
  await login(coach, "privacy-coach@example.test");
  const teams = await (await coach.request.get("/api/v1/teams")).json();
  const team = teams.results.find(
    (t: { name: string }) => t.name === "FE08 team",
  );
  const roster = await (
    await coach.request.get(`/api/v1/teams/${team.id}/players`)
  ).json();
  const foreign = roster.results.find(
    (r: { first_name: string; player_id: string }) =>
      r.first_name === "Privacy foreign",
  );
  expect(foreign).toBeTruthy();
  await page.goto(`/parent/children/${foreign.player_id}?team_id=${team.id}`);
  await expect(page.getByRole("alert").first()).toContainText(
    "Доступ недоступен",
  );
  await expect(
    page.getByRole("heading", {
      name: "Privacy foreign Synthetic",
      exact: true,
    }),
  ).toHaveCount(0);
  await rc.close();
});
test("real consent receipt waits for operator processing basis, withdrawal blocks photo while other basis preserves card", async ({
  page,
  browser,
}) => {
  await login(page);
  const ctx = await contextFor(page, "Privacy first");
  const path = `/parent/privacy/${ctx.id}`;
  await page.goto(path);
  await expect(
    page.getByText("Обработка сейчас: не разрешена", { exact: true }),
  ).toBeVisible();
  await provide(page);
  const detail = await (
    await page.request.get(`/api/v1/parent/privacy-contexts/${ctx.id}`)
  ).json();
  expect(detail.consents).toHaveLength(1);
  const receipt = detail.consents[0];
  expect(receipt.effective_status).toBe("active");
  const base = await (
    await page.request.get(
      `/api/v1/parent/players/${ctx.player_id}?team_id=${ctx.team_id}`,
    )
  ).json();
  expect(base.photo_id).toBeNull();
  const rc = await browser.newContext();
  const operator = await rc.newPage();
  await login(operator, "operator@example.test");
  const headers = { "X-CSRFToken": await csrf(operator) };
  const data = {
    subject_id: ctx.player_id,
    scope_id: ctx.team_id,
    purpose: "photo",
    kind: "consent",
    document_version: "synthetic-fe08-v1",
    reference: "synthetic-approved-after-receipt",
    consent: receipt.id,
    valid_until: receipt.review_at,
    review_at: receipt.review_at,
  };
  const approved = await operator.request.post("/api/v1/processing-bases", {
    headers,
    data,
  });
  expect(approved.status()).toBe(201);
  await page.goto(`/parent/children/${ctx.player_id}?team_id=${ctx.team_id}`);
  await expect(
    page.getByRole("img", { name: "Фото футболиста", exact: true }),
  ).toBeVisible();
  const available = await (
    await page.request.get(
      `/api/v1/parent/players/${ctx.player_id}?team_id=${ctx.team_id}`,
    )
  ).json();
  const asset = available.photo_id;
  await page.goto(path);
  await capture(page, "child-consents");
  await page
    .getByRole("button", { name: "Отозвать согласие", exact: true })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(
    page.getByRole("listitem").filter({ hasText: "Согласие отозвано" }),
  ).toHaveCount(1);
  expect(
    (await page.request.get(`/api/v1/parent/media/${asset}`)).status(),
  ).toBe(403);
  const main = await page.request.get(
    `/api/v1/parent/players/${ctx.player_id}?team_id=${ctx.team_id}`,
  );
  expect(main.status()).toBe(200);
  expect((await main.json()).photo_id).toBeNull();
  const independent = await operator.request.post("/api/v1/processing-bases", {
    headers,
    data: {
      ...data,
      kind: "other",
      reference: "synthetic-independent-other",
      consent: null,
    },
  });
  expect(independent.status()).toBe(201);
  expect(
    (await page.request.get(`/api/v1/parent/media/${asset}`)).status(),
  ).toBe(200);
  await page.reload();
  await expect(
    page.getByRole("listitem").filter({ hasText: "Согласие отозвано" }),
  ).toHaveCount(1);
  await expect(
    page.getByText("Обработка сейчас: разрешена действующим основанием", {
      exact: true,
    }),
  ).toHaveCount(3);
  await rc.close();
});
test("view abandonment leaves own consent receipt and stop request available without disclosing child profile", async ({
  page,
}) => {
  await login(page);
  const ctx = await contextFor(page, "Privacy second");
  await page.goto(`/parent/privacy/${ctx.id}`);
  await provide(page);
  const detail = await (
    await page.request.get(`/api/v1/parent/privacy-contexts/${ctx.id}`)
  ).json();
  const receipt = detail.consents[0];
  await page.goto("/parent/access");
  const grant = page.getByRole("listitem").filter({
    has: page.getByText("Privacy second Synthetic", { exact: true }),
  });
  await grant
    .getByRole("button", { name: "Отказаться от просмотра", exact: true })
    .click();
  await page
    .getByLabel("Причина прекращения доступа", { exact: true })
    .fill("Synthetic viewing only");
  await page
    .getByRole("button", {
      name: "Подтвердить прекращение доступа",
      exact: true,
    })
    .click();
  await page
    .getByRole("dialog")
    .last()
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(
    page.getByText("Synthetic viewing only", { exact: false }),
  ).toBeVisible();
  await page.goto(`/parent/privacy/${ctx.id}`);
  await expect(
    page.getByRole("listitem").filter({ hasText: "Согласие действует" }),
  ).toHaveCount(1);
  await expect(
    page.getByText("Privacy second Synthetic", { exact: true }),
  ).toHaveCount(0);
  const after = await (
    await page.request.get(`/api/v1/parent/privacy-contexts/${ctx.id}`)
  ).json();
  expect(after.consents[0].id).toBe(receipt.id);
  expect(after.consents[0].effective_status).toBe("active");
  await page
    .getByRole("button", {
      name: "Прочитать предоставленную версию",
      exact: true,
    })
    .click();
  await expect(
    page.getByRole("region", {
      name: "Текст информационного документа",
      exact: true,
    }),
  ).toContainText("Synthetic test-only");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Закрыть", exact: true })
    .click();
  await page.goto("/parent/settings");
  await page
    .getByLabel("Кого касается обращение", { exact: true })
    .selectOption(ctx.player_id);
  await page.getByLabel("Вид обращения", { exact: true }).selectOption("stop");
  await page
    .getByLabel("Описание обращения (необязательно)", { exact: true })
    .fill("Synthetic stop request, no document uploads");
  await page
    .getByRole("button", { name: "Отправить обращение", exact: true })
    .click();
  await expect(
    page
      .getByRole("listitem")
      .filter({ hasText: "Synthetic stop request, no document uploads" }),
  ).toBeVisible();
  const records = await (
    await page.request.get("/api/v1/me/data-subject-requests")
  ).json();
  expect(
    records.results.some(
      (r: { kind: string; subject_id: string; status: string }) =>
        r.kind === "stop" &&
        r.subject_id === ctx.player_id &&
        r.status === "pending",
    ),
  ).toBe(true);
});
test("combined account separates parent and coach settings, contact and own search preference", async ({
  page,
}) => {
  await login(page, "privacy-dual@example.test");
  await page.goto("/coach/settings");
  await page
    .getByLabel("Рабочее пространство", { exact: true })
    .selectOption("parent");
  await expect(page).toHaveURL(/\/parent$/);
  await page.goto("/parent/settings");
  await expect(page.getByLabel("Контакт", { exact: true })).toHaveValue(
    "Synthetic parent contact",
  );
  await expect(page.getByLabel("Образование", { exact: true })).toHaveCount(0);
  await expect(
    page.getByText("Фото тренера (JPEG/PNG, до 5 МБ)", { exact: true }),
  ).toHaveCount(0);
  await capture(page, "parent-profile");
  await page
    .getByLabel("Контакт", { exact: true })
    .fill("Synthetic parent updated");
  await page
    .locator("section.card")
    .filter({
      has: page.getByRole("heading", { name: "Профиль", exact: true }),
    })
    .last()
    .getByRole("button", { name: "Сохранить", exact: true })
    .click();
  await expect(
    page.getByText("Профиль сохранён", { exact: true }),
  ).toBeVisible();
  const coach = await (
    await page.request.get("/api/v1/me/profile?role=coach")
  ).json();
  expect(coach.contact).toBe("Synthetic coach contact");
  await page
    .getByLabel("Рабочее пространство", { exact: true })
    .selectOption("coach");
  await expect(page).toHaveURL(/\/coach$/);
  await page.goto("/coach/settings");
  await expect(page.getByLabel("Образование", { exact: true })).toHaveValue(
    "Synthetic coach education",
  );
  await page
    .getByLabel("Видимость в поиске родителей", { exact: true })
    .selectOption("false");
  await page
    .getByRole("button", { name: "Сохранить видимость", exact: true })
    .click();
  await expect(
    page.getByLabel("Видимость в поиске родителей", { exact: true }),
  ).toHaveValue("false");
  await expect(
    page.getByRole("button", { name: "Сохранить видимость", exact: true }),
  ).toBeEnabled();
  expect(
    (await (await page.request.get("/api/v1/me/profile?role=coach")).json())
      .search_visible,
  ).toBe(false);
  await capture(page, "coach-profile");
  await page
    .getByLabel("Рабочее пространство", { exact: true })
    .selectOption("parent");
  await expect(page).toHaveURL(/\/parent$/);
  await page.goto("/parent/settings");
  await expect(page.getByLabel("Контакт", { exact: true })).toHaveValue(
    "Synthetic parent updated",
  );
  await page.getByRole("button", { name: "Выйти", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Вход в кабинет", exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => JSON.stringify([localStorage, sessionStorage])),
  ).not.toContain("Synthetic parent updated");
});

test("legacy receipt is visible and real scoped withdrawal stops its photo without fictitious canonical history", async ({
  page,
}) => {
  await login(page, "privacy-legacy@example.test");
  const ctx = await contextFor(page, "Legacy child");
  const before = await (
    await page.request.get(
      `/api/v1/parent/players/${ctx.player_id}?team_id=${ctx.team_id}`,
    )
  ).json();
  expect(before.photo_id).toBeTruthy();
  await page.goto(`/parent/privacy/${ctx.id}`);
  await expect(
    page.getByText("Первоначальная запись согласия", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText(
      "Исторический текст документа не зарегистрирован оператором.",
      { exact: true },
    ),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Отозвать согласие", exact: true })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(
    page.getByRole("listitem").filter({ hasText: "Согласие отозвано" }),
  ).toHaveCount(1);
  expect(
    (
      await page.request.get(`/api/v1/parent/media/${before.photo_id}`)
    ).status(),
  ).toBe(403);
  const context = await (
    await page.request.get(`/api/v1/parent/privacy-contexts/${ctx.id}`)
  ).json();
  expect(context.consents).toHaveLength(1);
  expect(context.consents[0].source).toBe("players");
  expect(context.consents[0].effective_status).toBe("revoked");
  const after = await page.request.get(
    `/api/v1/parent/players/${ctx.player_id}?team_id=${ctx.team_id}`,
  );
  expect(after.status()).toBe(200);
  expect((await after.json()).photo_id).toBeNull();
});
test("archived team keeps representative receipts and stop request available while private card stays closed", async ({
  page,
}) => {
  await login(page, "privacy-history@example.test");
  const all = await (
    await page.request.get("/api/v1/parent/privacy-contexts")
  ).json();
  expect(all.count).toBe(1);
  const ctx = all.results[0];
  expect(ctx.label).not.toContain("Archived private child");
  await page.goto(`/parent/privacy/${ctx.id}`);
  await expect(
    page.getByText(/Командный контекст завершён или ограничен/),
  ).toBeVisible();
  await expect(
    page.getByRole("listitem").filter({ hasText: "Согласие действует" }),
  ).toHaveCount(1);
  await expect(
    page.getByRole("button", {
      name: "Ознакомиться с документом · synthetic-fe08-v1",
      exact: true,
    }),
  ).toHaveCount(0);
  await page
    .getByRole("button", {
      name: "Прочитать предоставленную версию",
      exact: true,
    })
    .click();
  await expect(
    page.getByRole("region", {
      name: "Текст информационного документа",
      exact: true,
    }),
  ).toContainText("Synthetic test-only");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Закрыть", exact: true })
    .click();
  expect(
    (
      await page.request.get(
        `/api/v1/parent/players/${ctx.player_id}?team_id=${ctx.team_id}`,
      )
    ).status(),
  ).toBe(403);
  await page.goto("/parent/settings");
  await page
    .getByLabel("Кого касается обращение", { exact: true })
    .selectOption(ctx.player_id);
  await page.getByLabel("Вид обращения", { exact: true }).selectOption("stop");
  await page
    .getByRole("button", { name: "Отправить обращение", exact: true })
    .click();
  await expect(
    page.getByRole("listitem").filter({ hasText: "Прекратить обработку" }),
  ).toHaveCount(1);
});
