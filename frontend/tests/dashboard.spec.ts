import { test, expect } from "@playwright/test";
test("dashboard shows real backend state and fails closed without a control token", async ({
  page,
}) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Kalshi Quant AI", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("PAPER ONLY · Live disabled")).toBeVisible();
  await expect(
    page.getByText("Protected reserve", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Start scanner" }),
  ).toBeDisabled();
  await expect(
    page.getByText("No sample markets are generated.", { exact: false }),
  ).toBeVisible();
  await expect(page.getByText("No paper trades yet.")).toBeVisible();
});
