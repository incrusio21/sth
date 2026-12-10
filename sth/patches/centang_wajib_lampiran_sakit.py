import json
import os

import frappe

LEAVE_TYPE_WAJIB_LAMPIRAN = ["Sakit R Jalan", "Sakit R Inap"]


def execute():
	"""Centang Wajib Lampiran pada Leave Type sakit.

	Field Leave Type dan Leave Application (termasuk tab Upload File)
	disinkronkan dulu: folder custom/
	baru diproses bench migrate sesudah semua patch.
	"""
	from frappe.modules.utils import sync_customizations_for_doctype

	folder = frappe.get_app_path("sth", "hr_customize", "custom")
	for nama_file in ("leave_type.json", "leave_application.json"):
		with open(os.path.join(folder, nama_file)) as f:
			sync_customizations_for_doctype(json.load(f), folder)

	hapus_field_lampiran_lama()

	frappe.clear_cache(doctype="Leave Type")
	frappe.clear_cache(doctype="Leave Application")

	for name in LEAVE_TYPE_WAJIB_LAMPIRAN:
		if not frappe.db.exists("Leave Type", name):
			print("Leave Type {0} tidak ada, dilewati.".format(name))
			continue

		frappe.db.set_value("Leave Type", name, "wajib_lampiran", 1, update_modified=False)
		print("Wajib Lampiran dicentang pada {0}.".format(name))

	# Isi field fetch di Leave Application lama supaya Mandatory Condition
	# "doc.wajib_lampiran" di Kriteria Dokumen Finance langsung benar untuknya.
	frappe.db.sql(
		"""update `tabLeave Application` la
		inner join `tabLeave Type` lt on lt.name = la.leave_type
		set la.wajib_lampiran = lt.wajib_lampiran"""
	)


def hapus_field_lampiran_lama():
	"""Field Attach Lampiran Pendukung diganti tab Upload File (Kriteria Upload Document).

	Sinkronisasi folder custom/ tidak pernah menghapus Custom Field, jadi field
	lama dibuang di sini. Kalau sudah ada file terlampir, field-nya dibiarkan
	supaya file itu tidak hilang dari form.
	"""
	nama = "Leave Application-lampiran"
	if not frappe.db.exists("Custom Field", nama):
		return

	if frappe.db.has_column("Leave Application", "lampiran"):
		terisi = frappe.get_all("Leave Application", filters={"lampiran": ["is", "set"]}, pluck="name")
		if terisi:
			print("Field lampiran dibiarkan, sudah terisi di: {0}".format(", ".join(terisi)))
			return

	frappe.delete_doc("Custom Field", nama, ignore_permissions=True)
	print("Field lampiran lama dihapus.")
