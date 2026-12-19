const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../srv_erp/public/smart_dsr/app.js'), 'utf8');
let receipt;
const context = vm.createContext({
  modal: (title, body) => { receipt = { title, body }; },
  money: (value) => `INR ${Number(value).toFixed(2)}`,
});
vm.runInContext(source.slice(source.indexOf('\tfunction showFuelReceipt('), source.indexOf('\n\tfunction dutySection()')), context);
context.closed = { duty: {fuel_distance_km: 120.1234, fuel_rate: 7}, fuel_reimbursement: 840.86, available_cash: 1159.14 };
vm.runInContext('showFuelReceipt(closed)', context);
assert.match(receipt.title, /Duty OFF/);
for (const value of ['120.12 KM', 'INR 7.00', 'INR 840.86', 'INR 1159.14', 'deducted from closing balance']) assert.ok(receipt.body.includes(value));
context.closed.duty.no_visit_duty = 1;
context.closed.fuel_reimbursement = 0;
vm.runInContext('showFuelReceipt(closed)', context);
assert.match(receipt.body, /fuel benefits are excluded/);
assert.ok(!receipt.body.includes('deducted from closing balance'));
console.log('Duty OFF fuel receipt checks passed');
