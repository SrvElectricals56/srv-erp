"""Verified distance must remain finite and nonnegative, including admin edits."""

import unittest
from unittest.mock import Mock, patch

import frappe

from srv_erp.smart_dsr import admin_override, api


class TestVerifiedKM(unittest.TestCase):
	def doc(self, value):
		doc = frappe.get_doc(dict(doctype="DSR Duty Session", account="Administrator", verified_km=value))
		doc.flags.smart_dsr_write = True
		return doc

	def test_negative_and_nonfinite_verified_distance_rejected(self):
		for value in (-1, -0.001, "-2.5", float("nan"), float("inf")):
			with self.subTest(value=value), self.assertRaisesRegex(frappe.ValidationError, "Verified KM"):
				self.doc(value).validate()

	def test_zero_and_fractional_verified_distance_allowed(self):
		for value in (0, 0.001, 12.5):
			with self.subTest(value=value):
				self.doc(value).validate()

	def test_admin_negative_edit_rejected_before_save(self):
		doc = Mock()
		doc.meta.get_field.return_value = frappe._dict(fieldtype="Float", label="Verified KM")
		with (
			patch.object(admin_override, "require_duty_override"),
			patch.object(api, "save") as save,
		):
			with self.assertRaisesRegex(frappe.ValidationError, "Verified KM"):
				admin_override.edit(doc, {"verified_km": "-1"}, "Test distance correction", "km-key")
			save.assert_not_called()
