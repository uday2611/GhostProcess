import { expect, type Page, test } from "@playwright/test";

async function connect(page: Page) {
  await page.getByRole("button", { name: "Operator access", exact: true }).click();
  await page.getByLabel("Operator token").fill("frontend-smoke-operator");
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByRole("button", { name: "Operator connected", exact: true })).toBeVisible();
}

async function inject(page: Page, environment: string, failure: string) {
  await page.goto(`/chaos-lab?environment=${environment}`);
  await page.getByRole("radio", { name: failure, exact: true }).check();
  if (failure === "Out-of-order event") await page.getByLabel("Target step").selectOption("receipt_generated");
  const injected = page.waitForResponse((response) => response.url().endsWith("/failures") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Inject failure", exact: true }).click();
  expect((await injected).status()).toBe(200);
  await expect(page.getByText("Failure injected. The backend has evaluated the workflow.")).toBeVisible();
}

test("desktop preview waits for approval and streams a verified recovery", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
  await connect(page);
  await inject(page, "education", "Out-of-order event");

  const stream = page.waitForResponse((response) => response.url().endsWith("/activity"));
  await page.getByRole("button", { name: "Investigate and Recover" }).click();
  expect((await stream).headers()["content-type"]).toContain("text/event-stream");
  await expect(page.getByText("Blast radius exceeds the automatic approval limit.")).toBeVisible();
  await expect(page.getByText("Recovery verified", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Approve plan" }).click();
  await expect(page.getByText("Recovery verified", { exact: true })).toBeVisible({ timeout: 12_000 });
  await page.getByRole("link", { name: "Replay case" }).click();
  await expect(page.getByRole("heading", { name: "Recorded timeline" })).toBeVisible();
  await page.getByRole("button", { name: "Next event" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download report" }).click();
  expect((await download).suggestedFilename()).toMatch(/^ghostprocess-case-.*\.txt$/);
});

test("mobile shows a provider rate limit without claiming recovery", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await connect(page);
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("link", { name: "Chaos Lab", exact: true })).toBeVisible();
  await inject(page, "recruitment", "Failed notification");
  await page.getByRole("button", { name: "Investigate and Recover" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "The LLM provider rate-limited this investigation." })).toBeVisible({ timeout: 12_000 });
  await expect(page.getByText("Escalated", { exact: true })).toBeVisible();
  await expect(page.getByText("Recovery verified", { exact: true })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
