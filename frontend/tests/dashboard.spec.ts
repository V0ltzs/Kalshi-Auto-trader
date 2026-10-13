import { test, expect } from "@playwright/test";

test("dashboard reflects backend state and disables controls without a token", async ({
  page,
  request,
}) => {
  const response = await request.get("/api/portfolio");
  expect(response.ok()).toBeTruthy();
  const portfolio = await response.json();
  expect(portfolio.live_enabled).toBe(false);
  expect(Number(portfolio.reserve)).toBeGreaterThanOrEqual(
    Number(portfolio.initial_cash) * 0.3,
  );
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
    page.getByRole("button", { name: "Save risk limits" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("heading", { name: "Market scanner", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Open positions & trade history" }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
