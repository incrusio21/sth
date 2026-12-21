# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import frappe,copy,random
import pymysql
from frappe.utils import add_days
from frappe.model.document import Document
from frappe.utils import get_datetime,flt,get_link_to_form,cint,cstr,now,getdate,add_to_date,format_time
from sth.mill.doctype.tbs_ledger_entry.tbs_ledger_entry import create_tbs_ledger,reverse_tbs_ledger,repost_qty_tbs
from sth.mill.doctype.data_tbs.data_tbs import hitung_ulang_setelah_timbangan
from sth.mill.rekap_sounding import hitung_ulang_setelah_timbangan as hitung_ulang_sounding_setelah_timbangan
from sth.custom.api import submit_after_insert, USER_API
from sth.controllers.item_default_unit import get_item_default
from frappe import _, delete_doc
from frappe.model.mapper import get_mapped_doc

class Timbangan(Document):

	def before_insert(self):
		# API sering kirim docstatus 1 langsung saat insert. Kalau dibiarkan,
		# Frappe hanya menulis docstatus=1 ke DB tanpa menjalankan lifecycle
		# submit (before_submit/on_submit tidak terpanggil). Jadi paksa masuk
		# sebagai draft dulu, lalu submit ulang secara eksplisit di after_insert.
		if self.owner and "api@sth" in self.owner and self.docstatus == 1:
			self.flags.submit_after_insert = True
			self.docstatus = 0

	def generate_trans_no(self):
		while True:
			trans_no = "TMBTML" + "".join(str(random.randint(0, 9)) for _ in range(18))
			if not frappe.db.exists("Timbangan", {"trans_no": trans_no}):
				return trans_no

	def after_insert(self):
		if not self.trans_no:
			# self.trans_no = self.generate_trans_no()
			self.trans_no = self.name
			self.db_update()

		elif self.flags.get("submit_after_insert"):
			submit_after_insert(self)

	def validate(self):
		# self.validate_ticket()
		self.map_api_ticket_number()
		self.validate_spb_pos()
		self.set_kebun_dan_divisi_dari_spb()
		self.set_kendaraan_eksternal()
		self.set_janjang_brondolan_kebun()
		self.isi_spb_detail()
		self.set_data_dari_po()
		# netto dihitung dulu: validate_qty_do membagi netto itu ke DO 1 dan DO 2
		self.hitung_netto()
		self.hitung_netto_eksternal()
		self.validate_qty_do()
		self.isi_delivery_note_asal()

		if self.do_no and not self.storage:
			self.storage = frappe.get_doc("Delivery Order", self.do_no).items[0].warehouse

		if self.company:
			unit = frappe.db.sql(""" SELECT name, company FROM `tabUnit` WHERE mill = 1 """,as_dict=1)
			for row in unit:
				if row.company == self.company:
					self.unit = row.name
	
	def validate_spb_pos(self):
		"""SPB yang dipilih tangan tidak boleh beda dengan SPB pos penjagaannya.

		Field `spb` ber-fetch_from ticket_number.spb dengan fetch_if_empty, supaya
		SPB yang dipilih operator untuk pos yang tidak mencatat SPB tidak
		ditimpa kosong tiap kali disimpan — dulu begitu, dan SPB-nya hilang saat
		submit sehingga update_spb_weight tidak pernah menulis berat ke SPB.
		Akibatnya pos yang punya SPB juga tidak lagi memaksakan SPB-nya, jadi
		bedanya ditolak di sini.
		"""
		if not (self.spb and self.ticket_number):
			return

		spb_pos = frappe.db.get_value("Security Check Point", self.ticket_number, "spb")
		if spb_pos and spb_pos != self.spb:
			frappe.throw(
				_("SPB {0} berbeda dengan SPB {1} di Security Check Point {2}.").format(
					frappe.bold(self.spb), frappe.bold(spb_pos), frappe.bold(self.ticket_number)
				)
			)

	def set_kebun_dan_divisi_dari_spb(self):
		"""Isi kebun dan divisinya dari SPB, menimpa isian pos penjagaan.

		Kebun di-fetch dari ticket_number.kebun, dan field itu di Security Check
		Point sendiri ber-fetch_from spb.unit — jadi ujungnya tetap SPB, cuma lewat
		dua tingkat yang urutannya tidak dijamin dalam satu penyimpanan. Sebelum
		pos punya field kebun, yang terbaca malah unitnya: pos berdiri di pabrik,
		jadi yang mendarat di sana kode pabrik (TPRM, ASRM, ABAM), bukan kebun yang
		memanen. Yang tahu kebun pengirimnya cuma SPB.

		Arah sebaliknya diurus resync_kebun_timbangan di Surat Pengantar Buah,
		untuk koreksi unit SPB yang datang sesudah timbangannya tersimpan. Yang di
		sini menutup arah satunya: timbangan yang baru dibuat sesudah SPB-nya
		dikoreksi, yang kalau tidak begini kembali mengambil unit pos.

		Yang tidak punya SPB — TBS Eksternal dan Lain - Lain — dibiarkan memakai
		hasil fetch dari Security Check Point.

		fetch_from dipasang _validate_links, yang jalan sebelum validate, jadi
		nilai yang ditulis di sini tidak tertimpa lagi. Field `unit` sengaja tidak
		ikut: itu pabrik yang menimbang.

		Divisi kebunnya ikut dari sumber yang sama. Field `divisi_kebun` memang
		sudah ber-fetch_from spb.divisi, tapi `spb` sendiri hasil fetch dari
		ticket_number — rantai dua tingkat dalam satu penyimpanan, yang urutannya
		tidak dijamin. Membacanya langsung di sini menghapus keraguan itu, dan
		sekalian menutup jalur API yang SPB-nya baru ketemu di map_api_ticket_number.
		"""
		if not self.spb:
			return

		spb = frappe.db.get_value(
			"Surat Pengantar Buah", self.spb, ["unit", "divisi"], as_dict=True
		)
		if not spb:
			return

		if spb.unit:
			self.kebun = spb.unit
		if spb.divisi:
			self.divisi_kebun = spb.divisi

	def set_kendaraan_eksternal(self):
		"""No polisi, supir, dan transportir dari SPB kendaraan eksternal, untuk input lewat form.

		Ketiganya ber-fetch_from ke Security Check Point, yang untuk truk eksternal
		tidak pernah mengisinya; dibaca langsung dari SPB supaya tidak bergantung
		pada urutan fetch dua tingkat. Kiriman API dilewati.
		"""
		if not self.spb or timbangan_dari_api(self):
			return

		from sth.mill.doctype.security_check_point.security_check_point import dari_rest_api
		from sth.plantation.doctype.surat_pengantar_buah.surat_pengantar_buah import (
			get_kendaraan_eksternal,
		)

		if dari_rest_api():
			return

		data = get_kendaraan_eksternal(self.spb)
		if not data:
			return

		if data.no_polisi:
			self.no_polisi = data.no_polisi

		if data.driver_name:
			self.driver_name = data.driver_name

		if data.transporter:
			self.transportir = data.transporter

	def set_janjang_brondolan_kebun(self):
		"""Isi jumlah janjang dan brondolan kendaraan inti kebun yang masih kosong.

		Keduanya diisi operator. Yang dibiarkan kosong diambil dari data
		sebelumnya: total_janjang/total_brondolan kiriman API dulu, lalu SPB
		(yang selama rincian bloknya belum datang sudah memegang catatan pos,
		lihat get_or_create_spb di Security Check Point), lalu catatan pos itu
		sendiri.

		total_janjang/total_brondolan sendiri tidak ditulis di sini. Perhitungan
		KUD memakai total_janjang sebagai pembagi netto ke baris rincian, dan
		total SPB ikut menghitung restan yang tidak ada di rincian; mengisinya
		membuat netto tiket tidak terbagi penuh.
		"""
		if self.receive_type != "TBS Internal":
			return

		if flt(self.jumlah_janjang) and flt(self.jumlah_brondolan):
			return

		spb = (
			frappe.db.get_value("Surat Pengantar Buah", self.spb, ["total_janjang", "total_brondolan"], as_dict=True)
			if self.spb
			else None
		) or frappe._dict()

		pos = (
			frappe.db.get_value("Security Check Point", self.ticket_number, ["total_jjg", "total_brd"], as_dict=True)
			if self.ticket_number
			else None
		) or frappe._dict()

		if not flt(self.jumlah_janjang):
			self.jumlah_janjang = flt(self.total_janjang) or flt(spb.total_janjang) or flt(pos.total_jjg)

		if not flt(self.jumlah_brondolan):
			self.jumlah_brondolan = flt(self.total_brondolan) or flt(spb.total_brondolan) or flt(pos.total_brd)

	def validate_janjang_wajib(self):
		"""Tiket TBS Internal wajib punya jumlah janjang sebelum disubmit.

		Dicek di before_submit, sesudah validate mengisi yang kosong dari SPB
		atau pos, jadi draft tetap bisa disimpan selama angkanya belum ada.
		Brondolan tidak diwajibkan: truk bisa datang tanpa brondolan.

		Kiriman API dilewati. SPB stub-nya memang bisa baru berisi janjang
		sesudah truknya ditimbang, dan tiket yang ditolak tidak dikirim ulang.
		"""
		if self.receive_type != "TBS Internal" or timbangan_dari_api(self):
			return

		if not flt(self.jumlah_janjang):
			frappe.throw(
				_("Jumlah Janjang wajib diisi untuk TBS Internal. SPB dan Security Check Point-nya juga belum mencatatnya."),
				title=_("Janjang Kosong"),
			)

	def isi_spb_detail(self):
		"""Isi rincian blok dari SPB kalau tabelnya masih kosong.

		Pengisiannya selama ini cuma ada di trigger `spb` di form, jadi timbangan
		yang datang lewat API EPCS rinciannya kosong. Tiket seperti itu hilang
		sama sekali dari Perhitungan KUD: netto dicatat sekali di kepala tiket dan
		baris-baris inilah yang membaginya ke tahun tanam, jadi tanpa baris tidak
		ada yang bisa ditempeli harga.

		Yang sudah berisi tidak disentuh, supaya koreksi di grid tidak terhapus
		tiap dokumennya disimpan. Koreksi yang datang dari sisi SPB diurus
		_resync_spb_detail_timbangan di Surat Pengantar Buah, dan dokumen lama
		oleh patch isi_spb_detail_timbangan.

		Restan tidak ikut, sama seperti get_spb_detail yang dipakai form: yang
		masuk `jumlah_janjang` hanya qty panen.
		"""
		if not self.spb or self.spb_detail:
			return

		for row in get_spb_detail(self.spb):
			self.append("spb_detail", row)

	def set_data_dari_po(self):
		"""Isi kode_barang dan supplier dari PO untuk Receive "Lain - Lain".

		Receive jenis ini tidak lewat SPB maupun DO, jadi Security Check Point
		tidak pernah mengisi items_do dan fetch_from ticket_number.items_do di
		kode_barang tidak menghasilkan apa-apa. PO-nya satu-satunya yang tahu
		barang apa yang masuk.

		Hanya PO berisi satu barang yang diisikan sendiri; kalau lebih, barangnya
		dibiarkan dipilih operator supaya yang ditimbang tidak ditebak. Yang sudah
		terisi tidak ditimpa — timbangan yang dibuat lewat UI sudah mengisinya
		duluan, termasuk pilihan operator untuk PO berbaris banyak.
		"""
		if self.receive_type != "Lain - Lain" or not self.purchase_order:
			return

		# Supplier "Lain - Lain" tidak datang dari QR supir seperti TBS Eksternal;
		# yang mengikat siapa pemasoknya cuma PO-nya. Tanpa ini Purchase Receipt
		# yang dibuat dari timbangan lahir tanpa supplier.
		if not self.supplier:
			self.supplier = frappe.db.get_value("Purchase Order", self.purchase_order, "supplier")

		if self.kode_barang:
			return

		items = get_item_purchase_order_list(self.purchase_order)
		if len(items) != 1:
			return

		self.kode_barang = items[0]
		# fetch_from kode_barang.item_name sudah lewat waktu validate dijalankan,
		# jadi nama barangnya ikut diisi di sini supaya tidak baru muncul di
		# penyimpanan berikutnya.
		self.nama_barang = frappe.db.get_value("Item", self.kode_barang, "item_name")

	def make_dn(self):
		if self.type == "Dispatch":
			self.create_delivery_notes()

	def hitung_netto(self):
		"""Isi netto dan netto_2 dari bruto dan tara.

		Kembaran calculate_weight di timbangan.js. Selama ini rumusnya cuma ada
		di form, jadi dokumen yang masuk lewat API atau import tersimpan dengan
		netto apa adanya — nol kalau pengirimnya tidak ikut mengisi — dan angka
		itulah yang dibaca Data TBS, SPB, sampai stok.

		Baru dihitung kalau bruto dan tara dua-duanya terisi. Truk ditimbang dua
		kali, dan di antara keduanya salah satu masih nol; menghitung netto di
		saat itu cuma menghasilkan berat truk penuh yang terlihat seperti muatan
		— persis yang terjadi pada timbangan yang taranya tidak pernah diambil.
		"""
		if not (flt(self.bruto) and flt(self.tara)):
			self.netto = 0
			self.netto_2 = 0
			return

		self.netto = flt(self.bruto) - flt(self.tara)
		self.netto_2 = self.netto - (self.netto * flt(self.potongan_sortasi) / 100)

	def before_update_after_submit(self):
		self.hitung_netto_eksternal()
		self.validate_netto_eksternal_setelah_dn()
		# Janjang & brondolan boleh dilengkapi sesudah submit untuk data lama.
		# Yang kosong tetap diambilkan dari SPB/pos, tapi tidak diwajibkan di
		# sini: tiket lama yang memang tidak punya catatannya jangan sampai
		# terkunci untuk perubahan field lain.
		self.set_janjang_brondolan_kebun()

	def on_update_after_submit(self):
		self.sinkronkan_janjang_brondolan_sortasi()

	def sinkronkan_janjang_brondolan_sortasi(self):
		"""Bawa jumlah janjang & brondolan ke Sortasi yang menunjuk tiket ini.

		Sortasi mengambilnya sendiri tiap disimpan, tapi Sortasi yang sudah
		submit tidak disimpan lagi, jadi koreksi di Timbangan diteruskan dari sini.
		"""
		if not (self.has_value_changed("jumlah_janjang") or self.has_value_changed("jumlah_brondolan")):
			return

		for name in frappe.get_all("Sortasi", filters={"no_timbangan": self.name, "docstatus": ["<", 2]}, pluck="name"):
			frappe.db.set_value(
				"Sortasi",
				name,
				{"total_janjang": flt(self.jumlah_janjang), "total_brondolan": flt(self.jumlah_brondolan)},
			)

	def validate_netto_eksternal_setelah_dn(self):
		"""Netto eksternal Dispatch tidak boleh berubah sesudah dokumen jualnya dibuat.

		Untuk Dispatch company Manual Timbangan, netto 2 eksternal — netto
		eksternal sesudah sortasi — qty Sales Invoice-nya (lihat berat_kirim),
		dan invoice itu sudah tersubmit sejak timbangannya disubmit. Timbangan
		lama dari sebelum alur Sales Invoice masih memegang Delivery Note.
		Mengubahnya di sini cuma membuat timbangan dan dokumen itu berselisih
		diam-diam.
		"""
		if not self.pakai_netto_eksternal():
			return

		dokumen = [
			d for d in (self.delivery_note, self.delivery_note_2, self.sales_invoice, self.sales_invoice_2) if d
		]
		if not dokumen:
			return

		if self.has_value_changed("netto_eksternal") or self.has_value_changed("netto_2_eksternal"):
			frappe.throw(
				_("Netto eksternal sudah menjadi qty {0}. Cancel timbangan ini untuk mengubahnya.").format(
					", ".join(dokumen)
				)
			)

	def pakai_netto_eksternal(self):
		"""Dispatch company Manual Timbangan: yang dikirim menurut timbangan pembeli."""
		return self.type == "Dispatch" and cint(self.manual_timbangan)

	def berat_kirim(self):
		"""Berat yang dibebankan ke DO dan menjadi qty Delivery Note atau, untuk
		company Manual Timbangan, qty Sales Invoice.

		Company Manual Timbangan dibayar menurut timbangan pembeli sesudah
		dipotong sortasinya, jadi Dispatch di sana memakai netto 2 eksternal.
		Selebihnya netto_2 pabrik, termasuk selama netto eksternalnya belum
		diisi — submit tetap menahannya di validate_berat, kecuali kiriman API.
		"""
		if self.pakai_netto_eksternal() and flt(self.netto_eksternal):
			return flt(self.netto_2_eksternal)

		return flt(self.netto_2)

	def hitung_netto_eksternal(self):
		"""Isi netto eksternal dan selisihnya terhadap netto pabrik.

		Hanya untuk company yang mencentang Manual Timbangan: hasil timbang pihak
		luar (pembeli, supplier) diketik dari tiketnya, dan wajib terisi sebelum
		submit (validate_berat). Untuk Receive cuma pembanding — tidak
		menggantikan bruto/tara pabrik dan tidak mengalir ke stok maupun SPB — dan
		masih boleh dikoreksi sesudah submit. Untuk Dispatch, netto 2 eksternal —
		netto eksternal dipotong sortasi pembeli, rumusnya sama dengan netto_2
		pabrik — yang dibayar, jadi itu qty Sales Invoice (lihat berat_kirim)
		sekaligus berat Mill di SPB (lihat update_spb_weight_dispatch).

		Aturannya sama dengan hitung_netto: selama bruto atau tara eksternal
		masih nol, netto dan selisihnya dibiarkan nol.
		"""
		if not (flt(self.bruto_eksternal) and flt(self.tara_eksternal)):
			self.netto_eksternal = 0
			self.netto_2_eksternal = 0
			self.selisih_netto_eksternal = 0
			return

		self.netto_eksternal = flt(self.bruto_eksternal) - flt(self.tara_eksternal)
		self.netto_2_eksternal = self.netto_eksternal - (self.netto_eksternal * flt(self.sortasi_eksternal) / 100)
		self.selisih_netto_eksternal = flt(self.netto) - self.netto_eksternal if flt(self.netto) else 0

	def before_submit(self):
		self.validate_berat()
		self.validate_delivery_note_asal()
		self.validate_janjang_wajib()

	def validate_berat(self):
		"""Bruto dan tara dua-duanya harus sudah ditimbang sebelum disubmit.

		Netto lahir dari selisih keduanya, dan netto itu yang mengalir ke Data
		TBS, SPB, Purchase Receipt, dan stok. Salah satu yang masih nol membuat
		seluruh rantai itu memakai angka yang terlalu besar, dan membetulkannya
		belakangan jauh lebih mahal daripada berhenti di sini.
		"""
		kosong = [nama for nilai, nama in ((self.bruto, "Bruto"), (self.tara, "Tara")) if not flt(nilai)]

		# Company Manual Timbangan wajib membawa hasil timbangan eksternal. Untuk
		# Dispatch angka itu juga yang jadi qty DN saat submit (lihat berat_kirim).
		# Kiriman API dilewati: disubmit otomatis, dan penolakan di sini
		# menggagalkan seluruh kirimannya.
		if not kosong and cint(self.manual_timbangan) and not timbangan_dari_api(self):
			kosong = [
				nama
				for nilai, nama in ((self.bruto_eksternal, "Bruto Eksternal"), (self.tara_eksternal, "Tara Eksternal"))
				if not flt(nilai)
			]

		if not kosong:
			return

		frappe.throw(
			_("{0} masih nol. Timbangan tidak bisa disubmit sebelum keduanya ditimbang.").format(
				frappe.bold(" dan ".join(kosong))
			)
		)

	def on_submit(self):
		if self.type == "Receive" and self.receive_type != "Lain - Lain":
			self.make_tbs_ledger()
		elif self.type == "Dispatch":
			if self.pakai_netto_eksternal():
				self.create_sales_invoices()
			else:
				self.create_delivery_notes()
		elif self.perlu_dn_retur():
			self.create_delivery_note_retur()
		if self.receive_type == "TBS Internal" or self.type == "Dispatch":
			self.update_spb_weight()

		hitung_ulang_setelah_timbangan(self)

		# Timbangan TBS memberi makan Data TBS, timbangan CPO/PK memberi makan
		# soundingnya. Dua pemicu terpisah karena yang disaring beda: yang atas
		# tipe timbangannya, yang bawah jenis barangnya.
		hitung_ulang_sounding_setelah_timbangan(self)

		self.ingatkan_timbangan_draft()

	def ingatkan_timbangan_draft(self):
		"""Sebut sisa timbangan draft hari itu sesudah yang ini disubmit.

		Truk ditimbang dua kali, dan di antara bruto dan tara truk lain ikut
		masuk, jadi beberapa draft hidup bersamaan di satu shift. Draft yang
		sudah lengkap bruto dan taranya tapi tidak pernah disubmit tidak pernah
		sampai ke Data TBS, SPB, maupun stok — dan baru ketahuan berhari-hari
		kemudian waktu angkanya dicari. Saat kerani menutup satu timbangan
		adalah saat dia paling mungkin masih ingat truk mana yang tertinggal.

		Cuma pemberitahuan: submit yang ini tidak dihalangi.
		"""
		# Submit lewat API tidak punya orang yang membaca pesannya; pesannya
		# cuma akan menumpang di respons tanpa pernah dilihat kerani.
		if self.flags.get("submit_after_insert") or frappe.session.user == USER_API:
			return

		if not self.posting_date:
			return

		filters = {
			"docstatus": 0,
			"posting_date": self.posting_date,
			"name": ("!=", self.name),
		}

		# Satu pabrik satu company, jadi tanpa saringan ini kerani unit lain
		# ikut disebut-sebut drafnya.
		if self.company:
			filters["company"] = self.company

		draft = frappe.get_all(
			"Timbangan",
			filters=filters,
			fields=["name", "no_polisi", "license_number", "bruto", "tara"],
			order_by="creation asc",
		)

		if not draft:
			return

		baris = []
		for row in draft:
			if flt(row.bruto) and flt(row.tara):
				keterangan = _("sudah selesai timbang, tinggal disubmit")
			elif flt(row.bruto):
				keterangan = _("tara belum diambil")
			else:
				keterangan = _("belum ditimbang")

			baris.append(
				"<li>{0} — {1} ({2})</li>".format(
					get_link_to_form("Timbangan", row.name),
					row.no_polisi or row.license_number or _("tanpa no polisi"),
					keterangan,
				)
			)

		frappe.msgprint(
			_("Masih ada {0} timbangan hari ini yang belum disubmit:").format(frappe.bold(len(draft)))
			+ "<ul>{0}</ul>".format("".join(baris)),
			title=_("Timbangan Belum Diselesaikan"),
			indicator="orange",
		)

	def update_spb_weight(self):
		"""Salin hasil timbang ke SPB.

		Dipisah dari on_submit supaya bisa dipanggil ulang saat janjang di SPB
		berubah sesudah timbangan disubmit (lihat create_or_update di Surat
		Pengantar Buah) — tanpa ikut menjalankan lagi make_tbs_ledger yang akan
		menggandakan TBS Ledger Entry.

		Dispatch punya jalurnya sendiri (update_spb_weight_dispatch); pemilahannya
		di sini supaya pemanggil dari Surat Pengantar Buah ikut benar.
		"""
		if not self.spb:
			return

		if self.type == "Dispatch":
			self.update_spb_weight_dispatch()
			return

		spb_doc = frappe.get_doc("Surat Pengantar Buah", self.spb)
		spb_doc.in_weight = self.bruto
		spb_doc.out_weight = self.tara
		spb_doc.total_weight = self.netto or self.bruto - self.tara
		spb_doc.in_time = self.weight_in_time
		spb_doc.out_time = self.weight_out_time
		spb_doc.workflow_state = "Weighed"
		# Pabrik yang menerima buah ini baru pasti di timbangannya: `unit` di sini
		# dipaksa ke unit ber-mill 1 milik company, sedangkan SPB cuma tahu kebun
		# pengirimnya. Field `pabrik` di SPB tidak dipakai — itu Link Mill Master
		# dan isian tangan.
		spb_doc.unit_pabrik = self.unit
		# SPB yang dibuat otomatis dari Security Check Point belum punya detail
		# blok, jadi total_janjang-nya masih 0 saat ditimbang
		spb_doc.bjr = flt(spb_doc.total_weight / spb_doc.total_janjang) if spb_doc.total_janjang else 0

		# netto dibagi menurut persentase tiap baris, bukan disalin utuh ke semua
		# baris. dulu tiap baris membawa netto penuh, jadi dua baris blok yang sama
		# sama-sama terhitung sebesar satu truk
		spb_doc.bagi_berat_ke_baris(spb_doc.total_weight)

		for row in spb_doc.details:
			row.db_update()

		spb_doc.db_update()
		submit_spb_tertimbang(spb_doc)

	def update_spb_weight_dispatch(self):
		"""Salin hasil timbang TBS yang dijual ke pabrik luar ke SPB-nya.

		Hanya company Manual Timbangan. SPB ke pabrik luar memegang dua berat,
		yang selama ini diketik lewat tombol Weighbridge di form SPB:

		- Internal: timbangan sendiri. Truk masuk kosong dan keluar bermuatan —
		  calculate_total_weight di SPB menghitungnya out - in — jadi tara ke
		  `in_weight_internal` dan bruto ke `out_weight_internal`.
		- Mill: timbangan pembeli, yang di sini timbangan eksternal. Truk datang
		  bermuatan, jadi bruto eksternal ke `in_weight`. Beratnya netto 2
		  eksternal — yang dibayar pembeli, sama dengan qty DN (berat_kirim) —
		  jadi potongan sortasi eksternal dalam kg ditulis ke `mill_cut`, supaya
		  in - out - mill_cut di SPB (calculate_total_weight) tetap sama hasilnya.

		Selama netto eksternal kosong — kiriman API yang dikecualikan
		validate_berat — yang ditulis cuma berat internal, dan SPB tidak ditandai
		Weighed supaya tombol Mill di SPB masih ada untuk mengisinya.
		"""
		if not cint(self.manual_timbangan):
			return

		spb_doc = frappe.get_doc("Surat Pengantar Buah", self.spb)
		spb_doc.in_weight_internal = flt(self.tara)
		spb_doc.out_weight_internal = flt(self.bruto)
		spb_doc.total_weight_internal = flt(self.netto) or flt(self.bruto) - flt(self.tara)
		spb_doc.in_time_internal = self.weight_in_time
		spb_doc.out_time_internal = self.weight_out_time

		if flt(self.netto_eksternal):
			spb_doc.in_weight = flt(self.bruto_eksternal)
			spb_doc.out_weight = flt(self.tara_eksternal)
			spb_doc.mill_cut = flt(self.netto_eksternal) - flt(self.netto_2_eksternal)
			spb_doc.total_weight = flt(self.netto_2_eksternal)
			spb_doc.workflow_state = "Weighed"

		# SPB dari pos penjagaan bisa belum punya rincian blok, jadi janjangnya 0
		if spb_doc.total_janjang:
			spb_doc.bjr = flt(spb_doc.total_weight / spb_doc.total_janjang)
			spb_doc.bjr_internal = flt(spb_doc.total_weight_internal / spb_doc.total_janjang)

		spb_doc.bagi_berat_ke_baris(spb_doc.total_weight)

		for row in spb_doc.details:
			row.db_update()

		spb_doc.db_update()
		submit_spb_tertimbang(spb_doc)

	def on_cancel(self):
		self.ignore_linked_doctypes = (
			"TBS Ledger Entry",
			"Sortasi"
		)
		
		if self.type == "Receive":
			reverse_tbs_ledger(self.name)
			# repost_qty_tbs(self.kode_barang,add_days(self.posting_date,-7))
			repost_qty_tbs(
				from_date=add_days(self.posting_date,-7),
				item_code=self.kode_barang
			)
		
		if sort_name:=frappe.db.get_value("Sortasi",{"no_timbangan": self.name}):
			sort_doc = frappe.get_doc("Sortasi",sort_name)
			if sort_doc.docstatus == 1:
				sort_doc.cancel()

		if self.type == "Dispatch":
			self.cancel_sales_invoices()
		elif self.type == "Return":
			self.cancel_delivery_note_retur()

		hitung_ulang_setelah_timbangan(self)
		hitung_ulang_sounding_setelah_timbangan(self)

	def map_api_ticket_number(self):
		if self.owner and "api@sth" in self.owner and self.trans_no == self.ticket_number:
			self.api_ticket_number = self.spb
			self.ticket_number = ""
			spb_name = frappe.db.get_value("Surat Pengantar Buah", {"trans_no": self.api_ticket_number}, "name")
			self.spb = spb_name or ""

			if self.type == "Wb Pabrik":
				self.type = "Receive"
				self.receive_type = "TBS Internal" 
				self.jumlah_janjang = self.total_janjang

	def validate_ticket(self):
		if frappe.db.exists("Timbangan",{"ticket_number": self.ticket_number,"docstatus":1}):
			frappe.throw("Ticket has been used before")
	
	def validate_qty_do(self):
		if not self.do_no:
			self.qty_do = 0
			self.qty_do_2 = 0
			self.sisa_do = 0
			self.sisa_do_2 = 0
			return

		# Sisa DO dihitung ulang tiap simpan. Dulu kedua field ini cuma diisi JS
		# waktu reference_do_item atau no_do_2 diubah, jadi angkanya berhenti di
		# keadaan saat timbangannya dibuat — dan tidak pernah ikut turun waktu
		# Delivery Note lain memakan DO yang sama. Yang menulis ulang sesudah DN
		# ada: perbarui_sisa_do_timbangan, dipanggil dari hook Delivery Note.
		self.sisa_do = format_sisa(hitung_sisa_do(self.do_no, self.kode_barang))
		if self.no_do_2:
			self.sisa_do_2 = format_sisa(hitung_sisa_do(self.no_do_2, self.kode_barang))
		else:
			self.sisa_do_2 = 0

		# Return mengembalikan barang ke DO, bukan memakannya, jadi tidak dibatasi
		# sisa DO. Dulu ikut dicek seperti Dispatch: DO yang sudah terkirim penuh
		# bersisa 0, dan Return-nya ditolak "Jumlah Netto melebihi qty DO".
		# Batas Return adalah sisa retur Delivery Note asalnya (get_baris_dn_asal).
		if self.type == "Return":
			self.qty_do = 0
			self.qty_do_2 = 0
			return

		# dilantai di 0: sisa DO 1 bisa minus kalau timbangan lain sudah memakannya
		# lebih dari qty DO-nya. Tanpa ini qty_do ikut minus, dan DN DO 1 dibuat
		# dengan qty negatif sehingga submit-nya ditolak.
		sisa_do_1 = max(0.0, self.get_sisa_do_available(self.do_no))
		berat = self.berat_kirim()
		self.qty_do = min(berat, sisa_do_1)
		remaining = berat - self.qty_do

		if remaining > 0:
			if not self.no_do_2:
				frappe.throw(f"Jumlah Netto melebihi qty DO {self.do_no} (sisa: {sisa_do_1}). Isi Delivery Order No 2 untuk menampung kelebihannya.")

			sisa_do_2 = self.get_sisa_do_available(self.no_do_2)
			if remaining > sisa_do_2:
				frappe.throw(f"Jumlah Netto melebihi qty DO {self.do_no} dan {self.no_do_2}. Kelebihan: {remaining - sisa_do_2}")

			self.qty_do_2 = remaining
		else:
			self.qty_do_2 = 0

	def get_sisa_do_available(self, do_no):
		"""Sisa qty DO yang belum dibebani timbangan lain (draft ikut dihitung)."""
		qty_do = frappe.db.get_value("Delivery Order Item",{"item_code":self.kode_barang,"parent": do_no},["qty"])

		# Yang dibebankan timbangan lain ke DO 1 bukan netto penuhnya melainkan
		# qty_do — sisanya ditampung DO 2. Dulu yang dijumlahkan netto_2, jadi
		# tiap timbangan yang terbelah ke dua DO terhitung memakan DO 1 sebesar
		# netto penuh dan sisa DO 1 bisa jadi minus.
		#
		# Yang tidak memakai DO 2 tetap dihitung senetto_2-nya: itu yang dipakai
		# create_delivery_notes, sekaligus menutup timbangan lama dari sebelum ada
		# fitur dua DO yang qty_do-nya tidak pernah terisi. Dispatch Manual
		# Timbangan dihitung senetto 2 eksternalnya, seperti di berat_kirim —
		# dirumuskan dari netto eksternal karena timbangan dari sebelum ada
		# sortasi eksternal belum punya netto_2_eksternal.
		#
		# Return justru mengembalikan qty ke DO, jadi dihitung minus — tapi hanya
		# yang sudah submit, karena baru saat itu DN Return-nya dibuat. Draft
		# Return yang belum tentu jadi tidak boleh membuka jatah DO lebih dulu.
		# Dulu Return ikut dijumlahkan sebagai pemakaian, jadi sisa DO malah turun.
		qty_timbangan = frappe.db.sql("""
			SELECT SUM(CASE WHEN type = 'Return' THEN
								(CASE WHEN docstatus = 1 THEN -COALESCE(netto_2, 0) ELSE 0 END)
							WHEN COALESCE(no_do_2, '') = '' THEN
								(CASE WHEN type = 'Dispatch' AND manual_timbangan = 1
										AND COALESCE(netto_eksternal, 0) > 0
									  THEN netto_eksternal * (1 - COALESCE(sortasi_eksternal, 0) / 100)
									  ELSE COALESCE(netto_2, 0) END)
						   ELSE COALESCE(qty_do, 0) END)
			FROM `tabTimbangan`
			WHERE do_no = %(do_no)s
			  AND name != %(name)s
			  AND kode_barang = %(kode_barang)s
			  AND docstatus != 2
		""", {"do_no": do_no, "name": self.name or "", "kode_barang": self.kode_barang})[0][0]

		qty_timbangan_2 = frappe.db.get_value("Timbangan",filters={"no_do_2":do_no,"name":["!=",self.name],"kode_barang": self.kode_barang,"docstatus":["!=",2]},fieldname=["sum(qty_do_2) as qty"])
		return flt(qty_do) - flt(qty_timbangan) - flt(qty_timbangan_2)

	def catatan_dua_do(self, urutan):
		"""Keterangan pembagian netto ke DO 1 dan DO 2 untuk DN/SI timbangan ini.

		Ditulis ke instructions Delivery Note dan remarks Sales Invoice, yang
		tidak dicetak, supaya dari DN atau SI DO 2 terbaca bahwa ia menampung
		kekurangan DO 1, dan berapa Kg yang diambil dari masing-masing DO.
		Kosong kalau timbangan ini cuma memakai satu DO.
		"""
		if not self.no_do_2 or flt(self.qty_do_2) <= 0:
			return None

		berat = fmt_kg(flt(self.qty_do) + flt(self.qty_do_2))
		qty_1, qty_2 = fmt_kg(self.qty_do), fmt_kg(self.qty_do_2)

		if urutan == 1:
			return _(
				"Timbangan {0} netto {1} Kg dibagi dua DO: {2} Kg dari DO ini ({3}), "
				"kekurangan {4} Kg dilanjutkan ke DO 2 {5}."
			).format(self.name, berat, qty_1, self.do_no, qty_2, self.no_do_2)

		if flt(self.qty_do) > 0:
			return _(
				"Pelengkap DO 1 {0}: DO 1 hanya tersisa {1} Kg, jadi {2} Kg dari netto {3} Kg "
				"Timbangan {4} ditampung DO 2 ini ({5})."
			).format(self.do_no, qty_1, qty_2, berat, self.name, self.no_do_2)

		return _(
			"Pengganti DO 1 {0} yang sudah habis: seluruh netto {1} Kg Timbangan {2} "
			"ditampung DO 2 ini ({3})."
		).format(self.do_no, qty_2, self.name, self.no_do_2)

	def create_delivery_notes(self):
		dn_names = []

		# qty_do 0 berarti DO 1 sudah habis dan seluruh netto ditampung DO 2, jadi
		# DN untuk DO 1 tidak dibuat sama sekali. Fallback ke berat_kirim cuma
		# untuk timbangan yang tidak memakai DO 2.
		if flt(self.qty_do) > 0 or not self.no_do_2:
			dn1 = make_delivery_note(self.name, do_no=self.do_no, qty=self.qty_do or self.berat_kirim())
			dn1.instructions = self.catatan_dua_do(1)
			dn1.insert()
			dn1.submit()
			self.db_set('delivery_note', dn1.name)
			dn_names.append(dn1.name)

		if self.no_do_2 and flt(self.qty_do_2) > 0:
			dn2 = make_delivery_note(self.name, do_no=self.no_do_2, qty=self.qty_do_2)
			dn2.instructions = self.catatan_dua_do(2)
			dn2.insert()
			dn2.submit()
			self.db_set('delivery_note_2', dn2.name)
			dn_names.append(dn2.name)

		frappe.msgprint(
			msg=f"Delivery Note {', '.join(dn_names)} has been created and submitted",
			title="Delivery Note Created",
			indicator="green"
		)

	def create_sales_invoices(self):
		"""Sales Invoice langsung dari DO untuk Dispatch company Manual Timbangan.

		Penjualan di company ini tidak menggerakkan stok, jadi tidak ada Delivery
		Note: yang ditagih langsung netto 2 eksternal lewat invoice tanpa update
		stock. Pembagiannya ke DO 1 dan DO 2 sama dengan create_delivery_notes.
		"""
		si_names = []

		if flt(self.qty_do) > 0 or not self.no_do_2:
			si1 = make_sales_invoice(self.name, do_no=self.do_no, qty=self.qty_do or self.berat_kirim())
			si1.remarks = self.catatan_dua_do(1) or si1.remarks
			si1.insert()
			si1.submit()
			self.db_set("sales_invoice", si1.name)
			si_names.append(si1.name)

		if self.no_do_2 and flt(self.qty_do_2) > 0:
			si2 = make_sales_invoice(self.name, do_no=self.no_do_2, qty=self.qty_do_2)
			si2.remarks = self.catatan_dua_do(2) or si2.remarks
			si2.insert()
			si2.submit()
			self.db_set("sales_invoice_2", si2.name)
			si_names.append(si2.name)

		frappe.msgprint(
			msg=_("Sales Invoice {0} sudah dibuat dan disubmit").format(", ".join(si_names)),
			title=_("Sales Invoice Dibuat"),
			indicator="green"
		)

	def cancel_sales_invoices(self):
		"""Batalkan Sales Invoice yang dibuat create_sales_invoices.

		Field sales_invoice dan sales_invoice_2 bertipe Data, jadi Frappe tidak
		menahan cancel timbangan selama invoicenya masih submitted — tanpa ini
		piutangnya tertinggal dan delivered_qty DO tidak kembali. Yang kembali
		mengurangi delivered_qty adalah before_cancel Sales Invoice sendiri
		(update_delivered_do).

		Hak akses Sales Invoice dilewati: yang berhak membatalkan timbangan berhak
		membatalkan invoicenya. Invoice yang sudah punya pembayaran tetap ditolak
		cancel-nya oleh ERPNext, dan
		penolakan itu ikut menggagalkan cancel timbangan ini: pembayarannya yang
		dibereskan dulu.
		"""
		si_names = []

		for si_name in (self.sales_invoice, self.sales_invoice_2):
			if not si_name or frappe.db.get_value("Sales Invoice", si_name, "docstatus") != 1:
				continue

			si = frappe.get_doc("Sales Invoice", si_name)
			# Kerani timbangan belum tentu boleh cancel Sales Invoice, padahal
			# invoice ini cuma turunan otomatis timbangannya.
			si.flags.ignore_permissions = True
			si.cancel()
			si_names.append(si_name)

		if si_names:
			frappe.msgprint(
				msg=_("Sales Invoice {0} ikut dibatalkan").format(", ".join(si_names)),
				title=_("Sales Invoice Dibatalkan"),
				indicator="orange"
			)

	def perlu_dn_retur(self):
		"""Timbangan Return atas DO mengembalikan barang dari Delivery Note asalnya.

		Tanpa DN Return, delivered_qty DO dan Sales Order tidak turun dan stoknya
		tidak masuk lagi, padahal get_sisa_do_available sudah menghitung netto
		minus timbangan Return sebagai sisa DO. Timbangan Dispatch berikutnya lalu
		membuat DN atas sisa itu dan ditolak status updater ERPNext ("Limit
		Crossed") karena Sales Order Item-nya sudah terkirim penuh.

		Company Manual Timbangan dilewati: kirimannya lewat Sales Invoice, bukan
		Delivery Note.
		"""
		return (
			self.type == "Return"
			and bool(self.do_no)
			and not cint(self.manual_timbangan)
			and self.qty_retur() > 0
		)

	def qty_retur(self):
		return abs(flt(self.berat_kirim()))

	def isi_delivery_note_asal(self):
		if not self.perlu_dn_retur():
			self.delivery_note_asal = None
			return

		if not self.delivery_note_asal:
			self.delivery_note_asal = cari_delivery_note_asal(self)
			return

		if not get_baris_dn_asal(self, self.delivery_note_asal):
			frappe.throw(
				_("Delivery Note {0} bukan kiriman {1} dari DO {2} yang sisa returnya cukup untuk {3}.").format(
					frappe.bold(self.delivery_note_asal),
					frappe.bold(self.kode_barang),
					frappe.bold(self.do_no),
					format_sisa(self.qty_retur()),
				)
			)

	def validate_delivery_note_asal(self):
		if self.perlu_dn_retur() and not self.delivery_note_asal:
			frappe.throw(
				_("Tidak ada Delivery Note dari DO {0} dengan No Polisi atau License Number yang sama. Pilih Delivery Note Asal secara manual.").format(
					frappe.bold(self.do_no)
				)
			)

	def create_delivery_note_retur(self):
		from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_return

		baris_asal = get_baris_dn_asal(self, self.delivery_note_asal)
		dn = make_sales_return(self.delivery_note_asal)

		# Yang dikembalikan hanya barang dan DO timbangan ini, sebanyak netto
		# timbangannya. delivery_order_item no_copy di DN Item, jadi disalin
		# sendiri: update_delivered_do memakainya untuk menurunkan delivered_qty DO.
		dn.items = [d for d in dn.items if d.dn_detail == baris_asal.name]
		for d in dn.items:
			d.qty = -self.qty_retur()
			d.stock_qty = d.qty * flt(d.conversion_factor or 1)
			d.delivery_order_item = baris_asal.delivery_order_item
			d.timbangan = self.name

		dn.timbangan_ref = self.name
		dn.set_posting_time = 1
		dn.posting_date = self.posting_date
		if self.get("posting_time"):
			dn.posting_time = self.posting_time
		self.majukan_jam_dn_retur(dn)

		dn.run_method("calculate_taxes_and_totals")
		dn.insert()

		# Status updater returned_qty (Sales Order Item dan DN asal) dipasang
		# DeliveryNote.__init__ hanya kalau is_return sudah terisi, sedangkan
		# make_sales_return mengisinya sesudah dokumennya dibuat. Dimuat ulang
		# supaya submit-nya ikut menulis returned_qty.
		dn = frappe.get_doc("Delivery Note", dn.name)
		dn.submit()
		self.db_set("delivery_note", dn.name)

		frappe.msgprint(
			msg=_("Delivery Note Return {0} atas {1} has been created and submitted").format(dn.name, self.delivery_note_asal),
			title=_("Delivery Note Return Created"),
			indicator="green"
		)

	def majukan_jam_dn_retur(self, dn):
		"""Jam DN Return dimajukan ke 1 detik setelah DN asal kalau di tanggal yang
		sama jamnya lebih awal, karena ERPNext menolak retur yang mendahului DN-nya.

		Jam timbangannya sendiri tidak diubah. Beda tanggal dibiarkan ditolak: itu
		salah tanggal atau salah pilih DN, bukan selisih jam.
		"""
		asal = frappe.db.get_value(
			"Delivery Note", self.delivery_note_asal, ["posting_date", "posting_time"], as_dict=True
		)
		if getdate(dn.posting_date) != getdate(asal.posting_date):
			return

		waktu_asal = get_datetime(f"{asal.posting_date} {asal.posting_time or '00:00:00'}")
		if get_datetime(f"{dn.posting_date} {dn.posting_time or '00:00:00'}") >= waktu_asal:
			return

		waktu_baru = add_to_date(waktu_asal, seconds=1)
		# DN asal di detik terakhir hari itu: jamnya disamakan supaya tidak pindah tanggal
		if waktu_baru.date() != waktu_asal.date():
			waktu_baru = waktu_asal

		jam_lama = dn.posting_time
		dn.posting_time = waktu_baru.strftime("%H:%M:%S.%f")
		frappe.msgprint(
			_("Jam DN Return dimajukan dari {0} ke {1} karena lebih awal dari {2}.").format(
				format_time(jam_lama), format_time(dn.posting_time), frappe.bold(self.delivery_note_asal)
			),
			title=_("Jam Retur Disesuaikan"),
			indicator="orange",
		)

	def cancel_delivery_note_retur(self):
		"""Field delivery_note bertipe Data, jadi seperti cancel_sales_invoices DN
		Return-nya dibatalkan sendiri supaya delivered_qty DO dan stoknya kembali."""
		if not self.delivery_note or frappe.db.get_value("Delivery Note", self.delivery_note, "docstatus") != 1:
			return

		frappe.get_doc("Delivery Note", self.delivery_note).cancel()
		frappe.msgprint(
			msg=_("Delivery Note Return {0} ikut dibatalkan").format(self.delivery_note),
			title=_("Delivery Note Dibatalkan"),
			indicator="orange"
		)

	def make_tbs_ledger(self):
		create_tbs_ledger(frappe._dict({
			"item_code": self.kode_barang,
			"posting_date": self.posting_date,
			"posting_time" : self.posting_time,
			"posting_datetime": get_datetime(f"{self.posting_date} {self.posting_time}"),
			"type": self.receive_type,
			"voucher_type": self.doctype,
			"voucher_no": self.name,
			"balance_qty": self.netto_2,
		}))


def timbangan_dari_api(doc):
	"""Timbangan ini tersimpan dari kiriman API.

	Bisa dipakai untuk dokumen maupun baris get_all yang membawa owner dan
	api_ticket_number. api_ticket_number hanya diisi map_api_ticket_number, jadi
	ikut jadi penanda walau pemiliknya kelak berganti. trans_no tidak dipakai:
	Timbangan salinan Administrator juga punya trans_no yang berbeda dengan
	namanya.
	"""
	return "api@sth" in cstr(doc.get("owner")) or bool(doc.get("api_ticket_number"))


@frappe.whitelist()
def get_spb_detail(spb):
	spb_details = frappe.db.sql("""
		select stp.blok,b.tahun_tanam, stp.qty as jumlah_janjang, b.unit, b.divisi, stp.total_janjang 
		from `tabSPB Timbangan Pabrik` stp
		join `tabBlok` b on b.name = stp.blok
		where stp.parent = %s
		order by stp.idx
	""",[spb],as_dict=True)

	return spb_details


def submit_spb_tertimbang(spb_doc):
	"""Submit SPB yang baru ditandai Weighed tapi masih draft.

	State Weighed ber-doc_status 1, tapi update_spb_weight menulisnya lewat
	db_update, yang tidak ikut menggeser docstatus. SPB yang belum di-Approve
	kebun — biasa di ASOE — jadi berhenti di "Weighed tapi draft": tidak
	terambil Rekap Timbangan Panen yang hanya membaca SPB submit, dan tidak bisa
	disubmit dari form karena workflow tidak punya transisi dari Weighed.

	Gagal validasi SPB tidak boleh menahan truk di timbangan, jadi submit-nya
	di dalam savepoint: berat yang sudah tertulis tetap, SPB-nya tetap draft,
	dan kegagalannya dicatat di Error Log serta disebut ke operator.
	"""
	if spb_doc.docstatus != 0 or spb_doc.workflow_state != "Weighed":
		return

	# Pesan dari validate SPB yang gagal dibuang semua, bukan cuma yang terakhir,
	# supaya operator hanya melihat satu peringatan di bawah.
	jumlah_pesan = len(frappe.local.message_log)
	frappe.db.savepoint("submit_spb_tertimbang")
	try:
		doc = frappe.get_doc("Surat Pengantar Buah", spb_doc.name)
		doc.flags.ignore_permissions = True
		doc.submit()
	except Exception as e:
		# Error database (deadlock, timeout) bisa sudah menggulung seluruh
		# transaksi di MariaDB beserta savepoint-nya, jadi dibiarkan naik.
		if isinstance(e, pymysql.Error):
			raise
		frappe.db.rollback(save_point="submit_spb_tertimbang")
		del frappe.local.message_log[jumlah_pesan:]
		frappe.log_error(
			title=_("SPB {0} gagal disubmit setelah ditimbang").format(spb_doc.name),
			reference_doctype="Surat Pengantar Buah",
			reference_name=spb_doc.name,
		)
		frappe.msgprint(
			_("SPB {0} sudah ditimbang tapi gagal disubmit, jadi belum masuk Rekap Timbangan Panen: {1}").format(
				get_link_to_form("Surat Pengantar Buah", spb_doc.name), frappe.utils.strip_html(str(e))
			),
			title=_("SPB Belum Tersubmit"),
			indicator="orange",
		)


# Kolom yang benar-benar dibaca dari rincian blok. `idx` diurus penyisipnya.
KOLOM_SPB_DETAIL = ("blok", "tahun_tanam", "unit", "divisi", "jumlah_janjang", "total_janjang")


def sinkronkan_spb_detail(timbangan, docstatus, spb):
	"""Tulis ulang rincian blok satu Timbangan dari SPB-nya, langsung lewat db.

	Dua pemanggilnya sama-sama menyentuh dokumen yang sudah submit: resync dari
	Surat Pengantar Buah waktu rincian SPB dikoreksi kiriman API, dan patch
	isi_spb_detail_timbangan untuk dokumen lama. Barisnya disisipkan lewat
	db_insert, bukan doc.save(), supaya validate dan on_submit tidak jalan ulang
	di tiket yang stok dan TBS Ledger-nya sudah jadi.

	SPB yang belum punya rincian dilewati, dan rincian tiket tidak pernah
	dikosongkan: SPB stub dari pos penjagaan memang baru berisi janjang beberapa
	saat sesudah truknya ditimbang.

	`modified` induknya ikut naik supaya sinkronisasi inkremental EPCS lewat
	modified_after melihat tiketnya lagi.

	Balikan: True kalau ada yang berubah.
	"""
	baru = get_spb_detail(spb) if spb else []
	if not baru:
		return False

	lama = frappe.get_all(
		"Timbangan SPB Detail",
		filters={"parent": timbangan, "parenttype": "Timbangan"},
		fields=list(KOLOM_SPB_DETAIL),
		order_by="idx",
		limit_page_length=0,
	)

	if _spb_detail_sama(lama, baru):
		return False

	frappe.db.delete("Timbangan SPB Detail", {"parent": timbangan, "parenttype": "Timbangan"})

	for idx, row in enumerate(baru, start=1):
		baris = frappe.new_doc("Timbangan SPB Detail")
		baris.update({kolom: row.get(kolom) for kolom in KOLOM_SPB_DETAIL})
		baris.parent = timbangan
		baris.parenttype = "Timbangan"
		baris.parentfield = "spb_detail"
		baris.idx = idx
		# barisnya harus seragam dengan induknya, supaya query yang menyaring
		# docstatus tidak melihat baris draft menempel di tiket yang sudah submit
		baris.docstatus = cint(docstatus)
		baris.db_insert()

	frappe.db.set_value("Timbangan", timbangan, "modified", now(), update_modified=False)

	return True


def _spb_detail_sama(lama, baru):
	"""Dua daftar rincian sama kalau isinya sama baris per baris."""
	if len(lama) != len(baru):
		return False

	for baris_lama, baris_baru in zip(lama, baru):
		for kolom in KOLOM_SPB_DETAIL:
			nilai_lama = baris_lama.get(kolom)
			nilai_baru = baris_baru.get(kolom)

			if kolom in ("jumlah_janjang", "total_janjang"):
				if abs(flt(nilai_lama) - flt(nilai_baru)) > 0.001:
					return False
			elif (nilai_lama or "") != (nilai_baru or ""):
				return False

	return True


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_spb_available(doctype, txt, searchfield, start, page_len, filters):
	"""Pilihan SPB untuk Timbangan, yang paling mungkin dicari di atas.

	Urutannya: yang belum ditimbang dan sudah lewat pos penjagaan, lalu yang
	belum ditimbang tanpa Security Check Point, lalu yang sudah ditimbang.
	SPB tanpa SCP tetap boleh dipilih karena memang ada SPB yang tidak lewat
	pos. Yang sudah ditimbang juga tidak dibuang: satu SPB bisa ditimbang
	lebih dari sekali, cuma ditaruh paling bawah supaya tidak menimbun yang
	masih menunggu.

	"Sudah ditimbang" dibaca dari Timbangan aktif atau workflow_state Weighed,
	karena SPB lama banyak yang Weighed tanpa dokumen Timbangan yang merujuknya.
	Draft tetap ikut: SPB yang dibuat pos penjagaan dari kiriman API masih
	draft sampai rincian bloknya datang (lihat get_or_create_spb).

	Ketikan dicocokkan ke nama, trans_no, dan no polisi, sebab operator lebih
	sering memegang nomor kiriman atau plat daripada nama dokumen.
	"""
	filters = filters or {}
	params = {
		"txt": f"%{txt}%",
		"start": start,
		"page_len": page_len,
		"company": filters.get("company"),
	}
	kondisi_company = "and spb.company = %(company)s" if params["company"] else ""

	return frappe.db.sql(f"""
		select spb.name, spb.trans_no, spb.no_polisi, spb.posting_date
		from `tabSurat Pengantar Buah` spb
		where spb.docstatus < 2
			and (spb.name like %(txt)s or spb.trans_no like %(txt)s or spb.no_polisi like %(txt)s)
			{kondisi_company}
		order by
			(spb.workflow_state = 'Weighed' or exists(
				select 1 from `tabTimbangan` t where t.spb = spb.name and t.docstatus < 2
			)),
			not exists(
				select 1 from `tabSecurity Check Point` scp where scp.spb = spb.name and scp.docstatus = 1
			),
			spb.posting_date desc,
			spb.name desc
		limit %(start)s, %(page_len)s
	""", params)

@frappe.whitelist()
def make_delivery_note(source_name, do_no=None, qty=None, target_doc=None):

	def set_missing_values(source, target):
		target.set_posting_time = 1
		effective_do_no = do_no or source.do_no

		if source.driver_name:
			# Cari driver berdasarkan driver_name
			driver = frappe.db.get_value('Driver', {'full_name': source.driver_name}, 'name')
			if driver:
				target.driver = driver
				target.driver_name = source.driver_name

		if source.transportir:
			# Cari transporter berdasarkan transportir
			transporter = frappe.db.get_value('Supplier', {'supplier_name': source.transportir, 'is_transporter': 1}, 'name')
			if transporter:
				target.transporter = transporter
				target.transporter_name = source.transportir

		# Set values from Delivery Order if effective_do_no exists
		if effective_do_no:
			do_doc = frappe.get_doc("Delivery Order", effective_do_no)
			target.delivery_order = effective_do_no
			target.customer = do_doc.customer
			target.penandatangan = do_doc.penandatangan
			target.jabatan_penandatangan = do_doc.jabatan_penandatangan
			target.unit = do_doc.unit
			target.komoditi = do_doc.komoditi
			target.tempat_penyerahan = do_doc.tempat_penyerahan
			target.jenis_berikat = do_doc.jenis_berikat
			# Copy child table keterangan_per_komoditi
			if do_doc.keterangan_per_komoditi:
				for row in do_doc.keterangan_per_komoditi:
					target.append('keterangan_per_komoditi', {
						'parameter': row.parameter,
						'keterangan': row.keterangan
					})

			if source.kode_barang and source.netto:
				fields_to_remove = ["doctype", "name", "owner","creation", "modified", "modified_by","idx"]
				item = next((r for r in do_doc.items if r.item_code == source.kode_barang),[])
				new_item = copy.deepcopy(item)
				new_item = new_item.as_dict()
				new_item.qty = flt(qty) if qty is not None else source.berat_kirim()
				new_item.timbangan = source.name
				new_item.delivery_order_item = item.name

				for f in fields_to_remove:
					new_item.pop(f, None)

				target.append("items",new_item)

		target.run_method("set_missing_values")
		target.run_method("calculate_taxes_and_totals")


	doclist = get_mapped_doc(
		"Timbangan",
		source_name,
		{
			"Timbangan": {
				"doctype": "Delivery Note",
				"field_map": {
					"name": "timbangan_ref",
					# posting_date tidak ikut tersalin sendiri karena no_copy, jadi
					# disebut di sini: DN mengikuti tanggal timbangannya, bukan tanggal
					# DN itu dibuat. set_posting_time di set_missing_values yang menjaga
					# validate_posting_time tidak menimpanya lagi dengan hari ini.
					"posting_date": "posting_date",
					"company": "company",
					"driver_name": "driver_name",
					"transportir": "transporter_name",
					"license_number": "lr_no",
					"do_no": "delivery_order"
				}
			},
		},
		target_doc,
		set_missing_values
	)

	for row in doclist.items:
		if row.item_code:
			default = get_item_default(row.item_code, doclist.company, doclist.get("unit"))
			if default.get("name"):
				row.warehouse = default.default_warehouse
	
	return doclist

def make_sales_invoice(source_name, do_no=None, qty=None):
	"""Sales Invoice Pengiriman tanpa update stock untuk satu DO timbangan ini.

	Pengganti make_delivery_note untuk company Manual Timbangan. Harga, Sales
	Order, dan atribut penjualan diambil dari baris DO barang ini, seperti
	Delivery Note mengambilnya. timbangan_ref dan delivery_order yang membuat
	invoice ini dikenali sebagai pengganti DN: delivered_qty DO ditambah dari
	sini (lihat update_delivered_do di sales_invoice), dan jurnal selisih
	timbang yang butuh DN dilewati.
	"""
	source = frappe.get_doc("Timbangan", source_name)
	do_no = do_no or source.do_no
	do_doc = frappe.get_doc("Delivery Order", do_no)

	item = next((r for r in do_doc.items if r.item_code == source.kode_barang), None)
	if not item:
		frappe.throw(_("Barang {0} tidak ada di Delivery Order {1}.").format(
			frappe.bold(source.kode_barang), get_link_to_form("Delivery Order", do_no)
		))

	si = frappe.new_doc("Sales Invoice")
	si.company = source.company
	si.customer = do_doc.customer
	# Invoice mengikuti tanggal timbangannya, sama dengan DN
	si.set_posting_time = 1
	si.posting_date = source.posting_date
	si.posting_time = source.posting_time
	si.update_stock = 0
	si.jenis_penagihan = "Pengiriman"
	si.timbangan_ref = source.name
	si.delivery_order = do_no

	si.currency = do_doc.currency
	si.conversion_rate = do_doc.conversion_rate
	si.selling_price_list = do_doc.selling_price_list
	si.price_list_currency = do_doc.price_list_currency
	si.plc_conversion_rate = do_doc.plc_conversion_rate

	si.unit = do_doc.unit
	si.komoditi = do_doc.komoditi
	si.tempat_penyerahan = do_doc.tempat_penyerahan
	si.jenis_berikat = do_doc.jenis_berikat
	for row in do_doc.get("keterangan_per_komoditi") or []:
		si.append("keterangan_per_komoditi", {
			"parameter": row.parameter,
			"keterangan": row.keterangan,
		})

	sales_order = item.against_sales_order or do_doc.sales_order
	if sales_order:
		si.no_kontrak_external = frappe.db.get_value("Sales Order", sales_order, "no_kontrak_external")

	qty = flt(qty) if qty is not None else source.berat_kirim()

	si.append("items", {
		"item_code": item.item_code,
		"item_name": item.item_name,
		"description": item.description,
		"uom": item.uom,
		"stock_uom": item.stock_uom,
		"conversion_factor": item.conversion_factor,
		"qty": qty,
		# qty-nya sudah netto 2 eksternal — timbangan pembeli — jadi berat
		# timbang customer sama persis dengannya
		"qty_timbang_customer": qty,
		"price_list_rate": item.price_list_rate,
		"rate": item.rate,
		"item_tax_template": item.item_tax_template,
		"cost_center": item.cost_center,
		"project": item.project,
		"sales_order": sales_order,
		"so_detail": item.so_detail,
	})

	si.run_method("set_missing_values")
	si.run_method("calculate_taxes_and_totals")

	return si

@frappe.whitelist()
def make_purchase_receipt(source_name, target_doc=None):
	
	def set_missing_values(source, target):
		target.run_method("set_missing_values")
		target.run_method("calculate_taxes_and_totals")
	
	doclist = get_mapped_doc(
		"Timbangan",
		source_name,
		{
			"Timbangan": {
				"doctype": "Purchase Receipt",
				"field_map": {
					"name": "timbangan_ref", 
					"company": "company",
					"transportir": "transporter_name",
					"license_number": "lr_no",
					# supplier ikut dipetakan supaya set_missing_values di atas sudah
					# melihatnya; kalau baru diisi sesudah get_mapped_doc, alamat dan
					# kontak supplier tidak ikut terisi.
					"supplier": "supplier",
				}
			},
		},
		target_doc,
		set_missing_values
	)
	
	source_doc = frappe.get_doc("Timbangan", source_name)
	
	if source_doc.kode_barang and source_doc.netto:
		baris = {
			'item_code': source_doc.kode_barang,
			'qty': source_doc.netto_2,
			'timbangan': source_doc.name
		}
		baris.update(get_referensi_po(source_doc))
		doclist.append('items', baris)
	
	return doclist


def get_referensi_po(source_doc):
	"""Kolom baris Purchase Receipt yang mengikatnya ke baris PO.

	Tanpa purchase_order_item, Purchase Receipt tidak pernah menutup PO-nya:
	received_qty di baris PO tetap 0 dan PO-nya menggantung "To Receive and Bill"
	selamanya, padahal barangnya sudah ditimbang masuk.

	qty timbangan selalu kilogram hasil jembatan, jadi satuannya dipaksa ke stock
	uom barangnya dengan conversion factor 1 dan harga PO dibagi conversion factor
	baris PO supaya nilainya tetap sama biarpun PO-nya dipesan dalam satuan lain.
	"""
	if not source_doc.purchase_order or not source_doc.kode_barang:
		return {}

	baris_po = get_baris_purchase_order(source_doc.purchase_order, source_doc.kode_barang)
	if not baris_po:
		return {}

	conversion_factor = flt(baris_po.conversion_factor) or 1

	return {
		"purchase_order": source_doc.purchase_order,
		"purchase_order_item": baris_po.name,
		"uom": baris_po.stock_uom,
		"stock_uom": baris_po.stock_uom,
		"conversion_factor": 1,
		"rate": flt(baris_po.rate) / conversion_factor,
		"warehouse": baris_po.warehouse,
	}


def get_baris_purchase_order(purchase_order, item_code):
	"""Baris PO yang dipakai baris Purchase Receipt untuk barang ini.

	Baris yang belum penuh didahulukan supaya penerimaan berikutnya tidak
	menumpuk di baris yang sudah tertutup. Kalau semua barisnya sudah penuh,
	baris pertama yang dipakai: kelebihannya lebih baik tetap menempel di PO —
	dan kena batas over receipt ERPNext — ketimbang masuk tanpa PO sama sekali.
	"""
	rows = frappe.db.sql("""
		select name, qty, received_qty, rate, uom, stock_uom, conversion_factor, warehouse
		from `tabPurchase Order Item`
		where parent = %(purchase_order)s and item_code = %(item_code)s
		order by idx
	""", {"purchase_order": purchase_order, "item_code": item_code}, as_dict=True)

	if not rows:
		return None

	for row in rows:
		if flt(row.received_qty) < flt(row.qty):
			return row

	return rows[0]

@frappe.whitelist()
def get_timbangan_settings():
	return frappe.db.get_all('Timbangan Setting Detail',['location','baudrate','baudrate','databits','parity','stopbits'])

@frappe.whitelist()
def get_sisa_do(reference):
	delivered,qty = frappe.db.get_value("Delivery Order Item",reference,["delivered_qty","qty"])
	return flt(qty) - flt(delivered)


def hitung_sisa_do(do_no, item_code):
	"""Sisa DO menurut Delivery Note: qty barisnya dikurangi yang sudah terkirim."""
	if not do_no or not item_code:
		return 0

	item = frappe.db.get_value(
		"Delivery Order Item",
		{"parent": do_no, "item_code": item_code},
		["qty", "delivered_qty"],
		as_dict=True,
	)
	if not item:
		return 0

	return flt(item.qty) - flt(item.delivered_qty)


def format_sisa(nilai):
	"""sisa_do dan sisa_do_2 fieldtype-nya Data, jadi angkanya disimpan sebagai
	teks. Yang bulat ditulis tanpa ".0" supaya bentuknya sama dengan yang selama
	ini ditulis JS."""
	nilai = flt(nilai)
	return int(nilai) if nilai == int(nilai) else nilai


def fmt_kg(nilai):
	"""Angka Kg untuk teks keterangan, pemisah ribuannya ikut Number Format sistem."""
	return frappe.format_value(flt(nilai), {"fieldtype": "Float", "precision": 0}).strip()


def perbarui_sisa_do_timbangan(do_no, item_code):
	"""Tulis ulang Sisa DO di semua Timbangan yang memakai DO dan barang ini.

	Dipanggil sesudah Delivery Note mengubah delivered_qty. Tanpa ini angkanya
	cuma potret saat timbangannya dibuat: DN berikutnya yang memakan DO yang
	sama tidak pernah ikut menurunkannya, padahal field-nya ikut tampil di
	preview list.
	"""
	if not do_no or not item_code:
		return

	sisa = format_sisa(hitung_sisa_do(do_no, item_code))

	# do_no dan no_do_2 dipisah: satu DO bisa jadi DO 1 di satu timbangan dan
	# DO 2 di timbangan lain.
	for fieldname, filter_do in (("sisa_do", "do_no"), ("sisa_do_2", "no_do_2")):
		for name in frappe.get_all(
			"Timbangan",
			filters={filter_do: do_no, "kode_barang": item_code, "docstatus": ("!=", 2)},
			pluck="name",
		):
			frappe.db.set_value("Timbangan", name, fieldname, sisa, update_modified=False)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_do_2_available(doctype, txt, searchfield, start, page_len, filters):
	do_no = filters.get("do_no")
	kode_barang = filters.get("kode_barang")
	customer = frappe.db.get_value("Delivery Order", do_no, "customer") if do_no else None

	conditions = ["do.name LIKE %(txt)s", "do.docstatus = 1"]
	params = {"txt": f"%{txt}%", "start": start, "page_len": page_len}

	if customer:
		conditions.append("do.customer = %(customer)s")
		params["customer"] = customer
	if kode_barang:
		conditions.append("doi.item_code = %(kode_barang)s")
		params["kode_barang"] = kode_barang
	if do_no:
		conditions.append("do.name != %(do_no)s")
		params["do_no"] = do_no

	return frappe.db.sql(f"""
		select do.name, do.customer
		from `tabDelivery Order` do
		join `tabDelivery Order Item` doi on doi.parent = do.name
		where {" and ".join(conditions)}
		group by do.name
		limit %(start)s, %(page_len)s
	""", params)

def get_dn_asal_tersedia(do_no, item_code, sampai=None, nama_dn=None, txt=None):
	"""Baris Delivery Note Dispatch atas DO dan barang ini yang masih bisa diretur,
	terbaru dulu, beserta No Polisi dan License Number timbangannya. Dicari lewat
	delivery_order_item, bukan delivery_order DN, supaya DN untuk DO 2 ikut."""
	conditions = [
		"dn.docstatus = 1",
		"dn.is_return = 0",
		"doi.parent = %(do_no)s",
		"dni.item_code = %(item_code)s",
	]
	params = {"do_no": do_no, "item_code": item_code}

	if sampai:
		conditions.append("dn.posting_date <= %(sampai)s")
		params["sampai"] = sampai
	if nama_dn:
		conditions.append("dn.name = %(nama_dn)s")
		params["nama_dn"] = nama_dn
	if txt:
		conditions.append("(dn.name LIKE %(txt)s OR t.no_polisi LIKE %(txt)s OR t.driver_name LIKE %(txt)s)")
		params["txt"] = f"%{txt}%"

	return frappe.db.sql(f"""
		SELECT dn.name AS delivery_note, dni.name, dni.delivery_order_item, dn.posting_date,
			dni.qty - dni.returned_qty / IFNULL(NULLIF(dni.conversion_factor, 0), 1) AS sisa_retur,
			t.no_polisi, t.license_number, t.driver_name
		FROM `tabDelivery Note` dn
		JOIN `tabDelivery Note Item` dni ON dni.parent = dn.name
		JOIN `tabDelivery Order Item` doi ON doi.name = dni.delivery_order_item
		LEFT JOIN `tabTimbangan` t ON t.name = dn.timbangan_ref
		WHERE {" AND ".join(conditions)}
		ORDER BY dn.posting_date DESC, dn.creation DESC
	""", params, as_dict=True)


def get_baris_dn_asal(timbangan, nama_dn):
	"""Baris DN asal yang menampung retur timbangan ini, atau None kalau DN-nya
	bukan dari DO dan barang yang sama atau sisa returnya kurang."""
	for row in get_dn_asal_tersedia(timbangan.do_no, timbangan.kode_barang, nama_dn=nama_dn):
		if flt(row.sisa_retur) >= timbangan.qty_retur():
			return row


def cari_delivery_note_asal(timbangan):
	"""DN Dispatch terbaru yang truknya sama dengan timbangan Return ini: No
	Polisi atau License Number sama, sebelum atau pada tanggal returnya, dan sisa
	returnya cukup. None kalau tidak ada; operator yang memilih."""
	def kunci(nilai):
		return cstr(nilai).replace(" ", "").upper()

	no_polisi = kunci(timbangan.no_polisi)
	license_number = kunci(timbangan.license_number)
	if not no_polisi and not license_number:
		return None

	for row in get_dn_asal_tersedia(timbangan.do_no, timbangan.kode_barang, sampai=timbangan.posting_date):
		if flt(row.sisa_retur) < timbangan.qty_retur():
			continue
		if (no_polisi and kunci(row.no_polisi) == no_polisi) or (
			license_number and kunci(row.license_number) == license_number
		):
			return row.delivery_note


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_delivery_note_asal(doctype, txt, searchfield, start, page_len, filters):
	if not filters.get("do_no") or not filters.get("kode_barang"):
		return []

	rows = get_dn_asal_tersedia(filters.get("do_no"), filters.get("kode_barang"), txt=txt)
	rows = [r for r in rows if flt(r.sisa_retur) > 0][cint(start):cint(start) + cint(page_len)]
	return [
		(r.delivery_note, f"{r.posting_date} · {r.no_polisi or r.license_number or '-'} · sisa {format_sisa(r.sisa_retur)}")
		for r in rows
	]

@frappe.whitelist()
def get_sisa_do_2(do_no, item_code):
	return hitung_sisa_do(do_no, item_code)


@frappe.whitelist()
def get_item_purchase_order_list(purchase_order):
	"""Kode barang yang ada di PO ini.

	Receive "Lain - Lain" tidak membawa SPB maupun DO, jadi PO-nya satu-satunya
	sumber barang untuk timbangan. Dipakai JS untuk mengisi kode_barang sendiri
	kalau PO-nya cuma berisi satu barang.
	"""
	if not purchase_order:
		return []

	rows = frappe.db.sql("""
		select item_code
		from `tabPurchase Order Item`
		where parent = %s
		order by idx
	""", purchase_order, pluck=True)

	# Satu barang bisa muncul di beberapa baris PO (jadwal kirim berbeda); yang
	# dihitung timbangan cuma barangnya, jadi barisnya diringkas tanpa mengubah
	# urutan supaya barang pertama PO tetap yang pertama.
	return list(dict.fromkeys(rows))


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_item_purchase_order(doctype, txt, searchfield, start, page_len, filters):
	"""Daftar barang untuk field kode_barang, dibatasi isi PO yang dipilih."""
	params = {
		"purchase_order": filters.get("purchase_order"),
		"txt": f"%{txt}%",
		"start": start,
		"page_len": page_len,
	}

	return frappe.db.sql("""
		select i.name, i.item_name
		from `tabPurchase Order Item` poi
		join `tabItem` i on i.name = poi.item_code
		where poi.parent = %(purchase_order)s
			and (i.name like %(txt)s or i.item_name like %(txt)s)
		group by i.name
		order by min(poi.idx)
		limit %(start)s, %(page_len)s
	""", params)

@frappe.whitelist()
def baris_po_untuk_timbangan(timbangan):
	"""PO dan baris PO yang dipakai Timbangan ini, untuk mengisi baris Purchase Receipt.

	Yang dipulangkan supplier PO-nya, nama PO-nya, dan satu baris PO yang barangnya
	sama dengan kode_barang timbangan. UOM dan project baris itu wajib dipakai apa
	adanya: ERPNext membandingkan keduanya — beserta item_code — waktu Purchase
	Receipt divalidasi terhadap PO, dan menolak dokumennya kalau berbeda.

	Kalau barangnya muncul di lebih dari satu baris, yang didahulukan baris yang
	belum penuh diterima, supaya penerimaan kedua tidak menempel lagi ke baris
	yang sudah lunas. Kalau tidak ada yang cocok sama sekali, barisnya kosong dan
	yang memanggil boleh tetap menambahkan barangnya tanpa tautan ke PO.
	"""
	kode_barang, purchase_order = frappe.db.get_value(
		"Timbangan", timbangan, ["kode_barang", "purchase_order"]
	)

	if not purchase_order:
		return {}

	po = frappe.get_doc("Purchase Order", purchase_order)
	po.check_permission("read")

	hasil = {"purchase_order": po.name, "supplier": po.supplier}

	cocok = [row for row in po.items if row.item_code == kode_barang]
	if not cocok:
		return hasil

	belum_penuh = [row for row in cocok if flt(row.received_qty) < flt(row.qty)]
	row = (belum_penuh or cocok)[0]

	hasil["baris"] = {
		"name": row.name,
		"item_code": row.item_code,
		"uom": row.uom,
		"conversion_factor": flt(row.conversion_factor),
		"rate": flt(row.rate),
		"warehouse": row.warehouse,
		"project": row.project,
		"qty": flt(row.qty),
		"received_qty": flt(row.received_qty),
		# Spesifikasi, merk, dan country yang dipesan bisa berbeda dari default
		# Item — itulah yang disepakati dengan supplier, jadi yang diterima harus
		# menyebut hal yang sama. row.get supaya site yang tidak memasang custom
		# field-nya tidak ikut pecah.
		"description": row.description,
		"custom_merk": row.get("custom_merk"),
		"custom_country": row.get("custom_country"),
	}

	return hasil

