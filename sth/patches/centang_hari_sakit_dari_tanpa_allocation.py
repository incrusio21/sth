import json
import os

import frappe


def execute():
	"""Centang Hari Libur pada Leave Type yang bercentang Tanpa Allocation.

	Salary Slip kini menghitung hari gaji pokok dari Hari Libur, bukan Tanpa
	Allocation. Supaya slip tidak berubah, centangnya disalin sekali; sesudah
	itu keduanya diatur terpisah. Field disinkronkan dulu karena folder custom/
	baru diproses bench migrate sesudah semua patch, dan resave Salary Slip
	sesudah patch ini butuh field-nya.
	"""
	from frappe.modules.utils import sync_customizations_for_doctype

	folder = frappe.get_app_path("sth", "hr_customize", "custom")
	with open(os.path.join(folder, "leave_type.json")) as f:
		sync_customizations_for_doctype(json.load(f), folder)
	frappe.clear_cache(doctype="Leave Type")

	names = frappe.get_all("Leave Type", filters={"tanpa_allocation": 1, "hari_libur": 0}, pluck="name")
	for name in names:
		frappe.db.set_value("Leave Type", name, "hari_libur", 1, update_modified=False)
		print("Hari Libur dicentang pada {0}.".format(name))
