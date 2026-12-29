# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint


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
	return _get_company_accounts("Kegiatan", "Kegiatan Company", kegiatan, company)


@frappe.whitelist()
def get_station_accounts(stasiun: str, company: str) -> list[str]:
	"""Account induk yang dikonfigurasi pada Station Master untuk satu company.

	Alasannya sama dengan get_kegiatan_accounts: satu stasiun berisi baris banyak company dan unit.
	"""
	return _get_company_accounts("Station Master", "Station Procurement Settings", stasiun, company)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def account_by_kepala_query(doctype, txt, searchfield, start, page_len, filters):
	"""Dropdown Account yang nomornya berawalan salah satu kepala akun, mis. "71, 8".

	Dibuat sebagai query karena filter bawaan link field hanya bisa DAN, sedangkan
	"berawalan 71 atau 8" butuh ATAU. Memakai get_list supaya User Permission tetap berlaku.
	"""
	filters = filters or {}
	kepala = [k.strip() for k in (filters.get("kepala_akun") or "").split(",") if k.strip()]
	if not kepala:
		return []

	kondisi = {"is_group": 0, "disabled": 0, "name": ["like", f"%{txt}%"]}
	if filters.get("company"):
		kondisi["company"] = filters.get("company")

	return frappe.get_list(
		"Account",
		filters=kondisi,
		or_filters=[["account_number", "like", f"{k}%"] for k in kepala],
		fields=["name"],
		order_by="account_number, name",
		limit_start=cint(start),
		limit_page_length=cint(page_len),
		as_list=True,
	)


def _get_company_accounts(doctype: str, child_doctype: str, name: str, company: str) -> list[str]:
	"""Ambil account satu company dari tabel anak; izin dicek di tingkat role, bukan per dokumen."""
	if not (frappe.has_permission(doctype, "select") or frappe.has_permission(doctype, "read")):
		frappe.throw(_("Anda tidak memiliki akses ke {0}").format(_(doctype)), frappe.PermissionError)

	return frappe.get_all(
		child_doctype,
		filters={
			"parent": name,
			"parenttype": doctype,
			"company": company,
			"account": ["is", "set"],
		},
		pluck="account",
		distinct=True,
		order_by="account",
	)
