import { syntheticAddress } from "./session";
import { test, expect, type Page } from "@playwright/test";
async function login(page: Page, email = "players@example.test") {
  await page.setExtraHTTPHeaders({
    "X-Forwarded-For": syntheticAddress(test.info()),
  });
  await page.goto("/");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill("Synthetic-Only-583!");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("navigation")).toBeVisible();
}
async function team(page: Page, name: string) {
  await page.goto("/coach/teams");
  await page
    .locator(".card")
    .filter({ has: page.getByRole("heading", { name, exact: true }) })
    .getByRole("link", { name: "Открыть состав" })
    .click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
}
test("no basis blocks identification, anonymous draft reload keeps only groups", async ({
  page,
}) => {
  await login(page);
  await team(page, "FE05 empty");
  await page
    .getByRole("link", { name: "Новый футболист", exact: true })
    .click();
  await expect(page.getByLabel("Имя", { exact: true })).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Создать карточку", exact: true }),
  ).toBeDisabled();
  await page
    .getByLabel("Возрастная группа", { exact: true })
    .selectOption("U12");
  await page
    .getByRole("button", {
      name: "Сохранить обезличенный черновик",
      exact: true,
    })
    .click();
  await expect(
    page.getByRole("heading", { name: "Обезличенный черновик", exact: true }),
  ).toBeVisible();
  const id = page.url().split("/").pop();
  await page.reload();
  await expect(
    page.getByText("Возрастная группа: U12", { exact: true }),
  ).toBeVisible();
  await expect(page.locator("input")).toHaveCount(0);
  const data = await (
    await page.request.get(`/api/v1/player-drafts/${id}`)
  ).json();
  expect(Object.keys(data).sort()).toEqual([
    "age_group",
    "created_at",
    "id",
    "position_group",
    "team",
  ]);
  await page
    .getByRole("link", { name: "К созданию карточки", exact: true })
    .click();
  await expect(
    page.getByRole("link", { name: "Открыть черновик", exact: true }),
  ).toBeVisible();
});
test("approved basis creates profile with optional positions then separate edit preserves values", async ({
  page,
}) => {
  await login(page);
  await team(page, "FE05 ready");
  await page
    .getByRole("link", { name: "Новый футболист", exact: true })
    .click();
  await page
    .getByLabel("Подтверждённое основание", { exact: true })
    .selectOption({ index: 1 });
  await expect(page.getByLabel("Имя", { exact: true })).toBeEnabled();
  await page.getByLabel("Имя", { exact: true }).focus();
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("Фамилия", { exact: true })).toBeFocused();
  for (const width of [320, 390, 810, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: test.info().outputPath(`create-${width}.png`),
      fullPage: true,
    });
  }
  await page.getByLabel("Имя", { exact: true }).fill("Created");
  await page.getByLabel("Фамилия", { exact: true }).fill("Synthetic");
  await page.getByLabel("Дата рождения", { exact: true }).fill("2999-01-01");
  await page
    .getByRole("button", { name: "Создать карточку", exact: true })
    .click();
  await expect(
    page.getByText("Дата рождения не может быть в будущем", { exact: true }),
  ).toBeVisible();
  await page.getByLabel("Дата рождения", { exact: true }).fill("2015-06-15");
  await page
    .getByRole("button", { name: "Создать карточку", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Created Synthetic", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Не выбраны", { exact: true })).toBeVisible();
  await page
    .getByRole("link", { name: "Редактировать данные", exact: true })
    .click();
  await expect(page.getByLabel("Имя", { exact: true })).toHaveValue("Created");
  for (const width of [320, 390, 810, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: test.info().outputPath(`edit-${width}.png`),
      fullPage: true,
    });
  }
  await page.getByLabel("Ведущая нога", { exact: true }).selectOption("both");
  await page
    .getByLabel("Увлечения (необязательно)", { exact: true })
    .fill("Synthetic hobby");
  await page
    .getByRole("button", { name: "Сохранить изменения", exact: true })
    .click();
  await expect(
    page.getByText("Synthetic hobby", { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByText("Synthetic hobby", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Доступ родителей", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "История членства", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Перевод и привязка существующей карточки", {
      exact: false,
    }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Оформить выход из команды", exact: true })
    .click();
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("heading", { name: "Created Synthetic", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Оформить выход из команды", exact: true })
    .click();
  await page
    .getByLabel("Причина выхода", { exact: true })
    .fill("Synthetic confirmed exit");
  await page
    .getByRole("button", { name: "Подтвердить выход", exact: true })
    .click();
  await expect(
    page.getByText("Показано 0 из 0", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Synthetic confirmed exit", { exact: true }),
  ).toBeVisible();
});
test("private photo real upload reload, error and selected card layouts", async ({
  page,
}) => {
  await login(page);
  await team(page, "FE05 photo");
  await page.getByRole("link", { name: "Открыть", exact: true }).click();
  await page
    .getByRole("link", { name: "Редактировать данные", exact: true })
    .click();
  const input = page.getByLabel("Фото футболиста", { exact: true });
  await input.setInputFiles({
    name: "invalid.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("synthetic invalid file"),
  });
  await expect(
    page.getByRole("alert").filter({ hasText: "Выберите JPEG" }),
  ).toBeVisible();
  let release: () => void = () => {};
  let held = false;
  await page.route("**/api/v1/teams/*/players/*/photo", async (route) => {
    held = true;
    await new Promise<void>((resolve) => {
      release = resolve;
    });
    await route.continue();
  });
  const png = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAMAAAADCAIAAADZSiLoAAAAEUlEQVR4nGP8zwAFTDAGEgsAHVsBBeg3qMUAAAAASUVORK5CYII=",
    "base64",
  );
  await input.setInputFiles({
    name: "synthetic.png",
    mimeType: "image/png",
    buffer: png,
  });
  await expect(
    page.getByRole("progressbar", {
      name: "Прогресс загрузки фото",
      exact: true,
    }),
  ).toBeVisible();
  await expect.poll(() => held).toBe(true);
  release();
  await expect(page.getByText("Фото сохранено", { exact: true })).toBeVisible();
  await page.unroute("**/api/v1/teams/*/players/*/photo");
  await page
    .getByRole("link", { name: "Вернуться к карточке", exact: true })
    .click();
  await expect(
    page.getByRole("img", { name: "Фото футболиста", exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("img", { name: "Фото футболиста", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Записей доступа: 0", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "История членства футболиста" }),
  ).toContainText("Вступление");
  for (const width of [320, 390, 810, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: test.info().outputPath(`player-${width}.png`),
      fullPage: true,
    });
  }
});
test("operator purpose withdrawal clears unsaved edit and blocks old media/card URLs", async ({
  page,
  browser,
}) => {
  await login(page);
  await team(page, "FE05 revoke");
  const teamId = page.url().split("/").pop();
  await page.getByRole("link", { name: "Открыть", exact: true }).click();
  const playerId = page.url().split("/").pop();
  await page
    .getByRole("link", { name: "Редактировать данные", exact: true })
    .click();
  await page
    .getByLabel("Увлечения (необязательно)", { exact: true })
    .fill("Unsaved private detail");
  const context = await browser.newContext();
  const operator = await context.newPage();
  await login(operator, "operator@example.test");
  const bases = await (
    await operator.request.get("/api/v1/processing-bases")
  ).json();
  const row = bases.results.find(
    (b: { subject_id: string }) => b.subject_id === playerId,
  );
  expect(row).toBeTruthy();
  const csrf = (await (await operator.request.get("/api/v1/auth/csrf")).json())
    .csrfToken;
  expect(
    (
      await operator.request.post(`/api/v1/processing-bases/${row.id}/revoke`, {
        headers: { "X-CSRFToken": csrf },
      })
    ).status(),
  ).toBe(200);
  await page
    .getByRole("button", { name: "Сохранить изменения", exact: true })
    .click();
  await expect(page.getByRole("alert")).toContainText(
    "Данные и несохранённая форма очищены",
  );
  await expect(
    page.getByLabel("Увлечения (необязательно)", { exact: true }),
  ).toHaveCount(0);
  expect(
    (
      await page.request.get(`/api/v1/teams/${teamId}/players/${playerId}`)
    ).status(),
  ).toBe(404);
  await context.close();
});

test("consumed basis clears identifying fields on the real server basis_id400", async ({
  page,
  browser,
}) => {
  await login(page);
  await team(page, "FE05 race");
  const teamId = page.url().split("/").pop();
  await page
    .getByRole("link", { name: "Новый футболист", exact: true })
    .click();
  await page
    .getByLabel("Подтверждённое основание", { exact: true })
    .selectOption({ index: 1 });
  await page
    .getByLabel("Имя", { exact: true })
    .fill("Unsaved identifying name");
  await page.getByLabel("Фамилия", { exact: true }).fill("Unsaved family");
  await page.getByLabel("Дата рождения", { exact: true }).fill("2015-06-15");
  const rc = await browser.newContext();
  const other = await rc.newPage();
  await login(other, "players-other@example.test");
  const rows = await (
    await other.request.get(`/api/v1/teams/${teamId}/player-bases`)
  ).json();
  const csrf = (await (await other.request.get("/api/v1/auth/csrf")).json())
    .csrfToken;
  const consumed = await other.request.post("/api/v1/players", {
    data: {
      team_id: teamId,
      basis_id: rows.results[0].id,
      first_name: "Authorized",
      last_name: "Synthetic",
      birth_date: "2015-06-15",
    },
    headers: { "X-CSRFToken": csrf },
  });
  expect(consumed.status()).toBe(201);
  await page
    .getByRole("button", { name: "Создать карточку", exact: true })
    .click();
  await expect(
    page
      .getByRole("alert")
      .filter({ hasText: "Введённые персональные данные очищены" }),
  ).toBeVisible();
  await expect(page.getByLabel("Имя", { exact: true })).toBeDisabled();
  await expect(page.getByLabel("Имя", { exact: true })).toHaveValue("");
  const roster = await (
    await page.request.get(`/api/v1/teams/${teamId}/players`)
  ).json();
  expect(roster.count).toBe(1);
  expect(roster.results[0].first_name).toBe("Authorized");
  await rc.close();
});
