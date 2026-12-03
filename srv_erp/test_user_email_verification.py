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
		)
		self.frappe.db.exists.return_value = False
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
