const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");

(async () => {
  const browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
  try {
    const page = await browser.newPage();
    const errors = [], external = [];
    let routeReady = false;
    await page.addInitScript(() => {
      window.googlePaths = [];
      class Item { constructor(options) { if (options?.path) window.googlePaths.push(options.path); } setMap() {} fitBounds() {} }
      window.google = {maps: {Map: Item, Polyline: Item, Marker: Item, LatLngBounds: class {extend() {}}}};
    });
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => {
      if (new URL(request.url()).hostname !== "127.0.0.1") external.push(request.url());
    });
    const assets = path.resolve(__dirname, "../srv_erp/public/smart_dsr");
    const read = (name) => fs.readFileSync(path.join(assets, name), "utf8");
    const duty = {
      doctype: "DSR Duty Session", name: "duty", account: "sales", status: "Closed",
      work_date: "2026-12-15", started_at: "2026-12-15T09:00:00+05:30", ended_at: "2026-12-15T10:00:00+05:30",
      verified_km: 2, estimated_km: 99, total_km: null, route_status: "awaiting_google", distance_source: null,
      vehicle_number: "PB31AB1234", opening_balance: 0, closing_balance: 0,
    };
    await page.route("**/api/method/**", (request) => {
      const method = request.request().url().split(".").pop();
      let result = {};
      if (method === "bootstrap") result = {
        user: "sales", account: "sales", employee_name: "Salesperson", configured: true, vehicles: [], territories: [], duties: [duty],
        current: { duty, activities: [], expenses: [], collections: [], breaks: [], fuel_reimbursement: 16 }, currency: "INR", today: "2026-12-15", users: [],
      };
      if (method === "list_records") result = { rows: [duty], total: 1 };
      if (method === "details") result = { record: duty };
      if (method === "duty_route") result = { ...duty, duty: duty.name, points: [{latitude: 28, longitude: 77, accuracy: 5}], visits: [], gaps: [], route_message: "Save both Google API keys in DSR Settings.", ...(routeReady ? {total_km: 42, route_status: "ready", distance_source: "Google road estimate", maps_browser_key: "test-browser-key", segments: [{coordinates: [[28,77],[28.1,77.05],[28.3,77]]}]} : {}) };
      return request.fulfill({ json: { message: result } });
    });
    for (const kind of ["user", "admin"]) {
      await page.route(`**/route-prep-${kind}`, (request) => request.fulfill({ contentType: "text/html", body: `<!doctype html><html><head><meta charset="utf-8"><style>${read(kind === "user" ? "app.css" : "admin.css")}</style><style>${read("route-map.css")}</style></head><body><div id="${kind === "user" ? "smart-dsr" : "dsr-admin"}"></div><script>window.smart_dsr_user='sales';window.smart_dsr_csrf='test';window.dsr_admin_csrf='test';</script><script>${read("route-map.js")}</script><script>${read(kind === "user" ? "app.js" : "admin.js")}</script></body></html>` }));
      for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: 1000 });
        await page.goto(`http://127.0.0.1:8001/route-prep-${kind}${kind === "admin" ? "#duties" : ""}`);
        await page.reload();
        if (kind === "admin") await page.getByRole("button", { name: "View Details", exact: true }).click();
        await page.getByText("Save both Google API keys in DSR Settings.").waitFor();
        await page.getByText("1 GPS readings · Verified GPS: 2.00 KM").waitFor();
        assert.equal(await page.locator("[data-route-map]").isVisible(), false);
        if (kind === "user") {
          assert.equal(await page.locator(".metric strong").nth(2).innerText(), "—", "GPS estimates must not become Google road KM");
          assert.match(await page.locator("[data-fuel-cost]").innerText(), /16/);
        } else {
          assert.equal(await page.locator(".duty-records-table tbody .duty-numeric").first().innerText(), "—");
          assert.equal(await page.locator('[data-record-details] [data-detail-field="total_km"] dd').innerText(), "—");
          assert.equal(await page.locator('[data-record-details] [data-detail-field="route_status"] dd').innerText(), "Google setup pending");
        }
      }
    }
    routeReady = true;
    for (const kind of ["user", "admin"]) {
      await page.goto(`http://127.0.0.1:8001/route-prep-${kind}${kind === "admin" ? "#duties" : ""}`);
      await page.reload();
      if (kind === "admin") await page.getByRole("button", {name: "View Details", exact: true}).click();
      await page.getByText("Total Journey: 42.00 KM · Google road estimate").waitFor();
      assert.ok(await page.locator("[data-route-map]").isVisible());
      assert.equal(await page.evaluate(() => window.googlePaths[0].length), 3);
      if (kind === "user") assert.equal(await page.locator(".metric strong").nth(2).innerText(), "42.00 KM");
      else assert.equal(await page.locator(".duty-records-table tbody .duty-numeric").first().innerText(), "42");
    }
    assert.deepEqual(errors, []);
    assert.deepEqual(external, [], "preparation must not load map providers or make billable API requests");
    console.log("Google routes: both interfaces, returned road KM and geometry, missing keys, desktop/mobile and credential-safe mocked rendering passed");
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
