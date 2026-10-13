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

test("model validation cards use actual backend reports", async ({
  page,
  request,
}) => {
  const response = await request.get("/api/research");
  expect(response.ok()).toBeTruthy();
  const data = await response.json();
  expect(data.forecasting.price_inputs_used).toBe(false);
  await page.goto("/");
  await expect(
    page.getByRole("heading", {
      name: "Sports data & model validation",
      exact: true,
    }),
  ).toBeVisible();
  const models = Object.entries(data.forecasting.models) as [
    string,
    {
      model_version: string;
      walk_forward: {
        brier: number;
        high_probability?: {
          calibrated: {
            bins: { games: number; observed_win_rate: number | null }[];
          };
        };
      }[];
    },
  ][];
  for (const [league, model] of models) {
    await expect(
      page.getByRole("heading", {
        name: league + " independent model",
        exact: true,
      }),
    ).toBeVisible();
    await expect(
      page.getByText(model.model_version, { exact: false }),
    ).toBeVisible();
    const tail =
      model.walk_forward[model.walk_forward.length - 1].high_probability;
    if (tail) {
      const card = page
        .getByRole("heading", {
          name: league + " independent model",
          exact: true,
        })
        .locator("..");
      await expect(
        card.getByText("90–100% held-out predictions", { exact: true }),
      ).toBeVisible();
      for (const [index, bin] of tail.calibrated.bins.entries()) {
        const cells = card
          .getByRole("row")
          .nth(index + 1)
          .getByRole("cell");
        await expect(cells.nth(1)).toHaveText(String(bin.games));
        if (bin.observed_win_rate === null)
          await expect(cells.nth(2)).toHaveText("Unavailable");
      }
    }
  }
  if (!models.length)
    await expect(
      page.getByText("No trained league models available.", { exact: false }),
    ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Train NFL model" }),
  ).toBeDisabled();
});
