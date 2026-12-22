# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt, formatdate, getdate

from erpnext.stock.report.stock_balance.stock_balance import StockBalanceReport

# Fieldname di DocType Warehouse yang menghubungkan gudang ke Unit.
# Ganti jika nama field-nya berbeda.
WAREHOUSE_UNIT_FIELD = "unit"

GROUPS = [
	("Saldo Awal", "saldo_awal", "opening_qty", "opening_val"),
	("Masuk", "masuk", "in_qty", "in_val"),
	("Keluar", "keluar", "out_qty", "out_val"),
	("Saldo Akhir", "saldo_akhir", "bal_qty", "bal_val"),
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = get_columns(filters)
	data = get_data(filters)
	return columns, data


def get_columns(filters):
	columns = [
		{"label": _("Periode"), "fieldname": "periode", "fieldtype": "Data", "width": 160},
		{"label": _("Kode Barang"), "fieldname": "kode_barang", "fieldtype": "Data", "width": 130},
		{"label": _("Nama Barang"), "fieldname": "nama_barang", "fieldtype": "Data", "width": 220},
		{"label": _("Kode Kelompok Barang"), "fieldname": "kode_kelompok_barang", "fieldtype": "Data", "width": 150},
		{"label": _("Kelompok Barang"), "fieldname": "kelompok_barang", "fieldtype": "Data", "width": 160},
		{"label": _("Kode Sub Kelompok Barang"), "fieldname": "kode_sub_kelompok_barang", "fieldtype": "Data", "width": 170},
		{"label": _("Sub Kelompok Barang"), "fieldname": "sub_kelompok_barang", "fieldtype": "Data", "width": 170},
		{"label": _("Satuan"), "fieldname": "satuan", "fieldtype": "Data", "width": 80},
	]

	for label, prefix, _qty, _val in GROUPS:
		columns += [
			{
				"label": _("{0} Kuantitas").format(_(label)),
				"fieldname": f"{prefix}_kuantitas",
				"fieldtype": "Float",
				"width": 120,
			},
			{
				"label": _("{0} Harga Satuan").format(_(label)),
				"fieldname": f"{prefix}_harga_satuan",
				"fieldtype": "Currency",
				"width": 150,
			},
			{
				"label": _("{0} Total Rupiah").format(_(label)),
				"fieldname": f"{prefix}_total_rupiah",
				"fieldtype": "Currency",
				"width": 150,
			},
		]

	return columns


# --------------------------------------------------------------------------- #
# Penerjemah filter laporan ini -> filter Stock Balance
# --------------------------------------------------------------------------- #

def build_stock_balance_filters(filters):
	"""
	company          -> company
	periode (FY)     -> from_date = awal fiscal year, to_date = akhir fiscal year
	tanggal_cut_off  -> to_date (harus berada di dalam fiscal year periode)
	kelompok_barang  -> item_group
	gudang           -> warehouse
	unit             -> dipakai untuk menyaring gudang (lihat get_unit_warehouses)
	"""
	if not filters.get("periode"):
		frappe.throw(_("Periode (Fiscal Year) wajib diisi"))

	fy = frappe.db.get_value(
		"Fiscal Year",
		filters.get("periode"),
		["year_start_date", "year_end_date"],
		as_dict=True,
	)
	if not fy:
		frappe.throw(_("Fiscal Year {0} tidak ditemukan").format(filters.get("periode")))

	from_date = getdate(fy.year_start_date)
	to_date = getdate(fy.year_end_date)

	if filters.get("tanggal_cut_off"):
		cut_off = getdate(filters.get("tanggal_cut_off"))
		if cut_off < from_date or cut_off > to_date:
			frappe.throw(
				_("Tanggal Cut Off harus berada di dalam periode {0} ({1} s/d {2})").format(
					filters.get("periode"), formatdate(from_date), formatdate(to_date)
				)
			)
		to_date = cut_off

	sb_filters = frappe._dict(
		company=filters.get("company"),
		from_date=from_date,
		to_date=to_date,
		item_group=filters.get("kelompok_barang"),
		warehouse=filters.get("gudang"),
	)

	periode_label = f"{filters.get('periode')} s/d {formatdate(to_date)}"
	return sb_filters, periode_label


def get_unit_warehouses(filters):
	"""Daftar gudang milik Unit terpilih, atau None jika filter Unit kosong."""
	if not filters.get("unit"):
		return None

	if not frappe.get_meta("Warehouse").has_field(WAREHOUSE_UNIT_FIELD):
		frappe.throw(
			_("Field {0} tidak ada di Warehouse. Ubah WAREHOUSE_UNIT_FIELD di report.").format(
				WAREHOUSE_UNIT_FIELD
			)
		)

	return set(
		frappe.get_all(
			"Warehouse",
			filters={WAREHOUSE_UNIT_FIELD: filters.get("unit")},
			pluck="name",
		)
	)


def get_item_group_map():
	"""name -> Item Group. Sesuaikan jika kode kelompok memakai custom field."""
	return {
		d.name: d
		for d in frappe.get_all(
			"Item Group",
			fields=["name", "item_group_name", "parent_item_group"],
		)
	}


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #

def get_data(filters):
	sb_filters, periode = build_stock_balance_filters(filters)
	unit_warehouses = get_unit_warehouses(filters)

	if unit_warehouses is not None and not unit_warehouses:
		return []

	# StockBalanceReport menghitung nilai per (company, item, gudang),
	# jadi logikanya identik dengan laporan Stock Balance
	_cols, rows = StockBalanceReport(sb_filters).run()

	if unit_warehouses is not None:
		rows = [r for r in rows if r.warehouse in unit_warehouses]

	# --- gabungkan semua gudang menjadi per item ---
	per_item = {}
	for r in rows:
		item = per_item.setdefault(
			r.item_code,
			frappe._dict(
				item_code=r.item_code,
				item_name=r.item_name,
				item_group=r.item_group,
				stock_uom=r.stock_uom,
				opening_qty=0.0, opening_val=0.0,
				in_qty=0.0, in_val=0.0,
				out_qty=0.0, out_val=0.0,
				bal_qty=0.0, bal_val=0.0,
			),
		)
		for key in (
			"opening_qty", "opening_val", "in_qty", "in_val",
			"out_qty", "out_val", "bal_qty", "bal_val",
		):
			item[key] += flt(r.get(key))

	group_map = get_item_group_map()

	data = []
	for item_code in sorted(per_item):
		item = per_item[item_code]

		# sub kelompok = Item Group milik item, kelompok = induknya
		sub = group_map.get(item.item_group)
		kelompok = group_map.get(sub.parent_item_group) if sub else None

		row = {
			"periode": periode,
			"kode_barang": item.item_code,
			"nama_barang": item.item_name,
			"kode_kelompok_barang": kelompok.name if kelompok else "",
			"kelompok_barang": kelompok.item_group_name if kelompok else "",
			"kode_sub_kelompok_barang": sub.name if sub else "",
			"sub_kelompok_barang": sub.item_group_name if sub else "",
			"satuan": item.stock_uom,
		}

		for _label, prefix, qty_key, val_key in GROUPS:
			qty = flt(item[qty_key])
			val = flt(item[val_key])
			row[f"{prefix}_kuantitas"] = qty
			# harga satuan = rata-rata tertimbang (total rupiah / kuantitas)
			row[f"{prefix}_harga_satuan"] = flt(val / qty) if qty else 0
			row[f"{prefix}_total_rupiah"] = val

		data.append(row)

	return data