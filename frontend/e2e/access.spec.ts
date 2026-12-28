import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { createHmac } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, PASSWORD, signIn, test } from "./helpers";

const NEW = "Fresh-Passw0rd-77";
/** The newest email to an address, saved by the test server. */
async function link(to: string, path: string): Promise<string> {
  const box = join(tmpdir(), "fraudshield-e2e", "outbox");
  const find = () => { try { return readdirSync(box).sort().reverse().map((f) => readFileSync(join(box, f), "utf8")).find((m) => m.startsWith(`To: ${to}\n`) && m.includes(`${path}#`)); } catch { return undefined; } };
  await expect.poll(find).toBeTruthy();
  return find()!.match(/https?:\/\/\S+#\S+/)![0];
}
/** What an authenticator app does. `ahead` gives the next code, because each works once. */
function code(secret: string, ahead = 0): string {
  const bits = [...secret.replace(/\s/g, "")].map((c) => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(c).toString(2).padStart(5, "0")).join("");
  const key = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
  const step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + ahead));
  const h = createHmac("sha1", key).update(step).digest();
  return String((h.readUInt32BE(h[19]! & 15) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}
const accessible = async (page: Page, name: string) => {
  // A dialog that is still fading in has too little contrast for a moment.
  await page.evaluate(() => Promise.allSettled(document.getAnimations().filter((x) => Number.isFinite(x.effect?.getComputedTiming().endTime)).map((x) => x.finished)));
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect.soft(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" | ")}`), name).toEqual([]);
};
async function enter(page: Page, email: string, password: string) {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}
test.use({ allowConsole: [/status of 40[0139]/] });

test("a new organization registers, adds sample accounts and can run the simulator", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Register your organization" }).first().click();
  await accessible(page, "register");
  await page.getByLabel("Organization name").fill("Harbour Test Bank");
  await page.getByLabel("Your name").fill("Asha Verma");
  await page.getByLabel("Work email").fill("asha@harbour.example");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();

  await page.goto(await link("asha@harbour.example", "/register/confirm"));
  await expect(page).toHaveURL(/\/register\/confirm$/); // the token has left the address bar
  await accessible(page, "choose password");
  await page.getByLabel("New password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Repeat new password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create organization" }).click();

  await expect(page.getByRole("button", { name: "Organization: Harbour Test Bank" })).toBeVisible();
  await accessible(page, "new organization");
  await page.getByLabel("Accounts CSV file").setInputFiles({ name: "a.csv", mimeType: "text/csv", buffer: Buffer.from("account_ref,holder_name,last4\nHB-1,First Customer,1234\n") });
  await expect(page.getByText("1 registered.")).toBeVisible();
  await page.getByRole("button", { name: "Add sample accounts" }).click();
  await expect(page.getByText("5 registered.")).toBeVisible();
  await page.getByRole("link", { name: "Open the simulator" }).click();
  await expect(page.getByLabel("Customer account")).toContainText("Sample Customer One");
});

test("a forgotten password is replaced through the emailed link, which works once", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("link", { name: "Forgot your password?" }).click();
  await accessible(page, "forgot password");
  await page.getByLabel("Email").fill("viewer@northwind.example");
  await page.getByRole("button", { name: "Email me a link" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  const url = await link("viewer@northwind.example", "/reset-password");
  await page.goto(url);
  await page.getByLabel("New password", { exact: true }).fill(NEW);
  await page.getByLabel("Repeat new password").fill("something else");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("The passwords do not match")).toBeVisible();
  await page.getByLabel("Repeat new password").fill(NEW);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Your password has changed.")).toBeVisible();
  await enter(page, "viewer@northwind.example", NEW);
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();

  await page.goto("about:blank");
  await page.goto(url);
  await page.getByLabel("New password", { exact: true }).fill(NEW);
  await page.getByLabel("Repeat new password").fill(NEW);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("heading", { name: "This link no longer works" })).toBeVisible();
});

test("two-factor sign-in: set up, sign in with a code, then with a recovery code", async ({ page }) => {
  const email = "auditor@northwind.example";
  await page.goto("/login");
  await enter(page, email, PASSWORD);
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
  await page.goto("/settings");
  await page.getByRole("button", { name: "Turn on" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Your password").fill(PASSWORD);
  await dialog.getByRole("button", { name: "Continue" }).click();
  const secret = (await page.getByTestId("mfa-secret").textContent())!;
  await accessible(page, "two-factor setup");
  await dialog.getByLabel("Code from the app").fill(code(secret));
  await dialog.getByRole("button", { name: "Turn on" }).click();
  await expect(dialog.getByRole("listitem")).toHaveCount(10);
  const recovery = (await dialog.getByRole("listitem").first().textContent())!;
  await dialog.getByRole("button", { name: "I have saved them" }).click();
  await expect(page.getByText("10 of 10 recovery codes left.")).toBeVisible();

  const signOut = async () => { await page.context().clearCookies(); await page.goto("/login"); await enter(page, email, PASSWORD); };
  await signOut();
  await expect(page.getByRole("heading", { name: "Two-factor sign-in" })).toBeVisible();
  await accessible(page, "code step");
  await page.getByLabel("Code").fill("000000");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("That code is not right.")).toBeVisible();
  await page.getByLabel("Code").fill(code(secret, 1));
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();

  await signOut();
  await page.getByRole("button", { name: "Use a recovery code" }).click();
  await page.getByLabel("Recovery code").fill(recovery);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
  await page.goto("/settings");
  await expect(page.getByText("9 of 10 recovery codes left.")).toBeVisible();
  await page.getByRole("button", { name: "New recovery codes" }).click();
  await expect(dialog.getByLabel("Authenticator or recovery code")).toBeVisible();
});

test("an admin invites a person, who chooses a password and joins; another invitation is cancelled", async ({ page }) => {
  await signIn(page, "admin", "northwind");
  await page.goto("/users");
  const invite = async (name: string, email: string) => {
    await page.getByRole("button", { name: "Invite user" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Full name").fill(name);
    await dialog.getByLabel("Email").fill(email);
    await dialog.getByRole("button", { name: "Send invitation" }).click();
    await expect(dialog).toBeHidden();
  };
  await invite("Mistaken Person", "mistake@northwind.example");
  await page.getByRole("button", { name: "Cancel invitation for Mistaken Person" }).click();
  await expect(page.getByText("mistake@northwind.example", { exact: true })).toBeHidden();
  await invite("Ravi Menon", "ravi@northwind.example");
  await expect(page.getByText("ravi@northwind.example", { exact: true })).toBeVisible();
  await accessible(page, "waiting to join");

  const url = await link("ravi@northwind.example", "/invitation");
  await page.context().clearCookies();
  await page.goto("about:blank");
  await page.goto(url);
  await expect(page.getByText(/You are joining .* as SOC Analyst, with ravi@northwind.example/)).toBeVisible();
  await accessible(page, "accept invitation");
  await page.getByLabel("New password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Repeat new password").fill(PASSWORD);
  await page.getByRole("button", { name: "Join" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
});

test("an organization requires two-factor sign-in, and a new member must set it up first", async ({ page }) => {
  const choose = async (url: string, button: string) => {
    await page.goto("about:blank");
    await page.goto(url);
    await page.getByLabel("New password", { exact: true }).fill(PASSWORD);
    await page.getByLabel("Repeat new password").fill(PASSWORD);
    await page.getByRole("button", { name: button }).click();
  };
  const setUp = async () => {
    await page.getByRole("button", { name: "Turn on" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Your password").fill(PASSWORD);
    await dialog.getByRole("button", { name: "Continue" }).click();
    await dialog.getByLabel("Code from the app").fill(code((await page.getByTestId("mfa-secret").textContent())!));
    await dialog.getByRole("button", { name: "Turn on" }).click();
    await dialog.getByRole("button", { name: "I have saved them" }).click();
  };
  await page.goto("/register");
  await page.getByLabel("Organization name").fill("Quayside Test Bank");
  await page.getByLabel("Your name").fill("Meera Shah");
  await page.getByLabel("Work email").fill("meera@quayside.example");
  await page.getByRole("button", { name: "Continue" }).click();
  await choose(await link("meera@quayside.example", "/register/confirm"), "Create organization");

  const rule = page.getByRole("switch", { name: "Require two-factor sign-in" });
  await expect(rule).toBeDisabled(); // the admin has to have it first
  await page.getByRole("link", { name: "Settings", exact: true }).last().click();
  await setUp();
  await expect(page.getByText("10 of 10 recovery codes left.")).toBeVisible();
  await page.goto("/organizations");
  await rule.click();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Settings saved", { exact: true })).toBeVisible();
  await page.goto("/settings");
  await expect(page.getByText("Required by Quayside Test Bank")).toBeVisible();
  await expect(page.getByRole("button", { name: "Turn off" })).toHaveCount(0);

  await page.goto("/users");
  await page.getByRole("button", { name: "Invite user" }).click();
  await page.getByRole("dialog").getByLabel("Full name").fill("Second Person");
  await page.getByRole("dialog").getByLabel("Email").fill("second@quayside.example");
  await page.getByRole("button", { name: "Send invitation" }).click();
  const url = await link("second@quayside.example", "/invitation");
  await page.context().clearCookies();
  await choose(url, "Join");
  await expect(page.getByRole("heading", { name: "Set up two-factor sign-in" })).toBeVisible();
  await accessible(page, "two-factor required");
  await page.goto("/alerts");
  await expect(page.getByRole("heading", { name: "Set up two-factor sign-in" })).toBeVisible();
  await setUp();
  await expect(page.getByRole("heading", { name: "Alerts", level: 1 })).toBeVisible();
});

test("an API key sends events until it is revoked", async ({ page }) => {
  await signIn(page, "admin", "northwind");
  await page.goto("/organizations");
  await page.getByRole("button", { name: "Create key" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Card switch");
  await dialog.getByRole("button", { name: "Create key" }).click();
  const key = (await page.getByTestId("api-key").textContent())!;
  await accessible(page, "new API key");
  await dialog.getByRole("button", { name: "I have saved it" }).click();
  await expect(page.getByText("Never used")).toBeVisible();

  const send = () => page.request.post("/api/v1/auth-events", { headers: { Authorization: `Bearer ${key}` }, data: { external_event_id: `key-${Date.now()}`, account_ref: "NWP-100137", occurred_at: new Date(Date.now() - 60_000).toISOString().replace(/\.\d+Z$/, "Z"), event_type: "login", outcome: "success" } });
  expect((await send()).status()).toBe(201);
  await page.reload();
  await expect(page.getByText(/^Used .+ from /)).toBeVisible();
  await accessible(page, "API keys");
  await page.getByRole("button", { name: "Revoke Card switch" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Revoke" }).click();
  await expect(page.getByText("No keys yet.")).toBeVisible();
  expect((await send()).status()).toBe(401);
});

test("a visitor explores the demo without an account and cannot change it", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Explore the demo" })).toBeVisible();
  await accessible(page, "home with demo");
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Explore the demo" })).toBeVisible();
  await accessible(page, "sign-in with demo");
  await page.getByRole("button", { name: "Explore the demo" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
  for (const [path, name] of [["/network", "Fraud Network"], ["/alerts", "Alerts"], ["/transactions", "Transactions"]] as const) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  }
  await page.goto("/settings");
  await expect(page.getByText("A shared demo account")).toBeVisible();
  await expect(page.getByLabel("New password", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Active sessions")).toHaveCount(0);
  await accessible(page, "settings for a demo visitor");
});

test("the home page opens the demo in one click", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Explore the demo" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
});
