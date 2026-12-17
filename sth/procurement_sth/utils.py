# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _


@frappe.whitelist()
def get_cost_center_from_divisi(sub_unit, company):
	"""Resolve Cost Center for a Sub Unit (Divisi): use Divisi.cost_center if set, else fall back to the company's UMUM cost center."""
	if not sub_unit:
		return None

	cost_center = frappe.db.get_value("Divisi", sub_unit, "cost_center")
	if cost_center:
		return cost_center

	abbr = frappe.db.get_value("Company", company, "abbr")
	if not abbr:
		return None

	umum_cost_center = f"UMUM - {abbr}"
	if frappe.db.exists("Cost Center", umum_cost_center):
		return umum_cost_center

	return None


@frappe.whitelist()
def get_kegiatan_accounts(kegiatan: str, company: str) -> list[str]:
	"""Account yang dikonfigurasi pada Kegiatan untuk satu company.

	Satu Kegiatan dipakai bersama banyak company lewat tabel Kegiatan Company. Membaca dokumen
	utuhnya (frappe.client.get) ditolak bila ada satu saja baris milik company di luar User
	Permission user, jadi di sini hanya baris milik company yang diminta yang dibaca.
	"""
	if not (frappe.has_permission("Kegiatan", "select") or frappe.has_permission("Kegiatan", "read")):
		frappe.throw(_("Anda tidak memiliki akses ke Kegiatan"), frappe.PermissionError)

	return frappe.get_all(
		"Kegiatan Company",
		filters={
			"parent": kegiatan,
			"parenttype": "Kegiatan",
			"company": company,
			"account": ["is", "set"],
		},
		pluck="account",
		distinct=True,
		order_by="account",
	)
