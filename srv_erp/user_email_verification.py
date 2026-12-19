"""Require proof of email ownership before inserting a User."""

from functools import partial

import hashlib
import secrets
import time

import frappe
from frappe import _
from frappe.utils import cint, validate_email_address

OTP_LIFETIME = 600
MAX_ATTEMPTS = 5


def _email(value):
	email = (value or "").strip().lower()
	if not email or validate_email_address(email, throw=True) != email:
		frappe.throw(_("Enter a single valid email address."))
	return email


def _key(email):
	identity = f"{frappe.session.user}:{email}"
	return "srv_user_email_otp:" + hashlib.sha256(identity.encode()).hexdigest()


def _digest(code):
	return hashlib.sha256(code.encode()).hexdigest()


def _email_exists(email):
	return bool(frappe.db.exists("User", {"email": email}) or frappe.db.exists("User", email))


def _require_available_email(email):
	if _email_exists(email):
		frappe.throw(_("This email already exists. Please enter a different email address."))


@frappe.whitelist(methods=["POST"])
def check_email_availability(email):
	frappe.has_permission("User", "create", throw=True)
	email = (email or "").strip().lower()
	# Availability is checked while typing; incomplete input must not raise a dialog.
	if not email or validate_email_address(email) != email:
		return {"available": False, "invalid": True}
	return {"available": not _email_exists(email)}


@frappe.whitelist(methods=["POST"])
def send_otp(email):
	"""Only an authenticated user creator may request verification email."""
	frappe.has_permission("User", "create", throw=True)
	email = _email(email)
	_require_available_email(email)
	if frappe.are_emails_muted() or cint(frappe.db.get_default("suspend_email_queue")):
		frappe.throw(_("OTP email cannot be sent while outgoing email is muted or suspended."))
	cache = frappe.cache
	key = _key(email)
	with cache.lock(cache.make_key(key + ":lock"), timeout=30, blocking_timeout=5):
		now = time.time()
		state = cache.get_value(key, expires=True)
		if state and now - state["sent_at"] < 60:
			frappe.throw(_("Please wait 60 seconds before requesting another OTP."))
		# Bound requests across different email addresses as well.
		rate_key = "srv_user_email_otp_rate:" + frappe.session.user
		count = cache.incr(cache.make_key(rate_key))
		if count == 1:
			cache.expire(cache.make_key(rate_key), 3600)
		if count > 20:
			frappe.throw(_("OTP email limit reached. Try again in one hour."))
		code = f"{secrets.randbelow(1000000):06d}"
		queue = frappe.sendmail(
			recipients=[email],
			subject=_("Verify your email for a new User account"),
			message=_("Your verification code is {0}. It expires in 10 minutes. If you did not request an account, ignore this email.").format(code),
			now=True,
		)
		# Frappe updates queue status in the database, not on the returned document.
		if not queue or frappe.db.get_value("Email Queue", queue.name, "status") != "Sent":
			frappe.throw(_("OTP email was not sent. Check outgoing email settings and try again."))
		cache.set_value(key, {"digest": _digest(code), "sent_at": now, "attempts": 0}, expires_in_sec=OTP_LIFETIME)
	return {"expires_in": OTP_LIFETIME}


def validate_new_user(doc, method=None):
	"""Enforce verification for every insertion, including REST and imports."""
	# Only Frappe's server-controlled installation context may bootstrap core users.
	# before_insert runs before autoname, so the submitted name alone is untrusted.
	core_flag = {"Administrator": "is_admin", "Guest": "is_guest"}.get(doc.name)
	if (
		frappe.flags.in_install == "frappe"
		and core_flag
		and doc.get(core_flag)
		and doc.get("first_name") == doc.name
	):
		return
	if doc.get("is_admin") or doc.get("is_guest"):
		frappe.throw(_("Core User flags are only allowed when Frappe installs its standard accounts."))
	email = _email(doc.email)
	_require_available_email(email)
	code = str(doc.get("email_verification_otp") or "").strip()
	doc.__dict__.pop("email_verification_otp", None)
	_check_otp(email, code, consume=True)


@frappe.whitelist(methods=["POST"])
def verify_otp(email, code):
	frappe.has_permission("User", "create", throw=True)
	email = _email(email)
	_require_available_email(email)
	_check_otp(email, str(code or "").strip(), consume=False)
	return True


def _check_otp(email, code, consume):
	cache = frappe.cache
	key = _key(email)
	with cache.lock(cache.make_key(key + ":lock"), timeout=10, blocking_timeout=5):
		state = cache.get_value(key, expires=True)
		if not state or time.time() - state["sent_at"] >= OTP_LIFETIME:
			frappe.throw(_("Send an email verification OTP before creating this User."))
		if state["attempts"] >= MAX_ATTEMPTS:
			frappe.throw(_("Too many incorrect OTP attempts. Request a new OTP."))
		if not secrets.compare_digest(state["digest"], _digest(code)):
			state["attempts"] += 1
			remaining = max(1, int(OTP_LIFETIME - (time.time() - state["sent_at"])))
			cache.set_value(key, state, expires_in_sec=remaining)
			frappe.throw(_("Incorrect email verification OTP."))
		if consume:
			# A later validation (for example password strength) can still fail.
			# Consume only once the User transaction has committed successfully.
			frappe.db.after_commit.add(partial(_consume_challenge, key, state["digest"], state["sent_at"]))


def _consume_challenge(key, digest, sent_at):
	cache = frappe.cache
	with cache.lock(cache.make_key(key + ":lock"), timeout=10, blocking_timeout=5):
		state = cache.get_value(key, expires=True)
		if state and state["digest"] == digest and state["sent_at"] == sent_at:
			cache.delete_key(key)


def setup_email_verification():
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields({"User": [{
		"fieldname": "custom_email_verification",
		"label": "Email Verification",
		"fieldtype": "HTML",
		"insert_after": "email",
		"depends_on": "eval:doc.__islocal",
	}, {
		"fieldname": "custom_new_user_roles",
		"label": "Assign Roles",
		"fieldtype": "HTML",
		"insert_after": "last_name",
		"depends_on": "eval:doc.__islocal",
	}]}, update=True)
