import { test, expect } from "@playwright/test";

test("AI Learning reflects champion metadata, missing forward metrics and disabled unauthenticated controls", async ({
  page,
  request,
}) => {
  const response = await request.get("/api/learning");
  expect(response.ok()).toBeTruthy();
  const state = await response.json();
  expect(state.automatic_promotion).toBe(false);
  expect(state.live_enabled).toBe(false);
  await page.goto("/");
  const panel = page.getByRole("region", { name: "AI Learning", exact: true });
  await expect(
    panel.getByRole("heading", { name: "AI Learning", exact: true }),
  ).toBeVisible();
  await expect(
    panel.getByRole("switch", { name: "Autonomous research" }),
  ).toBeDisabled();
  for (const league of ["NFL", "NBA"]) {
    const card = panel.getByRole("article", {
      name: `${league} learning champion`,
    });
    const champion = state.champions[league];
    if (champion) {
      await expect(card).toContainText(champion.version);
      const model = state.models.find(
        (m: { version: string }) => m.version === champion.version,
      );
      if (model?.metadata.pooled_metrics.brier != null)
        await expect(card).toContainText(
          model.metadata.pooled_metrics.brier.toFixed(4),
        );
    } else await expect(card).toContainText("Unavailable");
  }
  await expect(
    panel.getByRole("button", { name: "Collect research data" }),
  ).toBeDisabled();
  await expect(panel).toContainText("Research cannot clear an emergency halt");
  await page.getByLabel("Learning chart sport").selectOption("NBA");
  await page.getByLabel("Learning chart metric").selectOption("log_loss");
  await expect(panel).toContainText("Unavailable: no verified metric history.");
  await panel.screenshot({ path: "/tmp/phase6-learning-dashboard.png" });
});

test("research ON/OFF waits for the server and never changes paper authority", async ({
  page,
  request,
}) => {
  const before = await (await request.get("/api/portfolio")).json();
  const initial = await (await request.get("/api/learning")).json();
  let enabled = true;
  let posts = 0;
  await page.route("**/api/learning", (route) =>
    route.fulfill({ json: { ...initial, enabled, worker_alive: true } }),
  );
  await page.route("**/api/learning/control", async (route) => {
    expect(route.request().headers().authorization).toBe(
      "Bearer SYNTHETIC-LEARNING-UI-TOKEN",
    );
    enabled = route.request().postDataJSON().enabled;
    posts++;
    await route.fulfill({ json: { ...initial, enabled, worker_alive: true } });
  });
  await page.goto("/");
  await page
    .getByLabel("Control token", { exact: true })
    .fill("SYNTHETIC-LEARNING-UI-TOKEN");
  const toggle = page.getByRole("switch", { name: "Autonomous research" });
  await expect(toggle).toBeChecked();
  await toggle.click();
  await expect(toggle).not.toBeChecked();
  await page.reload();
  await expect(toggle).not.toBeChecked();
  await expect(toggle).toBeDisabled();
  expect(posts).toBe(1);
  const after = await (await request.get("/api/portfolio")).json();
  expect(after.cash).toBe(before.cash);
  expect(after.halted).toBe(before.halted);
});

test("manual promotion and rollback UI require evidence and confirmation; all writes are intercepted", async ({
  page,
  request,
}) => {
  const before = await (await request.get("/api/portfolio")).json();
  const state = await (await request.get("/api/learning")).json();
  const original = state.champions.NFL;
  if (!original)
    throw new Error(
      "This controlled UI fixture requires the restored NFL champion",
    );
  const baseline = state.models.find(
    (m: { version: string }) => m.version === original.version,
  );
  const candidate = structuredClone(baseline);
  candidate.version = "nfl-SYNTHETIC-UI-candidate";
  candidate.status = "shadow";
  candidate.origin = "challenger";
  candidate.evidence = {
    recommended: false,
    reason: "SYNTHETIC UI FIXTURE: forward evidence pending",
  };
  state.models.push(candidate);
  const mutations: string[] = [];
  await page.route("**/api/learning", (route) =>
    route.fulfill({ json: state }),
  );
  await page.route("**/api/learning/models/*/decision", async (route) => {
    const body = route.request().postDataJSON();
    mutations.push(body.action);
    expect(route.request().headers().authorization).toBe(
      "Bearer SYNTHETIC-LEARNING-UI-TOKEN",
    );
    expect(body.expected_champion).toBe(state.champions.NFL.version);
    expect(body.expected_generation).toBe(state.champions.NFL.generation);
    expect(body.reason.length).toBeGreaterThan(2);
    if (body.action === "approve") {
      expect(candidate.evidence.recommended).toBe(true);
      candidate.status = "champion";
      baseline.status = "superseded";
      state.champions.NFL = {
        ...original,
        version: candidate.version,
        generation: 2,
      };
    } else {
      expect(body.action).toBe("rollback");
      candidate.status = "superseded";
      baseline.status = "champion";
      state.champions.NFL = { ...original, generation: 3 };
    }
    await route.fulfill({
      json: {
        status: "champion",
        version: state.champions.NFL.version,
        generation: state.champions.NFL.generation,
        automatic: false,
      },
    });
  });
  await page.goto("/");
  await page
    .getByLabel("Control token", { exact: true })
    .fill("SYNTHETIC-LEARNING-UI-TOKEN");
  const panel = page.getByRole("region", { name: "AI Learning", exact: true });
  await panel
    .getByRole("button", { name: `Review ${candidate.version}`, exact: true })
    .click();
  await page
    .getByLabel(
      "I reviewed the evidence and intend this manual model decision.",
    )
    .check();
  await page
    .getByLabel("Learning decision reason")
    .fill("Synthetic UI review only");
  await expect(
    panel.getByRole("button", { name: "Approve champion promotion" }),
  ).toBeDisabled();
  expect(mutations).toEqual([]);
  candidate.status = "recommended";
  candidate.evidence = {
    recommended: true,
    reason: "SYNTHETIC qualified fixture; not real improvement evidence",
  };
  await page.reload();
  await page
    .getByLabel("Control token", { exact: true })
    .fill("SYNTHETIC-LEARNING-UI-TOKEN");
  await panel
    .getByRole("button", { name: `Review ${candidate.version}`, exact: true })
    .click();
  await expect(
    panel.getByRole("button", { name: "Approve champion promotion" }),
  ).toBeDisabled();
  await page
    .getByLabel(
      "I reviewed the evidence and intend this manual model decision.",
    )
    .check();
  await page
    .getByLabel("Learning decision reason")
    .fill("Synthetic approval fixture");
  await panel
    .getByRole("button", { name: "Approve champion promotion" })
    .click();
  await expect(
    panel.getByRole("article", { name: "NFL learning champion" }),
  ).toContainText(candidate.version);
  await panel
    .getByRole("button", { name: `Review ${baseline.version}`, exact: true })
    .click();
  await page
    .getByLabel(
      "I reviewed the evidence and intend this manual model decision.",
    )
    .check();
  await page
    .getByLabel("Learning decision reason")
    .fill("Synthetic rollback fixture");
  await panel
    .getByRole("button", { name: "Roll back to this champion" })
    .click();
  await expect(
    panel.getByRole("article", { name: "NFL learning champion" }),
  ).toContainText(original.version);
  expect(mutations).toEqual(["approve", "rollback"]);
  const after = await (await request.get("/api/portfolio")).json();
  expect(after.cash).toBe(before.cash);
  expect(after.halted).toBe(before.halted);
});
