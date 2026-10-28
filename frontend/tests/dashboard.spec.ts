import { test, expect } from "@playwright/test";

test("research dashboard reflects actual restored model metadata and unavailable executable returns", async ({
  page,
  request,
}) => {
  const response = await request.get("/api/research/observation?days=7");
  expect(response.ok()).toBeTruthy();
  const data = await response.json();
  expect(data.live_enabled).toBe(false);
  expect(data.profitability_supported).toBe(false);
  await page.goto("/");
  const panel = page.getByRole("region", { name: "Model research" });
  await expect(
    panel.getByRole("heading", { name: "Model quality & forward observation" }),
  ).toBeVisible();
  for (const league of ["NFL", "NBA"]) {
    const model = data.models.models[league];
    if (model) {
      await expect(page.getByTestId(`${league}-research-version`)).toHaveText(
        model.model_version,
      );
      if (model.pooled_metrics)
        await expect(
          page.getByTestId(`${league}-research-scores`),
        ).toContainText(model.pooled_metrics.brier.toFixed(4));
    } else
      await expect(
        panel.getByRole("article", { name: `${league} model research` }),
      ).toContainText("Model unavailable");
  }
  if (data.historical_roi === null)
    await expect(page.getByTestId("research-historical-roi")).toContainText(
      "Historical executable ROI: Unavailable",
    );
  await page.getByLabel("Research observation window").selectOption("30");
  await expect(page.getByLabel("Research observation window")).toHaveValue(
    "30",
  );
  if (!data.window_elapsed)
    await expect(panel).toContainText("Insufficient elapsed history");
  await panel.screenshot({ path: "/tmp/phase5-research-dashboard.png" });
});

test("85/90/95 research filters only read observations and never submit or authorize trades", async ({
  page,
}) => {
  const mutations: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST") mutations.push(req.url());
  });
  await page.route("**/api/research/watchlist?**", async (route) => {
    const url = new URL(route.request().url());
    const matches = Number(url.searchParams.get("minimum_probability")) <= 0.91;
    await route.fulfill({
      json: {
        observation_only: true,
        total: matches ? 1 : 0,
        items: matches
          ? [
              {
                key: "SYNTHETIC-UI-ONLY",
                ticker: "KXNFLGAME-SYNTHETIC",
                side: "yes",
                league: "NFL",
                market: { title: "SYNTHETIC OBSERVATION" },
                observed_at: new Date().toISOString(),
                snapshot_age_seconds: 1,
                model_version: "SYNTHETIC-ONLY",
                model_probability: ".91",
                conservative_probability: ".70",
                price: ".5",
                ev: { expected_roi: ".3", fees: ".02" },
                liquidity: 100,
                forecast: { validated: true, provisional: true },
                reasons: [
                  "Conservative probability below 95%",
                  "Production injury data unavailable",
                ],
                eligible_at_observation: false,
              },
            ]
          : [],
      },
    });
  });
  await page.goto("/");
  const panel = page.getByRole("region", { name: "Model research" });
  await expect(panel).toContainText("SYNTHETIC OBSERVATION");
  await expect(panel).toContainText("Conservative probability below 95%");
  await page.getByLabel("Research probability filter").selectOption("0.9");
  await expect(panel).toContainText("SYNTHETIC OBSERVATION");
  await page.getByLabel("Research probability filter").selectOption("0.95");
  await expect(panel).toContainText(
    "No recorded observations match these filters",
  );
  expect(mutations).toEqual([]);
  await expect(
    page.getByRole("switch", { name: "Automatic paper trading" }),
  ).toBeDisabled();
});

test("paper performance reflects backend values and missing period history", async ({
  page,
  request,
}) => {
  const response = await request.get("/api/performance");
  expect(response.ok()).toBeTruthy();
  const data = await response.json();
  expect(data.mode).toBe("paper");
  expect(data.live_enabled).toBe(false);
  expect(data.profitability_supported).toBe(false);
  await page.goto("/");
  const panel = page.getByRole("region", { name: "Paper performance" });
  await expect(
    panel.getByRole("heading", { name: "Simulated performance" }),
  ).toBeVisible();
  const money = (v: string | null) =>
    v === null
      ? "Unavailable"
      : new Intl.NumberFormat("en-US", {
          style: "currency",
          currency: "USD",
        }).format(Number(v));
  for (const period of ["daily", "weekly", "monthly"])
    await expect(page.getByTestId(period + "-profit")).toHaveText(
      money(data.periods[period].profit),
    );
  await expect(
    page.getByRole("switch", { name: "Automatic paper trading" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Emergency STOP", exact: true }),
  ).toBeDisabled();
  await page.getByLabel("Performance chart period").selectOption("7d");
  await expect(page.getByLabel("Performance chart period")).toHaveValue("7d");
});

test("browser control protocol persists ON across reload then STOP and emergency; no actual account mutation", async ({
  page,
  request,
}) => {
  // UI protocol fixture only. All mutation requests are intercepted; no real bot is enabled.
  const before = await (await request.get("/api/portfolio")).json();
  let enabled = false,
    halted = false;
  let starts = 0,
    stops = 0;
  const state = () => ({
    mode: "paper",
    live_enabled: false,
    enabled,
    authorized: enabled,
    account_halted: halted,
    worker_alive: true,
    heartbeat: new Date().toISOString(),
    reason: halted
      ? "Emergency/risk halt active"
      : enabled
        ? "User authorized automatic PAPER trading"
        : "Automatic paper trading OFF",
    pending_orders: 0,
    scan_interval_seconds: 60,
    jobs: { workers: [] },
  });
  await page.route("**/api/bot", async (route) => {
    if (route.request().method() === "POST") {
      expect(route.request().headers().authorization).toBe(
        "Bearer ui-protocol-fixture-token",
      );
      enabled = route.request().postDataJSON().enabled;
      if (enabled) starts++;
      else stops++;
    }
    await route.fulfill({ json: state() });
  });
  await page.route("**/api/emergency-stop", async (route) => {
    halted = true;
    enabled = false;
    await route.fulfill({ json: { halted: true, live_enabled: false } });
  });
  await page.goto("/");
  const toggle = page.getByRole("switch", { name: "Automatic paper trading" });
  await page
    .getByLabel("Control token", { exact: true })
    .fill("ui-protocol-fixture-token");
  await toggle.click();
  await expect(toggle).toBeChecked();
  await page.reload();
  await expect(toggle).toBeChecked();
  await expect(page.getByLabel("Control token", { exact: true })).toHaveValue(
    "",
  );
  await expect(toggle).toBeDisabled();
  await page
    .getByLabel("Control token", { exact: true })
    .fill("ui-protocol-fixture-token");
  await toggle.click();
  await expect(toggle).not.toBeChecked();
  await toggle.click();
  await expect(toggle).toBeChecked();
  await page
    .getByRole("button", { name: "Emergency STOP", exact: true })
    .click();
  await expect(toggle).not.toBeChecked();
  await expect(toggle).toBeDisabled();
  expect(starts).toBe(2);
  expect(stops).toBe(1);
  const after = await (await request.get("/api/portfolio")).json();
  expect(after.cash).toBe(before.cash);
  expect(after.halted).toBe(before.halted);
});

test("rejected START never displays an optimistic ON state", async ({
  page,
}) => {
  await page.route("**/api/bot", async (route) => {
    if (route.request().method() === "POST")
      return route.fulfill({
        status: 409,
        json: { detail: "Paper risk halt requires explicit reset" },
      });
    await route.fulfill({
      json: {
        enabled: false,
        account_halted: false,
        worker_alive: true,
        heartbeat: null,
        reason: "Automatic paper trading OFF",
        pending_orders: 0,
        scan_interval_seconds: 60,
        jobs: { workers: [] },
      },
    });
  });
  await page.goto("/");
  await page
    .getByLabel("Control token", { exact: true })
    .fill("ui-protocol-fixture-token");
  const toggle = page.getByRole("switch", { name: "Automatic paper trading" });
  await toggle.click();
  await expect(
    page.getByRole("alert").filter({ hasText: "Paper risk halt" }),
  ).toBeVisible();
  await expect(toggle).not.toBeChecked();
});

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
    const card = page
      .getByRole("heading", {
        name: league + " independent model",
        exact: true,
      })
      .locator("..");
    await expect(
      page.getByRole("heading", {
        name: league + " independent model",
        exact: true,
      }),
    ).toBeVisible();
    await expect(
      card.getByText(model.model_version, { exact: false }),
    ).toBeVisible();
    const tail =
      model.walk_forward[model.walk_forward.length - 1].high_probability;
    if (tail) {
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
