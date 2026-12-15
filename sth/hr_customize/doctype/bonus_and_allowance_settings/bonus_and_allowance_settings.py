# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _, scrub
from frappe.model.document import Document

KOMPONEN_PER_UNIT = ("thr", "bonus", "phk", "loan")


class BonusandAllowanceSettings(Document):
	
	def get_natura_setting(self, unit):
		unit_setting = self.get("thr_natura_settings", {"unit": unit}) or [{}]
		
		return scrub(unit_setting[0].get("fields") or "Employee Multiplier")

	def get_natura_setting_phk(self, unit):
		unit_setting = self.get("phk_natura_settings", {"unit": unit}) or [{}]
		
		return scrub(unit_setting[0].get("fields") or "Employee Multiplier")

	def get_komponen_unit(self, jenis, unit, golongan=None):
		"""Baris komponen milik unit: golongan yang sama dulu, lalu baris tanpa golongan."""
		rows = [row for row in self.get(f"{jenis}_salary_component_settings") or [] if row.unit == unit]

		cocok = [row for row in rows if golongan and row.golongan == golongan]
		umum = [row for row in rows if not row.golongan]

		return next(iter(cocok + umum), None)


@frappe.whitelist()
def get_salary_component_unit(jenis: str, unit: str, golongan: str | None = None):
	"""Komponen earning dan deduction satu unit untuk form THR, Bonus, dan PHK.

	Form tidak boleh mengambil dokumen setting-nya langsung: tabelnya memuat semua
	unit, sehingga user yang dibatasi per Unit ditolak karena baris unit lain.
	Yang diperiksa di sini akses user ke unit yang diminta saja.
	"""
	if jenis not in KOMPONEN_PER_UNIT:
		frappe.throw(_("Jenis komponen {0} tidak dikenal.").format(jenis))

	frappe.has_permission("Unit", "read", doc=unit, throw=True)

	settings = frappe.get_cached_doc("Bonus and Allowance Settings")
	row = settings.get_komponen_unit(jenis, unit, golongan)
	if not row:
		return None

	return {
		"earning": row.get(f"earning_{jenis}_component"),
		"deduction": row.get(f"deduction_{jenis}_component"),
	}
