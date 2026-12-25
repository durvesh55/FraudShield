import { expect, type Page, test as base } from "@playwright/test";

export const PASSWORD = "E2e-Demo-Passw0rd";
export async function signIn(page: Page, who = "admin", org = "meridian") {
  await page.goto("/login");
  await page.getByLabel("Email").fill(`${who}@${org}.example`);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
}
/** Fails the test on uncaught errors and console errors the browser logs on its own. */
export const test = base.extend<{ allowConsole: RegExp[]; watch: void }>({
  allowConsole: [[], { option: true }],
  watch: [async ({ page, allowConsole }, use) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => { if (m.type() === "error" && !allowConsole.some((r) => r.test(m.text()))) errors.push(m.text()); });
    await use();
    expect(errors, "browser errors").toEqual([]);
  }, { auto: true }],
});
export { expect };
