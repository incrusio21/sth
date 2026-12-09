"""Buang stok CPO sementara TPRM lalu submit sounding 20-30 November berurutan.

Tidak didaftarkan di patches.txt. Jalankan manual:

    bench --site <site> execute sth.patches.selesaikan_sounding_cpo_tprm_november.execute

Default-nya uji coba: seluruh pekerjaan dikerjakan sungguhan di dalam satu
transaksi, angkanya dicetak, lalu di-rollback. Tulis dengan

    --kwargs "{'terapkan': 1}"

Latar belakangnya: sounding CPO TPRM sejak tanggal proses 20 November belum ada
yang disubmit, jadi produksi CPO selama itu belum masuk Stock Ledger sementara
Delivery Note-nya terus mengurangi stok. Supaya DN bertanggal mundur tetap bisa
disubmit, dibuat tiga Material Receipt sementara (18.000 kg tanggal 20 Nov,
50.000 dan 300.000 kg tanggal 27 Nov) yang rencananya dicancel begitu stok tidak
minus lagi.

Urutannya tidak bisa dipisah jadi "submit sounding dulu, cancel STE nanti".
get_adjustment_stock membaca semua Stock Entry manual di gudang BST sebagai
adjustment, jadi selama STE sementara masih ada, sounding hari berikutnya
menganggapnya CPO sungguhan dan produksinya kurang sebesar itu — sounding 28
November malah jadi minus ratusan ton dan tidak bisa disubmit. Sebaliknya STE
sementara juga tidak bisa dicancel duluan: tanpa produksi 20-30 November saldo
gudang minus, dan ERPNext menolak pembatalannya.

Jadi keduanya dikerjakan di satu transaksi dengan larangan stok minus dimatikan
selama transaksi itu saja: STE sementara dicancel, lalu sounding disubmit urut
tanggal proses — tiap dokumen membaca ulang rekapnya (Get Data) dulu, karena
angka draft-nya dihitung waktu STE sementara masih ada. Setelan stok minus
ditulis di transaksi yang sama dan dikembalikan sebelum commit, jadi request
lain tidak pernah melihatnya menyala, dan kalau ada yang gagal semuanya
di-rollback bersama.

Berhenti (dan rollback) kalau:
- salah satu STE sementara bukan Material Receipt CPO ke gudang BST unit ini,
  atau menunjuk dokumen lain;
- ada dua draft di tanggal proses yang sama;
- sesudah Get Data sebuah sounding tidak wajar: produksi minus (kecuali susut
  sampai BATAS_TANPA_OLAH kg di hari tanpa olah, yang memang boleh disubmit),
  OER netto 1 di atas BATAS_OER, atau hari tanpa olah dengan produksi lebih
  dari BATAS_TANPA_OLAH kg — tanda hasil sounding salah input;

Jalankan betulkan_tinggi_sounding_sscpodb_0240 lebih dulu: bacaan tinggi
SSCPODB-0240 yang salah ketik akan menghentikan skrip ini di 22 November.
- sesudah semuanya, ada saldo Stock Ledger CPO gudang ini yang minus.
"""

import frappe
from frappe.utils import cint, flt, getdate

from sth.mill.doctype.sounding_stock_cpo_di_bst.sounding_stock_cpo_di_bst import (
	BATAS_SUSUT_TANPA_OLAH,
	get_warehouse_bst,
	susut_tanpa_olah,
)
from sth.mill.utils import set_allow_negative_stock

DOCTYPE = "Sounding Stock CPO di BST"
UNIT = "TPRM"
SEJAK = "2026-11-20"
SAMPAI = "2026-11-30"
STE_SEMENTARA = (
	"MAT-STE-2026-08170",  # +18.000, 20 Nov
	"MAT-STE-2026-07783",  # +50.000, 27 Nov
	"MAT-STE-2026-07786",  # +300.000, 27 Nov
)

# OER netto 1 harian TPRM berkisar 16-19%. Di atas 30% hampir pasti sounding-nya
# salah input, seperti SSCPODB-0240 yang stok BST-nya 1.957.415 kg.
BATAS_OER = 30
# Hari tanpa olah mestinya produksinya sekitar nol; selisih ukur tangki biasanya
# puluhan kilo. Sama dengan batas susut yang boleh disubmit controller-nya.
BATAS_TANPA_OLAH = BATAS_SUSUT_TANPA_OLAH


def execute(terapkan=0, unit=UNIT, sejak=SEJAK, sampai=SAMPAI, ste_sementara=STE_SEMENTARA, hapus_ste=1):
	terapkan = cint(terapkan)
	sejak, sampai = getdate(sejak), getdate(sampai)

	item_code = frappe.db.get_value("Item", {"tipe_barang": "CPO"})
	gudang = get_warehouse_bst(unit)
	if not (item_code and gudang):
		frappe.throw("Item CPO atau gudang BST unit {0} tidak ditemukan.".format(unit))

	print("== {0} | unit {1} | gudang {2} | {3} s/d {4}".format(
		"TERAPKAN" if terapkan else "UJI COBA (rollback di akhir)", unit, gudang, sejak, sampai))

	ste_dibatalkan = periksa_ste_sementara(ste_sementara, item_code, gudang)
	dokumen = ambil_draft(unit, sejak, sampai)

	print("Saldo minimum sejak {0} sebelum dikerjakan: {1}".format(
		sejak, format_kg(saldo_minimum(item_code, gudang, sejak))))

	asal = cint(frappe.db.get_single_value("Stock Settings", "allow_negative_stock"))

	try:
		# Tidak di-commit: cuma berlaku untuk koneksi ini sampai transaksinya
		# selesai.
		set_allow_negative_stock(1)

		for name in ste_dibatalkan:
			ste = frappe.get_doc("Stock Entry", name)
			ste.cancel()
			if cint(hapus_ste):
				ste.delete()
			print("STE sementara {0} dibatalkan{1}.".format(name, " dan dihapus" if cint(hapus_ste) else ""))

		print("")
		print("{:<14} {:<11} {:>12} {:>9} {:>10} {:>12} {:>12} {:>11} {:>7}".format(
			"Dokumen", "Tgl proses", "Stock awal", "Adjust", "Kirim", "Stock BST", "Produksi", "TBS olah", "OER 1"))

		for row in dokumen:
			doc = frappe.get_doc(DOCTYPE, row.name)
			doc.get_data()
			cetak_baris(doc)
			periksa_kewajaran(doc)
			doc.submit()

		print("")
		cocokkan_saldo_harian(dokumen, item_code, gudang)

		minimum = saldo_minimum(item_code, gudang, sejak)
		print("Saldo minimum sejak {0} sesudah dikerjakan: {1}".format(sejak, format_kg(minimum)))
		if minimum is not None and minimum < 0:
			frappe.throw("Masih ada saldo CPO minus ({0}) sesudah semua sounding disubmit.".format(format_kg(minimum)))

		set_allow_negative_stock(asal)

	except Exception:
		frappe.db.rollback()
		set_allow_negative_stock_cache_saja()
		print("\nGAGAL — semua perubahan di-rollback.")
		raise

	if terapkan:
		frappe.db.commit()
		print("\nSelesai dan di-commit.")
	else:
		frappe.db.rollback()
		set_allow_negative_stock_cache_saja()
		print("\nUji coba selesai, semua perubahan di-rollback. Jalankan dengan --kwargs \"{'terapkan': 1}\" untuk menulis.")


def periksa_ste_sementara(names, item_code, gudang):
	"""Kembalikan STE yang masih perlu dibatalkan; yang sudah batal dilewati."""
	perlu = []
	for name in names:
		if not frappe.db.exists("Stock Entry", name):
			print("STE {0} sudah tidak ada, dilewati.".format(name))
			continue

		ste = frappe.get_doc("Stock Entry", name)
		if ste.docstatus == 2:
			print("STE {0} sudah dibatalkan, dilewati.".format(name))
			continue
		if ste.docstatus != 1:
			frappe.throw("STE {0} masih draft, bukan stok sementara yang sudah masuk ledger.".format(name))

		salah = []
		if ste.purpose != "Material Receipt":
			salah.append("purpose {0}".format(ste.purpose))
		if ste.get("references") or ste.get("reference_doctype"):
			salah.append("menunjuk {0} {1}".format(ste.reference_doctype, ste.references))
		for item in ste.items:
			if item.item_code != item_code or item.t_warehouse != gudang or item.s_warehouse:
				salah.append("baris {0} {1} ke {2}".format(item.idx, item.item_code, item.t_warehouse))

		if salah:
			frappe.throw("STE {0} bukan stok CPO sementara: {1}.".format(name, "; ".join(salah)))

		qty = sum(flt(item.qty) for item in ste.items)
		print("STE sementara {0}: {1} tanggal {2}.".format(name, format_kg(qty), ste.posting_date))
		perlu.append(name)

	return perlu


def ambil_draft(unit, sejak, sampai):
	submitted = frappe.get_all(DOCTYPE, filters={
		"unit": unit, "docstatus": 1, "tanggal_proses": ("between", [sejak, sampai]),
	}, pluck="name")
	if submitted:
		print("Sudah submitted di rentang ini (dibiarkan, ikut dihitung ulang otomatis): {0}".format(
			", ".join(submitted)))

	dokumen = frappe.get_all(DOCTYPE, filters={
		"unit": unit, "docstatus": 0, "tanggal_proses": ("between", [sejak, sampai]),
	}, fields=["name", "tanggal_proses"], order_by="tanggal_proses asc, creation asc")

	tanggal = [getdate(row.tanggal_proses) for row in dokumen]
	dobel = sorted({t for t in tanggal if tanggal.count(t) > 1})
	if dobel:
		frappe.throw("Ada lebih dari satu draft di tanggal proses: {0}. Hapus yang tidak dipakai dulu.".format(
			", ".join(str(t) for t in dobel)))

	print("Draft yang akan disubmit: {0}".format(
		", ".join("{0} ({1})".format(row.name, row.tanggal_proses) for row in dokumen) or "-"))

	return dokumen


def periksa_kewajaran(doc):
	produksi = flt(doc.produksi_cpo)
	masalah = None

	if produksi < 0 and not susut_tanpa_olah(doc):
		masalah = "produksi CPO minus {0}".format(format_kg(produksi))
	elif flt(doc.tbs_olah) and flt(doc.oer_netto_1) > BATAS_OER:
		masalah = "OER netto 1 {0:.2f}% di atas {1}%".format(flt(doc.oer_netto_1), BATAS_OER)
	elif not flt(doc.tbs_olah) and abs(produksi) > BATAS_TANPA_OLAH:
		masalah = "tidak ada olah tapi produksi {0}".format(format_kg(produksi))

	if masalah:
		frappe.throw("{0} (tanggal proses {1}): {2}. Stock awal {3}, adjustment {4}, pengiriman {5}, "
			"stock BST {6}. Betulkan dokumennya dulu.".format(
				doc.name, doc.tanggal_proses, masalah, format_kg(doc.stock_awal), format_kg(doc.adjustment),
				format_kg(doc.pengiriman_cpo), format_kg(doc.stock_bst)))


def cocokkan_saldo_harian(dokumen, item_code, gudang):
	"""Saldo ledger akhir tiap tanggal proses dibanding stock BST hasil sounding.

	Mestinya sama, karena produksi sounding diposting 23:59:59 dan menutup selisih
	hari itu. Yang bisa membuatnya beda cuma koreksi manual atau retur di tanggal
	yang sama, yang dibaca sounding sebagai adjustment hari berikutnya.
	"""
	print("Saldo ledger akhir hari vs stock BST:")
	for row in dokumen:
		stock_bst = flt(frappe.db.get_value(DOCTYPE, row.name, "stock_bst"))
		saldo = frappe.db.sql("""
			select qty_after_transaction from `tabStock Ledger Entry`
			where item_code = %s and warehouse = %s and is_cancelled = 0 and posting_date <= %s
			order by posting_date desc, posting_time desc, creation desc
			limit 1
		""", (item_code, gudang, row.tanggal_proses))
		saldo = flt(saldo[0][0]) if saldo else 0
		print("  {0} {1}: ledger {2}, sounding {3}, selisih {4}".format(
			row.tanggal_proses, row.name, format_kg(saldo), format_kg(stock_bst), format_kg(saldo - stock_bst)))


def cetak_baris(doc):
	print("{:<14} {:<11} {:>12} {:>9} {:>10} {:>12} {:>12} {:>11} {:>7}".format(
		doc.name, str(doc.tanggal_proses), angka(doc.stock_awal), angka(doc.adjustment),
		angka(doc.pengiriman_cpo), angka(doc.stock_bst), angka(doc.produksi_cpo),
		angka(doc.tbs_olah), "{:.2f}".format(flt(doc.oer_netto_1))))


def saldo_minimum(item_code, gudang, sejak):
	hasil = frappe.db.sql("""
		select min(qty_after_transaction) from `tabStock Ledger Entry`
		where item_code = %s and warehouse = %s and is_cancelled = 0 and posting_date >= %s
	""", (item_code, gudang, sejak))
	return hasil[0][0] if hasil and hasil[0][0] is not None else None


def set_allow_negative_stock_cache_saja():
	"""Sesudah rollback nilai di database sudah kembali; cache-nya yang dibuang."""
	frappe.clear_document_cache("Stock Settings", "Stock Settings")
	value_cache = getattr(frappe.db, "value_cache", None)
	if value_cache:
		value_cache.pop("Stock Settings", None)


def angka(nilai):
	return "{:,.2f}".format(flt(nilai)).replace(",", "_").replace(".", ",").replace("_", ".")


def format_kg(nilai):
	return "-" if nilai is None else angka(nilai) + " kg"
