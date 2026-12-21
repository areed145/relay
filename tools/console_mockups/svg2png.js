// Render SVG screenshots to PNG in Chromium, with JetBrains Mono.
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const b = await chromium.launch();
  const pg = await b.newPage({ deviceScaleFactor: 2 });
  for (const path of process.argv.slice(2)) {
    let svg = fs.readFileSync(path, 'utf8');
    svg = svg.replace(/font-family:\s*"?Fira Code"?[^;]*;/g, 'font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;')
             .replace(/"Fira Code"/g, '"JetBrains Mono"').replace(/Fira Code/g, 'JetBrains Mono');
    const m = svg.match(/viewBox="0 0 ([\d.]+) ([\d.]+)"/);
    await pg.setViewportSize({ width: Math.ceil(+m[1]) + 1, height: Math.ceil(+m[2]) + 1 });
    await pg.setContent(`<html><body style="margin:0;background:#111217">${svg}</body></html>`);
    await pg.waitForTimeout(100);
    const out = path.replace(/\.svg$/, '.png');
    await pg.locator('svg').first().screenshot({ path: out });
    console.log(out);
  }
  await b.close();
})();
