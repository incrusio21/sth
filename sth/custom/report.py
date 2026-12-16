import frappe
from frappe.utils import cint


def jaga_satu_default_report_view(doc, method=None):
	"""Satu doctype hanya punya satu Default Report View: yang terakhir dicentang.

	Report View hanya bisa memuat Report Builder, jadi centangan di tipe lain
	dilepas. Dipanggil dari validate Report.
	"""
	if not cint(doc.get("default_report_view")):
		return

	if doc.report_type != "Report Builder":
		doc.default_report_view = 0
		return

	default_lain = frappe.get_all(
		"Report",
		filters={
			"ref_doctype": doc.ref_doctype,
			"default_report_view": 1,
			"name": ["!=", doc.name or ""],
		},
		pluck="name",
	)
	for name in default_lain:
		frappe.db.set_value("Report", name, "default_report_view", 0)
