"""Google keys are stored in DSR Settings; routing limits remain in code.

Google road calculation uses these limits and credentials at request time.
"""

import frappe

DAILY_ROUTE_REQUEST_LIMIT = 1100
ROUTE_UPDATE_INTERVAL_MINUTES = 12


def browser_api_key():
	"""Only this website-restricted key may be supplied to the Google map loader."""
	return _settings_password("google_maps_browser_key")


def routes_api_key():
	"""Backend-only credential; never include it in a browser/bootstrap response."""
	return _settings_password("google_routes_server_key")


def _settings_password(fieldname):
	settings = frappe.get_single("DSR Settings")
	return (settings.get_password(fieldname, raise_exception=False) or "").strip()
