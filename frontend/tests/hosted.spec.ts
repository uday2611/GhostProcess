import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

const frontendUrl = process.env.GHOSTPROCESS_HOSTED_FRONTEND_URL;
const backendUrl = process.env.GHOSTPROCESS_HOSTED_BACKEND_URL;

test("hosted production demo recovers an approved workflow and downloads a case", async ({ page, request }) => {
  test.skip(!frontendUrl && !backendUrl, "Set both public deployment URLs to run the hosted smoke test.");
  test.setTimeout(240_000);
  expect(frontendUrl, "Set the Vercel public URL.").toMatch(/^https:\/\//);
  expect(backendUrl, "Set the Render public URL.").toMatch(/^https:\/\//);
  const frontend = new URL(frontendUrl!).origin;
  const backend = new URL(backendUrl!).origin;
  expect(frontend).not.toBe(backend);
  for (const name of ["health", "ready"]) {
    const response = await request.get(`${backend}/api/v1/${name}`, { timeout: 90_000 });
    expect(response.ok(), `Render endpoint ${name}`).toBe(true);
  }
  await page.goto(`${frontend}/chaos-lab?environment=education`);
  await expect(page.getByRole("heading", { name: "GhostProcess AI demo" })).toBeVisible();
  await expect(page.getByText("Backend connected", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open demo access" }).click();
  const dialog = page.getByRole("dialog");
  const accessCode = dialog.getByLabel("Demo access code");
  if (await accessCode.isVisible()) {
    expect(Boolean(process.env.GHOSTPROCESS_HOSTED_DEMO_ACCESS_CODE), "Set the demo access code in the test environment.").toBe(true);
    await accessCode.fill(process.env.GHOSTPROCESS_HOSTED_DEMO_ACCESS_CODE!);
  }
  await dialog.getByRole("button", { name: "Start demo", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Configure a failure" })).toBeVisible();
  await page.getByRole("radio", { name: "Missing downstream record", exact: true }).check();
  const injected = page.waitForResponse((response) => response.url() === `${backend}/api/v1/environments/education/failures`);
  await page.getByRole("button", { name: "Inject failure", exact: true }).click();
  expect((await injected).status()).toBe(200);
  await page.getByRole("button", { name: "Investigate and Recover", exact: true }).click();
  await expect(page.getByRole("button", { name: "Approve plan", exact: true })).toBeVisible({ timeout: 65_000 });
  await expect(page.getByText("Recovery verified", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Approve plan", exact: true }).click();
  await expect(page.getByText("Recovery verified", { exact: true })).toBeVisible({ timeout: 65_000 });
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download report", exact: true }).click();
  expect(await readFile(await (await download).path(), "utf8")).toMatch(/Attempt \d+: passed/);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("button", { name: "Open navigation" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
