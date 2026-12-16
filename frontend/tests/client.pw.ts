import { test, expect } from "@playwright/test";

test("browser displays revocation error and never reuses a previous private response", async ({
  page,
}) => {
  let revoked = false;
  await page.route("**/api/v1/players/synthetic", (route) =>
    route.fulfill({
      status: revoked ? 404 : 200,
      contentType: "application/json",
      headers: { "Cache-Control": "private, no-store" },
      body: JSON.stringify(
        revoked
          ? {
              code: "not_found",
              message: "Ресурс недоступен",
              field_errors: {},
            }
          : { first_name: "Synthetic Player" },
      ),
    }),
  );
  await page.goto("/tests/client.html");
  await page.getByRole("button").click();
  await expect(page.getByRole("status")).toHaveText("Synthetic Player");
  revoked = true;
  await page.getByRole("button").click();
  await expect(page.getByRole("status")).toHaveText(
    "missing: Ресурс недоступен",
  );
  await page.reload();
  await expect(page.getByRole("status")).toBeEmpty();
});
