import json
import os

import frappe

LEAVE_TYPE_WAJIB_LAMPIRAN = ["Sakit R Jalan", "Sakit R Inap"]


def execute():
	"""Centang Wajib Lampiran pada Leave Type sakit.

	Field Leave Type dan Leave Application disinkronkan dulu: folder custom/
	baru diproses bench migrate sesudah semua patch.
	"""
	from frappe.modules.utils import sync_customizations_for_doctype

	folder = frappe.get_app_path("sth", "hr_customize", "custom")
	for nama_file in ("leave_type.json", "leave_application.json"):
		with open(os.path.join(folder, nama_file)) as f:
			sync_customizations_for_doctype(json.load(f), folder)

	frappe.clear_cache(doctype="Leave Type")
	frappe.clear_cache(doctype="Leave Application")

	for name in LEAVE_TYPE_WAJIB_LAMPIRAN:
		if not frappe.db.exists("Leave Type", name):
			print("Leave Type {0} tidak ada, dilewati.".format(name))
			continue

		frappe.db.set_value("Leave Type", name, "wajib_lampiran", 1, update_modified=False)
		print("Wajib Lampiran dicentang pada {0}.".format(name))

	# Isi field fetch di Leave Application lama supaya form-nya langsung
	# menandai Lampiran Pendukung sebagai wajib.
	frappe.db.sql(
		"""update `tabLeave Application` la
		inner join `tabLeave Type` lt on lt.name = la.leave_type
		set la.wajib_lampiran = lt.wajib_lampiran"""
	)
