"""Developer-only dummy OTP login by email address or mobile number."""

import re

import frappe
from frappe import _
from frappe.auth import LoginManager
from frappe.rate_limiter import rate_limit

DEVELOPMENT_OTP = "123456"


def _ensure_developer_mode():
	if not frappe.conf.get("developer_mode"):
		frappe.throw(_("OTP login is available only in developer mode."), frappe.PermissionError)


def _normalize_mobile(value):
	return re.sub(r"[\s()-]", "", value)


def _validate_mobile_number(value):
	mobile = _normalize_mobile((value or "").strip())
	if not re.fullmatch(r"\+?\d{7,15}", mobile):
		frappe.throw(_("Enter a valid mobile number with 7 to 15 digits."))
	return mobile


def _get_login_user(identifier):
	identifier = (identifier or "").strip()
	if not identifier:
		frappe.throw(_("Enter your email address or mobile number."))

	filters = {"enabled": 1, "user_type": "System User"}
	if "@" in identifier:
		filters["email"] = identifier.lower()
		users = frappe.get_all("User", filters=filters, fields=["name"])
	else:
		mobile = _validate_mobile_number(identifier)
		users = frappe.get_all(
			"User",
			filters=filters,
			or_filters=[{"mobile_no": identifier}, {"mobile_no": mobile}],
			fields=["name"],
		)

	user_names = {user.name for user in users if user.name != "Administrator"}
	if len(user_names) != 1:
		frappe.throw(_("No unique enabled user was found for that email or mobile number."))

	return user_names.pop()


@frappe.whitelist()
def get_my_mobile_number():
	"""Return the logged-in user's own mobile number."""
	if frappe.session.user == "Guest":
		frappe.throw(_("Please log in to update your mobile number."), frappe.AuthenticationError)

	return frappe.db.get_value("User", frappe.session.user, "mobile_no") or ""


@frappe.whitelist(methods=["POST"])
def update_my_mobile_number(mobile_no):
	"""Set the logged-in user's own mobile number without changing other fields."""
	if frappe.session.user == "Guest":
		frappe.throw(_("Please log in to update your mobile number."), frappe.AuthenticationError)

	user = frappe.session.user
	if user == "Administrator":
		frappe.throw(_("Administrator's mobile number must be changed from User settings."), frappe.PermissionError)

	mobile = _validate_mobile_number(mobile_no)
	matching_users = frappe.get_all(
		"User",
		filters={"mobile_no": mobile, "enabled": 1},
		pluck="name",
	)
	if any(existing_user != user for existing_user in matching_users):
		frappe.throw(_("This mobile number is already linked to another account."))

	frappe.db.set_value("User", user, "mobile_no", mobile, update_modified=True)
	frappe.clear_cache(user=user)
	return mobile


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(key="identifier", limit=5, seconds=300)
def request_login_otp(identifier):
	"""Return the fixed development OTP for an enabled System User."""
	_ensure_developer_mode()
	_get_login_user(identifier)
	return {"otp": DEVELOPMENT_OTP}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(key="identifier", limit=10, seconds=300)
def verify_login_otp(identifier, otp):
	"""Create a Frappe session when the development OTP is valid."""
	_ensure_developer_mode()
	if (otp or "").strip() != DEVELOPMENT_OTP:
		frappe.throw(_("The OTP is incorrect."), frappe.AuthenticationError)

	user = _get_login_user(identifier)
	LoginManager().login_as(user)
	return "Logged In"
