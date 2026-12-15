"""Isi Pengiriman (Sebelum Retur) dan Qty Retur di Sounding Palm Kernel lama.

Tidak didaftarkan di patches.txt. Jalankan manual sesudah migrate:

    bench --site <site> execute sth.patches.isi_qty_retur_sounding_pk.execute

Default-nya uji coba; tulis dengan --kwargs "{'terapkan': 1}".

Beda dengan CPO: dulu field Pengiriman di Palm Kernel masih kotor dan returnya
dikurangkan langsung dari produksi. Jadi retur yang benar-benar dipakai sebuah
dokumen dibaca dari angkanya sendiri: stock akhir - stock awal + pengiriman -
produksi. Kalau sama dengan Timbangan Return hari itu, Pengiriman dijadikan
bersih. Selain itu Pengiriman dibiarkan dan returnya ditulis 0; yang punya
selisih atau Timbangan Return dicetak untuk diperiksa. Produksi, KER, dan Stock
Entry tidak disentuh.
"""

import frappe
from frappe.utils import cint, flt

from sth.mill.utils import get_qty_retur_timbangan

DOCTYPE = "Sounding Stock Palm Kernel di Bunker Kernel"
FIELD = ("pengiriman_sebelum_retur", "qty_retur", "pengiriman")
TOLERANSI = 0.01


def execute(terapkan=0, sejak=None, unit=None):
	terapkan = cint(terapkan)
	filters = {"docstatus": ("<", 2)}
	if sejak:
		filters["tanggal_proses"] = (">=", sejak)
	if unit:
		filters["unit"] = unit

	dokumen = frappe.get_all(
		DOCTYPE,
		filters=filters,
		fields=["name", "unit", "tanggal_proses", "stock_awal", "stock_akhir", "produksi", *FIELD],
		order_by="tanggal_proses asc, creation asc",
		limit_page_length=0,
	)

	berubah = 0
	for row in dokumen:
		# Sudah berpola baru: dihitung kode baru atau sudah dilewati patch ini.
		if flt(row.qty_retur) and abs(
			flt(row.pengiriman_sebelum_retur) - flt(row.qty_retur) - flt(row.pengiriman)) < TOLERANSI:
			continue

		retur = get_qty_retur_timbangan("Palm Kernel", row.unit, row.tanggal_proses)
		terpakai = flt(row.stock_akhir) - flt(row.stock_awal) + flt(row.pengiriman) - flt(row.produksi)
		cocok = abs(terpakai - retur) < TOLERANSI

		nilai = {
			"pengiriman_sebelum_retur": flt(row.pengiriman),
			"qty_retur": retur if cocok else 0,
			"pengiriman": flt(row.pengiriman) - (retur if cocok else 0),
		}

		if retur or not cocok:
			print("{0} {1} {2}: sebelum retur {3}, retur {4}, pengiriman {5}{6}".format(
				row.name, row.unit, row.tanggal_proses, *(nilai[field] for field in FIELD),
				"" if cocok else " | TIDAK COCOK: Timbangan Return {0}, terpakai di produksi {1}".format(
					retur, flt(terpakai, 2))))

		if all(flt(row[field], 3) == flt(nilai[field], 3) for field in FIELD):
			continue

		berubah += 1
		if terapkan:
			frappe.db.set_value(DOCTYPE, row.name, nilai, update_modified=False)

	if terapkan:
		frappe.db.commit()

	print("{0}: {1} dari {2} dokumen {3}.".format(
		"TERAPKAN" if terapkan else "UJI COBA", berubah, len(dokumen), "diisi" if terapkan else "akan diisi"))
