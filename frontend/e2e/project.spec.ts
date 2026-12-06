import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

/**
 * End-to-end smoke test and screenshot capture. Requires a running stack and the local API key:
 *   P14_API_KEY=<from .env> node node_modules/@playwright/test/cli.js test
 * Set P14_SCREENSHOT_DIR to save PNGs (the README links docs/screenshots/).
 */
const KEY = process.env.P14_API_KEY ?? "";
const SHOTS = process.env.P14_SCREENSHOT_DIR ||
  fileURLToPath(new URL("../../docs/screenshots", import.meta.url));
const PLATFORM = `# Platform architecture

FastAPI serves the Knowledge Graph API. The Knowledge Graph stores Provenance for every edge.
Azure OpenAI supplies the extraction model. Email ops@example.com is redacted before any model call.
Blue Harbor Tools owns the Warehouse Console.
`;

async function shot(page: Page, name: string) {
  await page.screenshot({ path: path.join(SHOTS, name), fullPage: false });
}

async function connect(page: Page) {
  if (!KEY) throw new Error("P14_API_KEY is required for end-to-end testing");
  await page.goto("/");
  await page.getByLabel("API key").fill(KEY);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.locator(".connection-dot.online")).toBeAttached();
}

async function open(page: Page, label: string) {
  await page.getByRole("button", { name: label, exact: true }).first().click();
}

test.describe.serial("P14 smoke and screenshots", () => {
  test("connects and ingests a document through the UI, showing every stage", async ({ page }) => {
    await connect(page);
    await shot(page, "01-ingest-lab-connected.png");
    await page.getByLabel("Filename").fill("platform-architecture.md");
    await page.getByLabel("Document text").fill(PLATFORM);
    await page.getByRole("button", { name: "Start ingestion" }).click();
    await expect(page.getByRole("status").filter({ hasText: /Created:|Unchanged:/ })).toBeVisible();
    await expect(page.locator('[data-stage="store"]')).toHaveAttribute("data-status", /completed|skipped/);
    await shot(page, "02-ingest-run-stages.png");
  });

  test("documents page lists stored documents and their chunk previews", async ({ page }) => {
    await connect(page);
    await open(page, "Documents");
    // Most recent first: click the top document row.
    await page.locator("table tbody tr").first().getByRole("button").click();
    await expect(page.getByText(/chunks \/ hash/)).toBeVisible();
    await shot(page, "03-documents.png");
  });

  test("graph view draws the graph, and clicking a node shows its provenance", async ({ page }) => {
    await connect(page);
    await open(page, "Graph View");
    await expect(page.locator("svg.graph-svg")).toBeVisible();
    await page.locator('g.graph-node[data-node-id]').first().click();
    await expect(page.getByRole("heading", { name: "Provenance" })).toBeVisible();
    await expect(page.locator(".provenance-list blockquote").first()).toBeVisible();
    await shot(page, "04-graph-provenance.png");
  });

  test("node search returns scored, clearance-filtered nodes", async ({ page }) => {
    await connect(page);
    await open(page, "Node Search");
    await page.getByLabel("Search query").fill("Which systems depend on the ledger?");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.locator(".hit-card").first()).toBeVisible();
    await shot(page, "05-node-search.png");
  });

  test("knowledge base shows the project's own infographics and code", async ({ page }) => {
    await connect(page);
    await open(page, "About this Project");
    await expect(page.locator("svg").first()).toBeVisible();
    await shot(page, "06-about-infographics.png");
    await open(page, "Code Explained");
    await expect(page.locator("pre.source-code")).toContainText("class IngestionPipeline");
    await shot(page, "07-code-explained.png");
  });

  test("API explorer lists operations from the live OpenAPI document", async ({ page }) => {
    await connect(page);
    await open(page, "API Explorer");
    await expect(page.locator("code", { hasText: "/api/v1/graph/search" })).toBeVisible();
    await shot(page, "08-api-explorer.png");
  });

  test("check my understanding is reachable from the bottom of the menu and grades answers", async ({ page }) => {
    await connect(page);
    await open(page, "Check My Understanding");
    await expect(page.getByRole("heading", { name: "Check My Understanding" })).toBeVisible();
    const questions = page.locator("article.question");
    await expect(questions).toHaveCount(7);
    const grade = page.getByRole("button", { name: "Check all 7 answers" });
    await expect(grade).toBeDisabled();
    for (let index = 0; index < 7; index += 1) {
      await questions.nth(index).getByRole("button").first().click();
    }
    await grade.click();
    await expect(page.getByRole("status")).toContainText("/ 7 correct");
    await shot(page, "09-check-my-understanding.png");
  });

  test("layout has no horizontal scroll at phone width", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await connect(page);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(1);
    await shot(page, "10-mobile.png");
  });
});
