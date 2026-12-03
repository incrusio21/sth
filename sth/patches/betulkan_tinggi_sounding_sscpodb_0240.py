"""Betulkan bacaan tinggi ketiga SSCPODB-0240 yang salah ketik, tanpa lewat form.

Tidak didaftarkan di patches.txt. Jalankan manual sebelum
selesaikan_sounding_cpo_tprm_november:

    bench --site <site> execute sth.patches.betulkan_tinggi_sounding_sscpodb_0240.execute

Default-nya uji coba (dicetak lalu di-rollback); tulis dengan
--kwargs "{'terapkan': 1}".

SSCPODB-0240 (TPRM, tanggal proses 22 November) bacaan tingginya 2.259 / 2.259 /
22.559. Rata-ratanya jadi 9.025,67 dan tonase BST-nya 1.957.415 kg — produksi
sehari 1,44 juta kg. Bacaan ketiga itu salah ketik 2.259: 22 November pabrik
tidak mengolah dan tidak ada pengiriman, sounding 21 November (SSCPODB-0239)
terbaca 2.259 di ketiga titik dengan suhu dan berat jenis yang sama, dan LHP
mencatat stok 22 November tetap 513.022 kg.

Rantai yang di form dijalankan JS — rata-rata tinggi, volume dari tabel ukuran
BST 01, lalu tonase = volume × berat jenis — dikerjakan ulang di sini dengan
get_ukuran_sounding yang sama, lalu dokumennya disimpan supaya validate
menghitung stock BST dan produksinya.

Berhenti kalau dokumennya sudah bukan draft atau bacaannya sudah bukan 22.559,
supaya patch ini tidak menimpa bacaan yang sudah dibetulkan orang di form.
"""

import frappe
from frappe.utils import cint, flt

from sth.mill.doctype.sounding_stock_cpo_di_bst.sounding_stock_cpo_di_bst import get_ukuran_sounding

DOCTYPE = "Sounding Stock CPO di BST"
NAMA = "SSCPODB-0240"
FIELD = "uhst3"
SALAH = 22559
BENAR = 2259


def execute(terapkan=0):
	terapkan = cint(terapkan)
	doc = frappe.get_doc(DOCTYPE, NAMA)

	if doc.docstatus != 0:
		frappe.throw("{0} sudah bukan draft (docstatus {1}).".format(NAMA, doc.docstatus))
	if flt(doc.get(FIELD)) != SALAH:
		frappe.throw("{0}.{1} sekarang {2}, bukan {3} — sudah dibetulkan? Tidak ada yang diubah.".format(
			NAMA, FIELD, doc.get(FIELD), SALAH))

	cetak("Sebelum", doc)

	doc.set(FIELD, BENAR)
	doc.ukuran_hasil_sounding = (flt(doc.uhst1) + flt(doc.uhst2) + flt(doc.uhst3)) / 3
	doc.ukuran_hasil_sounding_kg = flt(get_ukuran_sounding(doc.ukuran_hasil_sounding, "BST 01", doc.pabrik or ""))
	doc.tonase_sebenarnya = flt(doc.ukuran_hasil_sounding_kg) * flt(doc.berat_jenis_suhu)

	if not doc.ukuran_hasil_sounding_kg:
		frappe.throw("Volume tinggi {0} tidak ditemukan di Ukuran Sounding BST 01 pabrik {1}.".format(
			doc.ukuran_hasil_sounding, doc.pabrik))

	doc.add_comment("Comment", "Bacaan tinggi ketiga dibetulkan dari {0} ke {1} lewat patch "
		"betulkan_tinggi_sounding_sscpodb_0240 (salah ketik).".format(SALAH, BENAR))
	doc.save()

	cetak("Sesudah", doc)

	if terapkan:
		frappe.db.commit()
		print("Di-commit.")
	else:
		frappe.db.rollback()
		print("Uji coba, di-rollback. Tulis dengan --kwargs \"{'terapkan': 1}\".")


def cetak(label, doc):
	print("{0}: tinggi {1} / {2} / {3}, rata {4}, volume {5}, berat jenis {6}, tonase {7}, stock BST {8}, produksi {9}".format(
		label, doc.uhst1, doc.uhst2, doc.uhst3, flt(doc.ukuran_hasil_sounding, 2), doc.ukuran_hasil_sounding_kg,
		doc.berat_jenis_suhu, flt(doc.tonase_sebenarnya, 2), flt(doc.stock_bst, 2), flt(doc.produksi_cpo, 2)))
