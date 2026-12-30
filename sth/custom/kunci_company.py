# Copyright (c) 2026, DAS and contributors
# See license.txt
"""Kunci input per company, untuk site yang company-nya sudah pindah ke server lain.

Aktif hanya kalau site_config.json berisi `company_dikunci`; site lain tidak terpengaruh.
Isinya pasangan company dan alamat barunya, karena tujuan pindahnya bisa berbeda:
{"PT. TRIMITRA LESTARI": "palmerp.sthgroup.com"}
"""

import frappe
from frappe import _


def tolak_company_terkunci(doc, method=None):
	terkunci = frappe.conf.get("company_dikunci")
	if not terkunci or _pekerjaan_terjadwal():
		return

	company = _company_dokumen(doc)
	if company not in terkunci:
		return

	alamat = terkunci[company]
	pesan = _("Data {0} sudah pindah, jadi tidak bisa diinput atau diubah di sini.").format(frappe.bold(company))
	if alamat:
		pesan += " " + _("Silakan input di {0}.").format(frappe.bold(alamat))
	frappe.throw(pesan, title=_("Company Sudah Pindah"))


def _pekerjaan_terjadwal() -> bool:
	# Satu pekerjaan terjadwal mengolah banyak company sekaligus. Kalau ditolak di
	# tengah jalan, company yang masih dipakai di site ini ikut gagal.
	return not getattr(frappe.local, "request", None) and frappe.session.user == "Administrator"


def _company_dokumen(doc) -> str | None:
	if doc.get("company"):
		return doc.company

	# Sebagian dokumen gudang dan mill hanya punya Unit, tanpa company.
	unit = doc.get("unit")
	field = doc.meta.get_field("unit") if unit else None
	if field and field.fieldtype == "Link" and field.options == "Unit":
		return frappe.get_cached_value("Unit", unit, "company")
	return None
