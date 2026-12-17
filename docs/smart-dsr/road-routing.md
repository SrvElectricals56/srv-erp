# Google Maps setup for Smart DSR

## Current state

Google Routes is now called by the authorized duty-route endpoint using the backend Password field in DSR Settings. Both Smart DSR and Smart DSR Admin use the shared Google map component and show the returned road KM, including estimated road connections across long GPS gaps. GPS collection and verified GPS evidence remain independent.

The map loads the Google Maps JavaScript API once per page using only the website-restricted browser key. The server key never enters a route/bootstrap response. Every routing batch has at most 10 intermediate waypoints; batches overlap by one point so no leg is skipped or counted twice. Routes follow GPS fixes in captured order without stop optimization. HTTP errors, impossible speeds, malformed geometry, exhausted quotas and incomplete calculations leave road Total KM unavailable rather than showing a partial total as a complete journey.

While an active duty's route view is open, it recalculates every 12 minutes. Manual calculation also consumes quota. Active summaries and administrator list rows show the last saved background KM after a scheduler calculation succeeds. Before the first successful calculation they show unavailable KM; opening the route can also calculate the current Total KM. Closed duties expose the saved fuel settlement KM. Google geometry/responses are not retained in the database or a reusable server response cache; the final accounting distance and its source are retained on the duty. The display retains its latest result in browser memory until the next calculation. Duty OFF now requires a complete Google road calculation for eligible duties. It records a financial distance/source snapshot on the duty, creates one Fuel Reimbursement expense, and deducts its value from closing balance through the cash ledger. The receipt popup shows journey KM, rate, reimbursement and closing balance. Closure fails with a retry message if Google/Redis/quota prevents a complete calculation; no partial amount is posted. Finalization and retries reuse the snapshot. Reclosing a reopened draft updates the same expense and posts only the difference. No-visit duties still receive no fuel benefits. Historical finalized duties retain their existing accounting. Active duties also receive a server scheduler update every 12 minutes, independent of whether the route map is open. Successful complete estimates are saved as the latest live Google KM with the newest GPS timestamp represented. Failed updates leave the last successful estimate visible with its old timestamp. These live snapshots do not create fuel expenses; Duty OFF recalculates against all GPS points and settles the final amount.

## Daily request limiter and multiple servers

Before calling Google, the server atomically reserves capacity for all batches against a 1,100-request daily ceiling in Redis. Reservations reset by Google's billing day in America/Los_Angeles; failed attempts and unused reservations are conservatively counted. Redis failure stops routing calls. Only counters are stored, not Google route content.

Sites sharing one Redis instance share the project counter (`srv-smart-dsr-maps`). **Independent development/production servers must use the same quota Redis database** to enforce a combined cap. Configure the private shared Redis connection in each site's secure server configuration as `google_routes_quota_redis_url`; without this setting, each installation uses its own configured Frappe cache Redis and cannot cap requests made by an unrelated Redis deployment. Restrict network access to the quota store. This setting is separate from the two API keys, which remain in DSR Settings.

The code ceiling is not a Google billing-account cap and does not cover unrelated API keys, clients bypassing this service or map loads. Budget alerts remain useful. Very large requests have a bounded calculation time; a timeout returns unavailable, never a truncated journey distance. API requests beyond the daily ceiling are refused while GPS capture continues.

## Steps for the account owner

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and create a dedicated project, for example **SRV Smart DSR Maps**.
2. Link a billing account. Use the correct billing country. India pricing requires Indian billing and predominantly Indian usage. Billing is usage-based; creating an account does not guarantee that the integration will remain free. See [India pricing eligibility](https://developers.google.com/maps/billing-and-pricing/india-overview).
3. In **APIs & Services → Library**, enable **Maps JavaScript API** and **Routes API**. These cover the Google map display and driving road-distance calculation. Do not enable extra APIs just for this setup. See [Routes setup](https://developers.google.com/maps/documentation/routes/get-api-key) and [Maps JavaScript setup](https://developers.google.com/maps/documentation/javascript/get-api-key).
4. In **APIs & Services → Credentials**, create two separate restricted keys:

   | Key | Application restriction | API restriction |
   | --- | --- | --- |
   | Browser map key | Websites / HTTP referrers: `https://proderp.srvelectricals.in/*`; add only the actual development hostname if needed | Maps JavaScript API |
   | Backend route key | The ERP server/worker's outbound public IP addresses | Routes API |

   The map key is visible to browsers by design and must have website/API restrictions. The route key belongs only in server configuration or the deployment secret manager. Do not paste it in chat, commit it to Git, or expose it in HTML, JavaScript, bootstrap responses or logs. See [Google API security guidance](https://developers.google.com/maps/api-security-best-practices).
5. Configure API usage quotas and billing alerts in the Google Cloud project **before activation**. For the current India free allowances, a conservative starting limit is **1,100 Compute Routes requests per day** and **2,000 Dynamic Map loads per day**, where matching daily quotas are available. Across 31 days these are at most 34,100 route requests and 62,000 map loads. Validate the quota units and applicable SKU, and account for any other projects using the same billing account. Enterprise features have lower allowances and are outside this example. Quota exhaustion must produce a clear unavailable/pending route state. Budget alerts notify; they do not stop charges. See [Google cost controls](https://developers.google.com/maps/billing-and-pricing/manage-costs) and the [India price list](https://developers.google.com/maps/billing-and-pricing/pricing-india).
6. Review and publish the required Terms of Use and Privacy Policy. Explain that salesperson coordinates are sent to Google to calculate routes. Google route geometry must be displayed on a Google map. Check Google's permitted storage and caching rules before deciding how to retain route results; the removed private-router cache must not be reused for Google content. See [Routes policies](https://developers.google.com/maps/documentation/routes/policies).
7. After deploying this update and migrating the site, open **DSR Settings → Google Maps Setup** as Administrator or an enabled user with the Administrator Role Profile and existing System Manager Desk access. Fill only these two fields and click **Save**:

   | DSR Settings field | Value |
   | --- | --- |
   | Google Maps Browser API Key | Website-restricted Maps JavaScript API key |
   | Google Routes Backend API Key | Separate Routes API key |

   Both fields use Frappe Password storage. `browser_api_key()` and `routes_api_key()` read their respective encrypted values from DSR Settings. No environment variables are required or consulted for these keys. Do not place actual credentials in Git or chat.

   The daily request limit remains `DAILY_ROUTE_REQUEST_LIMIT = 1100` and the update interval remains `ROUTE_UPDATE_INTERVAL_MINUTES = 12` in `srv_erp/smart_dsr/google_config.py`; neither has a field on the settings form.

   Saving the keys alone does not call Google. Open a duty route or click **Calculate road KM** to request a calculation. While that active route view is open, subsequent automatic calculations run at the code-defined 12-minute interval. These calls reserve capacity through the Redis limiter.

## Local validation and activation

1. Save both keys in the local site's DSR Settings, using Administrator or the enabled Administrator Role Profile with existing Desk permissions. Keys saved on another ERP site are not automatically available locally.
2. Add the browser's actual testing origin to the browser key's website restrictions; local testing at port 8001 needs `http://127.0.0.1:8001/*`. The backend key must allow the machine's actual outbound public IP.
3. On multiple ERP servers, configure the shared quota Redis database before relying on the combined daily ceiling.
4. Refresh Smart DSR, open a duty and select **Calculate road KM**. Confirm both interfaces display the same route for the same recorded points, and that provider errors are visible without displaying credential details.
5. Complete an eligible test duty. Check journey KM x fuel rate in the popup, exactly one Fuel Reimbursement expense for that duty, the matching cash ledger deduction, and the DSR amount/closing balance. Retrying must not deduct twice. Google failure must leave the duty open with a retry message.

Regression checks: `python -m unittest srv_erp.tests.test_google_routes srv_erp.tests.test_smart_dsr_route_map srv_erp.tests.test_smart_dsr_gps_accuracy`; `node ops/check_smart_dsr_route_map.cjs` uses a mocked Google Maps SDK and provider data to test both interfaces without billable calls.

## Usage estimate for 15 salespeople

15 salespeople × 12 hours × 26 days = **4,680 salesperson-hours per month**. A 12-minute schedule gives **23,400 update opportunities**, not necessarily 23,400 Google API calls. One update may require multiple requests to process all GPS locations within Google's waypoint limits, and extra map openings, retries or recalculations can add usage. Requests with up to 10 intermediate waypoints and basic features can use the Essentials tier; more waypoints or advanced options can increase the price category. See [Routes billing](https://developers.google.com/maps/documentation/routes/usage-and-billing).

Do not promise zero cost until real request counts and billable features have been measured against the account's free allowances. Use quotas to enforce an agreed ceiling; routing stops when the quota is reached while GPS recording continues.

## Acceptance checks

- Both interfaces show the same Google route and road KM for the same duty.
- Original GPS readings remain intact; missing locations, inaccurate fixes and implausible jumps are handled explicitly.
- Gaps are reconstructed only after a recovery location is uploaded, including a 2–3 hour gap.
- Inferred roads remain labelled as estimates; unrecorded detours cannot be guaranteed.
- Recording locations does not trigger a Google route request on every point.
- Partial results, denied permissions, offline phones, provider failures and quota exhaustion do not appear as complete/zero road KM.
- Google keys are restricted and backend credentials never reach the browser.
- Fuel uses complete Google road KM at Duty OFF, respects existing exclusions, and does not rewrite old finalized accounting entries.

The retained browser recovery safeguards reduce gaps while the app is open. Browser/OS suspension, a locked device or disabled GPS can still stop recording. Background tracking while locked needs a native mobile location service or a separate vehicle tracker.
