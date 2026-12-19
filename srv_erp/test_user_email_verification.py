import time
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from srv_erp import user_email_verification as otp


class VerificationError(Exception):
	pass


class TestUserEmailVerification(unittest.TestCase):
	def setUp(self):
		self.cache = MagicMock()
		self.cache.make_key.side_effect = lambda key: key
		self.cache.lock.side_effect = lambda *args, **kwargs: nullcontext()
		self.cache.get_value.return_value = {
			"digest": otp._digest("123456"), "sent_at": time.time(), "attempts": 0
		}
		self.frappe = SimpleNamespace(
			db=MagicMock(), has_permission=MagicMock(), sendmail=MagicMock(),
			cache=self.cache, session=SimpleNamespace(user="creator@example.com"),
			throw=MagicMock(side_effect=VerificationError),
			flags=SimpleNamespace(in_install=False), are_emails_muted=MagicMock(return_value=False),
		)
		self.frappe.db.exists.return_value = False
		self.frappe.db.get_default.return_value = "0"
		self.frappe.db.get_value.return_value = "Sent"
		self.frappe.sendmail.return_value = SimpleNamespace(name="otp-email", status="Not Sent")
		self.patch = patch.object(otp, "frappe", self.frappe)
		translation_patch = patch.object(otp, "_", lambda text: text)
		translation_patch.start()
		self.addCleanup(translation_patch.stop)
		self.patch.start()
		self.addCleanup(self.patch.stop)
		self.doc = SimpleNamespace(name="new-user", email="new@example.com", email_verification_otp="123456")
		self.doc.get = lambda key: getattr(self.doc, key, None)

	def test_correct_code_is_consumed_and_removed_from_document(self):
		otp.validate_new_user(self.doc)
		self.cache.delete_key.assert_not_called()
		self.frappe.db.after_commit.add.call_args.args[0]()
		self.cache.delete_key.assert_called_once()
		self.assertFalse(hasattr(self.doc, "email_verification_otp"))

	def test_wrong_code_increments_attempts_without_consuming(self):
		self.doc.email_verification_otp = "000000"
		with self.assertRaises(VerificationError):
			otp.validate_new_user(self.doc)
		self.assertEqual(self.cache.set_value.call_args.args[1]["attempts"], 1)
		self.cache.delete_key.assert_not_called()

	def test_expired_code_rejected(self):
		self.cache.get_value.return_value["sent_at"] -= 601
		with self.assertRaises(VerificationError):
			otp.validate_new_user(self.doc)
		self.cache.delete_key.assert_not_called()

	def test_missing_challenge_rejected(self):
		self.cache.get_value.return_value = None
		with self.assertRaises(VerificationError):
			otp.validate_new_user(self.doc)

	def test_attempt_limit_rejects_even_correct_code(self):
		self.cache.get_value.return_value["attempts"] = 5
		with self.assertRaises(VerificationError):
			otp.validate_new_user(self.doc)

	def test_challenge_bound_to_creator_and_email(self):
		first = otp._key("new@example.com")
		self.assertNotEqual(first, otp._key("other@example.com"))
		self.frappe.session.user = "other-creator@example.com"
		self.assertNotEqual(first, otp._key("new@example.com"))

	def test_missing_code_rejected(self):
		del self.doc.email_verification_otp
		with self.assertRaises(VerificationError):
			otp.validate_new_user(self.doc)

	def test_submitted_core_names_and_flags_do_not_bypass_otp(self):
		self.doc.email_verification_otp = ""
		for install in (False, "srv_erp"):
			self.frappe.flags.in_install = install
			for name, flag in (("Administrator", "is_admin"), ("Guest", "is_guest")):
				with self.subTest(install=install, name=name):
					self.doc.name = name
					self.doc.first_name = name
					setattr(self.doc, flag, 1)
					with self.assertRaises(VerificationError):
						otp.validate_new_user(self.doc)

	def test_core_accounts_can_be_created_during_frappe_install(self):
		self.frappe.flags.in_install = "frappe"
		for name, flag in (("Administrator", "is_admin"), ("Guest", "is_guest")):
			self.doc.name = self.doc.first_name = name
			setattr(self.doc, flag, 1)
			otp.validate_new_user(self.doc)
		self.cache.get_value.assert_not_called()

	def test_submitted_core_names_without_flags_still_require_otp(self):
		self.doc.email_verification_otp = ""
		for name in ("Administrator", "Guest"):
			with self.subTest(name=name):
				self.doc.name = name
				with self.assertRaises(VerificationError):
					otp.validate_new_user(self.doc)

	def test_core_flags_cannot_redirect_a_verified_email_during_autoname(self):
		self.doc.is_admin = 1
		self.doc.first_name = "other@example.com"
		with self.assertRaises(VerificationError):
			otp.validate_new_user(self.doc)
		self.cache.get_value.assert_not_called()

	def test_frappe_install_does_not_exempt_arbitrary_users(self):
		self.frappe.flags.in_install = "frappe"
		self.doc.name = "Guest"
		self.doc.first_name = "Ordinary User"
		self.doc.is_guest = 1
		self.doc.email_verification_otp = ""
		with self.assertRaises(VerificationError):
			otp.validate_new_user(self.doc)

	def test_verify_before_save_does_not_consume_code(self):
		otp._check_otp("new@example.com", "123456", consume=False)
		self.cache.delete_key.assert_not_called()
		otp.validate_new_user(self.doc)
		self.cache.delete_key.assert_not_called()
		self.frappe.db.after_commit.add.call_args.args[0]()
		self.cache.delete_key.assert_called_once()

	def test_duplicate_email_blocks_send_verify_and_save(self):
		self.frappe.db.exists.return_value = True
		for action in (
			lambda: otp.send_otp.__wrapped__("new@example.com"),
			lambda: otp.verify_otp.__wrapped__("new@example.com", "123456"),
			lambda: otp.validate_new_user(self.doc),
		):
			with self.subTest(action=action):
				with self.assertRaises(VerificationError):
					action()
		self.frappe.sendmail.assert_not_called()
		self.cache.delete_key.assert_not_called()
		self.assertIn("Please enter a different email", self.frappe.throw.call_args.args[0])

	def test_availability_normalizes_case_and_spaces(self):
		self.assertEqual(otp.check_email_availability.__wrapped__("  New@Example.COM  "), {"available": True})
		self.frappe.db.exists.assert_any_call("User", {"email": "new@example.com"})
		self.frappe.db.exists.return_value = True
		self.assertEqual(otp.check_email_availability.__wrapped__("NEW@example.com"), {"available": False})

	def test_incomplete_email_availability_does_not_raise_or_query_users(self):
		for email in ("", "raj", "raj@", "raj@example."):
			with self.subTest(email=email):
				self.assertEqual(
					otp.check_email_availability.__wrapped__(email),
					{"available": False, "invalid": True},
				)
		self.frappe.throw.assert_not_called()
		self.frappe.db.exists.assert_not_called()

	def test_new_challenge_is_not_deleted_by_previous_commit(self):
		otp.validate_new_user(self.doc)
		consume = self.frappe.db.after_commit.add.call_args.args[0]
		self.cache.get_value.return_value["sent_at"] += 60
		consume()
		self.cache.delete_key.assert_not_called()

	def test_save_validation_failure_keeps_challenge_for_retry(self):
		otp.validate_new_user(self.doc)
		self.cache.delete_key.assert_not_called()
		# Frappe discards after_commit callbacks on rollback.
		self.frappe.db.after_commit.add.reset_mock()
		self.doc.email_verification_otp = "123456"
		otp.validate_new_user(self.doc)
		self.frappe.db.after_commit.add.assert_called_once()

	def test_send_creates_challenge_after_successful_mail(self):
		self.cache.get_value.return_value = None
		self.cache.incr.return_value = 1
		self.assertEqual(otp.send_otp.__wrapped__(" NEW@example.com "), {"expires_in": 600})
		self.assertEqual(self.frappe.sendmail.call_args.kwargs["recipients"], ["new@example.com"])
		self.cache.set_value.assert_called_once()
		self.assertEqual(len(self.cache.set_value.call_args.args[1]["digest"]), 64)
		self.frappe.db.get_value.assert_called_once_with("Email Queue", "otp-email", "status")
		self.assertTrue(self.frappe.sendmail.call_args.kwargs["now"])

	def test_muted_or_suspended_email_blocks_send(self):
		for muted, suspended in ((True, "0"), (False, "1")):
			with self.subTest(muted=muted, suspended=suspended):
				self.frappe.are_emails_muted.return_value = muted
				self.frappe.db.get_default.return_value = suspended
				with self.assertRaises(VerificationError):
					otp.send_otp.__wrapped__("new@example.com")
		self.frappe.sendmail.assert_not_called()
		self.cache.set_value.assert_not_called()

	def test_unsent_queue_does_not_create_challenge(self):
		self.cache.get_value.return_value = None
		self.cache.incr.return_value = 1
		for status in ("Not Sent", "Sending", "Partially Sent", "Error", None):
			with self.subTest(status=status):
				self.frappe.db.get_value.return_value = status
				with self.assertRaises(VerificationError):
					otp.send_otp.__wrapped__("new@example.com")
		self.cache.set_value.assert_not_called()

	def test_missing_queue_does_not_create_challenge(self):
		self.cache.get_value.return_value = None
		self.cache.incr.return_value = 1
		for queue in (None, []):
			with self.subTest(queue=queue):
				self.frappe.sendmail.return_value = queue
				with self.assertRaises(VerificationError):
					otp.send_otp.__wrapped__("new@example.com")
		self.cache.set_value.assert_not_called()
		self.frappe.db.get_value.assert_not_called()

	def test_setup_runs_on_fresh_install_and_migration(self):
		from srv_erp import hooks

		setup = "srv_erp.user_email_verification.setup_email_verification"
		self.assertIn(setup, hooks.after_install)
		self.assertIn(setup, hooks.after_migrate)
		with patch("frappe.custom.doctype.custom_field.custom_field.create_custom_fields") as create:
			otp.setup_email_verification()
		self.assertEqual(
			{field["fieldname"] for field in create.call_args.args[0]["User"]},
			{"custom_email_verification", "custom_new_user_roles"},
		)
		self.assertTrue(create.call_args.kwargs["update"])

	def test_send_cooldown_blocks_additional_mail(self):
		with self.assertRaises(VerificationError):
			otp.send_otp.__wrapped__("new@example.com")
		self.frappe.sendmail.assert_not_called()

	def test_send_hourly_limit_blocks_mail(self):
		self.cache.get_value.return_value = None
		self.cache.incr.return_value = 21
		with self.assertRaises(VerificationError):
			otp.send_otp.__wrapped__("new@example.com")
		self.frappe.sendmail.assert_not_called()
		self.cache.set_value.assert_not_called()

	def test_mail_failure_does_not_create_challenge(self):
		self.cache.get_value.return_value = None
		self.cache.incr.return_value = 1
		self.frappe.sendmail.side_effect = RuntimeError("mail unavailable")
		with self.assertRaises(RuntimeError):
			otp.send_otp.__wrapped__("new@example.com")
		self.cache.set_value.assert_not_called()

	def test_permission_denied_prevents_lookup_and_send(self):
		self.frappe.has_permission.side_effect = VerificationError
		for action in (
			lambda: otp.check_email_availability.__wrapped__("new@example.com"),
			lambda: otp.send_otp.__wrapped__("new@example.com"),
			lambda: otp.verify_otp.__wrapped__("new@example.com", "123456"),
		):
			with self.assertRaises(VerificationError):
				action()
		self.frappe.db.exists.assert_not_called()
		self.frappe.sendmail.assert_not_called()
