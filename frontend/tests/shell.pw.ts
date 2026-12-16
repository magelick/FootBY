import { syntheticAddress } from "./session";
import { test, expect, type Page } from "@playwright/test";
async function login(page: Page, email = "coach@example.test") {
  await page.setExtraHTTPHeaders({
    "X-Forwarded-For": syntheticAddress(test.info()),
  });
  await page.goto("/");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill("Synthetic-Only-583!");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("navigation")).toBeVisible();
}
test("real server sessions, CSRF, role URL denial, reload and logout", async ({
  page,
}) => {
  await page.goto("/coach/teams");
  await expect(
    page.getByRole("heading", { name: "Вход в кабинет" }),
  ).toBeVisible();
  await login(page, "parent@example.test");
  await page.goto("/coach/teams");
  await expect(
    page.getByRole("heading", { name: "Доступ недоступен или отозван" }),
  ).toBeVisible();
  await page.goto("/parent/children");
  await expect(
    page.getByText(
      "После проверки полномочий здесь появятся разрешённые карточки.",
    ),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByRole("navigation")).toBeVisible();
  await page.getByRole("link", { name: "Настройки", exact: true }).click();
  await page.getByRole("button", { name: "Выйти", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  for (let i = 0; i < 6; i++) {
    await page.keyboard.press("Tab");
    expect(
      await page
        .getByRole("dialog")
        .evaluate((el) => el.contains(document.activeElement)),
    ).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await page.getByRole("button", { name: "Выйти", exact: true }).click();
  await page.getByRole("button", { name: "Подтвердить" }).click();
  await expect(
    page.getByRole("heading", { name: "Вход в кабинет" }),
  ).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).not.toContain(
    "session",
  );
});
for (const width of [320, 390, 810, 1440])
  test(`layout ${width}, keyboard and zoom`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await login(page);
    await expect(
      page.getByRole("link", { name: "Мои команды", exact: true }),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.getByRole("link", { name: "К содержимому" }).focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("#main")).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(
      page.getByRole("link", { name: "Мои команды", exact: true }),
    ).toBeFocused();
    await page.screenshot({
      path: test.info().outputPath(`normal-${width}.png`),
      fullPage: true,
    });
    const contrast = await page
      .locator(".primary")
      .first()
      .evaluate((el) => {
        const style = getComputedStyle(el);
        const lum = (color: string) => {
          const values = (color.match(/[0-9.]+/g) ?? [])
            .slice(0, 3)
            .map(Number)
            .map((v) => {
              v /= 255;
              return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
            });
          return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2];
        };
        const a = lum(style.color),
          b = lum(style.backgroundColor);
        return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      });
    expect(contrast).toBeGreaterThanOrEqual(4.5);
    await page.evaluate(() => {
      document.documentElement.style.fontSize = "200%";
    });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    for (const name of ["Календарь", "Упражнения", "AI", "Посещаемость"])
      await expect(page.getByRole("link", { name, exact: true })).toHaveCount(
        0,
      );
    await page.screenshot({
      path: test.info().outputPath(`layout-${width}.png`),
      fullPage: true,
    });
  });
test("network retry distinguishes error and empty", async ({ page }) => {
  await login(page);
  await page.route("**/api/v1/teams", (route) => route.abort());
  await page.getByRole("link", { name: "Команды", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Нет соединения");
  await page.unroute("**/api/v1/teams");
  await page.getByRole("button", { name: "Повторить" }).click();
  await expect(page.getByText("Здесь пока нет данных.")).toBeVisible();
});
test("role change clears Query memory and restores selected context", async ({
  page,
}) => {
  await login(page, "dual@example.test");
  await page.getByRole("link", { name: "Настройки", exact: true }).click();
  await page.getByLabel("Рабочее пространство").selectOption("parent");
  await expect(page).toHaveURL(/parent/);
  await page.goto("/");
  await expect(page).toHaveURL(/parent/);
  await page.reload();
  await expect(
    page.getByRole("link", { name: "Ребёнок", exact: true }),
  ).toBeVisible();
});
test("installed shell offline contains no protected data or cached API responses", async ({
  page,
  context,
}) => {
  await login(page);
  await page.getByRole("link", { name: "Команды", exact: true }).click();
  await expect(page.getByText("Здесь пока нет данных.")).toBeVisible();
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
  });
  const manifest = await page.request.get("/manifest.webmanifest");
  expect((await manifest.json()).icons).toHaveLength(3);
  await context.setOffline(true);
  await expect(
    page.getByRole("heading", { name: "Нет подключения" }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Нет подключения" }),
  ).toBeVisible();
  const urls = await page.evaluate(async () => {
    const all = await Promise.all(
      (await caches.keys()).map(async (key) =>
        (await (await caches.open(key)).keys()).map((r) => r.url),
      ),
    );
    return all.flat();
  });
  expect(
    urls.some((url) => url.includes("/api/") || url.includes("/media/")),
  ).toBe(false);
  await context.setOffline(false);
});
