"""Isi Pengiriman CPO (Sebelum Retur) dan Qty Retur di Sounding CPO lama.

Tidak didaftarkan di patches.txt. Jalankan manual sesudah migrate:

    bench --site <site> execute sth.patches.isi_qty_retur_sounding_cpo.execute

Default-nya uji coba; tulis dengan --kwargs "{'terapkan': 1}".

Cuma dua field keterangan yang ditulis. Pengiriman, produksi, OER, dan Stock
Entry tidak disentuh, jadi dokumen submitted aman. Qty Retur diisi hanya kalau
pengiriman dokumennya memang kirim - retur dari Timbangan. Dokumen dari masa
returnya masih jadi adjustment, atau yang Timbangan-nya berubah sesudah Get
Data, ditulis retur 0 dan pengiriman apa adanya supaya kolomnya tetap
berjumlah; yang punya Timbangan Return dicetak untuk diperiksa.
"""

import frappe
from frappe.utils import cint, flt

DOCTYPE = "Sounding Stock CPO di BST"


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
		fields=["name", "unit", "tanggal_proses", "pengiriman_cpo", "pengiriman_sebelum_retur", "qty_retur"],
		order_by="tanggal_proses asc, creation asc",
		limit_page_length=0,
	)

	berubah = 0
	for row in dokumen:
		tersimpan = flt(row.pengiriman_cpo)
		hitungan = frappe.new_doc(DOCTYPE)
		hitungan.unit, hitungan.tanggal_proses = row.unit, row.tanggal_proses
		hitungan.set_pengiriman()

		cocok = abs(flt(hitungan.pengiriman_cpo) - tersimpan) < 0.01
		nilai = {
			"pengiriman_sebelum_retur": hitungan.pengiriman_sebelum_retur if cocok else tersimpan,
			"qty_retur": hitungan.qty_retur if cocok else 0,
		}

		if flt(hitungan.qty_retur):
			print("{0} {1} {2}: sebelum retur {3}, retur {4}, pengiriman {5}{6}".format(
				row.name, row.unit, row.tanggal_proses, nilai["pengiriman_sebelum_retur"], nilai["qty_retur"],
				tersimpan, "" if cocok else " | TIDAK COCOK dengan Timbangan (kirim {0}, retur {1})".format(
					hitungan.pengiriman_sebelum_retur, hitungan.qty_retur)))

		if all(flt(row[field], 3) == flt(nilai[field], 3) for field in nilai):
			continue

		berubah += 1
		if terapkan:
			frappe.db.set_value(DOCTYPE, row.name, nilai, update_modified=False)

	if terapkan:
		frappe.db.commit()

	print("{0}: {1} dari {2} dokumen {3}.".format(
		"TERAPKAN" if terapkan else "UJI COBA", berubah, len(dokumen), "diisi" if terapkan else "akan diisi"))
