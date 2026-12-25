import { readFileSync } from "node:fs";
import { expect, signIn, test } from "./helpers";

test("simulated ₹8 lakh takeover: alert, investigation, evidence, resolution, report", async ({ page }) => {
  test.setTimeout(120_000);
  await signIn(page, "analyst");

  await page.getByRole("link", { name: "Simulator" }).click();
  await page.getByRole("radio", { name: /Account takeover/ }).check();
  await page.getByLabel("Total amount (₹)").fill("800000");
  await page.getByLabel("Speed").selectOption("600");
  await page.getByRole("button", { name: "Start simulation" }).click();
  const live = page.getByRole("list", { name: "Live events" });
  await expect(live.getByText("₹8,00,000.00")).toBeVisible({ timeout: 45_000 });
  await expect(page.getByText("Completed", { exact: true }).first()).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "Open the alert" }).click();

  // The alert explains itself.
  await expect(page.getByRole("heading", { name: "Highest-scoring event" })).toBeVisible();
  await expect(page.getByText("Critical", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Simulated", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("FS-003").first()).toBeVisible();

  await page.getByLabel("Assigned to").selectOption({ label: "Riya Kapoor (you)" });
  await expect(page.getByText("Assignment updated", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Start investigation" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Title").fill("₹8 lakh takeover rehearsal");
  await dialog.getByRole("button", { name: "Start investigation" }).click();
  await expect(page.getByRole("heading", { name: "₹8 lakh takeover rehearsal" })).toBeVisible();

  await page.getByLabel("Add a note").fill("Called the customer on the registered number.");
  await page.getByRole("button", { name: "Add note" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Called the customer" })).toBeVisible();

  await page.getByRole("tab", { name: /Evidence/ }).click();
  await page.getByLabel("Evidence file").setInputFiles({ name: "call-log.txt", mimeType: "text/plain", buffer: Buffer.from("02:20 customer denies transfer\n") });
  await page.getByLabel("Description").fill("Call log");
  await page.getByRole("button", { name: "Upload evidence" }).click();
  await expect(page.getByRole("tab", { name: "Evidence (1)" })).toBeVisible();
  const evidence = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download call-log.txt" }).click();
  expect(readFileSync(await (await evidence).path(), "utf8")).toBe("02:20 customer denies transfer\n");

  await page.getByRole("tab", { name: "Timeline" }).click();
  await expect(page.getByText("₹8,00,000").or(page.getByText("8,00,000")).first()).toBeVisible();

  await page.getByRole("button", { name: "Resolve" }).click();
  await dialog.getByLabel("Summary").fill("Customer confirmed the transfer was not theirs. Simulated case.");
  await dialog.getByRole("button", { name: "Resolve investigation" }).click();
  await expect(page.getByRole("button", { name: "Reopen" })).toBeVisible();

  const report = page.waitForEvent("download");
  await page.getByRole("button", { name: "PDF report" }).click();
  const pdf = await report;
  expect(pdf.suggestedFilename()).toMatch(/INC-\d+.*\.pdf$/);
  expect(readFileSync(await pdf.path()).subarray(0, 5).toString()).toBe("%PDF-");

  // The linked alert was resolved with the case.
  await page.getByRole("tab", { name: /Alerts/ }).click();
  await page.getByRole("tabpanel").getByRole("link").first().click();
  await expect(page.getByText("True positive")).toBeVisible();
});
