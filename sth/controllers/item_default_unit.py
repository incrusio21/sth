"""Item Defaults per company + unit.

Satu company boleh punya beberapa baris Item Defaults, satu per unit, ditambah
paling banyak satu baris tanpa Unit sebagai default umum company itu. Dokumen
yang ber-Unit mengambil baris unitnya; kalau unit itu tidak punya baris, jatuh ke
baris tanpa Unit. Baris unit lain tidak pernah dipinjam: gudang atau akun unit
lain yang terisi diam-diam kelihatan wajar padahal salah unit.

ERPNext membaca Item Defaults lewat get_item_defaults(item_code, company) yang
tidak kenal unit, dan dengan beberapa baris satu company yang menang baris
terakhir. install() menggantinya dengan versi yang memilih baris lewat
pilih_baris(), dengan unit diambil dari konteks yang dipasang pembungkus
get_item_details (Unit dokumennya). Pemanggil yang tidak memasang konteks
mendapat baris tanpa Unit.

Income account pengecualian: kalau baris terpilih tidak mengisinya, diambil dari
baris company tanpa Unit, kalau tidak ada dari baris pertama company itu.
"""

import copy
import json
import sys
from contextlib import contextmanager

import frappe
from frappe import _

FLAG_UNIT = "item_default_unit"


def pilih_baris(rows, company, unit=None):
	"""Baris Item Defaults untuk company + unit: yang unitnya cocok, kalau tidak
	ada baris tanpa Unit, kalau tidak ada juga None."""
	baris_company = [row for row in rows if row.get("company") == company]
	if unit:
		for row in baris_company:
			if row.get("unit") == unit:
				return row
	for row in baris_company:
		if not row.get("unit"):
			return row
	return None


def pilih_income_account(rows, company, row=None):
	"""Income account tidak ikut aturan unit di atas: kalau baris terpilih tidak
	mengisinya, ambil dari baris company tanpa Unit, kalau tidak ada dari baris
	pertama company itu (urutan tabel) yang mengisinya."""
	if row and row.get("income_account"):
		return row.get("income_account")
	baris_company = [r for r in rows if r.get("company") == company]
	for r in baris_company:
		if not r.get("unit") and r.get("income_account"):
			return r.get("income_account")
	for r in baris_company:
		if r.get("income_account"):
			return r.get("income_account")
	return None


def get_item_default(item_code, company, unit=None):
	"""Baris Item Defaults item untuk company + unit sebagai dict, income account
	dilengkapi lewat pilih_income_account. Tanpa baris yang cocok dict-nya tidak
	punya key name, paling banyak hanya income_account. Dipakai kode sth yang
	dulu membaca item_defaults sendiri."""
	if not item_code or not company:
		return frappe._dict()
	item = frappe.get_cached_doc("Item", item_code)
	rows = item.get("item_defaults") or []
	row = pilih_baris(rows, company, unit)
	out = frappe._dict(row.as_dict()) if row else frappe._dict()
	income_account = pilih_income_account(rows, company, row)
	if income_account:
		out.income_account = income_account
	return out


def get_item_defaults(item_code, company, unit=None):
	"""Pengganti erpnext.stock.doctype.item.item.get_item_defaults."""
	if unit is None:
		unit = frappe.flags.get(FLAG_UNIT)

	item = frappe.get_cached_doc("Item", item_code)
	out = item.as_dict()

	row = pilih_baris(item.item_defaults, company, unit)
	if row:
		baris = copy.deepcopy(row.as_dict())
		baris.pop("name")
		out.update(baris)

	income_account = pilih_income_account(item.item_defaults, company, row)
	if income_account:
		out["income_account"] = income_account
	return out


@contextmanager
def konteks_unit(unit):
	"""Selama blok ini get_item_defaults tanpa argumen unit memakai unit ini."""
	sebelumnya = frappe.flags.get(FLAG_UNIT)
	frappe.flags[FLAG_UNIT] = unit or None
	try:
		yield
	finally:
		frappe.flags[FLAG_UNIT] = sebelumnya


def unit_dari(*sumber):
	"""Unit dari args/doc get_item_details, yang bisa berupa JSON string, dict,
	atau Document."""
	for data in sumber:
		if not data:
			continue
		if isinstance(data, str):
			try:
				data = json.loads(data)
			except ValueError:
				continue
		if hasattr(data, "get") and data.get("unit"):
			return data.get("unit")
	return None


def validate_baris_item_defaults(rows):
	"""Company + unit tidak boleh kembar (baris tanpa Unit paling banyak satu
	per company), dan Unit harus milik company barisnya."""
	terlihat = {}
	for row in rows:
		kunci = (row.company, row.get("unit") or "")
		if kunci in terlihat:
			if row.get("unit"):
				pesan = _("Baris {0} dan {1} Item Defaults sama-sama untuk company {2} unit {3}.")
			else:
				pesan = _("Baris {0} dan {1} Item Defaults sama-sama untuk company {2} tanpa Unit.")
			frappe.throw(
				pesan.format(terlihat[kunci], row.idx, frappe.bold(row.company), frappe.bold(row.get("unit"))),
				title=_("Item Defaults Kembar"),
			)
		terlihat[kunci] = row.idx

		if row.get("unit"):
			company_unit = frappe.get_cached_value("Unit", row.unit, "company")
			if company_unit != row.company:
				frappe.throw(
					_("Baris {0} Item Defaults: Unit {1} milik company {2}, bukan {3}.").format(
						row.idx, frappe.bold(row.unit), frappe.bold(company_unit), frappe.bold(row.company)
					),
					title=_("Unit Tidak Sesuai Company"),
				)


def _ganti_di_semua_modul(asli, pengganti):
	for modul in list(sys.modules.values()):
		for nama in ("get_item_defaults", "get_item_details"):
			if getattr(modul, nama, None) is asli:
				setattr(modul, nama, pengganti)


def install():
	"""Pasang pengganti get_item_defaults dan pembungkus get_item_details di
	semua modul yang sudah mengimpornya. Modul yang diimpor belakangan
	mengambil nama itu dari modul asalnya, yang sudah diganti di sini."""
	from erpnext.stock import get_item_details as modul_details
	from erpnext.stock.doctype.item import item as modul_item

	if getattr(modul_details.get_item_details, "_sth_unit", False):
		return

	_ganti_di_semua_modul(modul_item.get_item_defaults, get_item_defaults)

	get_item_details_asli = modul_details.get_item_details

	@frappe.whitelist()
	def get_item_details(args, doc=None, for_validate=False, overwrite_warehouse=True):
		with konteks_unit(unit_dari(args, doc)):
			return get_item_details_asli(args, doc, for_validate, overwrite_warehouse)

	get_item_details._sth_unit = True
	get_item_details.__doc__ = get_item_details_asli.__doc__
	_ganti_di_semua_modul(get_item_details_asli, get_item_details)
