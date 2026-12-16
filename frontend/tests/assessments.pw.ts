import { syntheticAddress } from "./session";
import { test, expect, type Page } from "@playwright/test";
async function login(page: Page, email = "assess-coach@example.test") {
  await page.setExtraHTTPHeaders({
    "X-Forwarded-For": syntheticAddress(test.info()),
  });
  await page.goto("/");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill("Synthetic-Only-583!");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("navigation")).toBeVisible();
}
async function child(page: Page, name = "Assessment child") {
  await page.goto("/coach/teams");
  await page
    .locator(".card")
    .filter({
      has: page.getByRole("heading", { name: "FE06 team", exact: true }),
    })
    .getByRole("link", { name: "Открыть состав", exact: true })
    .click();
  await page
    .getByRole("listitem")
    .filter({ hasText: `${name} Synthetic` })
    .getByRole("link", { name: "Открыть", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: `${name} Synthetic`, exact: true }),
  ).toBeVisible();
}
async function publish(page: Page) {
  await expect(
    page.getByRole("button", { name: "Опубликовать", exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Опубликовать", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(
    page.getByRole("link", { name: "Исправить", exact: true }),
  ).toBeVisible();
}
async function passing(page: Page, value: string) {
  await page
    .getByLabel("Измерение: Synthetic passing", { exact: true })
    .selectOption("measured");
  await page
    .getByLabel("Количество попыток: Synthetic passing", { exact: true })
    .fill("20");
  await page
    .getByLabel("Успешные попытки: Synthetic passing", { exact: true })
    .fill(value);
}
test("real dynamic draft, parent denial, publication, correction and separated version graphs", async ({
  page,
  browser,
}) => {
  await login(page);
  await child(page);
  const card = page.url();
  const parts = card.split("/");
  const playerId = parts.pop()!,
    teamId = parts[parts.length - 2];
  await page
    .getByRole("link", { name: "Новое оценивание", exact: true })
    .click();
  await page
    .getByLabel("Методика и версия", { exact: true })
    .selectOption({ label: "Synthetic FE06 only · Synthetic FE06 1" });
  await page.getByLabel("Дата оценки", { exact: true }).fill("2026-06-14");
  await passing(page, "21");
  await page
    .getByRole("button", { name: "Сохранить черновик", exact: true })
    .click();
  await expect(page.getByRole("alert")).toContainText("Неверное число попыток");
  await passing(page, "16");
  await page
    .getByLabel("Измерение: Synthetic decision", { exact: true })
    .selectOption("measured");
  await page
    .getByLabel("Наблюдение 1–5: Synthetic decision", { exact: true })
    .selectOption("3");
  await page
    .getByLabel("Комментарий тренера", { exact: true })
    .fill("Synthetic passing and observation");
  for (const width of [320, 390, 810, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: test.info().outputPath(`assessment-form-${width}.png`),
      fullPage: true,
    });
  }
  await page
    .getByRole("button", { name: "Сохранить черновик", exact: true })
    .click();
  await expect(page).toHaveURL(/assessments\/[0-9a-f-]{36}$/);
  const originalId = page.url().split("/").pop()!;
  await expect(page.getByText("80", { exact: true })).toBeVisible();
  await page
    .getByLabel("Комментарий тренера", { exact: true })
    .fill("Saved before publication");
  await expect(
    page.getByRole("button", { name: "Опубликовать", exact: true }),
  ).toBeDisabled();
  await page
    .getByRole("button", { name: "Сохранить черновик", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Опубликовать", exact: true }),
  ).toBeEnabled();
  const rc = await browser.newContext();
  const parent = await rc.newPage();
  await login(parent, "assess-parent@example.test");
  await parent.goto(
    `/parent/children/${playerId}/assessments/${originalId}?team_id=${teamId}`,
  );
  await expect(parent.getByRole("alert")).toContainText("Объект не найден");
  await publish(page);
  await parent.goto(
    `/parent/children/${playerId}/assessments?team_id=${teamId}`,
  );
  await expect(
    parent.getByText("Synthetic Coach", { exact: true }),
  ).toHaveCount(0);
  await expect(
    parent.getByRole("button", { name: "Опубликовать", exact: true }),
  ).toHaveCount(0);
  await expect(
    parent.getByRole("link", { name: "Новое оценивание", exact: true }),
  ).toHaveCount(0);
  await expect(
    parent.getByRole("table", {
      name: "Сопоставимая серия: Synthetic passing · Synthetic FE06 1",
      exact: true,
    }),
  ).toContainText("80 %");
  await page.getByRole("link", { name: "Исправить", exact: true }).click();
  await page
    .getByLabel("Успешные попытки: Synthetic passing", { exact: true })
    .fill("18");
  await page
    .getByLabel("Причина исправления", { exact: true })
    .fill("Synthetic documented correction");
  await page
    .getByRole("button", { name: "Создать черновик исправления", exact: true })
    .click();
  const old = await (
    await page.request.get(`/api/v1/assessments/${originalId}`)
  ).json();
  expect(Number(old.metrics[0].result)).toBe(80);
  expect(old.is_current).toBe(true);
  await publish(page);
  await parent.goto(
    `/parent/children/${playerId}/assessments?team_id=${teamId}`,
  );
  let first = parent.getByRole("table", {
    name: "Сопоставимая серия: Synthetic passing · Synthetic FE06 1",
    exact: true,
  });
  await expect(first).toContainText("90 %");
  await expect(first.getByRole("row")).toHaveCount(2);
  await expect(
    parent.getByText("Опубликована, заменена исправлением", { exact: true }),
  ).toBeVisible();
  await expect(
    parent.getByText("Нет данных", { exact: true }).first(),
  ).toBeVisible();
  await page.goto(card);
  await page
    .getByRole("link", { name: "Новое оценивание", exact: true })
    .click();
  await page
    .getByLabel("Методика и версия", { exact: true })
    .selectOption({ label: "Synthetic FE06 only · Synthetic FE06 2" });
  await page.getByLabel("Дата оценки", { exact: true }).fill("2026-06-15");
  await passing(page, "8");
  await page
    .getByRole("button", { name: "Сохранить черновик", exact: true })
    .click();
  await publish(page);
  await parent.goto(
    `/parent/children/${playerId}/assessments?team_id=${teamId}`,
  );
  first = parent.getByRole("table", {
    name: "Сопоставимая серия: Synthetic passing · Synthetic FE06 1",
    exact: true,
  });
  const second = parent.getByRole("table", {
    name: "Сопоставимая серия: Synthetic passing · Synthetic FE06 2",
    exact: true,
  });
  await expect(first).toContainText("90 %");
  await expect(second).toContainText("40 %");
  await expect(first.getByRole("row")).toHaveCount(2);
  await expect(second.getByRole("row")).toHaveCount(2);
  const observation = parent.getByRole("figure", {
    name: "График: Synthetic decision · Synthetic FE06 1",
    exact: true,
  });
  await expect(
    observation.locator(".recharts-yAxis-tick-labels text"),
  ).toHaveCount(5);
  expect(
    (
      await observation
        .locator(".recharts-yAxis-tick-labels text")
        .allTextContents()
    )
      .map(Number)
      .sort((a, b) => a - b),
  ).toEqual([1, 2, 3, 4, 5]);
  for (const width of [320, 390, 810, 1440]) {
    await parent.setViewportSize({ width, height: 900 });
    await expect
      .poll(() =>
        parent.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      )
      .toBe(true);
    await parent.screenshot({
      path: test.info().outputPath(`assessment-history-${width}.png`),
      fullPage: true,
    });
  }
  await parent.getByLabel("Период с", { exact: true }).fill("2026-06-15");
  await parent.getByLabel("Период по", { exact: true }).fill("2026-06-15");
  await parent
    .getByRole("button", { name: "Применить период", exact: true })
    .click();
  await expect(first).toHaveCount(0);
  await expect(second).toContainText("40 %");
  await rc.close();
});
test("no eligible age protocol blocks entry and never invents an approved method", async ({
  page,
}) => {
  await login(page);
  await child(page, "No method age");
  await page
    .getByRole("link", { name: "Новое оценивание", exact: true })
    .click();
  await page
    .getByLabel("Методика и версия", { exact: true })
    .selectOption({ label: "Synthetic FE06 only · Synthetic FE06 1" });
  await expect(page.getByRole("alert")).toContainText(
    "нет утверждённых протоколов",
  );
  await expect(
    page.getByRole("button", { name: "Сохранить черновик", exact: true }),
  ).toBeDisabled();
});
test("parent permission withdrawal purges graph and old assessment endpoint denies", async ({
  page,
  browser,
}) => {
  await login(page);
  await child(page, "Assessment revoke");
  const parts = page.url().split("/");
  const playerId = parts.pop()!,
    teamId = parts[parts.length - 2];
  const rc = await browser.newContext();
  const parent = await rc.newPage();
  await login(parent, "assess-parent@example.test");
  await parent.goto(
    `/parent/children/${playerId}/assessments?team_id=${teamId}`,
  );
  await expect(
    parent.getByRole("table", {
      name: "Сопоставимая серия: Synthetic passing · Synthetic FE06 1",
      exact: true,
    }),
  ).toContainText("80 %");
  const records = await (
    await parent.request.get(
      `/api/v1/parent/players/${playerId}/assessments?team_id=${teamId}`,
    )
  ).json();
  const grants = await (
    await page.request.get(
      `/api/v1/players/${playerId}/parent-access?team_id=${teamId}`,
    )
  ).json();
  const csrf = (await (await page.request.get("/api/v1/auth/csrf")).json())
    .csrfToken;
  expect(
    (
      await page.request.post(
        `/api/v1/parent-access/${grants.results[0].id}/revoke`,
        {
          data: { reason: "Synthetic purpose test" },
          headers: { "X-CSRFToken": csrf },
        },
      )
    ).status(),
  ).toBe(200);
  await parent
    .getByLabel("Версия для истории", { exact: true })
    .selectOption({ label: "Synthetic FE06 only · Synthetic FE06 1" });
  await parent
    .getByRole("button", { name: "Применить период", exact: true })
    .click();
  await expect(parent.getByRole("alert").first()).toContainText(
    "Доступ недоступен",
  );
  await expect(parent.getByRole("table")).toHaveCount(0);
  expect(
    (
      await parent.request.get(
        `/api/v1/parent/assessments/${records.results[0].id}`,
      )
    ).status(),
  ).toBe(403);
  await rc.close();
});

test("stale publication shows real409 inside confirmation and refreshes the saved state", async ({
  page,
}) => {
  await login(page);
  await child(page, "Assessment conflict");
  await page
    .getByRole("link", { name: "Новое оценивание", exact: true })
    .click();
  await page
    .getByLabel("Методика и версия", { exact: true })
    .selectOption({ label: "Synthetic FE06 only · Synthetic FE06 1" });
  await page.getByLabel("Дата оценки", { exact: true }).fill("2026-06-14");
  await passing(page, "16");
  await page
    .getByRole("button", { name: "Сохранить черновик", exact: true })
    .click();
  await expect(page).toHaveURL(/assessments\/[0-9a-f-]{36}$/);
  await expect(
    page.getByRole("button", { name: "Опубликовать", exact: true }),
  ).toBeEnabled();
  const id = page.url().split("/").pop();
  const csrf = (await (await page.request.get("/api/v1/auth/csrf")).json())
    .csrfToken;
  expect(
    (
      await page.request.post(`/api/v1/assessments/${id}/publish`, {
        headers: { "X-CSRFToken": csrf },
      })
    ).status(),
  ).toBe(200);
  await page.getByRole("button", { name: "Опубликовать", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(page.getByRole("dialog").getByRole("alert")).toContainText(
    "Данные изменились",
  );
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Обновить сохранённую оценку", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: "Исправить", exact: true }),
  ).toBeVisible();
});
