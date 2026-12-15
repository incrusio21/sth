# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ProcurementSettings(Document):
	def validate(self):
		validate_default_account(self.default_account)


def validate_default_account(rows):
	"""Company + unit + type tidak boleh kembar (baris tanpa Unit paling banyak
	satu per company + type), dan Unit harus milik company barisnya."""
	terlihat = {}
	for row in rows:
		kunci = (row.company, row.unit or "", row.type)
		if kunci in terlihat:
			frappe.throw(
				_("Default Account baris {0} dan {1} sama-sama untuk company {2}, unit {3}, type {4}.").format(
					terlihat[kunci], row.idx, frappe.bold(row.company),
					frappe.bold(row.unit or _("(kosong)")), frappe.bold(row.type),
				),
				title=_("Default Account Kembar"),
			)
		terlihat[kunci] = row.idx

		if row.unit:
			company_unit = frappe.get_cached_value("Unit", row.unit, "company")
			if company_unit != row.company:
				frappe.throw(
					_("Default Account baris {0}: Unit {1} milik company {2}, bukan {3}.").format(
						row.idx, frappe.bold(row.unit), frappe.bold(company_unit), frappe.bold(row.company)
					),
					title=_("Unit Tidak Sesuai Company"),
				)


def get_default_accounts(company, unit=None):
	"""Default Account Procurement Settings untuk company + unit, satu baris per
	type: baris unit itu, kalau tidak ada baris company tanpa Unit. Baris unit
	lain tidak pernah dipinjam, sama dengan Item Defaults
	(sth/controllers/item_default_unit.py).

	Baris yang akunnya belum diisi dianggap tidak ada. Kalau ikut dikembalikan,
	form SQ/PO/PINV memasang baris pajak tanpa Account Head dan dokumennya tidak
	bisa disimpan walau type itu tidak dipakai."""
	rows = frappe.get_all(
		"Procurement Settings Account",
		filters={"parenttype": "Procurement Settings", "company": company},
		fields=["company", "unit", "account", "type"],
		order_by="idx",
	)
	# dict menjaga urutan type sesuai baris pertamanya, jadi urutan baris taxes
	# dokumen baru tidak bergeser gara-gara baris unit ada di bawah
	per_type = {}
	for row in rows:
		if not row.account or (row.unit and row.unit != unit):
			continue
		# baris unit yang cocok menang atas baris tanpa Unit
		if row.type not in per_type or (row.unit and not per_type[row.type].unit):
			per_type[row.type] = row
	return list(per_type.values())


def get_default_account(company, type, unit=None):
	for row in get_default_accounts(company, unit):
		if row.type == type:
			return row.account
	return None
