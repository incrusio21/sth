"""Betulkan bruto TBG-21227 ke hasil timbang sebenarnya, 26.690 kg.

Tidak didaftarkan di patches.txt. Jalankan manual, sebelum
selesaikan_sounding_cpo_tprm_november (pengiriman 20 November sounding-nya
dibaca dari netto timbangan ini):

    bench --site <site> execute sth.patches.betulkan_timbangan_tbg_21227.execute

Default-nya uji coba (dikerjakan, dicetak, lalu di-rollback); tulis dengan
--kwargs "{'terapkan': 1}".

TBG-21227 (truk BG 8128 GC, CPO TPRM, 20 November) dibagi ke dua DO: 200 kg
ke DO-146 — sisa yang terbuka lagi karena tiga Timbangan Return pagi itu — dan
sisanya ke DO-152. Bruto sebenarnya 26.690 (tara 8.490, netto 18.200), tapi
validate_qty_do menolak netto di atas gabungan sisa kedua DO, 200 + 17.980 =
18.180, sehingga brutonya diketik 26.670. Pengiriman ERP jadi 20 kg di bawah
jembatan timbang dan LHP.

Keputusan user (3 Des 2026): DO-152 menerima 18.000, jadi kontraknya ikut
naik 20 kg. Urutannya:

1. DN-00731 (17.980, DO-152) dibatalkan. Belum ada Sales Invoice-nya.
2. Qty SO-154 dan DO-152 dinaikkan 210.000 -> 210.020. SO lewat Update Items
   bawaan ERPNext (update_child_qty_rate), DO dengan cara yang sama seperti
   pecah_delivery_order menurunkannya.
3. Bruto, netto, dan qty_do_2 TBG-21227 ditulis langsung. Timbangannya tetap
   submitted: membatalkannya ikut membatalkan DN-00730 (DO-146) yang tidak
   salah apa-apa.
4. DN baru 18.000 untuk DO-152 dibuat lewat make_delivery_note timbangan, sama
   seperti yang dibuat submit timbangan, lalu dicatat di delivery_note_2.

Berhenti kalau keadaan awalnya bukan seperti di atas, supaya tidak menimpa
pembetulan yang sudah dikerjakan orang lewat form.
"""

import frappe
from frappe.utils import cint, flt

from erpnext.controllers.accounts_controller import update_child_qty_rate

from sth.mill.doctype.timbangan.timbangan import make_delivery_note, perbarui_sisa_do_timbangan
from sth.sales_sth.custom.sales_order import update_per_delivery_ordered

TIMBANGAN = "TBG-21227"
DN_LAMA = "MAT-DN-2026-00731"
DO = "MAT-DO-2026-00152"
SO = "SAL-ORD-2026-00154"

BRUTO_LAMA, BRUTO_BARU = 26670, 26690
QTY_DN_LAMA, QTY_DN_BARU = 17980, 18000
QTY_KONTRAK_LAMA, QTY_KONTRAK_BARU = 210000, 210020


def execute(terapkan=0):
	terapkan = cint(terapkan)

	tb = frappe.get_doc("Timbangan", TIMBANGAN)
	periksa_awal(tb)

	print("== {0}".format("TERAPKAN" if terapkan else "UJI COBA (rollback di akhir)"))
	cetak_keadaan("Sebelum", tb)

	try:
		# 1. DN lama dibatalkan dulu: delivered_qty DO dan SO turun, jadi qty
		#    kontrak bisa dinaikkan dan DN baru tidak kena batas kelebihan kirim.
		frappe.get_doc("Delivery Note", DN_LAMA).cancel()
		print("DN {0} dibatalkan.".format(DN_LAMA))

		# 2. Qty kontrak.
		naikkan_qty_so()
		naikkan_qty_do()

		# 3. Timbangan.
		tara = flt(tb.tara)
		netto = BRUTO_BARU - tara
		qty_do_2 = netto - flt(tb.qty_do)
		if qty_do_2 != QTY_DN_BARU:
			frappe.throw("Netto baru {0} dikurangi qty DO 1 {1} = {2}, bukan {3}.".format(
				netto, tb.qty_do, qty_do_2, QTY_DN_BARU))

		tb.db_set({
			"bruto": BRUTO_BARU,
			"netto": netto,
			"netto_2": netto,
			"qty_do_2": qty_do_2,
		})
		tb.add_comment("Comment", "Bruto dibetulkan {0} -> {1} (netto {2}) lewat patch "
			"betulkan_timbangan_tbg_21227. Dulu diketik {0} supaya netto muat di sisa DO-146 + DO-152; "
			"kontrak {3} dinaikkan ke {4}, DN {5} diganti.".format(
				BRUTO_LAMA, BRUTO_BARU, netto, SO, QTY_KONTRAK_BARU, DN_LAMA))

		# 4. DN baru untuk DO 2.
		tb.reload()
		dn = make_delivery_note(tb.name, do_no=DO, qty=qty_do_2)
		dn.insert()
		dn.submit()
		tb.db_set("delivery_note_2", dn.name)
		dn.add_comment("Comment", "Pengganti {0} ({1} kg) — bruto {2} dibetulkan ke {3}.".format(
			DN_LAMA, QTY_DN_LAMA, TIMBANGAN, BRUTO_BARU))
		print("DN baru {0}: {1} kg, tanggal {2} {3}.".format(dn.name, dn.items[0].qty, dn.posting_date, dn.posting_time))

		perbarui_sisa_do_timbangan(DO, tb.kode_barang)

		tb.reload()
		cetak_keadaan("Sesudah", tb)

	except Exception:
		frappe.db.rollback()
		print("\nGAGAL — semua perubahan di-rollback.")
		raise

	if terapkan:
		frappe.db.commit()
		print("\nSelesai dan di-commit.")
	else:
		frappe.db.rollback()
		print("\nUji coba selesai, di-rollback. Tulis dengan --kwargs \"{'terapkan': 1}\".")


def periksa_awal(tb):
	salah = []
	if tb.docstatus != 1:
		salah.append("timbangan docstatus {0}".format(tb.docstatus))
	if flt(tb.bruto) != BRUTO_LAMA:
		salah.append("bruto {0}, bukan {1}".format(tb.bruto, BRUTO_LAMA))
	if tb.delivery_note_2 != DN_LAMA or tb.no_do_2 != DO:
		salah.append("DO/DN 2 {0} / {1}".format(tb.no_do_2, tb.delivery_note_2))

	dn = frappe.db.get_value("Delivery Note", DN_LAMA, ["docstatus", "per_billed"], as_dict=True)
	if not dn or dn.docstatus != 1:
		salah.append("{0} bukan submitted".format(DN_LAMA))
	elif flt(dn.per_billed):
		salah.append("{0} sudah difakturkan {1}%".format(DN_LAMA, dn.per_billed))

	if frappe.get_all("Sales Invoice Item", filters={"delivery_note": DN_LAMA, "docstatus": ("<", 2)}, limit=1):
		salah.append("ada Sales Invoice atas {0}".format(DN_LAMA))

	if flt(frappe.db.get_value("Sales Order Item", {"parent": SO, "item_code": tb.kode_barang}, "qty")) != QTY_KONTRAK_LAMA:
		salah.append("qty {0} bukan {1}".format(SO, QTY_KONTRAK_LAMA))
	if flt(frappe.db.get_value("Delivery Order Item", {"parent": DO, "item_code": tb.kode_barang}, "qty")) != QTY_KONTRAK_LAMA:
		salah.append("qty {0} bukan {1}".format(DO, QTY_KONTRAK_LAMA))

	if salah:
		frappe.throw("Keadaan {0} tidak seperti yang diperbaiki patch ini: {1}. Tidak ada yang diubah.".format(
			TIMBANGAN, "; ".join(salah)))


def naikkan_qty_so():
	so = frappe.get_doc("Sales Order", SO)
	items = []
	for item in so.items:
		items.append({
			"docname": item.name,
			"item_code": item.item_code,
			"qty": QTY_KONTRAK_BARU if flt(item.qty) == QTY_KONTRAK_LAMA else item.qty,
			"rate": item.rate,
			"conversion_factor": item.conversion_factor,
			"uom": item.uom,
			"delivery_date": str(item.delivery_date) if item.delivery_date else None,
		})

	update_child_qty_rate("Sales Order", frappe.as_json(items), SO)
	so.reload()
	so.add_comment("Info", "Qty dinaikkan {0} -> {1} untuk TBG-21227 (bruto {2} -> {3}) lewat patch "
		"betulkan_timbangan_tbg_21227.".format(QTY_KONTRAK_LAMA, QTY_KONTRAK_BARU, BRUTO_LAMA, BRUTO_BARU))
	print("{0}: qty {1}, grand total {2}.".format(SO, [i.qty for i in so.items], so.grand_total))


def naikkan_qty_do():
	"""Kebalikan pecah_delivery_order: qty baris DO dinaikkan, totalnya dihitung ulang."""
	doc = frappe.get_doc("Delivery Order", DO)
	for item in doc.items:
		if flt(item.qty) == QTY_KONTRAK_LAMA:
			item.qty = QTY_KONTRAK_BARU
			item.stock_qty = flt(QTY_KONTRAK_BARU * flt(item.conversion_factor or 1), item.precision("stock_qty"))

	doc.calculate_taxes_and_totals()
	if hasattr(doc, "set_total_in_words"):
		doc.set_total_in_words()
	doc.modified = frappe.utils.now()
	doc.modified_by = frappe.session.user
	doc.db_update_all()

	doc.add_comment("Info", "Qty dinaikkan {0} -> {1} untuk TBG-21227 (bruto {2} -> {3}) lewat patch "
		"betulkan_timbangan_tbg_21227.".format(QTY_KONTRAK_LAMA, QTY_KONTRAK_BARU, BRUTO_LAMA, BRUTO_BARU))

	if doc.sales_order:
		update_per_delivery_ordered(doc.sales_order)
	for item in doc.items:
		perbarui_sisa_do_timbangan(doc.name, item.item_code)

	print("{0}: qty {1}, grand total {2}.".format(DO, [i.qty for i in doc.items], doc.grand_total))


def cetak_keadaan(label, tb):
	do_item = frappe.db.get_value("Delivery Order Item", {"parent": DO, "item_code": tb.kode_barang},
		["qty", "delivered_qty"], as_dict=True)
	so_item = frappe.db.get_value("Sales Order Item", {"parent": SO, "item_code": tb.kode_barang},
		["qty", "delivered_qty"], as_dict=True)
	print("{0}: {1} bruto {2} tara {3} netto {4} | DO1 {5} {6} kg -> {7} | DO2 {8} {9} kg -> {10} | "
		"DO-152 qty {11} terkirim {12} | SO-154 qty {13} terkirim {14}".format(
			label, tb.name, tb.bruto, tb.tara, tb.netto, tb.do_no, tb.qty_do, tb.delivery_note,
			tb.no_do_2, tb.qty_do_2, tb.delivery_note_2, do_item.qty, do_item.delivered_qty,
			so_item.qty, so_item.delivered_qty))
