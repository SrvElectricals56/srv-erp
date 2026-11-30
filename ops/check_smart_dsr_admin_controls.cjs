const { chromium } = require("playwright"),
  fs = require("fs"),
  path = require("path"),
  assert = require("assert/strict");
(async () => {
  const browser = await chromium.launch({
    headless: true,
    args: ["--no-sandbox"],
  });
  try {
    const page = await browser.newPage(),
      errors = [],
      calls = [],
      mutations = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const user = "sales@test",
      duty = {
        doctype: "DSR Duty Session",
        name: "duty-1",
        account: user,
        status: "Finalized",
        closing_balance: 1000,
      };
    let allocated = [
      { name: "PB31AB1234", registration_number: "PB31AB1234" },
      { name: "PB31AB4567", registration_number: "PB31AB4567" },
    ];
    const legacy = {
      doctype: "DSR",
      name: "record-1",
      docstatus: 1,
      smart_dsr: 0,
      smart_duty: null,
      miscellaneous_informations: "",
      opening_balance: 100,
      closing_balance: 100,
      lead: [],
    };
    const legacyFields = [
      {
        fieldname: "miscellaneous_informations",
        label: "Notes",
        fieldtype: "Text",
      },
      {
        fieldname: "opening_balance",
        label: "Opening Balance",
        fieldtype: "Currency",
      },
      {
        fieldname: "closing_balance",
        label: "Closing Balance",
        fieldtype: "Currency",
      },
      {
        fieldname: "lead",
        label: "Leads",
        fieldtype: "Table",
        columns: [
          { fieldname: "party_name", label: "Party Name", fieldtype: "Data" },
          {
            fieldname: "money_collected",
            label: "Money Collected",
            fieldtype: "Currency",
          },
        ],
      },
    ];
    const expense = {
      doctype: "DSR Expense Record",
      name: "expense-1",
      account: user,
      amount: 100,
      category: "Other Expense",
    };
    await page.route("**/api/method/srv_erp.smart_dsr.admin.*", (r) => {
      const method = r.request().url().split(".").pop(),
        body = r.request().postDataJSON();
      calls.push(method);
      let message;
      if (method === "bootstrap")
        message = {
          user: "Administrator",
          today: "2026-11-20",
          users: [],
          can_finance: true,
          can_override_duty: true,
          can_manage_users: true,
        };
      else if (method === "overview") message = {};
      else if (method === "visit_dealer_options") message = [];
      else if (method === "allocated_vehicles") message = allocated;
      else if (method === "add_allocated_vehicle") {
        allocated = [
          {
            name: body.registration_number,
            registration_number: body.registration_number,
          },
        ];
        message = { outcome: "Applied" };
      } else if (method === "list_records")
        message = {
          rows: [
            {
              name: "record-1",
              employee_name: "User",
              account: user,
              registration_number: "PB31AB1234",
            },
          ],
          total: 1,
          page_size: 20,
        };
      else if (method === "details")
        message =
          body.dataset === "people" || body.dataset === "balances"
            ? {
                profile: { name: user, employee_name: "Sales User" },
                current_duty: duty,
                duties: { rows: [duty] },
                dsrs: { rows: [] },
                ledger: { rows: [] },
              }
            : body.dataset === "vehicles"
              ? {
                  record: {
                    name: "vehicle-1",
                    registration_number: "PB31AB1234",
                  },
                }
              : body.dataset === "duties"
                ? {
                    record: duty,
                    allocated_vehicles: allocated,
                    vehicle_account: user,
                    editable_fields: [
                      {
                        fieldname: "work_date",
                        label: "Work Date",
                        fieldtype: "Date",
                        value: "2026-11-30",
                      },
                      {
                        fieldname: "started_at",
                        label: "Started At",
                        fieldtype: "Datetime",
                        value: "2026-11-30T09:00:00+00:00",
                      },
                      {
                        fieldname: "fuel_type",
                        label: "Fuel Type",
                        fieldtype: "Data",
                        value: "Diesel",
                      },
                      {
                        fieldname: "confirmed_puc",
                        label: "PUC",
                        fieldtype: "Check",
                        value: 1,
                      },
                      {
                        fieldname: "opening_balance",
                        label: "Opening Balance",
                        fieldtype: "Currency",
                      },
                      {
                        fieldname: "closing_balance",
                        label: "Closing Balance",
                        fieldtype: "Currency",
                      },
                      {
                        fieldname: "verified_km",
                        label: "Verified KM",
                        fieldtype: "Float",
                        value: 0,
                      },
                      {
                        fieldname: "vehicle_number",
                        label: "Vehicle Number",
                        fieldtype: "Data",
                        value: duty.vehicle_number || "",
                      },
                      {
                        fieldname: "odometer_end",
                        label: "Ending Meter",
                        fieldtype: "Float",
                        value: duty.odometer_end || 0,
                      },
                    ],
                    expenses: { rows: [expense] },
                  }
                : {
                    record: body.dataset === "expenses" ? expense : legacy,
                    editable_fields:
                      body.dataset === "dsrs" ? legacyFields : [],
                  };
      else if (
        [
          "change_duty_status",
          "correct_metadata",
          "delete_duty",
          "start_duty",
          "delete_dsr",
          "edit_dsr",
        ].includes(method)
      ) {
        mutations.push({ method, body });
        message = { outcome: "Applied" };
        if (method === "change_duty_status") duty.status = body.status;
        if (method === "correct_metadata")
          Object.assign(duty, JSON.parse(body.changes));
        if (method === "edit_dsr")
          Object.assign(legacy, JSON.parse(body.changes));
      } else throw Error("Unexpected mutation " + method);
      return r.fulfill({ json: { message } });
    });
    const dir = path.join(__dirname, "../srv_erp/public/smart_dsr");
    const deskDir = path.join(
      __dirname,
      "../../../sites/assets/frappe/dist/css",
    );
    const deskStyle = fs.readFileSync(
      path.join(
        deskDir,
        fs
          .readdirSync(deskDir)
          .find((name) => /^desk\.bundle\..*\.css$/.test(name)),
      ),
      "utf8",
    );
    await page.route("**/readonly-test", (r) =>
      r.fulfill({
        contentType: "text/html",
        body: `<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><style>${deskStyle} ${fs.readFileSync(dir + "/admin.css")} ${fs.readFileSync(dir + "/frappe-theme.css")}</style><div id="dsr-admin"></div><script>${fs.readFileSync(
          dir + "/admin.js",
        )}</script>`,
      }),
    );
    await page.goto("http://localhost/readonly-test#duties");

    await page
      .getByRole("button", { name: "Start New Duty", exact: true })
      .click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page
      .getByRole("button", { name: "Confirm Save", exact: true })
      .click();
    await page.waitForFunction(
      () => !document.querySelector("#admin-dialog[open]"),
    );
    assert.equal(mutations[0].method, "start_duty");
    assert.equal(mutations[0].body.vehicle_number, "");
    assert(!mutations[0].body.gps);
    const open = async () =>
      page.getByRole("button", { name: "View Details", exact: true }).click();
    await open();
    await page.getByRole("button", { name: "Duty ON", exact: true }).click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page
      .getByRole("button", { name: "Confirm Save", exact: true })
      .click();
    await page.waitForFunction(
      () => !document.querySelector("#admin-dialog[open]"),
    );
    await open();
    await page.getByRole("button", { name: "Duty OFF", exact: true }).click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page
      .getByRole("button", { name: "Confirm Save", exact: true })
      .click();
    await page.waitForFunction(
      () => !document.querySelector("#admin-dialog[open]"),
    );
    await open();
    for (const width of [1440, 768, 390, 320]) {
      await page.setViewportSize({ width, height: 900 });
      const layout = await page
        .locator(".duty-detail-actions")
        .evaluate((toolbar) => {
          const dialog = toolbar.closest("dialog").getBoundingClientRect();
          const buttons = [...toolbar.children].map((el) =>
            el.getBoundingClientRect(),
          );
          const header = toolbar.previousElementSibling.getBoundingClientRect();
          return {
            belowHeader: toolbar.getBoundingClientRect().top >= header.bottom,
            insideDialog: buttons.every(
              (r) => r.left >= dialog.left && r.right <= dialog.right,
            ),
            separate: buttons.every((a, i) =>
              buttons
                .slice(i + 1)
                .every(
                  (b) =>
                    a.right <= b.left ||
                    b.right <= a.left ||
                    a.bottom <= b.top ||
                    b.bottom <= a.top,
                ),
            ),
          };
        });
      assert.deepEqual(
        layout,
        { belowHeader: true, insideDialog: true, separate: true },
        `Duty actions at ${width}px`,
      );
      await page.screenshot({
        path: `/tmp/smart-dsr-duty-controls-${width}.png`,
      });
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    const recordHeading = await page.locator("#admin-dialog h2").innerText();
    const correctionsBefore = calls.filter(
      (method) => method === "correct_metadata",
    ).length;
    await page.getByRole("button", { name: "Edit DSR", exact: true }).click();
    assert.equal(
      await page.locator("#admin-dialog h2").innerText(),
      recordHeading,
    );
    assert.equal(await page.locator("#admin-dialog form").count(), 0);
    await page
      .getByLabel("Vehicle Number", { exact: true })
      .selectOption("PB31AB1234");
    await page.getByRole("button", { name: "Cancel", exact: true }).click();
    assert.equal(await page.locator("#admin-dialog input").count(), 0);
    assert.equal(
      calls.filter((method) => method === "correct_metadata").length,
      correctionsBefore,
    );
    await page.getByRole("button", { name: "Edit DSR", exact: true }).click();
    assert.equal(
      await page.getByLabel("Vehicle Number", { exact: true }).inputValue(),
      "",
    );
    const verifiedKM = page.getByLabel("Verified KM", { exact: true });
    await verifiedKM.fill("-1");
    assert.equal(await verifiedKM.evaluate((el) => el.checkValidity()), false);
    await verifiedKM.fill("0");
    assert.equal(await verifiedKM.evaluate((el) => el.checkValidity()), true);
    await verifiedKM.fill("0.25");
    assert.equal(await verifiedKM.evaluate((el) => el.checkValidity()), true);
    assert.equal(
      await page.getByLabel("Work Date", { exact: true }).getAttribute("type"),
      "date",
    );
    assert.equal(
      await page.getByLabel("Started At", { exact: true }).getAttribute("type"),
      "datetime-local",
    );
    assert.equal(
      await page.getByLabel("Fuel Type", { exact: true }).count(),
      0,
    );
    assert.equal(await page.getByLabel("PUC", { exact: true }).count(), 0);
    await page.getByLabel("Work Date", { exact: true }).fill("2026-11-29");
    await page
      .getByLabel("Vehicle Number", { exact: true })
      .selectOption("PB31AB4567");
    await page.getByLabel("Opening Balance", { exact: true }).fill("250");
    await page.getByLabel("Closing Balance", { exact: true }).fill("300");
    for (const width of [1440, 390, 320]) {
      await page.setViewportSize({ width, height: 900 });
      const inside = await page
        .locator("[data-record-details] input")
        .evaluateAll((inputs) =>
          inputs.every((input) => {
            if (!input.getClientRects().length) return true;
            const a = input.getBoundingClientRect(),
              b = input.closest("dd").getBoundingClientRect();
            return a.left >= b.left && a.right <= b.right + 1;
          }),
        );
      assert(inside, `Inline editors fit at ${width}px`);
      await page.screenshot({
        path: `/tmp/smart-dsr-inline-edit-${width}.png`,
      });
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page
      .getByRole("button", { name: "Confirm Save", exact: true })
      .click();
    await page.waitForFunction(
      () =>
        document.querySelector("#admin-dialog[open]") &&
        !document.querySelector("#admin-dialog [data-inline-save]"),
    );
    assert.equal(
      await page.locator("#admin-dialog h2").innerText(),
      recordHeading,
    );
    assert.equal(
      await page
        .locator('#admin-dialog [data-detail-field="vehicle_number"] dd')
        .innerText(),
      "PB31AB4567",
    );
    allocated = [];
    await page.getByRole("button", { name: "Close", exact: true }).click();
    await open();
    await page.getByRole("button", { name: "Edit DSR", exact: true }).click();
    await page
      .getByRole("button", { name: "Add Vehicle", exact: true })
      .click();
    await page
      .getByLabel("New Vehicle Number", { exact: true })
      .fill("PB31AB9876");
    await page
      .getByRole("button", { name: "Add & Allocate", exact: true })
      .click();
    await page.waitForFunction(
      () =>
        document.querySelector('[name="vehicle_number"]')?.value ===
        "PB31AB9876",
    );
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page
      .getByRole("button", { name: "Confirm Save", exact: true })
      .click();
    await page.waitForFunction(
      () =>
        document.querySelector("#admin-dialog[open]") &&
        !document.querySelector("#admin-dialog [data-inline-save]"),
    );
    await page
      .getByRole("button", { name: "Delete Duty", exact: true })
      .click();
    await page.getByLabel("Reason", { exact: true }).fill("Unused test draft");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page
      .getByRole("button", { name: "Confirm Save", exact: true })
      .click();
    await page.waitForFunction(
      () => !document.querySelector("#admin-dialog[open]"),
    );
    for (const method of [
      "change_duty_status",
      "correct_metadata",
      "delete_duty",
    ])
      assert(calls.includes(method));
    await page.locator('nav a[href="#dsrs"]').click();
    await page
      .getByRole("heading", { name: "DSR Records", exact: true, level: 1 })
      .waitFor();
    await page
      .getByRole("button", { name: "View Details", exact: true })
      .click();
    await page.getByRole("button", { name: "Edit DSR", exact: true }).click();
    assert.equal(await page.locator("#admin-dialog form").count(), 0);
    await page.getByLabel("Notes", { exact: true }).fill("Legacy inline notes");
    await page.getByLabel("Opening Balance", { exact: true }).fill("125");
    await page.getByLabel("Closing Balance", { exact: true }).fill("150");
    await page.getByRole("button", { name: "Add Row", exact: true }).click();
    await page
      .getByLabel("Leads row 1 Party Name", { exact: true })
      .fill("Test lead");
    await page
      .getByLabel("Leads row 1 Money Collected", { exact: true })
      .fill("12.5");
    await page.getByRole("button", { name: "Add Row", exact: true }).click();
    await page
      .getByRole("button", { name: "Remove Leads row 2", exact: true })
      .click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page
      .getByRole("button", { name: "Confirm Save", exact: true })
      .click();
    await page.waitForFunction(
      () =>
        document.querySelector("#admin-dialog[open]") &&
        !document.querySelector("#admin-dialog [data-inline-save]"),
    );
    assert.equal(legacy.miscellaneous_informations, "Legacy inline notes");
    assert.equal(legacy.opening_balance, "125");
    assert.equal(legacy.closing_balance, "150");
    assert.equal(legacy.lead.length, 1);
    assert.equal(legacy.lead[0].party_name, "Test lead");
    assert(calls.includes("edit_dsr"));
    await page.getByRole("button", { name: "Delete DSR", exact: true }).click();
    await page
      .getByText("This submitted DSR will be cancelled, then deleted.", {
        exact: false,
      })
      .waitFor();
    await page
      .getByLabel("Reason", { exact: true })
      .fill("Delete legacy test report");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page
      .getByRole("button", { name: "Confirm Save", exact: true })
      .click();
    await page.waitForFunction(
      () => !document.querySelector("#admin-dialog[open]"),
    );
    assert(calls.includes("delete_dsr"));
    assert.deepEqual(errors, []);
    console.log(
      "PASS: Optional-data Start New Duty, finalized Duty ON, Duty OFF, Edit DSR Delete Duty and submitted legacy Delete DSR submit through confirmed Save. Mocked APIs.",
    );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
