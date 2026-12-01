import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const email = `e2e-${Date.now()}@example.com`;
const password = "Passw0rd123";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/dashboard/);
}

test.describe.serial("Tenderlens end-to-end", () => {
  test("sign up and complete company profile", async ({ page }) => {
    await page.goto("/signup");
    await page.getByLabel("Your name").fill("Riya Sen");
    await page.getByLabel("Company").fill("Sen Infra Pvt Ltd");
    await page.getByLabel("Work email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Create account" }).click();
    await page.waitForURL(/settings/);
    await page.getByLabel("Average turnover, last 3 FY (₹ lakh)").fill("90");
    await page.getByLabel("Largest similar work completed (₹ lakh)").fill("120");
    await page.getByLabel("Certifications").fill("ISO 9001:2015");
    await page.getByLabel("Registrations & licences").fill("Electrical contractor licence");
    await page.getByLabel("Keywords").fill("road, bituminous");
    await page.getByRole("button", { name: "Save company profile" }).click();
    await expect(page.getByText(/Company profile saved/)).toBeVisible();
  });

  test("search with negative keyword, open detail, save", async ({ page }) => {
    await signIn(page);
    await page.goto("/tenders?q=road%20-bituminous");
    await expect(page.getByText(/excluding bituminous/)).toBeVisible();
    const cards = page.getByTestId("tender-card");
    await expect(cards.first()).toBeVisible();
    await expect(page.locator("[data-testid=tender-card]", { hasText: /bituminous/i })).toHaveCount(0);
    await cards.first().locator("a").nth(1).click();
    await expect(page.getByText("fictional demonstration record")).toBeVisible();
    await page.getByRole("button", { name: /^Save$/ }).click();
    await page.goto("/saved");
    await expect(page.locator("table tbody tr")).toHaveCount(1);
  });

  test("results show L1 bidders and BOQ comparison", async ({ page }) => {
    await page.goto("/results?statuses=awarded");
    await page.locator("table tbody tr a").first().click();
    await expect(page.getByText("Awarded to")).toBeVisible();
    await expect(page.getByRole("cell", { name: "L1", exact: true }).first()).toBeVisible();
    await page.getByRole("tab", { name: /BOQ/ }).click();
    await expect(page.getByText("BOQ bid comparison")).toBeVisible();
  });

  test("AI document analysis with citations and Q&A", async ({ page }) => {
    page.on("pageerror", (e) => console.log("PAGEERROR", e.message, (e.stack || "").slice(0, 600)));
    await signIn(page);
    await page.goto("/analysis");
    await page.getByTestId("file-input").setInputFiles([path.join(__dirname, "fixtures", "NIT.pdf"), path.join(__dirname, "fixtures", "BOQ.xlsx")]);
    await page.getByRole("button", { name: /Analyse 2 files/ }).click();
    await page.waitForURL(/analysis\/\d+/);
    await expect(page.getByRole("heading", { name: "Bid readiness" })).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText("Eligible", { exact: true }).first()).toBeVisible();
    await expect(page.getByText(/Rs\. 4,80,000/)).toBeVisible();
    await page.getByRole("button", { name: /NIT\.pdf · p2/ }).first().click();
    await expect(page.locator("mark")).toContainText("Earnest Money");
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "What is the EMD?" }).click();
    await expect(page.getByText(/The EMD \/ bid security is/)).toBeVisible();
  });

  test("analytics shows the four sections", async ({ page }) => {
    await signIn(page);
    await page.goto("/analytics?q=road&window=all");
    for (const h of ["How much is out there right now?", "Who is buying, and where?", "Who will you be up against?", "What should you look at first?"]) {
      await expect(page.getByRole("heading", { name: h })).toBeVisible();
    }
  });

  test("assistant answers with tenders from the database", async ({ page }) => {
    await signIn(page);
    await page.goto("/assistant");
    await page.getByLabel("Message").fill("Show me road construction tenders in Uttar Pradesh");
    await page.getByRole("button", { name: "Send" }).click();
    await expect(page.getByText(/search tenders/)).toBeVisible();
    await expect(page.getByText(/Found|No tenders/).first()).toBeVisible();
  });

  test("alert with preview", async ({ page }) => {
    await signIn(page);
    await page.goto("/alerts");
    await page.getByPlaceholder("e.g. Road works in Bengal").fill("Roads");
    await page.getByPlaceholder("road, highway, bituminous").fill("road");
    await page.getByRole("button", { name: /Preview matches/ }).click();
    await expect(page.getByText(/tenders match right now/)).toBeVisible();
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Create alert" }).click();
    await expect(page.getByText("Alert created")).toBeVisible();
  });

  test("sandbox upgrade to Pro", async ({ page }) => {
    await signIn(page);
    await page.goto("/pricing");
    await page.getByRole("button", { name: "Choose Pro" }).click();
    await page.getByRole("button", { name: /Pay ₹/ }).click();
    await expect(page.getByText(/Upgraded to pro/)).toBeVisible();
  });

  test("mobile layout has no horizontal scroll", async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true });
    const page = await ctx.newPage();
    for (const p of ["/", "/tenders", "/pricing"]) {
      await page.goto(p);
      await page.waitForLoadState("networkidle");
      const sw = await page.evaluate(() => document.documentElement.scrollWidth);
      expect(sw, p).toBeLessThanOrEqual(392);
    }
    await ctx.close();
  });
});
