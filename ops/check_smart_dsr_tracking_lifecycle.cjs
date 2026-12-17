const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

(async () => {
  const source = fs.readFileSync(require('node:path').join(__dirname, '../srv_erp/public/smart_dsr/app.js'), 'utf8');
  let now = 100000, requests = 0, released = 0, interrupted = false;
  const callbacks = {}, watches = [], cleared = [], intervals = [];
  const state = {
    profile: { current: { duty: { name: 'duty', status: 'Active' } } },
    watch: null, networkWatch: null, watchGeneration: 0,
    wakeLock: null, wakeLockPending: false, permissionObserverStarted: false,
    lastLocationSync: 0, watchStartedAt: 0,
  };
  const document = { visibilityState: 'visible', addEventListener: (type, fn) => { callbacks[type] = fn; } };
  const context = vm.createContext({
    s: state, document,
    window: { addEventListener: (type, fn) => { callbacks[type] = fn; } },
    navigator: {
      wakeLock: { request: async () => { requests++; return { release: async () => { released++; }, addEventListener() {} }; } },
      geolocation: {
        watchPosition: (ok, fail) => { watches.push({ok, fail}); return watches.length; },
        clearWatch: (id) => cleared.push(id),
      },
    },
    Date: class extends Date { static now() { return now; } },
    setInterval: (fn) => intervals.push(fn),
    root: { querySelector: () => null },
    showLocationWarning: (value) => { interrupted = value; },
    sample: async () => ({ gps_status: 'Tracking' }),
  });
  vm.runInContext(source.slice(source.indexOf('\tconst trackingActive ='), source.indexOf('\n\tasync function load()')), context);
  vm.runInContext('watch()', context);
  await new Promise(setImmediate);
  assert.equal(requests, 1);
  assert.equal(watches.length, 1);
  now += 61000;
  intervals[0]();
  assert.equal(interrupted, true);
  assert.equal(watches.length, 2);
  await watches[0].ok({ timestamp: now, coords: {latitude: 28, longitude: 77, accuracy: 5} });
  assert.equal(state.lastLocationSync, 0, 'superseded watchers cannot restore tracking');
  await watches[1].ok({ timestamp: now, coords: {latitude: 28, longitude: 77, accuracy: 5} });
  assert.equal(state.lastLocationSync, now);
  assert.equal(interrupted, false);
  callbacks.online();
  assert.equal(watches.length, 3);
  document.visibilityState = 'hidden';
  callbacks.visibilitychange();
  await new Promise(setImmediate);
  assert.equal(released, 1);
  document.visibilityState = 'visible';
  callbacks.visibilitychange();
  await new Promise(setImmediate);
  assert.equal(requests, 2);
  let prevented = false;
  callbacks.beforeunload({ preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  state.orderNavigation = true;
  prevented = false;
  callbacks.beforeunload({ preventDefault() { prevented = true; } });
  assert.equal(prevented, false, 'Make Order navigation must not show the leave warning');
  state.orderNavigation = false;
  state.profile.current.duty.status = 'Closed';
  vm.runInContext('watch()', context);
  await new Promise(setImmediate);
  assert.equal(state.watch, null);
  assert.equal(state.networkWatch, null);
  assert.equal(released, 2);
  const count = watches.length;
  callbacks.online(); intervals[0]();
  assert.equal(watches.length, count, 'closed duty must not restart tracking');
  assert.ok(cleared.length >= 3);
  console.log('Tracking lifecycle checks passed');
})().catch((error) => { console.error(error); process.exitCode = 1; });
