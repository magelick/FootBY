import { syntheticAddress } from "./session";
import { test, expect, type Page } from "@playwright/test";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
async function address(page: Page) {
  await page.setExtraHTTPHeaders({
    "X-Forwarded-For": syntheticAddress(test.info()),
  });
}
function mailLink(email: string, route: string) {
  const folder = process.env.FOOTBY_EMAIL_FILE_PATH!;
  for (const name of readdirSync(folder).reverse()) {
    const text = readFileSync(join(folder, name), "utf8");
    if (text.includes(email)) {
      const links =
        text.match(/http:\/\/127\.0\.0\.1:4173\/auth\/[^\s<>]+/g) ?? [];
      const link = links.find((value) =>
        value.includes("/auth/" + route + "#"),
      );
      if (link) return link;
    }
  }
  throw new Error("Expected synthetic mail was not delivered");
}
async function login(
  page: Page,
  email: string,
  password = "Synthetic-Only-583!",
  chooseRole = false,
) {
  await page.goto("/login");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  if (chooseRole) {
    await page.getByRole("button", { name: "Я родитель", exact: true }).click();
  }
  await expect(page.getByRole("navigation")).toBeVisible();
}
test("registration verification and first role", async ({ page }) => {
  await address(page);
  await page.goto("/auth/register");
  await page.getByLabel("Имя", { exact: true }).fill("Same");
  await page.getByLabel("Фамилия", { exact: true }).fill("Name");
  await page
    .getByLabel("Email", { exact: true })
    .fill("new-browser@example.test");
  await page.getByLabel("Пароль", { exact: true }).fill("Synthetic-Only-591!");
  await page.getByRole("button", { name: "Зарегистрироваться" }).click();
  await expect(page.getByRole("status")).toContainText("Проверьте почту");
  const link = mailLink("new-browser@example.test", "verify");
  await page.goto("/auth/login");
  await page
    .getByLabel("Email", { exact: true })
    .fill("new-browser@example.test");
  await page.getByLabel("Пароль", { exact: true }).fill("Synthetic-Only-591!");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("подтверждение");
  await page.goto(link);
  await expect(page).not.toHaveURL(/#token=/);
  await page.getByRole("button", { name: "Подтвердить", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Email подтверждён");
  await login(page, "new-browser@example.test", "Synthetic-Only-591!", true);
});
test("reset link single-use, new password login and reveal control", async ({
  page,
}) => {
  await address(page);
  await page.goto("/auth/reset-request");
  await page.getByLabel("Email", { exact: true }).fill("reset@example.test");
  await page.getByRole("button", { name: "Подтвердить" }).click();
  await expect(page.getByRole("status")).toContainText("письмо");
  const link = mailLink("reset@example.test", "reset");
  await page.goto(link);
  await expect(page).not.toHaveURL(/#token=/);
  await page.getByLabel("Пароль", { exact: true }).fill("New-Synthetic-594!");
  await page.getByRole("button", { name: "Показать пароль" }).click();
  await expect(page.getByLabel("Пароль", { exact: true })).toHaveAttribute(
    "type",
    "text",
  );
  await page.getByRole("button", { name: "Подтвердить" }).click();
  await expect(page.getByRole("status")).toContainText("Пароль изменён");
  await page.goto(link);
  await page.getByLabel("Пароль", { exact: true }).fill("Other-Synthetic-595!");
  await page.getByRole("button", { name: "Подтвердить" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await login(page, "reset@example.test", "New-Synthetic-594!");
});
test("own profile, private photo, email confirmation and additional role", async ({
  page,
}) => {
  await address(page);
  await login(page, "profile@example.test");
  await page.getByRole("link", { name: "Настройки", exact: true }).click();
  await page.getByLabel("Имя", { exact: true }).fill("Edited");
  await page.getByLabel("Контакт", { exact: true }).fill("Synthetic contact");
  await page
    .getByLabel("Образование", { exact: true })
    .fill("Synthetic education");
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(page.getByText("Профиль сохранён")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Имя", { exact: true })).toHaveValue("Edited");
  await page.getByLabel(/Фото тренера/).setInputFiles({
    name: "avatar.png",
    mimeType: "image/png",
    buffer: readFileSync("public/icon-192.png"),
  });
  await expect(page.getByRole("img", { name: "Ваше фото" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Ваше фото" })).toHaveAttribute(
    "src",
    /^blob:/,
  );
  await page.reload();
  await expect(page.getByRole("img", { name: "Ваше фото" })).toBeVisible();
  await page.getByLabel("Новый email").fill("changed-browser@example.test");
  await page.getByRole("button", { name: "Отправить подтверждение" }).click();
  await expect(
    page.getByText("Письмо отправлено. Подтвердите новый email."),
  ).toBeVisible();
  const link = mailLink("changed-browser@example.test", "email-change");
  await page.goto(link);
  await page.getByRole("button", { name: "Подтвердить" }).click();
  await expect(page.getByRole("status")).toContainText("Email изменён");
  await page.goto("/coach/settings");
  await expect(
    page.getByText(/Текущий email: changed-browser@example.test/),
  ).toBeVisible();
  await page.getByRole("button", { name: "Я родитель", exact: true }).click();
  await expect(
    page
      .getByLabel("Рабочее пространство")
      .getByRole("option", { name: "Родитель" }),
  ).toHaveCount(1);
});
test("real account deletion requires consequences and confirmation then terminates session", async ({
  page,
}) => {
  await address(page);
  await login(page, "delete@example.test");
  await page.getByRole("link", { name: "Настройки", exact: true }).click();
  await page.getByRole("button", { name: "Показать последствия" }).click();
  await page
    .getByRole("button", { name: "Запросить удаление аккаунта", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText(
    "Карточки детей не удаляются автоматически",
  );
  await page.getByRole("button", { name: "Подтвердить", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Вход в кабинет" }),
  ).toBeVisible();
  await expect(page.getByRole("status")).toContainText("Запрос на удаление");
  await page.goto("/coach");
  await expect(
    page.getByRole("heading", { name: "Вход в кабинет" }),
  ).toBeVisible();
});
test("OAuth cancellation and conflict never link an account automatically", async ({
  page,
}) => {
  await address(page);
  await page.goto("/auth/external?error=conflict");
  await expect(page.getByRole("alert")).toContainText("Подтвердите владение");
  await expect(page.getByRole("alert")).toContainText(
    "Автоматическая привязка не выполняется",
  );
  await page.goto("/auth/external?error=cancelled");
  await expect(page.getByRole("alert")).toContainText("Вход отменён");
  await expect(
    page.getByRole("button", { name: /Google|Яндекс|VK/ }),
  ).toHaveCount(0);
});
