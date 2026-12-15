import json
import os

import frappe


def execute():
	"""Centang Default Report View pada report yang selama ini tampil otomatis.

	Dulu Report View memilih report bernama "...Report : ..." yang terakhir
	diubah; sekarang membaca centangan. Doctype yang sudah punya default dilewati.

	Field-nya disinkronkan dulu: folder custom/ baru diproses bench migrate
	sesudah semua patch.
	"""
	from frappe.modules.utils import sync_customizations_for_doctype

	folder = frappe.get_app_path("sth", "accounting_sth", "custom")
	with open(os.path.join(folder, "report.json")) as f:
		sync_customizations_for_doctype(json.load(f), folder)

	frappe.clear_cache(doctype="Report")

	sudah_ada = set(frappe.get_all("Report", filters={"default_report_view": 1}, pluck="ref_doctype"))
	reports = frappe.get_all(
		"Report",
		filters={"name": ["like", "%Report : %"], "report_type": "Report Builder", "disabled": 0},
		fields=["name", "ref_doctype"],
		order_by="modified desc",
	)

	for report in reports:
		if report.ref_doctype in sudah_ada:
			continue

		frappe.db.set_value("Report", report.name, "default_report_view", 1, update_modified=False)
		sudah_ada.add(report.ref_doctype)
		print("{0}: default {1}.".format(report.ref_doctype, report.name))
