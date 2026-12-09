import frappe
from frappe.tests.utils import FrappeTestCase

from sth.hr_customize.custom.leave_type import get_disabled_leave_types, validate_leave_type_aktif


class TestLeaveTypeNonaktif(FrappeTestCase):
	def setUp(self):
		self.aktif = self._leave_type("_Test LT Aktif", 0)
		self.nonaktif = self._leave_type("_Test LT Nonaktif", 1)

	def _leave_type(self, nama: str, disabled: int) -> str:
		if not frappe.db.exists("Leave Type", nama):
			frappe.get_doc({"doctype": "Leave Type", "leave_type_name": nama}).insert()
		frappe.db.set_value("Leave Type", nama, "disabled", disabled)
		return nama

	def test_daftar_nonaktif(self):
		self.assertEqual(get_disabled_leave_types([self.aktif, self.nonaktif, None]), [self.nonaktif])

	def test_dokumen_baru_ditolak(self):
		doc = frappe.new_doc("Leave Allocation")
		doc.leave_type = self.nonaktif
		self.assertRaises(frappe.ValidationError, validate_leave_type_aktif, doc)

		doc.leave_type = self.aktif
		validate_leave_type_aktif(doc)
