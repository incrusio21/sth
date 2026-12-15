"""Pindahkan retur dari Pengiriman ke Stock Awal di Sounding CPO dan Palm Kernel.

Tidak didaftarkan di patches.txt. Jalankan manual sesudah migrate:

    bench --site <site> execute sth.patches.hitung_retur_sounding.execute

Default-nya uji coba, mulai 1 Desember 2026. Tulis dengan

    --kwargs "{'terapkan': 1}"

Bisa ditambah 'sejak' dan 'unit'. Yang ditulis cuma Qty Retur, Stock Awal, dan
Pengiriman. Produksi, OER/KER, dan Stock Entry tidak disentuh: retur yang dulu
memotong pengiriman (atau produksi, di Palm Kernel lama) sekarang menambah stock
awal, dan hasilnya sama.

Karena itu sebuah dokumen hanya ditulis kalau produksinya memang stock akhir +
Timbangan keluar - Timbangan Return - saldo awal. Yang tidak cocok dibiarkan
dan dicetak: Timbangan-nya berubah sesudah Get Data, atau returnya
masih tercatat sebagai adjustment. Itu pekerjaan Get Data / Hitung Ulang.
"""

import frappe
from frappe.utils import cint, flt

SEJAK = "2026-12-01"
TOLERANSI = 0.02

# doctype: (field pengiriman, field stock akhir, field produksi)
FIELD = {
	"Sounding Stock CPO di BST": ("pengiriman_cpo", "stock_bst", "produksi_cpo"),
	"Sounding Stock Palm Kernel di Bunker Kernel": ("pengiriman", "stock_akhir", "produksi"),
}


def execute(terapkan=0, sejak=SEJAK, unit=None):
	terapkan = cint(terapkan)

	for doctype in FIELD:
		print("== {0} sejak {1}".format(doctype, sejak))
		berubah, jumlah = kerjakan(doctype, terapkan, sejak, unit)
		print("{0}: {1} dari {2} dokumen {3}.".format(
			"TERAPKAN" if terapkan else "UJI COBA", berubah, jumlah, "diisi" if terapkan else "akan diisi"))

	if terapkan:
		frappe.db.commit()


def kerjakan(doctype, terapkan, sejak, unit):
	kirim, akhir, produksi = FIELD[doctype]
	filters = {"docstatus": ("<", 2), "tanggal_proses": (">=", sejak)}
	if unit:
		filters["unit"] = unit

	dokumen = frappe.get_all(
		doctype,
		filters=filters,
		fields=["name", "unit", "tanggal_proses", "stock_awal_sebelum_adjustment", "adjustment",
			"qty_retur", "stock_awal", kirim, akhir, produksi],
		order_by="tanggal_proses asc, creation asc",
		limit_page_length=0,
	)

	berubah = 0
	for row in dokumen:
		hitungan = frappe.new_doc(doctype)
		hitungan.unit, hitungan.tanggal_proses = row.unit, row.tanggal_proses
		hitungan.set_pengiriman()

		retur = flt(hitungan.qty_retur)
		# Tanpa retur stock awalnya tidak bergeser. Dokumen Juli juga belum punya
		# pecahan adjustment, jadi saldo di bawah ini nol untuk mereka.
		if not (retur or flt(row.qty_retur)):
			continue

		saldo = flt(row.stock_awal_sebelum_adjustment) + flt(row.adjustment)
		nilai = {"qty_retur": retur, "stock_awal": saldo + retur, kirim: flt(hitungan.get(kirim))}
		selisih = flt(row[akhir]) + nilai[kirim] - nilai["stock_awal"] - flt(row[produksi])

		if abs(selisih) >= TOLERANSI:
			print("  {0} {1} {2}: DILEWATI, retur {3}, produksi tidak cocok (selisih {4})".format(
				row.name, row.unit, row.tanggal_proses, retur, flt(selisih, 2)))
			continue

		if all(flt(row[field], 3) == flt(nilai[field], 3) for field in nilai):
			continue

		berubah += 1
		print("  {0} {1} {2}: ".format(row.name, row.unit, row.tanggal_proses) + ", ".join(
			"{0} {1} -> {2}".format(field, flt(row[field], 2), flt(nilai[field], 2)) for field in nilai))
		if terapkan:
			frappe.db.set_value(doctype, row.name, nilai, update_modified=False)

	return berubah, len(dokumen)
