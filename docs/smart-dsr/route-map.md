# Smart DSR Google route map

Both Smart DSR and Smart DSR Admin request Google road routes through the shared, authorized duty-route service. The map displays Google geometry and road KM; long GPS gaps remain estimated travel. Backend credentials stay in DSR Settings Password storage and are never returned to browsers.

The server updates active duties every 12 minutes, even with no route view open. Open a duty route to calculate on demand, or use **Calculate road KM**. Active route views also update every 12 minutes. Every routing batch counts against the server's Redis daily limiter. Incomplete/error results show unavailable KM. Multiple independent ERP servers need a shared quota Redis database for a combined limit.

GPS recording, accuracy checks, gap events, dealer locations and odometer evidence remain. At Duty OFF, complete Google journey KM determines fuel reimbursement. The duty retains its accounting distance; a Fuel Reimbursement expense and cash ledger deduction update the same duty and linked DSR. Retries do not deduct twice. Google failure blocks settlement with a retry message; historical finalized records are not recalculated.

See [Google setup, limiter configuration and activation](road-routing.md).
