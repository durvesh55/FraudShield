import AxeBuilder from "@axe-core/playwright";
import { expect, PASSWORD, signIn, test } from "./helpers";

const PAGES: [string, string, string][] = [
  ["Command Center", "/dashboard", "Command Center"], ["Transactions", "/transactions", "Transactions"], ["Authentication", "/authentication", "Authentication"],
  ["Fraud Detection", "/detection", "Fraud Detection"], ["Fraud Network", "/network", "Fraud Network"], ["Alerts", "/alerts", "Alerts"], ["Investigations", "/incidents", "Investigations"], ["Evidence", "/evidence", "Evidence"],
  ["Audit Logs", "/audit-logs", "Audit Logs"], ["Reports", "/reports", "Reports"], ["Detection Analytics", "/analytics", "Detection Analytics"], ["Simulator", "/simulator", "Simulator"],
  ["Users & Roles", "/users", "Users & Roles"], ["Organization", "/organizations", "Organization"], ["Settings", "/settings", "Settings"],
];

test("every navigation item opens its page", async ({ page }) => {
  await signIn(page);
  for (const [link, path, heading] of PAGES) {
    await page.getByRole("navigation").getByRole("link", { name: link, exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  }
});

for (const theme of ["dark", "light"]) {
  test(`no accessibility violations (${theme})`, async ({ page }) => {
    test.setTimeout(300_000);
    await page.emulateMedia({ reducedMotion: "reduce" }); // the 3D scene stands still, so scans are not slowed by software rendering
    await page.addInitScript((t) => localStorage.setItem("fs-theme", t), theme);
    const scan = async (name: string) => {
      const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect.soft(violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => `${n.target} ${n.failureSummary?.split("\n")[1] ?? ""}`).join(" | ")}`), name).toEqual([]);
    };
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await scan("home");
    await page.goto("/login");
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
    await scan("login");
    await signIn(page);
    for (const [, path] of [...PAGES, ["", "/detection?tab=weights"], ["", "/detection?tab=models"], ["", "/users?tab=roles"]] as [string, string][]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await scan(path);
    }
    // The seeded data has no investigations, so open one to have a page to scan.
    await page.goto("/alerts?status=new");
    await page.locator("tbody a").first().click();
    await page.getByRole("button", { name: "Start investigation" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Start investigation" }).click();
    await expect(page).toHaveURL(/incidents\//);
    for (const list of ["/transactions?sort=-risk_score", "/alerts?status=all", "/incidents"]) {
      await page.goto(list);
      await page.locator("tbody a").first().click();
      await page.waitForLoadState("networkidle");
      await scan(`first of ${list}`);
    }
  });
}

test("the home page is public, tells the takeover story and leads to sign-in", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Fraud starts with one odd login" })).toBeVisible();
  await page.getByRole("button", { name: /A fourth failure/ }).click();
  await expect(page.getByRole("paragraph").filter({ hasText: /^36$/ })).toBeVisible();
  await page.getByRole("button", { name: /leaves the account/ }).click();
  await expect(page.getByRole("paragraph").filter({ hasText: /^85$/ })).toBeVisible();
  await page.getByRole("button", { name: "Alter the second entry" }).click();
  await expect(page.getByText("The chain breaks from that entry on.")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await page.getByRole("banner").getByRole("link", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/login/);
  await signIn(page);
  await page.goto("/");
  await page.getByRole("banner").getByRole("link", { name: "Open Command Center" }).click();
  await expect(page).toHaveURL(/dashboard/);
});

test("fits a phone: no sideways scroll, and the menu opens as a drawer", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);
  for (const [, path] of [...PAGES, ["", "/detection?tab=models"]] as [string, string][]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    expect.soft(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(0);
  }
  await page.getByRole("button", { name: /menu|navigation/i }).first().click();
  await page.getByRole("dialog").getByRole("link", { name: "Alerts" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Alerts" })).toBeVisible();
  await expect(page.getByRole("dialog")).toBeHidden();
});

test("filters live in the URL and survive reload and back", async ({ page }) => {
  await signIn(page);
  await page.goto("/transactions");
  const total = page.getByText(/^1–\d+ of \d+$/);
  const unfiltered = await total.textContent();
  await page.getByLabel("Suspicious only").check();
  await expect(page).toHaveURL(/suspicious=true/);
  await expect(total).not.toHaveText(unfiltered!); // the old page stays visible until the filtered one arrives
  const before = await total.textContent();
  await page.reload();
  await expect(page.getByLabel("Suspicious only")).toBeChecked();
  await expect(total).toHaveText(before!);
  await page.getByRole("button", { name: /Clear/ }).click();
  await expect(page).not.toHaveURL(/suspicious/);
});

test("search finds a customer and opens their history", async ({ page }) => {
  await signIn(page);
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder(/search/i).last().fill("MCB-");
  await page.getByRole("group", { name: "Accounts" }).getByRole("option", { name: /MCB-/ }).first().click();
  await expect(page).toHaveURL(/transactions\?account=/);
  await expect(page.getByRole("heading", { name: "Beneficiaries" })).toBeVisible();
});

test("switching organization changes the data and leaves none behind", async ({ page }) => {
  await signIn(page);
  await page.goto("/transactions");
  await expect(page.locator("tbody").getByText(/MCB-/).first()).toBeVisible();
  await page.getByRole("button", { name: /Meridian Cooperative Bank/ }).click();
  await page.getByRole("menuitem", { name: /Northwind/ }).click();
  await expect(page.getByRole("button", { name: /Northwind Payments/ })).toBeVisible();
  await page.goto("/transactions");
  await expect(page.locator("tbody").getByText(/NWP-/).first()).toBeVisible();
  await expect(page.locator("tbody").getByText(/MCB-/)).toHaveCount(0);
});

test("a viewer sees no write controls and is stopped at restricted pages", async ({ page }) => {
  await signIn(page, "viewer");
  await expect(page.getByRole("navigation").getByRole("link", { name: "Audit Logs" })).toHaveCount(0);
  await page.goto("/audit-logs");
  await expect(page.getByText("You do not have access to this page")).toBeVisible();
  await page.goto("/alerts?status=all");
  await page.locator("tbody a").first().click();
  await expect(page.getByRole("heading", { name: "Handling" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Resolve" })).toHaveCount(0);
});

test("rule changes are saved, versioned and can be undone", async ({ page }) => {
  await signIn(page, "manager");
  await page.goto("/detection");
  const rule = page.getByRole("listitem").filter({ hasText: "FS-002" });
  await rule.getByLabel("Transactions").fill("7");
  await rule.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("FS-002 updated", { exact: true })).toBeVisible();
  await page.reload();
  await expect(rule.getByLabel("Transactions")).toHaveValue("7");
  await rule.getByRole("button", { name: "Restore defaults" }).click();
  await expect(rule.getByLabel("Transactions")).toHaveValue("5");
  await expect(rule.getByText("Customised")).toHaveCount(0);
});

test("a running simulation can be stopped", async ({ page }) => {
  await signIn(page, "manager");
  await page.goto("/simulator");
  await page.getByRole("radio", { name: /Transaction burst/ }).check();
  await page.getByLabel("Speed").selectOption("20");
  await page.getByRole("button", { name: "Start simulation" }).click();
  await page.getByRole("button", { name: "Stop simulation" }).click();
  await expect(page.getByText("Stopped", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Start simulation" })).toBeVisible();
});

test("a mule ring passes every rule, shows in Fraud Network and becomes an investigation", async ({ page }) => {
  await signIn(page, "manager");
  await page.goto("/simulator");
  await page.getByRole("radio", { name: /Mule ring/ }).check();
  await page.getByLabel("Speed").selectOption("600");
  await page.getByRole("button", { name: "Start simulation" }).click();
  await expect(page.getByText(/No alert was raised/)).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "open Fraud Network" }).click();
  await expect(page.getByRole("heading", { level: 2, name: /customers share a device, an IP address and a new payee/ })).toBeVisible();
  await expect(page.getByText(/None raised an alert/)).toBeVisible();
  expect(await page.getByRole("region", { name: "Linked transfers" }).getByRole("row").count()).toBeGreaterThan(4);
  await page.getByRole("button", { name: "Open investigation" }).click();
  await expect(page).toHaveURL(/incidents\/[0-9a-f-]{36}/);
  await expect(page.getByRole("heading", { level: 1, name: /customers share a device/ })).toBeVisible();
});

test("a rule change can be tried on past events before it is saved", async ({ page }) => {
  await signIn(page, "manager");
  await page.goto("/detection");
  const rule = page.getByRole("listitem").filter({ hasText: "FS-006" }).first();
  const field = rule.getByRole("spinbutton").first();
  const before = await field.inputValue();
  await field.fill(before === "1" ? "2" : "1");
  await rule.getByRole("button", { name: "Try on past events" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/Replayed [\d,]+ events/)).toBeVisible();
  await expect(dialog.getByText("Fraud missed")).toBeVisible();
  await dialog.getByRole("button", { name: "Keep editing" }).click();
  await page.reload();
  await expect(rule.getByRole("spinbutton").first()).toHaveValue(before); // trying it saved nothing
});

test("a deep link asks for sign-in, then opens; signing out ends access", async ({ page }) => {
  await page.goto("/audit-logs");
  await expect(page).toHaveURL(/login/);
  await page.getByLabel("Email").fill("auditor@meridian.example");
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Audit Logs" })).toBeVisible();
  await page.getByRole("button", { name: "Verify integrity" }).click();
  await expect(page.getByText(/entries are intact/)).toBeVisible();
  await page.getByRole("button", { name: /account|user menu/i }).click();
  await page.getByRole("menuitem", { name: /Sign out/ }).click();
  await expect(page).toHaveURL(/login/);
  await page.goto("/audit-logs");
  await expect(page).toHaveURL(/login/);
});

test.describe("failures", () => {
  test.use({ allowConsole: [/Failed to load resource/] });

  test("a wrong password is explained without revealing which part was wrong", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill("nobody@meridian.example");
    await page.getByLabel("Password", { exact: true }).fill("wrong");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toContainText(/email or password/i);
  });

  test("server errors show a retry that works, and unknown pages a way back", async ({ page }) => {
    await signIn(page);
    let broken = true;
    await page.route("**/api/v1/alerts?**", (r) => (broken ? r.fulfill({ status: 500, contentType: "application/json", body: '{"error":{"code":"internal_error","message":"Something went wrong"}}' }) : r.continue()));
    await page.goto("/alerts");
    const retry = page.getByRole("button", { name: /try again|retry/i });
    await expect(retry).toBeVisible({ timeout: 20_000 });
    broken = false;
    await retry.click();
    await expect(page.locator("tbody a").first()).toBeVisible();
    await page.goto("/transactions/00000000-0000-0000-0000-000000000000");
    await expect(page.getByText(/does not exist or is not in your organization/)).toBeVisible();
    await page.goto("/no-such-page");
    await page.getByRole("link", { name: "Go to Command Center" }).click();
    await expect(page).toHaveURL(/dashboard/);
  });
});
