from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from srv_erp.selling.sales_order_uom import validate_sales_order_uom


class TestSalesOrderUomLookups(TestCase):
    def test_shared_hierarchy_is_loaded_once_and_root_rule_wins(self):
        values = {
            ("Item", "A"): "Child",
            ("Item", "B"): "Sibling",
            ("Item Group", "Child"): ("Root", "Box"),
            ("Item Group", "Sibling"): ("Root", None),
            ("Item Group", "Root"): (None, "PC"),
        }
        doc = SimpleNamespace(items=[
            SimpleNamespace(item_code=code, uom="PC") for code in ["A", "A", "B"]
        ])
        with patch("frappe.db", new=Mock()) as db:
            db.get_value.side_effect = lambda dt, name, fields: values[(dt, name)]
            validate_sales_order_uom(doc)
            self.assertEqual(db.get_value.call_count, 5)

    def test_invalid_uom_is_still_rejected(self):
        doc = SimpleNamespace(items=[SimpleNamespace(item_code="A", uom="Box")])
        with patch("frappe.db", new=Mock()) as db, patch("frappe.throw", side_effect=ValueError):
            db.get_value.side_effect = ["Root", (None, "PC")]
            with self.assertRaises(ValueError):
                validate_sales_order_uom(doc)
