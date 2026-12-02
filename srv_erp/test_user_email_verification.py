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
			cache=self.cache, session=SimpleNamespace(user="creator@example.com"),
			throw=MagicMock(side_effect=VerificationError),
		)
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
		self.cache.delete_key.assert_called_once()
