"""Hitung ulang Sounding CPO dan Palm Kernel mulai 1 Desember 2026.

Tidak didaftarkan di patches.txt. Jalankan manual sesudah migrate:

    bench --site <site> execute sth.patches.hitung_ulang_sounding_desember.execute

Default-nya uji coba: seluruhnya dikerjakan sungguhan di satu transaksi, angka
yang bergeser dicetak, lalu di-rollback. Tulis dengan

    --kwargs "{'terapkan': 1}"

Satu doctype atau satu unit saja: 'doctype' dan 'unit' di kwargs yang sama.

Yang dikerjakan sama dengan tombol Hitung Ulang (hitung_ulang_rekap): rekap tiap
dokumen dibaca ulang urut tanggal proses, dan Stock Entry dokumen submitted yang
tidak lagi cocok dibuat ulang. Kolom Sebelum Retur dan Qty Retur ikut terisi.
Dokumen sebelum Desember beserta Stock Entry-nya tidak disentuh. Tidak ada batas
akhir: stock awal tiap dokumen dibentuk dokumen sebelumnya, jadi kalau dijalankan
sesudah Desember, dokumen Januari dan seterusnya memang harus ikut.

Beda dengan hitung_ulang_rekap_sounding yang commit per dokumen: di sini semua
atau tidak sama sekali. Larangan stok minus dimatikan di dalam transaksi ini saja
dan dikembalikan sebelum commit. Dibatalkan kalau saldo gudangnya jadi minus, atau
lebih minus dari semula.
"""

import frappe
from frappe.utils import cint, flt

from sth.mill.doctype.sounding_stock_cpo_di_bst.sounding_stock_cpo_di_bst import get_warehouse_bst
from sth.mill.doctype.sounding_stock_palm_kernel_di_bunker_kernel.sounding_stock_palm_kernel_di_bunker_kernel import (
	get_warehouse_palm,
)
from sth.mill.rekap_sounding import REKAP_SOUNDING, hitung_ulang_rekap
from sth.mill.utils import set_allow_negative_stock
from sth.patches.hitung_ulang_rekap_sounding import laporkan_antrian_repost, unit_dikerjakan

SEJAK = "2026-12-01"
GUDANG = {
	"Sounding Stock CPO di BST": get_warehouse_bst,
	"Sounding Stock Palm Kernel di Bunker Kernel": get_warehouse_palm,
}
STATUS = {0: "draft", 1: "submit"}


def execute(terapkan=0, doctype=None, unit=None):
	terapkan = cint(terapkan)
	print("== {0} | sejak {1}".format("TERAPKAN" if terapkan else "UJI COBA (rollback di akhir)", SEJAK))

	asal = cint(frappe.db.get_single_value("Stock Settings", "allow_negative_stock"))

	try:
		set_allow_negative_stock(1)

		for nama in [doctype] if doctype else list(REKAP_SOUNDING):
			for unit_ini in unit_dikerjakan(nama, SEJAK, unit):
				kerjakan(nama, unit_ini)

		set_allow_negative_stock(asal)
	except Exception:
		frappe.db.rollback()
		buang_cache_stock_settings()
		print("\nGAGAL, semua perubahan di-rollback.")
		raise

	if terapkan:
		frappe.db.commit()
		print("\nSelesai dan di-commit.")
		laporkan_antrian_repost()
	else:
		frappe.db.rollback()
		buang_cache_stock_settings()
		print("\nUji coba selesai, semua perubahan di-rollback. Tulis dengan --kwargs \"{'terapkan': 1}\".")


def kerjakan(doctype, unit):
	cfg = REKAP_SOUNDING[doctype]
	sebelum = baca_angka(doctype, unit, cfg)
	minimum_sebelum = saldo_minimum(doctype, unit, cfg)

	hasil = hitung_ulang_rekap(doctype, unit, SEJAK, izinkan_minus=False, commit=False)

	print("\n{0} | {1}: {2} dokumen, {3} angka berubah, {4} Stock Entry dibuat ulang".format(
		doctype, unit, hasil.dokumen, hasil.angka, hasil.ste))

	for name, baru in baca_angka(doctype, unit, cfg).items():
		cetak_perubahan(name, sebelum[name], baru, cfg)

	minimum = saldo_minimum(doctype, unit, cfg)
	print("  Saldo minimum sejak {0}: {1} -> {2}".format(SEJAK, angka(minimum_sebelum), angka(minimum)))
	if minimum < -0.01 and minimum < minimum_sebelum - 0.01:
		frappe.throw("Saldo {0} unit {1} jadi minus ({2}) sesudah dihitung ulang.".format(
			cfg["tipe_barang"], unit, angka(minimum)))


def baca_angka(doctype, unit, cfg):
	return {
		row.name: row
		for row in frappe.get_all(
			doctype,
			filters={"unit": unit, "docstatus": ("<", 2), "tanggal_proses": (">=", SEJAK)},
			fields=["name", "tanggal_proses", "docstatus", *cfg["turunan"]],
			order_by="tanggal_proses asc, creation asc",
			limit_page_length=0,
		)
	}


def cetak_perubahan(name, lama, baru, cfg):
	berubah = [field for field in cfg["turunan"] if abs(flt(lama[field]) - flt(baru[field])) >= 0.005]
	minus = flt(baru[cfg["produksi"]]) < 0

	if not (berubah or minus):
		return

	print("  {0} {1} {2}{3}".format(name, baru.tanggal_proses, STATUS[baru.docstatus],
		" | PRODUKSI MINUS {0}".format(angka(baru[cfg["produksi"]])) if minus else ""))
	for field in berubah:
		print("      {0}: {1} -> {2}".format(field, angka(lama[field]), angka(baru[field])))


def saldo_minimum(doctype, unit, cfg):
	hasil = frappe.db.sql("""
		select min(qty_after_transaction) from `tabStock Ledger Entry`
		where item_code = %s and warehouse = %s and is_cancelled = 0 and posting_date >= %s
	""", (frappe.db.get_value("Item", {"tipe_barang": cfg["tipe_barang"]}), GUDANG[doctype](unit), SEJAK))

	return flt(hasil[0][0]) if hasil else 0


def buang_cache_stock_settings():
	"""Sesudah rollback nilai di database sudah kembali; cache-nya yang dibuang."""
	frappe.clear_document_cache("Stock Settings", "Stock Settings")
	value_cache = getattr(frappe.db, "value_cache", None)
	if value_cache:
		value_cache.pop("Stock Settings", None)


def angka(nilai):
	return "{:,.2f}".format(flt(nilai))
