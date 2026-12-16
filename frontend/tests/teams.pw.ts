import { syntheticAddress } from "./session";
import { test, expect, type Page } from "@playwright/test";
async function login(page: Page, email: string) {
  await page.setExtraHTTPHeaders({
    "X-Forwarded-For": syntheticAddress(test.info()),
  });
  await page.goto("/login");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill("Synthetic-Only-583!");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("navigation")).toBeVisible();
}
async function openTeam(page: Page, name: string) {
  await page.getByRole("link", { name: "Команды", exact: true }).click();
  const card = page
    .getByRole("article")
    .filter({ has: page.getByRole("heading", { name, exact: true }) });
  await card.getByRole("link", { name: "Открыть состав" }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
}
test("creates two teams, validates year/name, edits and filters actual server data", async ({
  page,
}) => {
  await login(page, "team-create@example.test");
  await page.getByRole("link", { name: "Команды", exact: true }).click();
  const open = page.getByRole("button", {
    name: "Создать команду",
    exact: true,
  });
  await open.click();
  await page.keyboard.press("Escape");
  await expect(open).toBeFocused();
  await open.click();
  let dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Создать", exact: true }).click();
  await expect(dialog.getByText("Заполните поле")).toBeVisible();
  await dialog.getByLabel("Название команды").fill("Created Alpha");
  await dialog
    .getByLabel("Основной год рождения")
    .fill(String(new Date().getFullYear() + 1));
  await dialog.getByRole("button", { name: "Создать", exact: true }).click();
  await expect(dialog.getByText("Проверьте значение")).toBeVisible();
  await dialog.getByLabel("Основной год рождения").fill("2014");
  await dialog.getByRole("button", { name: "Создать", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Created Alpha", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Редактировать команду" }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Название команды").fill("Edited Alpha");
  await dialog.getByLabel("Город").fill("Synthetic city");
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Edited Alpha", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Все команды", exact: false }).click();
  await open.click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Название команды").fill("Created Beta");
  await dialog.getByLabel("Основной год рождения").fill("2015");
  await dialog.getByRole("button", { name: "Создать", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Created Beta", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Команды", exact: true }).click();
  await expect(page.getByText("Найдено команд: 2")).toBeVisible();
  await page.getByLabel("Поиск команд").fill("Beta");
  await expect(page.getByText("Найдено команд: 1")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Edited Alpha", exact: true }),
  ).toHaveCount(0);
  await page.getByLabel("Поиск команд").fill("");
  await openTeam(page, "Edited Alpha");
  await page
    .getByRole("button", { name: "Архивировать команду", exact: true })
    .click();
  dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("не удаляются автоматически");
  await dialog
    .getByLabel("Причина архивирования")
    .fill("Synthetic completed season");
  await dialog
    .getByRole("button", { name: "Подтвердить архивирование" })
    .click();
  await expect(page.getByText("Архивная", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Редактировать команду" }),
  ).toHaveCount(0);
  await page.getByRole("link", { name: "Команды", exact: true }).click();
  await page.getByLabel("Статус команды").selectOption("archived");
  await expect(page.getByText("Найдено команд: 1")).toBeVisible();
});
test("large roster search stays in selected team and every player opens a real card", async ({
  page,
}) => {
  await login(page, "teams@example.test");
  await openTeam(page, "Alpha synthetic");
  await expect(page.getByText("Показано 30 из 30")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Открыть", exact: true }),
  ).toHaveCount(30);
  const list = page.getByRole("region", { name: "Список футболистов" });
  expect(await list.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(
    true,
  );
  await list.focus();
  await page.keyboard.press("End");
  await expect
    .poll(() => list.evaluate((el) => el.scrollTop))
    .toBeGreaterThan(0);
  await page.getByLabel("Поиск в составе").fill("Beta");
  await expect(page.getByText("Показано 0 из 30")).toBeVisible();
  await page.getByLabel("Поиск в составе").fill("Alpha 01");
  await expect(page.getByText("Показано 1 из 30")).toBeVisible();
  await page.getByRole("link", { name: "Открыть", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Alpha 01 Synthetic", exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Alpha 01 Synthetic", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("link", { name: "Состав команды", exact: false })
    .click();
  await expect(page.getByText("Показано 30 из 30")).toBeVisible();
  const history = page.getByRole("region", { name: "События состава" });
  await expect(
    history.getByText("Создание команды", { exact: true }),
  ).toBeVisible();
  expect(
    await history.evaluate((el) => el.scrollHeight > el.clientHeight),
  ).toBe(true);
  await history.focus();
  await page.keyboard.press("End");
  await expect
    .poll(() => history.evaluate((el) => el.scrollTop))
    .toBeGreaterThan(0);
  for (const width of [320, 390, 810, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: test.info().outputPath(`roster-${width}.png`),
      fullPage: true,
    });
  }
});
test("same coach is assistant in one team and primary in another with distinct actions", async ({
  page,
}) => {
  await login(page, "assistant@example.test");
  await openTeam(page, "Alpha synthetic");
  await expect(
    page.getByRole("button", { name: "Пригласить тренера" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Архивировать команду", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Редактировать команду" }),
  ).toBeVisible();
  await openTeam(page, "Assistant own team");
  await expect(
    page.getByRole("button", { name: "Пригласить тренера" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Архивировать команду", exact: true }),
  ).toBeVisible();
});
test("primary removal keeps joined and left history as separate events and retains players", async ({
  page,
}) => {
  await login(page, "teams@example.test");
  await openTeam(page, "Alpha synthetic");
  await page
    .getByRole("button", { name: "Прекратить членство", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText(
    "Карточки футболистов и история сохранятся",
  );
  await dialog
    .getByLabel("Причина прекращения членства")
    .fill("Synthetic completed cooperation");
  await dialog.getByRole("button", { name: "Подтвердить прекращение" }).click();
  await expect(page.getByText(/Тренер завершил членство/)).toBeVisible();
  await expect(page.getByText(/Тренер вступил в команду/)).toHaveCount(2);
  await expect(page.getByText("Показано 30 из 30")).toBeVisible();
});
test("pagination and dashboard selection restore real context after reload", async ({
  page,
}) => {
  await login(page, "paging@example.test");
  await page.getByRole("link", { name: "Команды", exact: true }).click();
  await expect(page.getByText("Найдено команд: 25")).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(20);
  await page.getByRole("button", { name: "Далее", exact: true }).click();
  await expect(page.getByRole("article")).toHaveCount(5);
  await page.getByLabel("Поиск команд").fill("Page 24");
  await expect(page.getByText("Найдено команд: 1")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Page 24", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Главная", exact: true }).click();
  const selector = page.getByLabel("Выбранная команда");
  await expect(selector.getByRole("option")).toHaveCount(25);
  await selector.selectOption({ label: "Page 24" });
  await page.reload();
  await expect(
    page.getByLabel("Выбранная команда").locator("option:checked"),
  ).toHaveText("Page 24");
});
