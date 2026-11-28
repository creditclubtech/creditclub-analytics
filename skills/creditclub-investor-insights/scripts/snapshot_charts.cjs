/* Embed native chart snapshots for previewers that disable JavaScript. */
const fs = require("node:fs/promises");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

async function main() {
  const filename = path.resolve(process.argv[2]);
  const source = await fs.readFile(filename, "utf8");
  if (source.includes('class="native-snapshot"')) return;
  const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || undefined});
  const pictures = new Map();
  try {
    for (const theme of ["light", "dark"]) {
      const page = await browser.newPage({colorScheme: theme, reducedMotion: "reduce", deviceScaleFactor: 1});
      await page.context().setOffline(true);
      for (const width of [392, 1088]) {
        await page.setViewportSize({width, height: 860});
        await page.goto(pathToFileURL(filename).href);
        for (const slot of await page.locator("[data-viz-container]").all()) {
          const control = await slot.evaluate(el => el.closest("[data-switch]")?.dataset.switch);
          if (control && !(await page.locator("#" + control).isChecked())) {
            await page.locator('label[for="' + control + '"]').click();
          }
          // A narrow reader scrolls the complete annual plot, including the saved image.
          // Capture it at its actual canvas width with both edges inside the viewport.
          const canvas = slot.locator("..");
          const annual = await canvas.evaluate(el => el.classList.contains("plot-canvas"));
          const captureWidth = annual ? await canvas.evaluate(el => el.clientWidth) : 0;
          if (captureWidth > width) {
            await canvas.evaluate((el, px) => { el.style.width = px + "px"; }, captureWidth);
            await page.setViewportSize({width:captureWidth + 100, height:860});
          }
          await slot.scrollIntoViewIfNeeded();
          await slot.locator("svg, canvas").first().waitFor({state:"visible", timeout:10000});
          await page.evaluate(() => document.fonts.ready);
          await page.mouse.move(0, 0);
          const id = await slot.getAttribute("id");
          const bytes = await slot.screenshot({animations:"disabled"});
          if (captureWidth > width) {
            await page.setViewportSize({width, height:860});
            await canvas.evaluate(el => el.style.removeProperty("width"));
          }
          const uri = "data:image/png;base64," + bytes.toString("base64");
          const entry = pictures.get(id) || {};
          entry[theme + width] = uri;
          pictures.set(id, entry);
        }
      }
      await page.close();
    }
  } finally {
    await browser.close();
  }
  let report = source;
  for (const [id, e] of pictures) {
    const marker = '<div class="chart-preview" data-preview-for="' + id + '">';
    if (!report.includes(marker)) throw new Error("Missing native preview slot " + id);
    const picture = '<picture class="native-snapshot"><source media="(prefers-color-scheme:dark) and (max-width:600px)" srcset="' + e.dark392
      + '"><source media="(prefers-color-scheme:dark)" srcset="' + e.dark1088
      + '"><source media="(max-width:600px)" srcset="' + e.light392
      + '"><img src="' + e.light1088 + '" alt="Диаграмма; значения в таблице ниже."></picture>';
    report = report.replace(marker, () => marker + picture);
  }
  // Replace only our own input, leaving a newer report intact on a retry.
  const dir = await fs.mkdtemp(path.join(path.dirname(filename), ".report-snapshot-"));
  try {
    const temp = path.join(dir, "report.html");
    await fs.writeFile(temp, report, {mode:0o600});
    if (await fs.readFile(filename, "utf8") !== source) throw new Error("Report changed while rendering");
    await fs.rename(temp, filename);
  } finally { await fs.rm(dir, {recursive:true,force:true}); }
}
main().catch(error=>{console.error(error.message);process.exitCode=1;});
