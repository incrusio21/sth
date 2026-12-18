# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

import frappe,math
from frappe.model.document import Document
from frappe.utils import today,flt,getdate,date_diff
from frappe.model.mapper import get_mapped_doc

from sth.accounting_sth.doctype.sth_accounting_settings.sth_accounting_settings import get_akun_difference
from sth.mill.rekap_sounding import hitung_ulang_dokumen_sesudahnya, hitung_ulang_rekap
from sth.mill.utils import (
	get_adjustment_stock,
	get_potongan_sortasi,
	get_qty_retur_timbangan,
	get_saldo_tanggal_proses,
	get_tbs_olah,
	set_rata_rata_rendemen_bulanan,
	wajib_ada_data_tbs,
)


class SoundingStockCPOdiBST(Document):
	def onload(self):
		set_rata_rata_rendemen_bulanan(self)

	def before_validate(self):
		self.gudang = get_warehouse_bst(self.unit)

	def validate(self):
		# minta dipindah sebelum submit dari Rezky - 17-09
		# self.validate_minus_value()
		self.validate_duplicate()
		wajib_ada_data_tbs(self)

		if not self.gudang:
			frappe.throw(f"Silahkan set default gudang product untuk unit {self.unit}")

		set_rata_rata_rendemen_bulanan(self)
		self.calculate_totals()
		
	def before_submit(self):
		self.validate_minus_value()

	def on_submit(self):
		self.create_ste()
		self.update_document_afterwards()
	
	def on_cancel(self):
		self.cancel_ste()
		self.update_document_afterwards()
	
	def on_trash(self):
		self.delete_ste()
		
	def validate_duplicate(self):
		if name := frappe.db.get_value(self.doctype,{"tanggal_proses":self.tanggal_proses,"unit":self.unit,"docstatus":["<",2],"name":["!=",self.name]},"name"):
			frappe.throw(f"Terdapat document dengan tanggal proses yang sama untuk unit {self.unit}: {name}")

	# def validate_minus_value(self):
	# 	if self.produksi_cpo < 0 or self.oer_netto_1 < 0 or self.oer_netto_2 or self.rata_rata_oer_bulanan < 0 or self.total_produksi_bulanan < 0:
	# 		frappe.throw(f"Produksi CPO/OER tidak boleh minus")

	def validate_minus_value(self):
		if (
			(flt(self.produksi_cpo) < 0 and not susut_tanpa_olah(self))
			or flt(self.oer_netto_1) < 0
			or flt(self.oer_netto_2) < 0
			or flt(self.rata_rata_oer_bulanan) < 0
			or flt(self.total_produksi_bulanan) < 0
		):
			frappe.throw("Produksi CPO/OER tidak boleh minus")

	# def validate_backdate(self):
	# 	allowed_diff = frappe.db.get_value("Backdate Setting",{"backdate_doc":self.doctype},"max_days") or 1

	# 	if date_diff(today(),self.tanggal_proses) > allowed_diff:
	# 		frappe.throw(f"Tanggal proses maksimal mundur : {allowed_diff} hari.")

	def validate_previous_documents(self):
		draft_doc = frappe.get_all(
			self.doctype,
			filters=[
				["docstatus","=",0],
				["tanggal_proses","<",self.tanggal_proses]
			],

			pluck="name"
		)

		if draft_doc:
			frappe.throw(f"Terdapat dokument sebelumnya yang belum di submit")

	@frappe.whitelist()
	def get_data(self):
	
		# get_total_stock = frappe.db.sql("""
		# 	select b.actual_qty as qty from `tabBin` b
		# 	join `tabItem` i on b.item_code = i.name
		# 	join `tabWarehouse` w on w.name = b.warehouse
		# 	where i.tipe_barang = "CPO" and w.unit = %s and w.name = %s
		# """,(self.unit,get_warehouse_bst(self.unit)),as_dict=True)
	
		# stock_saat_ini = get_total_stock[0].qty if get_total_stock else 0
		stock_saat_ini = self.get_total_stock()
		self.set_pengiriman()
		self.stock_awal = flt(stock_saat_ini)
		self.set_adjustment()
		# Paling akhir: pecahan adjustment di atas berpijak pada saldo Stock Ledger
		self.stock_awal = flt(self.stock_awal) + flt(self.qty_retur)
		self.tbs_olah = get_tbs_olah(self.tanggal_proses, self.pabrik)
		self.potongan_sortasi = self.get_sortasi()

		self.calculate_totals()

	def set_pengiriman(self):
		"""Pengiriman hari itu dari Timbangan keluar, dan Timbangan Return-nya.

		Return CPO adalah sisa muatan truk yang kembali ke tangki. Returnya
		menambah stock awal (lihat get_data), tidak memotong pengiriman:
		permintaan user 15 Desember 2026. Contohnya 10 Desember TPRM: pengiriman
		tetap 78.440 dan stock awalnya bertambah 890.

		Produksinya sama saja dengan waktu retur masih memotong pengiriman, karena
		rumusnya stock BST + pengiriman - stock awal.
		"""
		data = frappe.db.sql("""
			select sum(coalesce(netto_2,0)) as qty
			from `tabTimbangan` t
			join `tabItem` i on t.kode_barang = i.name
			where i.tipe_barang = "CPO" and t.docstatus = 1 and unit  = %s and t.posting_date = %s
				and coalesce(t.type, '') != 'Return'
		""",(self.unit,self.tanggal_proses),as_dict=True)

		self.pengiriman_cpo = flt(data[0].qty) if data else 0
		self.qty_retur = get_qty_retur_timbangan("CPO", self.unit, self.tanggal_proses)

	def get_sortasi(self):
		"""Potongan sortasi yang belum terpakai sampai tanggal proses.

		Bukan cuma sortasi hari ini: hari yang pabriknya tidak mengolah ikut
		terkumpul di sini sampai ada olah. Rinciannya di get_potongan_sortasi.
		"""
		return get_potongan_sortasi(self.unit, self.tanggal_proses, self.pabrik)

	def get_total_stock(self):
		warehouse = get_warehouse_bst(self.unit)
		item_code = frappe.db.get_value("Item",{"tipe_barang": "CPO"})

		if not (warehouse and item_code):
			return 0

		terakhir = frappe.db.sql("""
			select qty_after_transaction
			from `tabStock Ledger Entry`
			where item_code = %s and warehouse = %s and is_cancelled = 0
				and posting_date < %s
			order by posting_date desc, posting_time desc, creation desc
			limit 1
		""",(item_code, warehouse, self.tanggal_proses))

		# Nol berarti belum ada saldo sebelum tanggal proses, jadi yang dipakai
		# saldo di tanggal prosesnya sendiri. Sama dengan Sounding PK.
		return (flt(terakhir[0][0]) if terakhir else 0) or get_saldo_tanggal_proses(
			item_code, warehouse, self.tanggal_proses)

	def set_adjustment(self):
		"""Pecah stock awal jadi bagian sebelum koreksi dan koreksinya sendiri.

		Sekadar keterangan: produksi dan OER tetap dihitung dari stock_awal yang
		utuh, yaitu yang sudah termasuk adjustment. Stock awal di sini saldo
		pembuka hari itu, persis seperti Sounding PK, jadi yang dihitung koreksi
		sebelum tanggal proses saja.

		Dulu di sini termasuk_tanggal_proses=True, dari masa stock awal CPO masih
		saldo Bin berjalan ditambah pengiriman hari itu. Sejak get_total_stock
		membaca saldo Stock Ledger sebelum tanggal proses, jendela itu meleset
		sehari ke dua arah sekaligus: koreksi di tanggal prosesnya sendiri ikut
		terhitung padahal belum masuk stock awal, sementara koreksi tepat di
		tanggal sounding sebelumnya — yang justru ada di dalam stock awal — tidak
		pernah terhitung sama sekali.

		Timbangan Return di tanggal proses bukan adjustment. Ia punya kolom sendiri,
		qty_retur, yang ditambahkan ke stock awal sesudah method ini.
		"""
		self.adjustment = get_adjustment_stock(
			frappe.db.get_value("Item", {"tipe_barang": "CPO"}),
			get_warehouse_bst(self.unit),
			self.unit,
			self.doctype,
			self.tanggal_proses,
		)
		if flt(self.stock_awal) > 0:
			self.stock_awal_sebelum_adjustment = flt(self.stock_awal) - flt(self.adjustment)
			if self.stock_awal_sebelum_adjustment < 0:
				self.adjustment += self.stock_awal_sebelum_adjustment
				self.stock_awal_sebelum_adjustment = 0
		else:
			self.stock_awal = flt(self.stock_awal_sebelum_adjustment) + flt(self.adjustment)

	def calculate_totals(self) :
		# Dua tonase ini dihitung di sisi JS dari hasil sounding dikali berat jenis.
		# Kalau salah satu bahannya belum ada, hasil kalinya NaN dan JSON menuliskan
		# NaN sebagai null, jadi yang sampai di sini None - bukan nol. Tanpa flt,
		# penjumlahannya meledak sebelum sempat divalidasi.
		total_stock = flt(self.tonase_sebenarnya) + flt(self.tonase_sebenarnya_2)
		# Timbangan Return sudah ada di dalam stock_awal (get_data), jadi tidak
		# dihitung lagi di sini.
		total_produksi = (total_stock + flt(self.pengiriman_cpo)) - flt(self.stock_awal)
		self.stock_bst = total_stock
		# Dua desimal, sama dengan qty di Stock Ledger. stock_awal dibaca dari
		# ledger yang sudah dibulatkan, sedangkan tonase hasil kali belum; tangki
		# yang tidak berubah jadi menyisakan pecahan seperti -0.0012 yang
		# menahan submit lewat validate_minus_value.
		self.produksi_cpo = flt(total_produksi, 2)

		# OER-nya ikut di sini supaya tidak bisa ketinggalan lagi: produksi_cpo baru
		# dihitung di baris atas, dan yang dipakai OER cuma angka itu dengan tbs olah
		# serta potongan sortasi yang sudah terisi sebelum calculate_totals dipanggil.
		self.calculate_oer_netto()

	def calculate_oer_netto(self):
		self.oer_netto_1 = self.produksi_cpo / self.tbs_olah * 100 if self.tbs_olah else 0

		# Dua penjaga sekaligus. Penyebut nol: seluruh TBS yang masuk kena potongan
		# sortasi, tbs_olah terisi tapi selisihnya nol dan pembagiannya error.
		# tbs_olah nol: potongan sortasinya sedang menumpuk untuk hari olah
		# berikutnya, jadi penyebutnya negatif dan hasilnya OER minus yang tidak
		# berarti apa-apa selain menahan submit lewat validate_minus_value.
		penyebut_netto_2 = flt(self.tbs_olah) - flt(self.potongan_sortasi)
		self.oer_netto_2 = (
			self.produksi_cpo / penyebut_netto_2 * 100
			if (flt(self.tbs_olah) and penyebut_netto_2)
			else 0
		)


	def create_ste(self):
		if round(self.produksi_cpo,2) == 0: return

		ste_type = "Material Receipt" if self.produksi_cpo > 0 else "Material Issue"
		def postprocess(source,target):
			 
			target.stock_entry_type = ste_type

			# Tanpa ini validate_posting_time menimpa posting_date dengan hari
			# ini, jadi penerimaan bertanggal mundur tercatat di tanggal STE-nya
			# dibuat, bukan di tanggal soundingnya.
			target.set_posting_time = 1
			target.posting_time = "23:59:59"

			update_fields = (
				"item_name",
				"stock_uom",
				"description",
				"expense_account",
				"cost_center",
				"conversion_factor",
				"barcode",
				"uom"
			)

			# akun_expense = ""
			# procurement_settings = frappe.get_single("Procurement Settings")
			
			# for row in procurement_settings.akun_pengeluaran_table:
			# 	if row.company == self.company:
			# 		akun_expense = row.akun_pengeluaran

			item = target.append("items")
			item.item_code = frappe.db.get_value("Item",{"tipe_barang": "CPO"})
			item.qty = abs(self.produksi_cpo)
			# Diisi sebelum get_item_details supaya tidak ditimpa akun bawaan.
			item.expense_account = get_akun_difference(target.company, "CPO")

			if ste_type == "Material Receipt":
				item.t_warehouse = self.gudang
			else:
				item.s_warehouse = self.gudang

			item_details = target.get_item_details(
				frappe._dict(
					{
						"item_code": item.item_code,
						"company": target.company,
						"project": target.project,
					}
				),
				for_update=True,
			)

			for field in update_fields:
				if not item.get(field):
					item.set(field, item_details.get(field))
				if field == "conversion_factor" and item.uom == item_details.get("stock_uom"):
					item.set(field, item_details.get(field))
			
			
			target.run_method("set_missing_values")
			

		mapper = {
			"Sounding Stock CPO di BST": {
				"doctype": "Stock Entry",
				"field_map": {
					"name":"references",
					"doctype": "reference_doctype",
					"tanggal_proses":"posting_date",
					
				}
			},
		}

		# posting_date diambil dari tanggal_proses, bukan field tanggal: tanggal
		# adalah kapan soundingnya dicatat, sementara produksinya milik hari
		# prosesnya — sama seperti tbs olah dan potongan sortasi yang diambil per
		# tanggal_proses di get_data(). Sama dengan Sounding Palm Kernel.
		doc = get_mapped_doc(self.doctype,self.name,mapper,None,postprocess,True)
		doc.insert()
		doc.submit()
	
	def cancel_ste(self):
		ste = frappe.db.get_all("Stock Entry",{"references": self.name})
		for row in ste:
			doc = frappe.get_doc("Stock Entry",row)
			doc.cancel()
	
	def delete_ste(self):
		ste = frappe.db.get_all("Stock Entry",{"references": self.name})
		for row in ste:
			doc = frappe.get_doc("Stock Entry",row)
			doc.delete()

	# recreate_ste dihapus: satu-satunya pemakainya update_document_afterwards,
	# dan sekarang yang membuat ulang Stock Entry buat_ulang_ste di mill/utils.py
	# — yang dipakai Data TBS dan patch sounding juga. Dua salinan cara yang sama
	# cuma menunggu salah satunya ketinggalan waktu aturannya berubah.

	def update_document_afterwards(self):
		"""Sounding sesudah dokumen ini ikut dihitung ulang.

		Dulu dikerjakan di sini sendiri, dengan tiga cacat yang sekarang dipegang
		hitung_ulang_dokumen_sesudahnya: dokumen unit lain ikut terseret karena
		saringannya cuma tanggal, dokumen draft ikut dibuatkan Stock Entry
		padahal yang membuatnya on_submit, dan Stock Entry yang sebetulnya sudah
		cocok tetap dibatalkan lalu dibuat ulang — tiap pembatalan mengantrikan
		Repost Item Valuation.
		"""
		hitung_ulang_dokumen_sesudahnya(self)

	@frappe.whitelist()
	def hitung_ulang(self):
		"""Tombol Hitung Ulang: dokumen ini sendiri ikut, bukan cuma sesudahnya.

		Bedanya dengan update_document_afterwards yang jalan otomatis waktu
		submit. Yang dikejar di sini pengiriman CPO atau koreksi stok yang masuk
		sesudah dokumen ini disubmit — itu menggeser rekap dokumen ini sendiri,
		bukan cuma dokumen sesudahnya.
		"""
		return hitung_ulang_rekap(self.doctype, self.unit, self.tanggal_proses)




# Di hari tanpa olah produksinya mestinya nol, jadi selisih ukur tangki
# yang tersisa adalah susut — biasanya puluhan kilo. Batas ini memisahkan
# susut wajar dari hasil sounding yang salah input.
BATAS_SUSUT_TANPA_OLAH = 1000


def susut_tanpa_olah(doc):
	"""Produksi minus kecil di hari pabrik tidak mengolah, yang boleh disubmit.

	Contohnya SSCPODB-0236 (TPRM, 20 November): tanpa olah, tangki terukur
	415.387 kg sementara stock awal dikurangi pengiriman bersih 483.688 -
	68.250 = 415.438 kg, jadi produksinya -50,81. Hasil ukur tangki memang yang
	dipegang. Susutnya keluar sebagai Material Issue lewat
	create_ste, yang sudah menangani produksi minus.

	Hari yang mengolah tetap ditolak kalau minus: di sana minus berarti
	pengiriman, stock awal, atau sounding-nya yang salah.
	"""
	produksi = flt(doc.produksi_cpo)
	return not flt(doc.tbs_olah) and -BATAS_SUSUT_TANPA_OLAH <= produksi < 0


@frappe.whitelist()
def get_ukuran_sounding(tinggi,bst,pabrik):
	
	desimal, bulat = math.modf(flt(tinggi))

	ukuran_sounding = frappe.db.sql("""
		select usbd.volume from `tabUkuran Sounding BST` usb
		join `tabUkuran Sounding BST Detail` usbd on usbd.parent = usb.name
		where usb.nama_bst = %s and usbd.tinggi = %s and usb.pabrik = %s
	""",(bst,bulat,pabrik),as_dict=True)
	volume_sounding = ukuran_sounding[0].volume if ukuran_sounding else 0
	desimal = round(desimal * 10,1) 
	if desimal > 0:
		ukuran_cincin = frappe.db.sql("""
			select ucbd.liter from `tabUkuran Cincin BST` ucb
			join `tabUkuran Cincin BST Detail` ucbd on ucbd.parent = ucb.name
			where ucb.sampai_ukuran >= %s and %s >= ucb.dari_ukuran and ucb.nama_bst = %s and ucbd.mm = %s and ucb.pabrik = %s
		""",(bulat,bulat,bst,desimal,pabrik),as_dict=True)
		print(ukuran_cincin)
		volume_sounding += ukuran_cincin[0].liter if ukuran_cincin else 0

	return volume_sounding

@frappe.whitelist()
def get_perkiraan_volume_bawah(tinggi, bst, pabrik):
	"""Bahan Hitung Manual untuk tinggi sounding di bawah tabel Ukuran Sounding BST.

	Tabel tangki baru mulai dari tinggi tertentu (TPRM: 10 mm), jadi
	get_ukuran_sounding mengembalikan 0 untuk tinggi di bawahnya walau isinya
	masih puluhan ribu liter. Perkiraannya ditarik mundur dari dua baris
	terbawah tabel: volume di tinggi terendah dikurangi selisih tinggi kali
	laju liter per mm dua baris itu. Hasilnya cuma usulan, petugas bisa
	menggantinya di dialog.
	"""
	baris = frappe.db.sql("""
		select usbd.tinggi, usbd.volume from `tabUkuran Sounding BST` usb
		join `tabUkuran Sounding BST Detail` usbd on usbd.parent = usb.name
		where usb.nama_bst = %s and usb.pabrik = %s
		order by usbd.tinggi asc
		limit 2
	""", (bst, pabrik), as_dict=True)

	if not baris:
		frappe.throw(f"Ukuran Sounding BST untuk {bst} di pabrik {pabrik} belum dibuat")

	tinggi_min = flt(baris[0].tinggi)
	volume_min = flt(baris[0].volume)
	if flt(tinggi) >= tinggi_min:
		frappe.throw(
			f"Tinggi {flt(tinggi)} mm tidak di bawah tabel {bst} (terendah {tinggi_min} mm). "
			"Hitung Manual hanya untuk tinggi di bawah tabel, periksa lagi Ukuran Sounding BST."
		)
	laju_per_mm = 0
	if len(baris) > 1 and flt(baris[1].tinggi) > tinggi_min:
		laju_per_mm = (flt(baris[1].volume) - volume_min) / (flt(baris[1].tinggi) - tinggi_min)

	selisih = max(tinggi_min - flt(tinggi), 0)
	perkiraan = max(volume_min - selisih * laju_per_mm, 0)

	return {
		"tinggi_min": tinggi_min,
		"volume_min": volume_min,
		"laju_per_mm": flt(laju_per_mm, 3),
		"perkiraan": flt(perkiraan, 2),
	}

@frappe.whitelist()
def get_warehouse_bst(unit):
	return frappe.db.get_value("Warehouse",{"unit":unit,"warehouse_category": "Product CPO"})

@frappe.whitelist()
def get_berat_jenis(pabrik,suhu):
	return frappe.get_value("Ukuran Berat Jenis Detail",{"pabrik": pabrik,"parent": suhu},["berat_jenis"])