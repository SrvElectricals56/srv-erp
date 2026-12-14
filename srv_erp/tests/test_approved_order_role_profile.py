from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from srv_erp.selling.role_profile import ApprovedOrderRoleProfile


class TestApprovedOrderRoleProfile(TestCase):
	def profile(self, roles, previous=None):
		doc = object.__new__(ApprovedOrderRoleProfile)
		doc.roles = [frappe._dict(role=role) for role in roles]
		doc.get_doc_before_save = Mock(return_value=previous)
		doc.clear_cache = Mock()
		doc.update_all_users = Mock()
		doc.queue_action = Mock()
		return doc

	def test_access_profile_syncs_without_queue_or_document_lock(self):
		doc = self.profile(["edit approved order"])
		doc.on_update()
		doc.update_all_users.assert_called_once_with()
		doc.queue_action.assert_not_called()

	def test_revocation_also_syncs_without_queue(self):
		doc = self.profile([], frappe._dict(roles=[frappe._dict(role="edit approved order")]))
		doc.on_update()
		doc.update_all_users.assert_called_once_with()
		doc.queue_action.assert_not_called()

	@patch("frappe.core.doctype.role_profile.role_profile.RoleProfile.on_update")
	def test_unrelated_profiles_keep_native_behavior(self, native):
		doc = self.profile(["Sales User"])
		doc.on_update()
		native.assert_called_once_with()
		doc.update_all_users.assert_not_called()
