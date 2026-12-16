import { syntheticAddress } from "./session";
import { test, expect, type Page } from "@playwright/test";
async function login(page: Page, email: string, path = "/") {
  await page.setExtraHTTPHeaders({
    "X-Forwarded-For": syntheticAddress(test.info()),
  });
  await page.goto(path);
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill("Synthetic-Only-583!");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("navigation")).toBeVisible();
}
async function ownerTeam(page: Page, name: string) {
  await page.goto("/coach/teams");
  await page
    .locator(".card")
    .filter({ has: page.getByRole("heading", { name, exact: true }) })
    .getByRole("link", { name: "Открыть состав" })
    .click();
}
async function confirm(page: Page) {
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
}
async function csrfPost(page: Page, path: string, body: unknown = {}) {
  const token = (await (await page.request.get("/api/v1/auth/csrf")).json())
    .csrfToken;
  return page.request.post("/api/v1/" + path, {
    data: body,
    headers: { "X-CSRFToken": token },
  });
}
test("real two-coach invitation and ownership rejection then acceptance preserve child and roles", async ({
  page,
  browser,
}) => {
  await login(page, "handover-owner@example.test");
  await ownerTeam(page, "FE04 live");
  const teamId = page.url().split("/").pop()!;
  await page
    .getByRole("button", { name: "Пригласить тренера", exact: true })
    .click();
  await page
    .getByLabel("Email тренера", { exact: true })
    .fill("handover-recipient@example.test");
  await page
    .getByRole("button", { name: "Отправить приглашение", exact: true })
    .click();
  await expect(
    page.getByText("Ожидает принятия", { exact: true }),
  ).toBeVisible();
  const invitations = await (
    await page.request.get(`/api/v1/teams/${teamId}/coach-invitations`)
  ).json();
  const id = invitations.results[0].id;
  await page.goto(`/coach/invitations/${id}`);
  await expect(
    page.getByRole("heading", { name: "FE04 live", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Принять", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Отклонить", exact: true }),
  ).toHaveCount(0);
  await page.goto(`/coach/teams/${teamId}/coaches`);
  const recipientContext = await browser.newContext();
  const recipient = await recipientContext.newPage();
  await login(
    recipient,
    "handover-recipient@example.test",
    `/coach/invitations/${id}`,
  );
  await expect(recipient).toHaveURL(new RegExp(`/coach/invitations/${id}$`));
  expect(
    (await recipient.request.get(`/api/v1/teams/${teamId}`)).status(),
  ).toBe(404);
  await expect(
    recipient.getByRole("heading", { name: "FE04 live", exact: true }),
  ).toBeVisible();
  await recipient.getByRole("button", { name: "Принять", exact: true }).click();
  await confirm(recipient);
  await expect(recipient.getByText("Принято", { exact: true })).toBeVisible();
  await recipient
    .getByRole("link", { name: "Открыть команду", exact: true })
    .click();
  await expect(recipient.getByText("Показано 1 из 1")).toBeVisible();
  await expect(
    recipient.getByRole("button", { name: "Пригласить тренера", exact: true }),
  ).toHaveCount(0);
  await page.reload();
  await page
    .getByLabel("Получатель", { exact: true })
    .selectOption({ label: "Test User" });
  await page
    .getByLabel("Причина передачи", { exact: true })
    .fill("Synthetic documented handover");
  await page
    .getByRole("button", { name: "Предложить передачу", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText(
    "вы станете вторым тренером",
  );
  await confirm(page);
  const transferRows = await (
    await page.request.get(`/api/v1/teams/${teamId}/transfer-ownership`)
  ).json();
  await page.goto(`/coach/transfers/${transferRows.results[0].id}`);
  await expect(
    page.getByRole("heading", { name: "FE04 live", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Принять", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Отклонить", exact: true }),
  ).toHaveCount(0);
  await page.goto(`/coach/teams/${teamId}/coaches`);
  await recipient.goto("/coach/invitations");
  let row = recipient
    .getByRole("listitem")
    .filter({ hasText: "FE04 live" })
    .filter({ hasText: "Ожидает принятия" });
  await row.getByRole("link", { name: "Открыть решение" }).click();
  await recipient
    .getByRole("button", { name: "Отклонить", exact: true })
    .click();
  await confirm(recipient);
  await expect(recipient.getByText("Отклонено", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Отклонено", { exact: true })).toBeVisible();
  expect(
    (await (await page.request.get(`/api/v1/teams/${teamId}/players`)).json())
      .count,
  ).toBe(1);
  await page
    .getByLabel("Получатель", { exact: true })
    .selectOption({ label: "Test User" });
  await page
    .getByLabel("Причина передачи", { exact: true })
    .fill("Second documented handover");
  await page
    .getByRole("button", { name: "Предложить передачу", exact: true })
    .click();
  await confirm(page);
  await recipient.goto("/coach/invitations");
  row = recipient
    .getByRole("listitem")
    .filter({ hasText: "FE04 live" })
    .filter({ hasText: "Ожидает принятия" });
  await row.getByRole("link", { name: "Открыть решение" }).click();
  await recipient.getByRole("button", { name: "Принять", exact: true }).click();
  await confirm(recipient);
  await recipient
    .getByRole("link", { name: "Открыть команду", exact: true })
    .click();
  await expect(
    recipient.getByRole("button", { name: "Пригласить тренера", exact: true }),
  ).toBeVisible();
  await expect(recipient.getByText("Показано 1 из 1")).toBeVisible();
  expect(
    (await (await page.request.get(`/api/v1/teams/${teamId}`)).json()).role,
  ).toBe("assistant");
  await recipientContext.close();
});
test("repeat invitation, cancellation and expired recipient decision never grant membership", async ({
  page,
  browser,
}) => {
  await login(page, "handover-owner@example.test");
  await ownerTeam(page, "FE04 cancel");
  const teamId = page.url().split("/").pop()!;
  await page
    .getByRole("button", { name: "Пригласить тренера", exact: true })
    .click();
  await page
    .getByLabel("Email тренера", { exact: true })
    .fill("handover-recipient@example.test");
  await page
    .getByRole("button", { name: "Отправить приглашение", exact: true })
    .click();
  await expect(
    page.getByText("Ожидает принятия", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Отправить приглашение", exact: true })
    .click();
  const rows = await (
    await page.request.get(`/api/v1/teams/${teamId}/coach-invitations`)
  ).json();
  expect(rows.count).toBe(1);
  const id = rows.results[0].id;
  await expect(
    page.getByRole("button", { name: "Отправить приглашение", exact: true }),
  ).toBeEnabled();
  for (const width of [320, 390, 810, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: test.info().outputPath(`invitation-${width}.png`),
      fullPage: true,
    });
  }
  await page
    .getByRole("button", { name: "Отменить приглашение", exact: true })
    .click();
  await confirm(page);
  await expect(page.getByText("Отменено", { exact: true })).toBeVisible();
  const rc = await browser.newContext();
  const rp = await rc.newPage();
  await login(
    rp,
    "handover-recipient@example.test",
    `/coach/invitations/${id}`,
  );
  await expect(rp.getByText("Отменено", { exact: true })).toBeVisible();
  await expect(
    rp.getByRole("button", { name: "Принять", exact: true }),
  ).toHaveCount(0);
  expect((await csrfPost(rp, `coach-invitations/${id}/accept`)).status()).toBe(
    409,
  );
  expect((await rp.request.get(`/api/v1/teams/${teamId}`)).status()).toBe(404);
  await rp.goto("/coach/invitations");
  await rp
    .getByRole("listitem")
    .filter({ hasText: "FE04 expired" })
    .getByRole("link", { name: "Открыть решение" })
    .click();
  await expect(rp.getByText("Срок истёк", { exact: true })).toBeVisible();
  await expect(
    rp.getByRole("button", { name: "Принять", exact: true }),
  ).toHaveCount(0);
  await rc.close();
});
