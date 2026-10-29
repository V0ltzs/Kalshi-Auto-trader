import { test, expect } from "@playwright/test";

test("operations shows actual backend state and unavailable recovery evidence", async ({
  page,
  request,
}) => {
  const result = await request.get("/api/operations");
  expect(result.ok()).toBeTruthy();
  const actual = await result.json();
  expect(actual.live_enabled).toBe(false);
  await page.goto("/");
  const panel = page.getByRole("region", { name: "Operations", exact: true });
  await expect(
    panel.getByRole("heading", { name: "Operations and forward evidence" }),
  ).toBeVisible();
  await expect(panel).toContainText(actual.database.backend);
  await expect(
    panel.getByRole("switch", { name: "Challenger training" }),
  ).toBeDisabled();
  const recovery = panel.getByRole("article", {
    name: "Backup and measured resources",
  });
  if (actual.backup == null)
    await expect(recovery).toContainText("Last backup: Unavailable");
  if (actual.restoration == null)
    await expect(recovery).toContainText(
      "Latest restoration test: Unavailable",
    );
  await expect(panel).toContainText(
    `Predictions: ${actual.forward.genuine_predictions}`,
  );
  await expect(panel).toContainText("Live trading: DISABLED");
  await panel.screenshot({ path: "/tmp/phase7-operations-dashboard.png" });
});

test("training pause uses server confirmation and never changes paper authority", async ({
  page,
  request,
}) => {
  const actual = await (await request.get("/api/operations")).json();
  let enabled = true;
  let release: (() => void) | undefined;
  const writes: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST") writes.push(new URL(r.url()).pathname);
  });
  await page.route("**/api/operations", (route) =>
    route.fulfill({
      json: {
        ...actual,
        research: { ...actual.research, training_enabled: enabled },
      },
    }),
  );
  await page.route("**/api/learning/training-control", async (route) => {
    expect(route.request().headers().authorization).toBe(
      "Bearer SYNTHETIC-OPERATIONS-UI-TOKEN",
    );
    expect(route.request().postDataJSON()).toEqual({ enabled: false });
    await new Promise<void>((resolve) => {
      release = resolve;
    });
    enabled = false;
    await route.fulfill({
      json: { ...actual.research, training_enabled: false },
    });
  });
  await page.goto("/");
  await page.getByLabel("Control token").fill("SYNTHETIC-OPERATIONS-UI-TOKEN");
  const button = page.getByRole("switch", { name: "Challenger training" });
  await expect(button).toBeChecked();
  await button.click();
  await expect(button).toBeDisabled();
  await expect(button).toBeChecked();
  await expect.poll(() => Boolean(release)).toBe(true);
  release!();
  await expect(button).not.toBeChecked();
  expect(writes).toEqual(["/api/learning/training-control"]);
  expect((await (await request.get("/api/portfolio")).json()).halted).toBe(
    actual.paper.account_halted,
  );
});

test("database outage never appears as healthy or fabricated zero metrics", async ({
  page,
}) => {
  await page.route("**/api/operations", (route) =>
    route.fulfill({
      json: {
        status: "critical",
        observed_at: new Date().toISOString(),
        mode: "paper",
        live_enabled: false,
        database: { healthy: false, backend: "postgresql", latency_ms: null },
        workers: null,
        research: null,
        paper: null,
        providers: null,
        models: null,
        forward: null,
        comparisons: null,
        backup: null,
        restoration: null,
        resources: null,
        alerts: [
          {
            severity: "critical",
            message: "Database unavailable; execution controls fail closed",
            action: "Check the database service; preserve the emergency halt",
          },
        ],
      },
    }),
  );
  await page.goto("/");
  const panel = page.getByRole("region", { name: "Operations", exact: true });
  await expect(panel).toContainText("Operational status: critical");
  await expect(panel).toContainText("Database: postgresql · UNAVAILABLE");
  await expect(panel).toContainText("Predictions: Unavailable");
  await expect(panel).toContainText("Database query: Unavailable");
  await expect(
    panel.getByRole("switch", { name: "Challenger training" }),
  ).toBeDisabled();
  await expect(panel).toContainText("Emergency halt: Unavailable");
});
