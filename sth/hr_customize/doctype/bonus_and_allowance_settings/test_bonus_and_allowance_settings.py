# Copyright (c) 2025, DAS and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from sth.hr_customize.doctype.bonus_and_allowance_settings.bonus_and_allowance_settings import (
	BonusandAllowanceSettings,
	get_salary_component_unit,
)


def buat_settings():
	def baris(unit, golongan, akhiran):
		return frappe._dict(
			unit=unit,
			golongan=golongan,
			earning_thr_component=f"E-{akhiran}",
			deduction_thr_component=f"D-{akhiran}",
		)

	settings = BonusandAllowanceSettings({"doctype": "Bonus and Allowance Settings"})
	settings.__dict__["thr_salary_component_settings"] = [
		baris("AMRO", None, "AMRO"),
		baris("TPRE", None, "TPRE"),
		baris("TPRE", "STAF", "TPRE-STAF"),
		baris("TPRM", "STAF", "TPRM-STAF"),
	]
	return settings


class TestBonusandAllowanceSettings(FrappeTestCase):
	def ambil(self, jenis="thr", unit="TPRE", golongan=None):
		with (
			patch.object(frappe, "has_permission") as izin,
			patch.object(frappe, "get_cached_doc", return_value=buat_settings()),
		):
			hasil = get_salary_component_unit(jenis, unit, golongan)
		izin.assert_called_once_with("Unit", "read", doc=unit, throw=True)
		return hasil

	def test_golongan_yang_sama_didahulukan(self):
		self.assertEqual(self.ambil(golongan="STAF"), {"earning": "E-TPRE-STAF", "deduction": "D-TPRE-STAF"})

	def test_jatuh_ke_baris_tanpa_golongan(self):
		umum = {"earning": "E-TPRE", "deduction": "D-TPRE"}
		self.assertEqual(self.ambil(), umum)
		self.assertEqual(self.ambil(golongan="NON STAF"), umum)

	def test_kosong_kalau_unit_belum_diatur(self):
		self.assertIsNone(self.ambil(unit="TPRM"))
		self.assertIsNone(self.ambil(jenis="bonus"))

	def test_unit_di_luar_akses_ditolak(self):
		with patch.object(frappe, "has_permission", side_effect=frappe.PermissionError):
			self.assertRaises(frappe.PermissionError, get_salary_component_unit, "thr", "AMRO")

	def test_jenis_tidak_dikenal_ditolak(self):
		self.assertRaises(frappe.ValidationError, get_salary_component_unit, "loan", "TPRE")
