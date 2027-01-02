import { expect, test } from "@playwright/test";

test("public demo starts an isolated session and protects observations", async ({ page, browser, baseURL }) => {
  await page.goto("/chaos-lab?environment=education");
  await expect(page.getByRole("heading", { name: "GhostProcess AI demo" })).toBeVisible();
  await page.getByRole("button", { name: "Open demo access" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Start demo", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Configure a failure" })).toBeVisible();
  await expect(page.getByRole("radio", { name: "Missing downstream record", exact: true })).toBeChecked();
  const map = page.getByRole("list", { name: "Workflow steps" });
  await expect(map.getByText("Target", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Inject failure", exact: true }).click();
  await expect(page.getByText("Failure injected. The backend has evaluated the workflow.")).toBeVisible();

  await expect(map.getByText("Incident", { exact: true }).first()).toBeVisible();
  const other = await browser.newContext({
    baseURL, viewport: { width: 390, height: 844 },
  });
  try {
    const second = await other.newPage();
    await second.goto("/");
    await second.getByRole("button", { name: "Show guide" }).click();
    await expect(second.getByText("Create a failure", { exact: true })).toBeVisible();
    await second.getByRole("button", { name: /Try a workflow/ }).click();
    await second.locator(".agent-art img").evaluate((image: HTMLImageElement) => image.decode());
    await second.getByRole("button", { name: /E-commerce/ }).click();
    await expect(second).toHaveURL(/chaos-lab.*environment=e-commerce/);
    await second.getByRole("dialog").getByRole("button", { name: "Close operator access" }).click();
    await second.goto("/");
    await second.getByRole("button", { name: "Open demo access" }).click();
    await second.getByRole("dialog").getByRole("button", { name: "Start demo", exact: true }).click();
    await expect(second.getByText("No open incidents", { exact: true })).toBeVisible();
    await second.getByRole("button", { name: /Recruitment/ }).click();
    await expect(second.getByRole("heading", { name: "Recruitment workflow" })).toBeVisible();
    expect(await second.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  } finally {
    await other.close();
  }

  await page.getByRole("button", { name: "Investigate and Recover", exact: true }).click();
  await page.getByRole("button", { name: "Review plan", exact: true }).click();
  await expect(page.getByText("Proposed state", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve plan", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Approve plan", exact: true }).click();
  await expect(page.getByText("Recovery verified", { exact: true })).toBeVisible({ timeout: 12_000 });
});

test("Approvals can start a simulation and display its real plan", async ({ page }) => {
  await page.goto("/approvals");
  await expect(page.getByRole("heading", { name: "Approvals" })).toBeVisible();
  await expect(page.locator('link[rel="icon"]')).toHaveAttribute("type", "image/svg+xml");
  await expect(page.getByText("0 pending")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve plan" })).toHaveCount(0);
  await page.getByRole("button", { name: "Inject failure" }).click();
  await page.getByRole("button", { name: "Investigate and Recover" }).click();
  await expect(page.getByText("1 pending")).toBeVisible({ timeout: 12000 });
  await expect(page.getByText("Proposed state", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Approve plan" }).click();
  await expect(page.getByText("Recovery verified", { exact: true })).toBeVisible({ timeout: 12000 });
  await page.goto("/approvals");
  await expect(page.getByText("0 pending")).toBeVisible();
  await expect(page.getByText("Verified recovery", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "GhostProcess AI" }).click();
  await expect(page.getByRole("heading", { name: "GhostProcess AI demo" })).toBeVisible();
  await page.getByRole("link", { name: "Open Command Center" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
});

test("duplicate delivery explains the escalation and links to the affected workflow", async ({ page }) => {
  await page.goto("/approvals");
  await page.getByRole("link", { name: "Chaos Lab" }).click();
  await page.getByRole("radio", { name: "Duplicate event", exact: true }).check();
  await page.getByRole("button", { name: "Inject failure" }).click();
  await page.getByRole("button", { name: "Investigate and Recover" }).click();
  await expect(page.getByText("No repair was attempted")).toBeVisible({ timeout: 12000 });
  await expect(page.getByRole("button", { name: "Approve plan" })).toHaveCount(0);
  await expect(page.getByText("Recovery verified", { exact: true })).toHaveCount(0);
  await page.getByRole("link", { name: "Review delivery events" }).click();
  await expect(page.getByText("Ignored", { exact: true })).toBeVisible();
});

test("Recruitment can investigate a failed notification without the test-only rate limit", async ({ page }) => {
  await page.goto("/chaos-lab?environment=recruitment");
  await page.getByRole("button", { name: "Open demo access" }).click();
  await page.getByRole("button", { name: "Start demo" }).click();
  await page.getByRole("radio", { name: "Failed notification", exact: true }).check();
  await page.getByRole("button", { name: "Inject failure" }).click();
  await page.getByRole("button", { name: "Investigate and Recover" }).click();
  await expect(page.getByText("Recovery verified", { exact: true })).toBeVisible({ timeout: 12000 });
});

test("close an escalated incident, reset one workflow and retain operator history", async ({ page }) => {
  test.setTimeout(60000);
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await page.goto("/welcome");
  await button("Try this simulation").click();
  await button("Start demo").click();
  await expect(page.getByRole("list", { name: "Workflow steps" })).toBeVisible();
  await page.getByRole("radio", { name: "Malformed payload" }).check();
  await button("Inject failure").click();
  await button("Investigate and Recover").click();
  await expect(page.getByText("Escalated", { exact: true })).toBeVisible({ timeout: 12000 });
  await expect(page.getByText(/The delivery contains missing or inconsistent IDs/)).toBeVisible();
  await button("Close incident").click();
  await page.getByLabel("Reason for closing").fill("   ");
  await expect(button("Confirm closure")).toBeDisabled();
  await page.getByLabel("Reason for closing").fill("Reference missing. Sent to the records team.");
  await button("Confirm closure").click();
  await expect(page.getByRole("link", { name: "View operator history" })).toBeVisible();
  await expect(button("Close incident")).toHaveCount(0);
  await expect(button("Investigate and Recover")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await button("Reset workflow").click();
  await button("Cancel").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await button("Reset workflow").click();
  await button("Confirm reset").click();
  await expect(page.getByText("Workflow reset. You can inject a new failure.")).toBeVisible();
  await expect(button("Investigate and Recover")).toBeDisabled();
  await button("Inject failure").click();
  await expect(button("Investigate and Recover")).toBeEnabled();
  await expect(page.getByText(/reset. You can inject a new failure/)).toHaveCount(0);
  await button("Reset workflow").click();
  await button("Confirm reset").click();
  await expect(page.getByText(/reset. You can inject a new failure/)).toBeVisible();
  await expect(button("Investigate and Recover")).toBeDisabled();
  await button("Open navigation").click();
  await page.getByRole("navigation").getByRole("link", {name: "History", exact: true}).click();
  await button("Operator actions").click();
  await expect(page.getByText("Closed without resolution", { exact: true })).toBeVisible();
  await expect(page.getByText("Reference missing. Sent to the records team.")).toBeVisible();
  await expect(page.getByText("Workflow reset", { exact: true })).toHaveCount(2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("mobile walkthrough respects reduced motion and opens the Education demo dialog", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/welcome");
  await page.getByRole("button", { name: /Explore the recovery/ }).click();
  const stage = page.locator(".story-stage");
  await expect(stage).toBeInViewport();
  // Inspect the real scene instead of allocating a competing WebGL context.
  await expect(page.locator('.story-stage[data-rendered="true"], .story-stage:has(canvas[data-unavailable="true"])'))
    .toBeVisible({ timeout: 12000 });
  if (await stage.locator("canvas").getAttribute("data-unavailable")) {
    await expect(stage.locator(".story-fallback")).toBeVisible();
  }
  const steps = page.getByRole("group", { name: "Recovery walkthrough" });
  for (const name of ["Review", "Detect", "Verify"]) {
    const button = steps.getByRole("button", { name, exact: true });
    await button.click();
    await expect(button).toHaveAttribute("aria-current", "step");
  }
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(page.locator(".story-orbit")).toHaveCSS("animation-name", "none");
  const review = steps.getByRole("button", { name: "Review", exact: true });
  await review.click();
  await expect(review).toHaveAttribute("aria-current", "step");
  await page.getByRole("button", { name: "Try this simulation" }).click();
  await expect(page).toHaveURL(/chaos-lab.*environment=education/);
  await expect(page.getByRole("dialog", { name: "Start your demo" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
