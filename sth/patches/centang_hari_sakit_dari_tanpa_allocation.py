import json
import os

import frappe

FIELD_LAMA = "Leave Type-hari_libur"


def execute():
	"""Isi centang Hari Sakit pada Leave Type.

	Salary Slip menghitung hari gaji pokok dari Hari Sakit, bukan Tanpa
	Allocation. Supaya slip tidak berubah, centangnya disalin sekali dari Tanpa
	Allocation; sesudah itu keduanya diatur terpisah. Site yang sempat memasang
	field ini dengan nama hari_libur memakai centang dari sana, lalu field lama
	dihapus. Field disinkronkan dulu karena folder custom/ baru diproses bench
	migrate sesudah semua patch, dan resave Salary Slip sesudah patch ini butuh
	field-nya.
	"""
	from frappe.modules.utils import sync_customizations_for_doctype

	folder = frappe.get_app_path("sth", "hr_customize", "custom")
	with open(os.path.join(folder, "leave_type.json")) as f:
		sync_customizations_for_doctype(json.load(f), folder)
	frappe.clear_cache(doctype="Leave Type")

	sumber = "tanpa_allocation"
	if frappe.db.exists("Custom Field", FIELD_LAMA) and frappe.db.has_column("Leave Type", "hari_libur"):
		sumber = "hari_libur"

	names = frappe.get_all("Leave Type", filters={sumber: 1, "hari_sakit": 0}, pluck="name")
	for name in names:
		frappe.db.set_value("Leave Type", name, "hari_sakit", 1, update_modified=False)
		print("Hari Sakit dicentang pada {0} (dari {1}).".format(name, sumber))

	if frappe.db.exists("Custom Field", FIELD_LAMA):
		frappe.delete_doc("Custom Field", FIELD_LAMA, ignore_permissions=True)
		frappe.clear_cache(doctype="Leave Type")
		print("Custom Field {0} dihapus.".format(FIELD_LAMA))
