# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

import erpnext
import frappe
from erpnext.accounts.general_ledger import make_gl_entries, make_reverse_gl_entries
from erpnext.stock.doctype.stock_reconciliation.stock_reconciliation import (
	EmptyStockReconciliationItemsError,
)
from frappe.model.document import Document
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, strip_html

from sth.accounting_sth.revaluasi_stok import ganti_rate_masuk, repost_item_gudang

# Produk dikenali lewat Item.tipe_barang. Gudangnya ikut Default Warehouse di
# Item Defaults item itu sendiri, bukan Warehouse Category.
TIPE_BARANG = {"TBS": "TBS", "CPO": "CPO", "Palm Kernel": "Palm Kernel"}

PREFIKS = {"TBS": "tbs", "CPO": "cpo", "Palm Kernel": "pk"}

VOUCHER_PEMBELIAN = ("Purchase Receipt", "Purchase Invoice")
VOUCHER_PENJUALAN = ("Delivery Note", "Sales Invoice")
VOUCHER_ADJUSTMENT = "Stock Reconciliation"

# Akun pembelian TBS, dikenali lewat nomor akun supaya berlaku di semua company:
# tiap company punya salinannya sendiri dengan abbr di belakang nama, misalnya
# '6511001 - PEMBELIAN TBS LUAR - TML' dan '6511002 - PEMBELIAN TBS PLASMA - TML'.
AKUN_PEMBELIAN_TBS = ("6511001", "6511002")

# Biaya Mill = total kepala akun 63 (Proses Pabrik) dan 72 (Biaya Tidak
# Langsung). Dipakai patch isi_sumber_biaya_mill_cogs untuk mengisi tabel COGS
# Sumber Biaya; sesudah terisi, yang dibaca tetap tabel setelannya, jadi
# kepala akun lain bisa ditambah atau dibuang dari sana tanpa mengubah kode.
KEPALA_AKUN_MILL = ("63", "72")

# Susunan baris rincian, mengikuti urutan di Formula COGS Mill dan Kebun.xlsx.
BARIS = (
	("tbs_opening", "TBS", "Opening Stock"),
	("tbs_production", "TBS", "Production"),
	("tbs_purchase", "TBS", "FFB Purchase"),
	("tbs_available", "TBS", "Available"),
	("tbs_closing", "TBS", "Closing Stock"),
	("tbs_cop", "TBS", "Cost Of Production"),
	("tbs_sold", "TBS", "Sold to Third Parties"),
	("tbs_internal", "TBS", "Internal Consumption"),
	("cpo_opening", "CPO", "Opening Stock"),
	("cpo_purchase", "CPO", "Purchase"),
	("cpo_production", "CPO", "Production"),
	("cpo_available", "CPO", "Available"),
	("cpo_adjustment", "CPO", "Stock Adjustment"),
	("cpo_closing", "CPO", "Closing Stock"),
	("cpo_cogs", "CPO", "Cost Of Goods Sold"),
	("pk_opening", "Palm Kernel", "Opening Stock"),
	("pk_purchase", "Palm Kernel", "Purchase"),
	("pk_production", "Palm Kernel", "Production"),
	("pk_available", "Palm Kernel", "Available"),
	("pk_adjustment", "Palm Kernel", "Stock Adjustment"),
	("pk_closing", "Palm Kernel", "Closing Stock"),
	("pk_cogs", "Palm Kernel", "Cost Of Goods Sold"),
)

# Dokumen sumber angka posisi tiap produk. Doctype-nya beda-beda tapi polanya
# sama: satu dokumen per unit per hari, qty produksi dan stok akhir ada di
# field-nya sendiri, dan Stock Entry yang dibuatnya menempelkan nama dokumen di
# field references. Stock Ledger tidak dipakai untuk angka-angka ini karena
# Stock Entry-nya cuma memposting selisih, bukan posisi.
#
# 'opening_dari_sumber' memindahkan Opening dari saldo Stock Ledger ke dokumen
# sumber, dipakai TBS saja: Closing bulan lalu harus jadi Opening bulan ini.
#
# 'produksi_total' dan 'closing_total' membedakan jumlah sepanjang periode dari
# posisi terakhir. Production ketiganya dijumlahkan; Closing ketiganya memakai
# posisi dokumen terakhir di bulan itu, karena Closing memang saldo akhir, bukan
# jumlah sebulan. TBS memakai total_tbs_restan — restan halaman ditambah loading
# ramp, yaitu angka yang diwarisi Data TBS hari berikutnya sebagai restan awal.
# Field produksi CPO dan PK sengaja yang sama dengan qty Stock Entry bikinan
# Sounding, jadi qty yang dibebani biaya sama dengan qty yang masuk Stock Ledger.
#
# 'rendemen_bulanan' adalah field rata-rata rendemen sebulan di dokumen Sounding,
# yang jadi OER dan KER dokumen ini. Isinya total produksi dibagi total TBS olah
# sejak awal bulan sampai tanggal proses dokumen itu, jadi dokumen
# terakhir bulan itu sudah membawa rendemen sebulan penuh. TBS tidak punya.
SUMBER_PRODUK = {
	"tbs": {
		"doctype": "Data TBS",
		"tanggal": "tanggal_produksi",
		"produksi": "tbs_olah",
		"produksi_total": True,
		"closing": "total_tbs_restan",
		"closing_total": False,
		"opening_dari_sumber": True,
	},
	"cpo": {
		"doctype": "Sounding Stock CPO di BST",
		"tanggal": "tanggal_proses",
		"produksi": "produksi_cpo",
		"produksi_total": True,
		"closing": "stock_bst",
		"closing_total": False,
		"rendemen_bulanan": "rata_rata_oer_bulanan",
	},
	"pk": {
		"doctype": "Sounding Stock Palm Kernel di Bunker Kernel",
		"tanggal": "tanggal_proses",
		"produksi": "produksi",
		"produksi_total": True,
		"closing": "stock_akhir",
		"closing_total": False,
		"rendemen_bulanan": "rata_rata_ker_bulanan",
	},
}

WAKTU_REKONSILIASI = "23:59:59"

# Batas bawah pencarian dokumen sumber kalau memang tidak dibatasi ke belakang.
AWAL_MULA = "1900-01-01"

KETERANGAN_KEBUN = "KAPITALISASI BIAYA KEBUN KE PERSEDIAAN TBS"
KETERANGAN_OLAH = "PENGOLAHAN TBS MENJADI CPO DAN PALM KERNEL"

# Revaluasi HPP jalan di background: repost bisa makan menit-menitan, lebih
# lama dari batas waktu request. Statusnya dicatat di dokumen.
METHOD_REVALUASI = "sth.accounting_sth.doctype.cogs_mill_dan_kebun.cogs_mill_dan_kebun.proses_revaluasi"
STATUS_JALAN = ("Antri", "Berjalan")

# Transaksi yang GL-nya ditulis ulang repost. Kalau salah satunya sudah ditutup
# Accounting Period, repost mati di tengah jalan, jadi diperiksa sebelum mulai.
VOUCHER_DIREPOST = (
	"Stock Entry",
	"Delivery Note",
	"Stock Reconciliation",
	"Purchase Receipt",
	"Purchase Invoice",
	"Sales Invoice",
)


class COGSMilldanKebun(Document):

	def validate(self):
		self.validasi_periode()
		self.hitung()

	def before_submit(self):
		if self.revaluasi_hpp:
			self.validasi_periode_akuntansi_terbuka()

	def on_submit(self):
		if self.posting_jurnal:
			self.make_gl_entry()
		else:
			frappe.msgprint(
				"Tabel Closing sudah tersusun tapi tidak diposting ke buku besar karena "
				"<b>Posting Jurnal ke Buku Besar</b> masih mati.",
				indicator="orange",
				alert=True,
			)

		# Revaluasi sudah membuat Stock Reconciliation sisa selisihnya sendiri
		# sesudah repost, jadi yang dibuat langsung di sini cuma kalau revaluasi
		# dimatikan.
		if self.revaluasi_hpp:
			self.antrikan_revaluasi()
		elif self.buat_stock_reconciliation:
			self.buat_rekonsiliasi()

	def before_cancel(self):
		if self.status_revaluasi in STATUS_JALAN:
			frappe.throw(
				"Revaluasi HPP dokumen ini masih <b>{0}</b>. Tunggu sampai selesai sebelum "
				"membatalkan.".format(self.status_revaluasi)
			)
		self.validasi_periode_sesudahnya()

	def on_cancel(self):
		self.ignore_linked_doctypes = ("GL Entry",)
		if self.posting_jurnal:
			self.make_gl_entry()

		# Rate asal Stock Entry dikembalikan di background, dengan repost yang
		# sama beratnya dengan waktu submit. Dokumen lama tanpa revaluasi cukup
		# membatalkan Stock Reconciliation-nya.
		if self.get("revaluasi"):
			self.antrikan_revaluasi()
		else:
			self.batalkan_rekonsiliasi()

	def on_trash(self):
		frappe.db.delete("GL Entry", {
			"voucher_type": self.doctype,
			"voucher_no": self.name,
		})

	# ------------------------------------------------------------------
	# Validasi
	# ------------------------------------------------------------------

	def validasi_periode(self):
		validasi_sebulan(self.periode_dari, self.periode_sampai)

		filters = {
			"company": self.company,
			"periode_dari": self.periode_dari,
			"periode_sampai": self.periode_sampai,
			"docstatus": ("<", 2),
			"name": ("!=", self.name),
		}
		filters["unit"] = self.unit if self.unit else ("is", "not set")

		kembar = frappe.db.exists("COGS Mill dan Kebun", filters)
		if kembar:
			frappe.throw(
				"Periode ini sudah punya dokumen <b>{0}</b>.".format(kembar),
				title="Duplikat Tidak Diizinkan",
			)

	def validasi_periode_sesudahnya(self):
		"""Opening bulan berikutnya diambil dari Closing dokumen ini, dan rate yang
		dipulihkan waktu cancel ikut menggeser nilai bulan-bulan sesudahnya. Jadi
		yang dibatalkan harus yang paling akhir lebih dulu."""
		filters = {
			"company": self.company,
			"docstatus": 1,
			"periode_dari": (">", self.periode_sampai),
			"name": ("!=", self.name),
		}
		filters["unit"] = self.unit if self.unit else ("is", "not set")

		sesudahnya = frappe.db.get_value(
			"COGS Mill dan Kebun", filters, "name", order_by="periode_dari asc"
		)
		if sesudahnya:
			frappe.throw(
				"Periode sesudahnya sudah punya dokumen <b>{0}</b> yang disubmit. Batalkan "
				"dokumen itu lebih dulu.".format(sesudahnya)
			)

	def validasi_periode_akuntansi_terbuka(self):
		"""Repost menulis ulang GL transaksi stok sejak awal periode ini sampai
		hari ini, termasuk bulan-bulan sesudahnya. Accounting Period yang sudah
		menutup salah satu jenis transaksi itu membuat repost mati di tengah
		jalan, jadi ditolak sebelum mulai."""
		tertutup = frappe.db.sql("""
			select distinct ap.name
			from `tabAccounting Period` ap
			inner join `tabClosed Document` cd on cd.parent = ap.name
			where ap.company = %(company)s and cd.closed = 1
				and cd.document_type in %(voucher)s
				and ap.end_date >= %(dari)s
		""", {"company": self.company, "voucher": VOUCHER_DIREPOST, "dari": self.periode_dari})

		if tertutup:
			frappe.throw(
				"Accounting Period <b>{0}</b> sudah menutup transaksi stok pada atau sesudah "
				"periode ini, padahal revaluasi HPP harus menulis ulang GL-nya. Submit COGS "
				"sebelum periodenya ditutup, atau matikan <b>Revaluasi HPP saat Submit</b>."
				.format(", ".join(row[0] for row in tertutup))
			)

	# ------------------------------------------------------------------
	# Perhitungan
	# ------------------------------------------------------------------

	@frappe.whitelist()
	def ambil_data(self):
		"""Isi ulang rincian dari dokumen sumber lalu langsung hitung turunannya.

		Dipanggil lewat frm.call dengan dokumennya ikut dikirim, mengikuti pola
		Costing Kebun. Sebelumnya tombol ini cuma mengisi baris masukan lewat
		fungsi modul, jadi Available, Cost Of Production, dan Internal Consumption
		tetap nol sampai dokumennya disimpan dan hasilnya kelihatan seperti salah.

		Mengembalikan daftar peringatan; baris turunannya ikut terkirim balik
		bersama dokumen.
		"""
		if not (self.periode_dari and self.periode_sampai):
			frappe.throw("Harap isi Periode Dari dan Periode Sampai terlebih dahulu.")

		validasi_sebulan(self.periode_dari, self.periode_sampai)

		if not self.company:
			frappe.throw("Harap isi Company terlebih dahulu.")

		data = ambil_data(self.periode_dari, self.periode_sampai, self.company, self.unit)

		for fieldname in (
			"biaya_kebun",
			"biaya_mill",
			"harga_rata_cpo",
			"harga_rata_pk",
			"saldo_gl_tbs",
			"saldo_gl_cpo",
			"saldo_gl_pk",
			"qty_tbs_internal",
			"nilai_tbs_internal",
			"qty_tbs_eksternal",
			"nilai_tbs_eksternal",
			"qty_tbs_plasma",
			"nilai_tbs_plasma",
		):
			self.set(fieldname, data[fieldname])

		self.set("rincian", [])
		for row in data["rincian"]:
			self.append("rincian", row)

		self.hitung()

		return data["peringatan"]

	@frappe.whitelist()
	def hitung_ulang(self):
		"""Hitung ulang tanpa mengambil data baru dari dokumen sumber.

		Dipanggil dari form waktu field yang boleh diketik manual berubah — Biaya
		Kebun, Biaya Mill, dan Average Price CPO/PK. Perhitungannya semua di sini,
		bukan diduplikasi di JS, supaya angka yang kelihatan di form tidak pernah
		beda dengan yang tersimpan waktu disave.
		"""
		self.hitung()

	def hitung(self):
		"""Hitung ulang seluruh baris turunan, conversion cost, dan jurnal.

		Baris masukan (Opening, Purchase, dan qty Closing/Sold/Adjustment)
		dipertahankan apa adanya supaya bisa dikoreksi manual di grid.
		"""
		nilai = {}
		for row in self.rincian:
			if row.kode:
				nilai[row.kode] = {"qty": flt(row.qty), "amount": flt(row.amount)}

		def q(kode):
			return flt(nilai.get(kode, {}).get("qty"))

		def a(kode):
			return flt(nilai.get(kode, {}).get("amount"))

		def isi(kode, qty=None, amount=None):
			baris = nilai.setdefault(kode, {"qty": 0.0, "amount": 0.0})
			if qty is not None:
				baris["qty"] = flt(qty)
			if amount is not None:
				baris["amount"] = flt(amount)

		# Rate TBS dibaca ulang dari Stock Entry Data TBS, tidak disimpan di
		# field: nilainya harus selalu sama dengan yang dipakai Stock Ledger, jadi
		# tidak boleh ada yang mengetiknya sendiri di form. CPO dan PK tidak lagi
		# memakai rate Stock Entry sama sekali — nilai produksinya dibagi dari biaya.
		rate_tbs = 0.0
		if self.company and self.periode_dari and self.periode_sampai:
			rate_tbs = rate_dari_stock_entry(
				"tbs", "TBS", self.company, self.unit,
				self.periode_dari, self.periode_sampai,
			)

		# --- TBS: nilai Production diambil dari Biaya Kebun periode ini, bukan
		# dari rate Stock Entry. Seluruh biaya kebun dikapitalisasi ke TBS yang
		# dipanen, jadi rate baris ini hasil bagi biaya kebun dengan qty panen —
		# lihat tulis_rincian, yang selalu mengisi rate dari amount / qty.
		# Opening tetap memakai rate Stock Entry dokumen sumber.
		# Cuma Opening yang dinilai dengan rate Stock Entry. Amount FFB Purchase
		# datang dari akun pembelian TBS lewat ambil_data dan dibiarkan apa adanya,
		# supaya nilai pembelian tidak berubah jadi qty dikali rate produksi sendiri.
		isi("tbs_opening", amount=rate_tbs * q("tbs_opening"))
		isi("tbs_production", amount=flt(self.biaya_kebun))
		isi(
			"tbs_available",
			qty=q("tbs_opening") + q("tbs_production") + q("tbs_purchase"),
			amount=a("tbs_opening") + a("tbs_production") + a("tbs_purchase"),
		)
		# Closing dan Sold TBS disimpan negatif lalu dijumlahkan, mengikuti excel.
		# Closing dinilai dengan rate baris Available, bukan rate Stock Entry:
		# permintaan user, supaya yang disisakan dinilai dengan rata-rata barang
		# yang tersedia periode ini — campuran biaya kebun untuk yang dipanen dan
		# rate Stock Entry untuk stok awal dan pembelian.
		rate_available_tbs = a("tbs_available") / q("tbs_available") if q("tbs_available") else 0
		isi("tbs_closing", amount=rate_available_tbs * q("tbs_closing"))
		isi(
			"tbs_cop",
			qty=q("tbs_available") + q("tbs_closing"),
			amount=a("tbs_available") + a("tbs_closing"),
		)
		isi("tbs_sold", amount=rate_tbs * q("tbs_sold"))
		isi(
			"tbs_internal",
			qty=q("tbs_cop") + q("tbs_sold"),
			amount=a("tbs_cop") + a("tbs_sold"),
		)

		# --- Conversion cost: TBS diolah dijumlahkan dari tbs_olah di Data TBS,
		# OER dan KER dari rendemen harian di dokumen Sounding.
		#
		# TBS diolah tidak lagi diambil dari baris Internal Consumption. Baris itu
		# sisa rantai Available dikurangi Closing dan Sold, jadi ikut bergeser tiap
		# kali qty di grid dikoreksi manual, sedangkan angka yang dipakai memantau
		# OER dan KER harus TBS yang benar-benar dicatat masuk olah pabrik.
		self.qty_tbs_diolah = self.oer = self.ker = 0
		if self.company and self.periode_dari and self.periode_sampai:
			self.qty_tbs_diolah = sumber_total(
				"tbs", "tbs_olah", self.company, self.unit,
				self.periode_dari, self.periode_sampai,
			)
			for prefiks, fieldname in (("cpo", "oer"), ("pk", "ker")):
				self.set(fieldname, rendemen_dari_sounding(
					prefiks, self.company, self.unit, self.periode_dari, self.periode_sampai
				))

		nilai_cpo = flt(self.oer) * flt(self.harga_rata_cpo)
		nilai_pk = flt(self.ker) * flt(self.harga_rata_pk)
		pembagi = nilai_cpo + nilai_pk

		self.conversion_cost_cpo = (nilai_cpo / pembagi * 100) if pembagi else 0
		self.conversion_cost_pk = (100 - flt(self.conversion_cost_cpo)) if pembagi else 0

		# --- Biaya yang dibagi ke CPO dan PK: nilai TBS yang diolah sendiri — baris
		# Internal Consumption, yang sudah membawa Biaya Kebun lewat Production —
		# ditambah Biaya Mill periode ini. Polanya sama dengan TBS: amount baris
		# Production ditetapkan lebih dulu, rupiah per kg-nya menyusul dari
		# amount / qty di tulis_rincian.
		dibagi = flt(a("tbs_internal"), 2) + flt(self.biaya_mill, 2)

		if dibagi and not pembagi:
			pesan = (
				"Average Price CPO dan PK belum terisi, conversion cost tidak bisa dihitung "
				"sehingga nilai TBS diolah dan Biaya Mill tidak punya tujuan alokasi."
			)
			if self.docstatus == 1:
				frappe.throw(pesan)
			frappe.msgprint(pesan, indicator="orange", alert=True)

		if pembagi:
			amount_cpo = flt(dibagi * flt(self.conversion_cost_cpo) / 100, 2)
			amount_produksi = {"cpo": amount_cpo, "pk": dibagi - amount_cpo}
		else:
			# Tanpa conversion cost tidak ada dasar pembagian. Dinolkan dua-duanya,
			# bukan dibiarkan PK menampung sisa pengurangan dari nol.
			amount_produksi = {"cpo": 0.0, "pk": 0.0}

		# --- CPO dan PK: Production dari pembagian biaya, sisanya rata-rata
		# tertimbang. Closing negatif seperti TBS, jadi COGS menjumlahkan.
		for prefiks in ("cpo", "pk"):
			isi(prefiks + "_production", amount=amount_produksi[prefiks])
			isi(
				prefiks + "_available",
				qty=q(prefiks + "_opening") + q(prefiks + "_production") + q(prefiks + "_purchase"),
				amount=a(prefiks + "_opening") + a(prefiks + "_production") + a(prefiks + "_purchase"),
			)
			rate_rata = (
				a(prefiks + "_available") / q(prefiks + "_available")
				if q(prefiks + "_available")
				else 0
			)
			# Selisih nilai stock adjustment sengaja tidak dijurnal, mengikuti
			# excel: qty-nya menambah COGS, nilainya terserap lewat rate.
			isi(prefiks + "_adjustment", amount=0)
			isi(prefiks + "_closing", amount=rate_rata * q(prefiks + "_closing"))
			isi(
				prefiks + "_cogs",
				qty=q(prefiks + "_available") + q(prefiks + "_adjustment") + q(prefiks + "_closing"),
				amount=a(prefiks + "_available") + a(prefiks + "_adjustment") + a(prefiks + "_closing"),
			)

		self.hitung_rate_tbs_per_sumber()
		self.tulis_rincian(nilai)
		self.susun_closing(nilai)
		# Dengan revaluasi, Stock Reconciliation cuma menutup sisa selisih yang
		# baru ketahuan sesudah repost. Pratinjau sebelum repost akan menampilkan
		# angka yang tidak akan pernah diposting, jadi tabelnya diisi proses
		# revaluasi saja.
		if self.revaluasi_hpp:
			self.set("rekonsiliasi", [])
		else:
			self.susun_rekonsiliasi(nilai)
		self.hitung_selisih_gl(nilai)

	def hitung_rate_tbs_per_sumber(self):
		"""Informasi saja, tidak ikut ke rincian maupun jurnal: rupiah per kg TBS
		dari kebun sendiri, dari pembelian pihak ketiga, dan dari plasma.

		Qty dan nilainya tetap angka waktu Ambil Data."""
		for sumber in ("internal", "eksternal", "plasma"):
			qty = flt(self.get("qty_tbs_" + sumber))
			nilai = flt(self.get("nilai_tbs_" + sumber))
			self.set("rate_tbs_" + sumber, (nilai / qty) if qty else 0)

	def tulis_rincian(self, nilai):
		self.set("rincian", [])
		for kode, produk, label in BARIS:
			baris = nilai.get(kode) or {"qty": 0.0, "amount": 0.0}
			qty = flt(baris["qty"])
			amount = flt(baris["amount"], 2)
			self.append("rincian", {
				"kode": kode,
				"produk": produk,
				"baris": label,
				"qty": qty,
				"amount": amount,
				"rate": (amount / qty) if qty else 0,
			})

	def hitung_selisih_gl(self, nilai):
		"""Informasi saja: saldo GL akun persediaan waktu Ambil Data dibandingkan
		dengan nilai Closing Stock hasil perhitungan.

		Jurnal dokumen ini tidak lagi menyentuh akun persediaan — nilainya
		digeser revaluasi HPP dan Stock Reconciliation lewat transaksi stok —
		jadi selisih ini besarnya nilai yang akan digeser keduanya.
		"""

		def a(kode):
			return flt(nilai.get(kode, {}).get("amount"))

		# Closing disimpan negatif di ketiga produk, jadi ikut dijumlahkan.
		for prefiks in ("tbs", "cpo", "pk"):
			self.set(
				"selisih_gl_" + prefiks,
				flt(flt(self.get("saldo_gl_" + prefiks)) + a(prefiks + "_closing"), 2),
			)

	# ------------------------------------------------------------------
	# Revaluasi HPP
	#
	# Permintaan user 29 September 2026: HPP bulan ini harus kena ke semua
	# barang yang masuk dan keluar bulan itu, bukan cuma saldo akhirnya. Rate
	# masuk Stock Entry produksi diganti rate hasil dokumen ini, lalu Repost
	# Item Valuation menghitung ulang nilai setiap Delivery Note, Material Issue
	# gudang transit, dan GL-nya. Rate asalnya dicatat di tabel revaluasi supaya
	# cancel bisa mengembalikannya persis.
	#
	# Valuasinya moving average, jadi barang yang keluar di awal bulan tetap
	# membawa campuran rate bulan lalu dan rate baru. Sisa selisih terhadap
	# Closing ditutup Stock Reconciliation di akhir periode.
	# ------------------------------------------------------------------

	def antrikan_revaluasi(self):
		self.set_status_revaluasi("Antri")
		frappe.enqueue(
			METHOD_REVALUASI,
			queue="long",
			timeout=7200,
			enqueue_after_commit=True,
			job_id="cogs-revaluasi-" + self.name,
			deduplicate=True,
			nama=self.name,
		)
		frappe.msgprint(
			"Revaluasi HPP diantrikan dan berjalan di background. Statusnya terlihat di "
			"bagian Revaluasi HPP dokumen ini.",
			indicator="blue",
			alert=True,
		)

	@frappe.whitelist()
	def jalankan_ulang_revaluasi(self):
		"""Tombol untuk revaluasi yang gagal. Semua langkahnya aman diulang: rate
		asal yang sudah tercatat tidak ditimpa, dan Stock Reconciliation yang
		sudah jadi tidak dibuat dua kali."""
		self.check_permission("submit" if self.docstatus == 1 else "cancel")
		if self.status_revaluasi != "Gagal":
			frappe.throw("Revaluasi cuma bisa dijalankan ulang kalau statusnya Gagal.")
		self.antrikan_revaluasi()

	def set_status_revaluasi(self, status, catatan=None):
		self.db_set(
			{"status_revaluasi": status, "catatan_revaluasi": catatan},
			update_modified=False,
		)

	def nilai_rincian(self):
		return {
			row.kode: {"qty": flt(row.qty), "amount": flt(row.amount)}
			for row in self.rincian
			if row.kode
		}

	def rate_revaluasi(self):
		"""Rate masuk baru Stock Entry produksi tiap produk: nilai barang yang
		masuk lewat Stock Entry itu dibagi qty-nya.

		CPO dan PK cuma Production, karena pembeliannya masuk lewat Purchase
		Receipt dengan rate-nya sendiri. TBS ditambah FFB Purchase: TBS beli
		tidak punya transaksi stok sendiri, dia ikut masuk bersama TBS kebun di
		Stock Entry Data TBS yang memposting selisih restan.
		"""
		nilai = self.nilai_rincian()

		def rate(*kode):
			qty = sum(flt(nilai.get(k, {}).get("qty")) for k in kode)
			amount = sum(flt(nilai.get(k, {}).get("amount")) for k in kode)
			return amount / qty if qty else 0.0

		return {
			"tbs": rate("tbs_production", "tbs_purchase"),
			"cpo": rate("cpo_production"),
			"pk": rate("pk_production"),
		}

	def terapkan_revaluasi(self):
		"""Ganti rate masuk Stock Entry produksi, nilai ulang semua transaksi
		sesudahnya, lalu tutup sisa selisih Closing dengan Stock Reconciliation.

		Repost ERPNext melakukan commit sendiri, jadi keadaan setengah jadi bisa
		tertinggal kalau prosesnya berhenti. Setiap langkah di sini karena itu
		aman diulang dari awal. Mengembalikan catatan untuk dokumen.
		"""
		rate = self.rate_revaluasi()
		tercatat = {row.stock_entry_detail: row for row in self.get("revaluasi") or []}

		per_stock_entry = {}
		tanpa_rate = []
		for baris in stock_entry_produksi(
			self.company, self.unit, self.periode_dari, self.periode_sampai
		):
			row = tercatat.get(baris.detail)
			if not row:
				rate_baru = flt(rate.get(baris.prefiks))
				if not rate_baru:
					# Rate nol menghapus nilai barang yang masuk, jadi produk tanpa
					# nilai produksi dibiarkan dengan rate-nya sendiri.
					if baris.produk not in tanpa_rate:
						tanpa_rate.append(baris.produk)
					continue
				# Rate asal dicatat sekali, sebelum diganti. Kalau prosesnya
				# diulang, baris yang sudah tercatat tidak ditimpa dengan rate
				# yang sudah diganti.
				row = self.append("revaluasi", {
					"produk": baris.produk,
					"stock_entry": baris.stock_entry,
					"stock_entry_detail": baris.detail,
					"item_code": baris.item_code,
					"gudang": baris.gudang,
					"tanggal": baris.posting_date,
					"qty": baris.qty,
					"rate_asal": baris.basic_rate,
					"rate_baru": rate_baru,
				})
				row.db_insert()
			per_stock_entry.setdefault(row.stock_entry, {})[row.stock_entry_detail] = row.rate_baru

		pasangan = set()
		for stock_entry, rate_per_baris in per_stock_entry.items():
			pasangan |= ganti_rate_masuk(stock_entry, rate_per_baris)
		frappe.db.commit()

		self.repost_dan_sinkronkan_transit(pasangan)

		if self.buat_stock_reconciliation:
			# Disusun sesudah repost, dari saldo yang sudah bergeser, supaya yang
			# direkonsiliasi cuma sisa selisihnya.
			if not self.rekonsiliasi_sudah_dibuat():
				self.susun_rekonsiliasi(self.nilai_rincian())
				self.simpan_rekonsiliasi()
				self.buat_rekonsiliasi()
				frappe.db.commit()

			# Stock Reconciliation di akhir periode menggeser nilai keluar bulan
			# sesudahnya, termasuk Delivery Note yang punya penerimaan transit.
			pasangan_sr = {
				(row.item_code, row.gudang)
				for row in self.rekonsiliasi
				if row.stock_reconciliation
			}
			if pasangan_sr:
				self.repost_dan_sinkronkan_transit(pasangan_sr)

		if tanpa_rate:
			return (
				"Rate Production {0} nol, jadi Stock Entry produksinya tidak direvaluasi."
				.format(", ".join(tanpa_rate))
			)
		return None

	def pulihkan_revaluasi(self):
		"""Kebalikan terapkan_revaluasi, dijalankan sesudah dokumen dibatalkan:
		Stock Reconciliation dibatalkan, rate asal Stock Entry produksi
		dikembalikan, lalu semua transaksi sesudahnya dinilai ulang lagi."""
		pasangan = {
			(row.item_code, row.gudang)
			for row in self.get("rekonsiliasi") or []
			if row.stock_reconciliation
		}
		self.batalkan_rekonsiliasi()
		frappe.db.commit()

		per_stock_entry = {}
		for row in self.get("revaluasi") or []:
			if frappe.db.get_value("Stock Entry", row.stock_entry, "docstatus") != 1:
				continue
			per_stock_entry.setdefault(row.stock_entry, {})[row.stock_entry_detail] = row.rate_asal

		for stock_entry, rate_per_baris in per_stock_entry.items():
			pasangan |= ganti_rate_masuk(stock_entry, rate_per_baris)
		frappe.db.commit()

		self.repost_dan_sinkronkan_transit(pasangan)

	def repost_dan_sinkronkan_transit(self, pasangan):
		"""Repost pasangan item-gudang, lalu samakan penerimaan gudang transit
		dengan nilai keluar Delivery Note yang baru dan repost gudang transitnya.

		Urutannya penting: nilai keluar Delivery Note baru bergeser sesudah gudang
		asalnya direpost, sedangkan Material Receipt transit tidak ikut bergeser
		sendiri.
		"""
		from sth.mill.gudang_transit import sinkronkan_penerimaan_transit

		repost_item_gudang(pasangan, self.company, self.periode_dari)

		transit = sinkronkan_penerimaan_transit(self.company, self.periode_dari)
		frappe.db.commit()
		repost_item_gudang(transit, self.company, self.periode_dari)

	def rekonsiliasi_sudah_dibuat(self):
		return any(
			frappe.db.get_value("Stock Reconciliation", row.stock_reconciliation, "docstatus") == 1
			for row in self.get("rekonsiliasi") or []
			if row.stock_reconciliation
		)

	def simpan_rekonsiliasi(self):
		"""Tabel rekonsiliasi disusun ulang di dokumen yang sudah disubmit, jadi
		barisnya ditulis langsung ke database, bukan lewat save."""
		frappe.db.delete("COGS Mill dan Kebun Rekonsiliasi", {
			"parent": self.name,
			"parenttype": self.doctype,
			"parentfield": "rekonsiliasi",
		})
		for row in self.rekonsiliasi:
			row.db_insert()

	# ------------------------------------------------------------------
	# Stock Reconciliation
	# ------------------------------------------------------------------

	def susun_rekonsiliasi(self, nilai):
		"""Daftar gudang yang akan disamakan nilainya, disusun sejak draft
		supaya bisa diperiksa sebelum submit. Nama Stock Reconciliation-nya
		baru terisi waktu submit, jadi yang sudah ada dipertahankan."""
		sebelumnya = {
			(row.item_code, row.gudang): row.stock_reconciliation
			for row in self.get("rekonsiliasi") or []
			if row.stock_reconciliation
		}

		self.set("rekonsiliasi", [])
		if not self.buat_stock_reconciliation or not self.company or not self.periode_sampai:
			return

		def rate_produk(prefiks):
			# Rate Closing Stock; kalau tidak ada stok akhir, rate Available
			# dipakai supaya gudang yang masih menyimpan barang tetap punya
			# nilai satuan yang sama dengan periode ini.
			for akhiran in ("_closing", "_available"):
				baris = nilai.get(prefiks + akhiran) or {}
				if flt(baris.get("qty")) and flt(baris.get("amount")):
					return flt(baris["amount"]) / flt(baris["qty"])
			return 0.0

		tanpa_rate = []
		for produk, prefiks in PREFIKS.items():
			rate = rate_produk(prefiks)
			for item_code in get_item_produk(produk):
				for gudang, unit in gudang_berstok(
					item_code, self.company, self.unit, self.periode_sampai
				):
					qty, nilai_stok = saldo_sle(item_code, gudang, self.periode_sampai)
					if not qty and not nilai_stok:
						continue
					if qty and not rate:
						# Menilai barang yang masih ada dengan rate nol akan
						# menghapus nilainya, jadi produknya dilewat saja.
						if produk not in tanpa_rate:
							tanpa_rate.append(produk)
						continue
					# Gudang kosong bernilai nol; rate hanya dipasang kalau
					# masih ada barangnya.
					rate_baris = flt(rate) if qty else 0.0
					if flt(nilai_stok, 2) == flt(rate_baris * qty, 2):
						continue
					self.append("rekonsiliasi", {
						"produk": produk,
						"item_code": item_code,
						"gudang": gudang,
						"unit": unit or self.unit,
						"qty": qty,
						"rate": rate_baris,
						"amount": flt(rate_baris * qty, 2),
						"stock_reconciliation": sebelumnya.get((item_code, gudang)),
					})

		if tanpa_rate:
			frappe.msgprint(
				"Rate Closing Stock <b>{0}</b> nol padahal gudangnya masih menyimpan barang, "
				"jadi produk itu tidak ikut direkonsiliasi.".format(", ".join(tanpa_rate)),
				indicator="orange",
				alert=True,
			)

	def buat_rekonsiliasi(self):
		if not self.get("rekonsiliasi"):
			frappe.msgprint(
				"Tidak ada gudang yang perlu direkonsiliasi: nilai persediaannya sudah sama "
				"dengan rate Closing Stock periode ini.",
				indicator="orange",
				alert=True,
			)
			return

		setelan = get_setelan(self.company) or frappe._dict()

		tanpa_unit = sorted({row.gudang for row in self.rekonsiliasi if not row.unit})
		if tanpa_unit:
			frappe.throw(
				"Gudang berikut belum punya Unit, padahal Stock Reconciliation mewajibkannya: "
				"<b>{0}</b>.".format(", ".join(tanpa_unit))
			)

		# Satu Stock Reconciliation per produk per unit: cost center-nya beda
		# antara kebun dan mill, dan Unit wajib diisi satu nilai per dokumen.
		kelompok = {}
		for row in self.rekonsiliasi:
			kelompok.setdefault((row.produk, row.unit), []).append(row)

		tanpa_akun = sorted({
			produk for produk, _unit in kelompok if not self.akun_selisih(setelan, produk)
		})
		if tanpa_akun:
			frappe.throw(
				"Lawan jurnal rekonsiliasi untuk <b>{0}</b> belum ada. Isi <b>Akun Selisih "
				"Rekonsiliasi</b> di STH Accounting Settings tab COGS untuk company <b>{1}</b>, "
				"atau lengkapi akun alokasinya.".format(", ".join(tanpa_akun), self.company)
			)

		dibuat = []
		for (produk, unit), baris in kelompok.items():
			nama = self.submit_stock_reconciliation(setelan, produk, unit, baris)
			if not nama:
				continue
			dibuat.append(nama)
			for row in baris:
				row.stock_reconciliation = nama
				frappe.db.set_value(
					row.doctype, row.name, "stock_reconciliation", nama, update_modified=False
				)

		if dibuat:
			frappe.msgprint(
				"Stock Reconciliation <b>{0}</b> berhasil dibuat.".format(", ".join(sorted(dibuat))),
				indicator="green",
				alert=True,
			)

	def akun_selisih(self, setelan, produk):
		"""Lawan jurnal Stock Reconciliation.

		Kalau field khususnya kosong, dipakai akun alokasi produk itu — akun yang
		dulu dikredit tabel Closing. Selisih penilaiannya jadi menutup biaya kebun
		atau biaya mill periode ini, bukan lahir sebagai untung-rugi baru.
		"""
		if setelan.akun_selisih_rekonsiliasi:
			return setelan.akun_selisih_rekonsiliasi
		return setelan.akun_alokasi_kebun if produk == "TBS" else setelan.akun_alokasi_pabrik

	def submit_stock_reconciliation(self, setelan, produk, unit, baris):
		sr = frappe.new_doc("Stock Reconciliation")
		sr.purpose = "Stock Reconciliation"
		sr.company = self.company
		sr.unit = unit
		sr.set_posting_time = 1
		sr.posting_date = self.periode_sampai
		sr.posting_time = WAKTU_REKONSILIASI
		sr.expense_account = self.akun_selisih(setelan, produk)
		sr.cost_center = (
			setelan.cost_center_kebun if produk == "TBS" else setelan.cost_center_mill
		)

		for row in baris:
			sr.append("items", {
				"item_code": row.item_code,
				"warehouse": row.gudang,
				"qty": flt(row.qty),
				"valuation_rate": flt(row.rate),
			})

		# Kalau ternyata ERPNext menilai tidak ada baris yang berubah, dokumennya
		# batal dibuat tanpa menghentikan submit COGS-nya.
		batas_pesan = len(frappe.local.message_log)
		try:
			sr.insert(ignore_permissions=True)
			sr.submit()
		except EmptyStockReconciliationItemsError:
			del frappe.local.message_log[batas_pesan:]
			return None

		return sr.name

	def batalkan_rekonsiliasi(self):
		nama = []
		for row in self.get("rekonsiliasi") or []:
			if row.stock_reconciliation and row.stock_reconciliation not in nama:
				nama.append(row.stock_reconciliation)

		dibatalkan = []
		for sr in nama:
			if frappe.db.get_value("Stock Reconciliation", sr, "docstatus") == 1:
				frappe.get_doc("Stock Reconciliation", sr).cancel()
				dibatalkan.append(sr)

		if dibatalkan:
			frappe.msgprint(
				"Stock Reconciliation <b>{0}</b> ikut dibatalkan.".format(", ".join(dibatalkan)),
				indicator="orange",
				alert=True,
			)

	# ------------------------------------------------------------------
	# Jurnal
	# ------------------------------------------------------------------

	def susun_closing(self, nilai):
		# Setelan yang belum lengkap tidak menghentikan penyusunan tabel: baris
		# jurnalnya tetap dibentuk dengan kolom akun kosong supaya nilainya bisa
		# diperiksa lebih dulu. Yang menuntut akun lengkap cuma posting.
		setelan = get_setelan(self.company) or frappe._dict()

		if self.docstatus == 1 and self.posting_jurnal and not setelan:
			frappe.throw(
				"Company <b>{0}</b> belum punya baris di tabel COGS pada "
				"STH Accounting Settings, jadi jurnalnya tidak bisa diposting.".format(self.company)
			)

		def a(kode):
			return flt(nilai.get(kode, {}).get("amount"), 2)

		cc_kebun = setelan.cost_center_kebun
		cc_mill = setelan.cost_center_mill

		# Jurnal kapitalisasi saja. Persediaan dan HPP sudah dibukukan transaksi
		# stok — Stock Entry produksi mendebit persediaan, Delivery Note dan
		# gudang transit mendebit HPP — dan revaluasi menyamakan nilainya dengan
		# angka dokumen ini. Menjurnal keduanya lagi di sini membuatnya dobel.
		#
		# Yang tersisa: Stock Entry produksi mengkredit akun lawannya sendiri
		# (Stock Adjustment untuk CPO dan PK, akun pembelian TBS untuk Data TBS),
		# bukan akun alokasi. Kolom persediaan jurnal lama karena itu diganti
		# akun lawan tersebut, supaya kreditnya pindah ke akun alokasi dan biaya
		# periode keluar dari laba rugi. Keputusan user 29 September 2026.
		lawan = akun_lawan_produksi(
			self.company, self.unit, self.periode_dari, self.periode_sampai
		) if self.company and self.periode_dari and self.periode_sampai else {}

		def akun_lawan(prefiks):
			daftar = lawan.get(prefiks) or []
			return daftar[0] if len(daftar) == 1 else None

		baris = []

		def tambah(akun, cost_center, debit, credit, keterangan):
			if not flt(debit, 2) and not flt(credit, 2):
				return
			baris.append({
				"no_coa": akun,
				"cost_center": cost_center,
				"debit": flt(debit, 2),
				"credit": flt(credit, 2),
				"keterangan": keterangan,
			})

		# 1. Biaya kebun dikapitalisasi jadi nilai TBS
		tambah(akun_lawan("tbs"), cc_kebun, a("tbs_production"), 0, KETERANGAN_KEBUN)
		tambah(setelan.akun_alokasi_kebun, cc_kebun, 0, a("tbs_production"), KETERANGAN_KEBUN)

		# 2. TBS yang diolah plus biaya mill pindah ke nilai CPO dan PK
		tambah(akun_lawan("cpo"), cc_mill, a("cpo_production"), 0, KETERANGAN_OLAH)
		tambah(akun_lawan("pk"), cc_mill, a("pk_production"), 0, KETERANGAN_OLAH)
		tambah(akun_lawan("tbs"), cc_mill, 0, a("tbs_internal"), KETERANGAN_OLAH)
		tambah(setelan.akun_alokasi_pabrik, cc_mill, 0, flt(self.biaya_mill, 2), KETERANGAN_OLAH)

		if self.docstatus == 1 and self.posting_jurnal:
			ganda = {
				prefiks: daftar for prefiks, daftar in lawan.items() if len(daftar) > 1
			}
			if ganda:
				frappe.throw(
					"Stock Entry produksi periode ini memakai lebih dari satu akun lawan, jadi "
					"jurnal kapitalisasinya tidak tahu harus mendebit yang mana: {0}".format(
						"; ".join(
							"{0}: {1}".format(prefiks.upper(), ", ".join(daftar))
							for prefiks, daftar in ganda.items()
						)
					)
				)

			kurang = sorted({row["keterangan"] for row in baris if not row["no_coa"]})
			if kurang:
				frappe.throw(
					"Akun untuk jurnal berikut belum ada: <b>{0}</b>. Akun alokasi diisi di STH "
					"Accounting Settings; akun lawan diambil dari Stock Entry produksi periode "
					"ini, jadi kosong kalau Stock Entry-nya belum ada.".format(", ".join(kurang))
				)

		self.set("closing", [])
		for row in baris:
			self.append("closing", row)

		# Kedua sisi dijumlahkan sendiri-sendiri, bukan satu total, supaya beda
		# antara debit dan kredit langsung kelihatan kalau ada baris yang belum
		# punya lawan jurnal.
		self.total_closing = sum(flt(row["debit"]) for row in baris)
		self.total_credit = sum(flt(row["credit"]) for row in baris)

	def make_gl_entry(self):
		if self.docstatus == 1:
			make_gl_entries(self.get_gl_entries(), merge_entries=False)
		elif self.docstatus == 2:
			make_reverse_gl_entries(voucher_type=self.doctype, voucher_no=self.name)

	def get_gl_entries(self):
		gl_entries = []
		default_cost_center = erpnext.get_default_cost_center(self.company)

		total_debit = 0
		total_credit = 0

		for row in self.closing:
			cost_center = row.cost_center or default_cost_center

			if row.debit:
				total_debit += flt(row.debit)
				gl_entries.append(self.get_gl_dict({
					"account": row.no_coa,
					"cost_center": cost_center,
					"debit": row.debit,
					"debit_in_account_currency": row.debit,
					"remarks": row.keterangan,
				}))
			if row.credit:
				total_credit += flt(row.credit)
				gl_entries.append(self.get_gl_dict({
					"account": row.no_coa,
					"cost_center": cost_center,
					"credit": row.credit,
					"credit_in_account_currency": row.credit,
					"remarks": row.keterangan,
				}))

		if gl_entries and flt(total_debit, 2) != flt(total_credit, 2):
			frappe.throw(
				"Debit ({0}) dan Kredit ({1}) di tabel Closing tidak seimbang. "
				"Jalankan ulang Ambil Data.".format(flt(total_debit, 2), flt(total_credit, 2))
			)

		return gl_entries

	def get_gl_dict(self, args):
		gl_dict = frappe._dict({
			"company": self.company,
			"posting_date": self.periode_sampai,
			"voucher_type": self.doctype,
			"voucher_no": self.name,
			"remarks": "COGS Mill dan Kebun {0}".format(self.name),
			"against": None,
			"debit": 0,
			"credit": 0,
			"debit_in_account_currency": 0,
			"credit_in_account_currency": 0,
			"is_opening": "No",
			"party_type": None,
			"party": None,
			"cost_center": None,
			"company_currency": erpnext.get_company_currency(self.company),
		})
		gl_dict.update(args)
		return gl_dict


# ---------------------------------------------------------------------------
# Setelan, Item, dan Gudang
# ---------------------------------------------------------------------------

def get_setelan(company):
	if not company:
		return None
	setelan = frappe.get_single("STH Accounting Settings")
	for row in setelan.get("sth_accounting_settings_cogs") or []:
		if row.company == company:
			return row
	return None


def get_sumber_biaya(company, kelompok):
	setelan = frappe.get_single("STH Accounting Settings")
	return [
		row.akun
		for row in setelan.get("sth_accounting_settings_cogs_sumber_biaya") or []
		if row.company == company and row.kelompok == kelompok and row.akun
	]


def get_item_produk(produk):
	"""Semua item dengan tipe barang ini. Satu produk boleh punya lebih dari
	satu item, jadi hasilnya daftar dan angkanya dijumlahkan."""
	return frappe.get_all(
		"Item",
		filters={"tipe_barang": TIPE_BARANG[produk], "disabled": 0},
		pluck="name",
		order_by="name",
	)


def gudang_berstok(item_code, company, unit, sampai):
	"""Semua gudang company ini yang pernah dilewati item, termasuk gudang
	transit. Yang dipakai rekonsiliasi bukan cuma gudang default karena nilai
	satuan barang harus sama di mana pun barangnya berada."""
	rows = frappe.db.sql("""
		select distinct sle.warehouse as gudang, w.unit as unit
		from `tabStock Ledger Entry` sle
		inner join `tabWarehouse` w on w.name = sle.warehouse
		where sle.item_code = %s and sle.posting_date <= %s and sle.is_cancelled = 0
			and w.company = %s
		order by sle.warehouse
	""", (item_code, sampai, company), as_dict=True)
	# Gudang tanpa Unit ikut, bukan dibuang: gudang transit disetel per company
	# dan lazimnya tidak berunit. Kalau dibuang, barang yang menginap di transit
	# tidak ikut dinilai ulang dan harga pokoknya waktu invoice memakai rate lama.
	return [
		(row.gudang, row.unit)
		for row in rows
		if not unit or not row.unit or row.unit == unit
	]


def get_gudang_transit(company, item_codes):
	"""Pasangan item dan gudang transit, untuk item yang memang ikut alur transit.

	Barang yang sudah keluar lewat Delivery Note tapi belum ditagih menumpuk di
	gudang transit; secara harga pokok dia masih persediaan sampai Sales Invoice
	terbit, jadi saldonya ikut Opening dan Closing. Mutasinya sengaja tidak
	ikut dihitung supaya penerimaan transit tidak terbaca sebagai produksi.
	"""
	from sth.mill.gudang_transit import get_item_transit, get_setelan_transit

	setelan = get_setelan_transit(company)
	if not setelan.warehouse:
		return []

	transit = get_item_transit(company)
	return [(item_code, setelan.warehouse) for item_code in item_codes if item_code in transit]


def get_sumber_stok(item_codes, company, unit=None):
	"""Pasangan item dan gudangnya. Gudang diambil dari Default Warehouse pada
	Item Defaults baris company + unit ini (kalau unit itu tidak punya baris,
	baris company tanpa Unit). Gudang milik unit lain tetap dibuang — diam-diam
	memakai gudang unit lain bikin angkanya kelihatan wajar padahal salah unit."""
	from sth.controllers.item_default_unit import get_item_default

	pasangan = []
	for item_code in item_codes:
		gudang = get_item_default(item_code, company, unit).get("default_warehouse")
		if not gudang:
			continue
		if unit and frappe.db.get_value("Warehouse", gudang, "unit") != unit:
			continue
		pasangan.append((item_code, gudang))
	return pasangan


# ---------------------------------------------------------------------------
# Pengambilan data
# ---------------------------------------------------------------------------

def saldo_sle(item_code, warehouse, sampai):
	row = frappe.db.sql("""
		select qty_after_transaction, stock_value
		from `tabStock Ledger Entry`
		where item_code = %s and warehouse = %s and posting_date <= %s and is_cancelled = 0
		order by posting_date desc, posting_time desc, creation desc
		limit 1
	""", (item_code, warehouse, sampai), as_dict=True)
	if not row:
		return 0.0, 0.0
	return flt(row[0].qty_after_transaction), flt(row[0].stock_value)


def mutasi_sle(item_code, warehouse, dari, sampai):
	"""Mutasi periode dipecah per jenis voucher dan arah, supaya pembelian,
	produksi, penjualan, dan stock adjustment bisa dibedakan.

	Yang masih dipakai cuma 'pembelian_qty' dan 'pembelian_nilai' untuk baris
	Purchase ketiga produk. Production, Closing, dan Stock Adjustment sekarang
	diambil dari dokumen sumber di SUMBER_PRODUK, karena Stock Entry bikinan
	dokumen-dokumen itu cuma memposting selisih, bukan posisi. Bucket sisanya
	dibiarkan supaya pemisahan voucher-nya tetap terbaca kalau nanti diperlukan
	lagi."""
	rows = frappe.db.sql("""
		select
			voucher_type,
			case when actual_qty > 0 then 1 else -1 end as arah,
			sum(actual_qty) as qty,
			sum(stock_value_difference) as nilai
		from `tabStock Ledger Entry`
		where item_code = %s and warehouse = %s
			and posting_date between %s and %s and is_cancelled = 0
		group by voucher_type, arah
	""", (item_code, warehouse, dari, sampai), as_dict=True)

	hasil = {
		"pembelian_qty": 0.0, "pembelian_nilai": 0.0,
		"produksi_qty": 0.0,
		"penjualan_qty": 0.0,
		"adjustment_qty": 0.0,
	}

	for row in rows:
		qty = flt(row.qty)
		if row.voucher_type == VOUCHER_ADJUSTMENT:
			hasil["adjustment_qty"] += qty
		elif row.arah > 0 and row.voucher_type in VOUCHER_PEMBELIAN:
			hasil["pembelian_qty"] += qty
			hasil["pembelian_nilai"] += flt(row.nilai)
		elif row.arah > 0:
			hasil["produksi_qty"] += qty
		elif row.voucher_type in VOUCHER_PENJUALAN:
			hasil["penjualan_qty"] += abs(qty)

	return hasil


def _sumber(prefiks, field=None):
	"""Konfigurasi dokumen sumber satu produk, sekalian memastikan nama field yang
	diminta memang terdaftar. Nama doctype dan field masuk langsung ke SQL, jadi
	satu-satunya yang boleh lewat adalah yang tertulis di SUMBER_PRODUK."""
	cfg = SUMBER_PRODUK.get(prefiks)
	if not cfg:
		frappe.throw("Produk '{0}' tidak punya dokumen sumber.".format(prefiks))
	if field is not None and field not in (cfg["produksi"], cfg["closing"]):
		frappe.throw(
			"Field '{0}' tidak terdaftar sebagai sumber {1}.".format(field, cfg["doctype"])
		)
	return cfg


def _syarat_unit(unit, nilai):
	"""Company disaring lewat Unit, bukan lewat field company dokumen sumber:
	di Data TBS field itu tidak punya default maupun fetch_from dan lazimnya
	kosong, jadi menyaringnya membuang semua barisnya."""
	if not unit:
		return ""
	nilai["unit"] = unit
	return "and d.unit = %(unit)s"


def sumber_terakhir(prefiks, field, company, unit, dari, sampai):
	"""Isi satu field pada dokumen sumber terakhir dalam rentang tanggal.

	Dipakai Closing CPO dan PK. Angka posisi, bukan jumlah.

	Tanpa Unit, tiap unit diambil dokumen terakhirnya sendiri lalu dijumlahkan.
	Kalau dicari satu dokumen terakhir untuk seluruh company, unit yang berhenti
	produksi lebih dulu hilang gara-gara unit lain punya dokumen yang lebih baru."""
	cfg = _sumber(prefiks, field)
	daftar_unit = [unit] if unit else frappe.get_all("Unit", filters={"company": company}, pluck="name")

	total = 0.0
	for nama_unit in daftar_unit:
		row = frappe.db.sql("""
			select `{field}`
			from `tab{doctype}`
			where docstatus = 1 and unit = %(unit)s
				and `{tanggal}` between %(dari)s and %(sampai)s
			order by `{tanggal}` desc, creation desc
			limit 1
		""".format(field=field, doctype=cfg["doctype"], tanggal=cfg["tanggal"]),
			{"unit": nama_unit, "dari": dari, "sampai": sampai})
		if row:
			total += flt(row[0][0])

	return total


def sumber_total(prefiks, field, company, unit, dari, sampai):
	"""Jumlah satu field pada seluruh dokumen sumber dalam rentang tanggal.
	Dipakai Production ketiga produk dan Closing TBS."""
	cfg = _sumber(prefiks, field)
	nilai = {"company": company, "dari": dari, "sampai": sampai}
	syarat = _syarat_unit(unit, nilai)

	row = frappe.db.sql("""
		select sum(d.`{field}`)
		from `tab{doctype}` d
		inner join `tabUnit` u on u.name = d.unit
		where d.docstatus = 1 and u.company = %(company)s
			and d.`{tanggal}` between %(dari)s and %(sampai)s
			{syarat}
	""".format(field=field, doctype=cfg["doctype"], tanggal=cfg["tanggal"], syarat=syarat), nilai)

	return flt(row[0][0]) if row and row[0] else 0.0


def rendemen_dari_sounding(prefiks, company, unit, dari, sampai):
	"""OER dan KER dari dokumen Sounding terakhir dalam periode.

	OER diambil dari rata_rata_oer_bulanan di Sounding Stock CPO di BST, KER dari
	rata_rata_ker_bulanan di Sounding Stock Palm Kernel di Bunker Kernel — bukan
	dihitung ulang dari Production terhadap TBS diolah: yang dipakai pabrik adalah
	angka yang terbaca di dokumen Sounding itu sendiri.

	Field itu sendiri berisi total produksi dibagi total TBS olah sejak awal bulan
	sampai tanggal proses dokumennya — ditimbang tonase, cara yang sama dengan
	rata-rata harga jual di sini — jadi dokumen terakhir bulan itu sudah
	membawa rendemen sebulan penuh. Mengambilnya dari sana, bukan menghitung
	sendiri di sini, membuat angka di COGS sama persis dengan yang terbaca di
	dokumen Sounding terakhir — termasuk hari yang produksinya nol atau minus,
	yang tetap ikut lewat pembilang.

	Rentang field itu selalu mulai dari awal bulan tanggal prosesnya, dan itu
	cocok karena periode COGS selalu satu bulan penuh — lihat validasi_sebulan.

	Tanpa Unit, tiap unit diambil dokumen terakhirnya sendiri lalu dirata-rata —
	dijumlahkan seperti Closing tidak masuk akal untuk angka persen. Unit yang
	tidak punya dokumen sama sekali tidak ikut membagi.
	"""
	cfg = _sumber(prefiks)
	field = cfg.get("rendemen_bulanan")

	if not field:
		return 0.0

	daftar_unit = [unit] if unit else frappe.get_all("Unit", filters={"company": company}, pluck="name")

	terkumpul = []
	for nama_unit in daftar_unit:
		row = frappe.db.sql("""
			select `{field}`
			from `tab{doctype}`
			where docstatus = 1 and unit = %(unit)s
				and `{tanggal}` between %(dari)s and %(sampai)s
			order by `{tanggal}` desc, creation desc
			limit 1
		""".format(field=field, doctype=cfg["doctype"], tanggal=cfg["tanggal"]),
			{"unit": nama_unit, "dari": dari, "sampai": sampai})
		if row:
			terkumpul.append(flt(row[0][0]))

	return sum(terkumpul) / len(terkumpul) if terkumpul else 0.0


def validasi_sebulan(dari, sampai):
	"""COGS selalu dibuat per satu bulan takwim penuh — permintaan user
	29 September 2026, yang sebelumnya cuma peringatan.

	Tiga hal cuma benar untuk satu bulan utuh: OER dan KER dibaca dari
	rata-rata bulanan dokumen Sounding terakhir, yang rentangnya selalu mulai
	awal bulan; Opening diambil dari Closing bulan sebelumnya; dan revaluasi HPP
	mengganti rate seluruh Stock Entry produksi bulan itu.
	"""
	if not (dari and sampai):
		return

	dari, sampai = getdate(dari), getdate(sampai)
	if dari == getdate(get_first_day(dari)) and sampai == getdate(get_last_day(dari)):
		return

	frappe.throw(
		"COGS dibuat per satu bulan penuh: Periode Dari tanggal 1 dan Periode Sampai "
		"tanggal terakhir bulan yang sama. {0} sampai {1} bukan satu bulan penuh."
		.format(frappe.format(dari, "Date"), frappe.format(sampai, "Date")),
		title="Periode Bukan Satu Bulan",
	)


def ada_dokumen_sumber(prefiks, company, unit, dari, sampai):
	"""Membedakan 'memang tidak ada produksi' dari 'dokumennya belum disubmit';
	tanpa ini Production nol lewat tanpa peringatan."""
	cfg = _sumber(prefiks)
	nilai = {"company": company, "dari": dari, "sampai": sampai}
	syarat = _syarat_unit(unit, nilai)

	return bool(frappe.db.sql("""
		select d.name
		from `tab{doctype}` d
		inner join `tabUnit` u on u.name = d.unit
		where d.docstatus = 1 and u.company = %(company)s
			and d.`{tanggal}` between %(dari)s and %(sampai)s
			{syarat}
		limit 1
	""".format(doctype=cfg["doctype"], tanggal=cfg["tanggal"], syarat=syarat), nilai))


def rate_dari_stock_entry(prefiks, produk, company, unit, dari, sampai):
	"""Basic Rate produk pada Stock Entry bikinan dokumen sumber terakhir.

	Ketiga dokumen sumber menempelkan namanya di field references Stock Entry,
	jadi rate yang dipakai ERPNext memvaluasi produk itu bisa dibaca balik.
	Sengaja tidak disimpan di field dokumen supaya tidak bisa diketik ulang di
	form: nilainya harus selalu sama dengan yang dipakai Stock Ledger.

	Yang memakainya tinggal TBS, untuk baris Opening, Purchase, dan Sold; nilai
	Production ketiga produk sekarang dibagi dari biaya, bukan dari rate ini.

	Yang dicari dokumen terakhir yang punya Stock Entry, bukan dokumen terakhir
	lalu menyerah kalau kosong: ketiganya cuma membuat Stock Entry kalau ada
	produksi, jadi hari terakhir bisa saja tidak punya.

	Satu rate untuk semua unit. Kalau unit-unitnya punya rate yang berbeda jauh,
	isi Unit di dokumen ini supaya tiap unit dihitung sendiri."""
	cfg = _sumber(prefiks)
	nilai = {
		"company": company,
		"dari": dari,
		"sampai": sampai,
		"doctype": cfg["doctype"],
		"tipe": TIPE_BARANG[produk],
	}
	syarat = _syarat_unit(unit, nilai)

	row = frappe.db.sql("""
		select sed.basic_rate, sed.valuation_rate
		from `tabStock Entry Detail` sed
		inner join `tabStock Entry` se on se.name = sed.parent
		inner join `tab{doctype}` d on d.name = se.references
		inner join `tabUnit` u on u.name = d.unit
		inner join `tabItem` i on i.name = sed.item_code
		where se.docstatus = 1 and se.reference_doctype = %(doctype)s
			and d.docstatus = 1 and u.company = %(company)s
			and i.tipe_barang = %(tipe)s
			and d.`{tanggal}` between %(dari)s and %(sampai)s
			{syarat}
		order by d.`{tanggal}` desc, d.creation desc, sed.idx desc
		limit 1
	""".format(doctype=cfg["doctype"], tanggal=cfg["tanggal"], syarat=syarat), nilai, as_dict=True)

	if not row:
		return 0.0
	return flt(row[0].basic_rate) or flt(row[0].valuation_rate)


def stock_entry_produksi(company, unit, dari, sampai):
	"""Baris masuk Stock Entry bikinan dokumen sumber ketiga produk dalam
	periode ini, yaitu baris yang rate-nya diganti revaluasi HPP.

	Baris keluar tidak ikut — Material Issue Data TBS waktu restannya turun,
	misalnya. Nilainya dihitung ulang repost dari rate masuk.
	"""
	hasil = []
	for produk, prefiks in PREFIKS.items():
		cfg = _sumber(prefiks)
		nilai = {
			"company": company,
			"dari": dari,
			"sampai": sampai,
			"doctype": cfg["doctype"],
			"tipe": TIPE_BARANG[produk],
		}
		syarat = _syarat_unit(unit, nilai)

		rows = frappe.db.sql("""
			select se.name as stock_entry, sed.name as detail, sed.item_code,
				sed.t_warehouse as gudang, sed.transfer_qty as qty, sed.basic_rate,
				sed.expense_account, se.posting_date
			from `tabStock Entry Detail` sed
			inner join `tabStock Entry` se on se.name = sed.parent
			inner join `tab{doctype}` d on d.name = se.references
			inner join `tabUnit` u on u.name = d.unit
			inner join `tabItem` i on i.name = sed.item_code
			where se.docstatus = 1 and se.reference_doctype = %(doctype)s
				and se.company = %(company)s and u.company = %(company)s
				and i.tipe_barang = %(tipe)s
				and ifnull(sed.t_warehouse, '') != '' and ifnull(sed.s_warehouse, '') = ''
				and se.posting_date between %(dari)s and %(sampai)s
				{syarat}
			order by se.posting_date, se.name, sed.idx
		""".format(doctype=cfg["doctype"], syarat=syarat), nilai, as_dict=True)

		for row in rows:
			row.produk = produk
			row.prefiks = prefiks
		hasil.extend(rows)

	return hasil


def akun_lawan_produksi(company, unit, dari, sampai):
	"""Akun lawan Stock Entry produksi tiap produk dalam periode ini, dari
	expense_account baris masuknya. Normalnya satu akun per produk; lebih dari
	satu ditolak waktu jurnal diposting."""
	lawan = {}
	for row in stock_entry_produksi(company, unit, dari, sampai):
		daftar = lawan.setdefault(row.prefiks, [])
		if row.expense_account and row.expense_account not in daftar:
			daftar.append(row.expense_account)
	return lawan


def qty_pembelian_tbs(company, unit, dari, sampai):
	"""Qty baris FFB Purchase: TBS unit plasma yang ditimbang di PKS ditambah
	pembelian TBS lewat Pengakuan Pembelian TBS.

	Yang plasma dibaca dari dokumen Timbangan bertipe Receive: unit asalnya
	ditelusuri lewat Surat Pengantar Buah, dan yang ikut cuma SPB dari Unit yang
	ditandai Plasma. Field `unit` di Timbangan sendiri adalah pabrik yang
	menimbang, bukan kebun pengirim, jadi tidak bisa dipakai membedakan plasma.

	Yang dijumlahkan netto 2 — netto sesudah potongan sortasi — karena itu yang
	benar-benar diterima pabrik; kalau kosong dipakai netto apa adanya.

	Pembelian pihak ketiga dibaca dari Pengakuan Pembelian TBS, bukan lagi dari
	Purchase Invoice — permintaan user. Purchase Invoice cuma turunan pengakuan
	itu (make_purchase_invoice mengisi qty-nya dari total_terima), dan selama
	sumbernya PI, faktur yang dihapus meninggalkan baris dengan qty tersisa dari
	plasma saja tanpa ketahuan dari mana. Pengakuan adalah dokumen tempat tonase
	pembeliannya benar-benar dicatat.

	Disaring `tanggal_timbangan`, bukan tanggal dokumennya — permintaan user.
	Itu tanggal TBS-nya benar-benar masuk pabrik, sejajar dengan baris TBS
	Production dan bagian plasma di atas yang sama-sama memakai tanggal timbang,
	jadi buah akhir bulan yang pengakuannya dibuat awal bulan berikutnya tetap
	jatuh di bulan yang benar.

	Saringan Unit sekarang berlaku untuk dua-duanya. Purchase Invoice memang
	tidak dipakai lagi; Pengakuan Pembelian TBS punya field unit sendiri, dan
	unit itu yang ikut diturunkan ke PI-nya. Barangnya tidak disaring: seluruh
	doctype itu memang pembelian TBS.

	Nilai barisnya tidak ikut pindah ke sini — tetap dari akun pembelian TBS di
	buku besar lewat nilai_pembelian_tbs, permintaan user. Pengakuan yang belum
	difakturkan karena itu tampil sebagai qty tanpa nilai, dan itu memang
	penandanya.
	"""
	item_codes = get_item_produk("TBS")
	if not item_codes:
		return 0.0

	nilai = {"company": company, "dari": dari, "sampai": sampai, "items": tuple(item_codes)}
	syarat_unit = ""
	syarat_unit_ppt = ""
	if unit:
		nilai["unit"] = unit
		syarat_unit = "and t.unit = %(unit)s"
		syarat_unit_ppt = "and ppt.unit = %(unit)s"

	plasma = frappe.db.sql("""
		select sum(case when t.netto_2 then t.netto_2 else t.netto end)
		from `tabTimbangan` t
		inner join `tabSurat Pengantar Buah` spb on spb.name = t.spb
		inner join `tabUnit` u on u.name = spb.unit
		where t.docstatus = 1 and t.type = 'Receive' and u.plasma = 1
			and t.company = %(company)s and t.kode_barang in %(items)s
			and t.posting_date between %(dari)s and %(sampai)s
			{syarat_unit}
	""".format(syarat_unit=syarat_unit), nilai)

	pengakuan = frappe.db.sql("""
		select sum(ppt.total_terima)
		from `tabPengakuan Pembelian TBS` ppt
		where ppt.docstatus = 1 and ppt.company = %(company)s
			and ppt.tanggal_timbangan between %(dari)s and %(sampai)s
			{syarat_unit_ppt}
	""".format(syarat_unit_ppt=syarat_unit_ppt), nilai)

	return (flt(plasma[0][0]) if plasma else 0.0) + (flt(pengakuan[0][0]) if pengakuan else 0.0)


def qty_produksi_tbs_timbangan(company, unit, dari, sampai):
	"""Qty baris TBS Production: TBS Internal yang ditimbang masuk di PKS.

	Sebelumnya angkanya diambil dari `tbs_olah` di Data TBS, yaitu TBS yang
	diolah pabrik. Yang dimaksud baris Production sebenarnya tonase yang masuk
	pabrik, dan itu tercatat di jembatan timbang — permintaan user.

	Yang dijumlahkan `netto`, Netto 1, sebelum potongan sortasi. Beda dengan
	baris FFB Purchase yang memakai netto 2: yang dibeli dinilai sebesar yang
	lolos sortasi, sedangkan yang dihasilkan sendiri dihitung sebesar yang
	ditimbang.

	Asal buahnya tidak lagi ditelusuri lewat dokumen lain. Saringan flag Plasma
	dilepas 11 September 2026, lalu join ke Surat Pengantar Buah menyusul di hari
	yang sama: permintaan user, angkanya diambil dari Timbangan saja.

	Yang membatasi tinggal receive_type, disaring ke "TBS Internal" — permintaan
	user. Kebun sendiri dan plasma dua-duanya masuk situ; SPB malah wajib diisi
	kalau receive_type-nya TBS Internal, jadi saringan ini mencakup yang dulu
	didapat lewat join SPB. "TBS Eksternal", yaitu pembelian dari pihak ketiga,
	sengaja ditinggalkan karena sudah terhitung di baris FFB Purchase.

	Tonase plasma tetap terhitung dua kali: ikut di sini, dan ikut juga di FFB
	Purchase lewat qty_pembelian_tbs, yang sengaja tidak diubah.

	Saringan yang sama dipakai get_total_tbs di Data TBS, bedanya di sana TBS
	Eksternal ikut — yang masuk pabrik memang semuanya, sedangkan yang dihitung
	di sini cuma yang dihasilkan sendiri.

	Unitnya dari field `unit` di Timbangan sendiri. Field itu memang cuma terisi
	untuk TBS Internal, jadi cocok dengan saringan receive_type-nya; unit kebun
	pengirim lewat SPB sudah tidak dibaca lagi.
	"""
	item_codes = get_item_produk("TBS")
	if not item_codes:
		return 0.0

	nilai = {"company": company, "dari": dari, "sampai": sampai, "items": tuple(item_codes)}
	syarat_unit = ""
	if unit:
		nilai["unit"] = unit
		syarat_unit = "and t.unit = %(unit)s"

	row = frappe.db.sql("""
		select sum(t.netto)
		from `tabTimbangan` t
		where t.docstatus = 1 and t.type = 'Receive'
			and t.receive_type = 'TBS Internal'
			and t.company = %(company)s
			and t.posting_date between %(dari)s and %(sampai)s
			{syarat_unit}
	""".format(syarat_unit=syarat_unit), nilai)

	return flt(row[0][0]) if row else 0.0


def stok_tbs_internal(company, unit, sampai):
	"""Qty dan nilai Rate TBS Internal: saldo stok TBS di gudang per Periode
	Sampai, dijumlahkan dari SLE terakhir tiap gudang yang pernah dilewati item
	TBS. Permintaan user 2 Oktober 2026, untuk ditunjukkan ke klien dulu;
	sebelumnya Biaya Kebun dibagi tonase timbangan kebun non-plasma.

	Rate gudang adalah rata-rata bergerak semua TBS yang masuk — kebun sendiri,
	plasma, dan pembelian — dan sesudah COGS disubmit, rate masuk Stock Entry
	Data TBS diganti revaluasi. Angka ini dibekukan waktu Ambil Data, jadi yang
	tampil di dokumen submitted adalah rate sebelum revaluasinya sendiri.
	"""
	qty = nilai = 0.0
	for item_code in get_item_produk("TBS"):
		for gudang, _unit in gudang_berstok(item_code, company, unit, sampai):
			qty_gudang, nilai_gudang = saldo_sle(item_code, gudang, sampai)
			qty += qty_gudang
			nilai += nilai_gudang
	return qty, nilai


def pembelian_tbs_eksternal(company, unit, dari, sampai):
	"""Qty dan nilai Rate TBS Eksternal dari Purchase Invoice item TBS.

	Nilainya net amount, sebelum pajak: PPh 22 yang dipotong bukan harga TBS.
	Faktur turunan Perhitungan KUD dibuang karena itu buah plasma.

	Faktur yang dibuat dari Pengakuan Pembelian TBS disaring `tanggal_timbangan`
	pengakuannya, sejajar dengan qty baris FFB Purchase, supaya buah akhir bulan
	yang difakturkan bulan berikutnya tetap jatuh di bulan timbangnya. Faktur
	lain memakai posting_date-nya sendiri. Unit mengikuti pengakuan kalau ada.
	"""
	item_codes = get_item_produk("TBS")
	if not item_codes:
		return 0.0, 0.0

	nilai = {"company": company, "dari": dari, "sampai": sampai, "items": tuple(item_codes)}
	syarat_unit = ""
	if unit:
		nilai["unit"] = unit
		syarat_unit = "and ifnull(ppt.unit, pi.unit) = %(unit)s"

	row = frappe.db.sql("""
		select sum(pii.stock_qty), sum(pii.base_net_amount)
		from `tabPurchase Invoice Item` pii
		inner join `tabPurchase Invoice` pi on pi.name = pii.parent
		left join `tabPengakuan Pembelian TBS` ppt on ppt.name = pi.document_no
		where pi.docstatus = 1 and pi.is_return = 0
			and pi.company = %(company)s
			and ifnull(pi.perhitungan_kud, '') = ''
			and pii.item_code in %(items)s
			and ifnull(ppt.tanggal_timbangan, pi.posting_date) between %(dari)s and %(sampai)s
			{syarat_unit}
	""".format(syarat_unit=syarat_unit), nilai)

	if not row:
		return 0.0, 0.0
	return flt(row[0][0]), flt(row[0][1])


def pembelian_tbs_plasma(company, unit, dari, sampai):
	"""Qty dan nilai Rate TBS Plasma dari Perhitungan KUD yang disubmit.

	Nilainya Total Penjualan TBS (jumlah_produksi), yaitu yang didebit ke
	Pembelian TBS Plasma, sebelum dipotong biaya, management fee, dan PPh 22.
	Qty-nya Total Netto KUD, netto 2.

	Perhitungan KUD dipilih lewat bulan dan tahunnya, bukan tanggal: rentangnya
	ikut masa SHU dan bisa melewati batas bulan kalender, sedangkan COGS selalu
	sebulan penuh.

	Unit di KUD adalah kebun plasma, bukan pabrik. Kalau COGS diisi Unit, yang
	ikut cuma KUD yang buahnya ditimbang di pabrik itu selama masanya.
	"""
	awal = getdate(dari)
	nilai = {"company": company, "tahun": awal.year, "bulan_no": awal.month}
	syarat_unit = ""
	if unit:
		nilai["unit"] = unit
		syarat_unit = """
			and exists (
				select 1
				from `tabPerhitungan KUD Unit` ku
				inner join `tabTimbangan` t on t.kebun = ku.unit
				where ku.parent = kud.name and ku.parenttype = 'Perhitungan KUD'
					and t.docstatus = 1 and t.unit = %(unit)s
					and t.posting_date between kud.tanggal_mulai and kud.tanggal_selesai
			)
		"""

	row = frappe.db.sql("""
		select sum(kud.total_netto), sum(kud.jumlah_produksi)
		from `tabPerhitungan KUD` kud
		where kud.docstatus = 1 and kud.company = %(company)s
			and kud.tahun = %(tahun)s and kud.bulan_no = %(bulan_no)s
			{syarat_unit}
	""".format(syarat_unit=syarat_unit), nilai)

	if not row:
		return 0.0, 0.0
	return flt(row[0][0]), flt(row[0][1])


def nilai_pembelian_tbs(company, dari, sampai):
	"""Nilai pembelian TBS dari akun 6511001 dan 6511002 sepanjang periode.

	Kredit dikurangi debit, bukan sebaliknya seperti Biaya Kebun dan Biaya Mill:
	kedua akun ini dipakai sebagai lawan jurnal Stock Entry TBS, jadi penerimaan
	TBS masuk di sisi kredit dan pengeluaran di debit. Keputusan user 7 September
	2026.

	Sempat terbalik jadi debit dikurangi kredit sejak commit 8812309c, sementara
	docstring ini tetap menyebut kredit dikurangi debit. Akibatnya nilai
	pembelian TBS keluar negatif — Agustus 2026 di PT. TRIMITRA LESTARI:
	debit 1.610.000.600 lawan kredit 1.712.529.728, jadi -102.529.128 — lalu
	mengurangi dua kali karena angka yang sama juga ditambahkan ke Biaya Mill.
	Dikembalikan atas permintaan user 10 September 2026.
	"""
	akun = frappe.get_all(
		"Account",
		filters={"company": company, "is_group": 0, "account_number": ("in", AKUN_PEMBELIAN_TBS)},
		pluck="name",
	)

	if not akun:
		return 0.0

	total = frappe.db.sql("""
		select sum(debit) - sum(credit)
		from `tabGL Entry`
		where company = %s and posting_date between %s and %s
			and is_cancelled = 0 and account in %s
	""", (company, dari, sampai, tuple(akun)))

	return flt(total[0][0]) if total else 0.0


def total_biaya(company, kelompok, dari, sampai, kecuali_voucher=()):
	"""Mutasi debit dikurangi kredit akun di bawah kepala akun kelompok itu.

	`kecuali_voucher` membuang GL Entry bertipe voucher tertentu. Biaya Kebun
	membuang Perhitungan KUD — permintaan user 2 Oktober 2026, dicoba dulu:
	jurnal KUD mengkredit biaya BKM unit plasma sampai nol, jadi tanpa
	pengecualian ini biaya kebun plasma tidak pernah ikut Biaya Kebun.
	"""
	akun_induk = get_sumber_biaya(company, kelompok)
	if not akun_induk:
		return 0.0

	akun = set()
	for nama in akun_induk:
		batas = frappe.db.get_value("Account", nama, ["lft", "rgt"])
		if not batas:
			continue
		lft, rgt = batas
		akun.update(frappe.get_all(
			"Account",
			filters={
				"company": company,
				"is_group": 0,
				"lft": (">=", lft),
				"rgt": ("<=", rgt),
			},
			pluck="name",
		))

	if not akun:
		return 0.0

	syarat_voucher = ""
	nilai = [company, dari, sampai, tuple(akun)]
	if kecuali_voucher:
		syarat_voucher = "and voucher_type not in %s"
		nilai.append(tuple(kecuali_voucher))

	total = frappe.db.sql("""
		select sum(debit) - sum(credit)
		from `tabGL Entry`
		where company = %s and posting_date between %s and %s
			and is_cancelled = 0 and account in %s
			{syarat_voucher}
	""".format(syarat_voucher=syarat_voucher), nilai)

	return flt(total[0][0]) if total else 0.0


def saldo_akun(company, akun, sampai):
	if not akun:
		return 0.0
	total = frappe.db.sql("""
		select sum(debit) - sum(credit)
		from `tabGL Entry`
		where company = %s and account = %s and posting_date <= %s and is_cancelled = 0
	""", (company, akun, sampai))
	return flt(total[0][0]) if total else 0.0


def harga_rata_jual(company, item_codes, dari, sampai):
	if not item_codes:
		return 0.0
	row = frappe.db.sql("""
		select sum(sii.base_net_amount) as nilai, sum(sii.qty) as qty
		from `tabSales Invoice Item` sii
		join `tabSales Invoice` si on si.name = sii.parent
		where si.docstatus = 1 and si.is_return = 0 and si.company = %s
			and si.posting_date between %s and %s and sii.item_code in %s
	""", (company, dari, sampai, tuple(item_codes)), as_dict=True)
	if not row or not flt(row[0].qty):
		return 0.0
	return flt(row[0].nilai) / flt(row[0].qty)


def ambil_data(periode_dari, periode_sampai, company, unit=None):
	"""Kumpulkan angka dari dokumen sumber. Tidak lagi diekspos ke klien: yang
	dipanggil tombol Ambil Data adalah method dokumen dengan nama sama, supaya
	baris turunannya ikut terhitung."""
	setelan = get_setelan(company)

	nilai = {}
	peringatan = []

	for produk, prefiks in PREFIKS.items():
		item_codes = get_item_produk(produk)
		if not item_codes:
			peringatan.append(
				"{0}: belum ada Item dengan Tipe Barang '{1}'.".format(produk, TIPE_BARANG[produk])
			)
			continue

		pasangan = get_sumber_stok(item_codes, company, unit)
		if not pasangan:
			peringatan.append(
				"{0}: Item dengan Tipe Barang '{1}' belum punya Default Warehouse "
				"di Item Defaults untuk company {2}{3}.".format(
					produk,
					TIPE_BARANG[produk],
					company,
					" unit {0}".format(unit) if unit else "",
				)
			)
			continue

		# Satu produk bisa tersebar di beberapa item/gudang, jadi saldo dan
		# mutasinya dijumlahkan dulu sebelum masuk ke baris rincian.
		opening_qty = opening_nilai = 0.0
		mutasi = {
			"pembelian_qty": 0.0, "pembelian_nilai": 0.0,
			"produksi_qty": 0.0,
			"penjualan_qty": 0.0,
			"adjustment_qty": 0.0,
		}
		for item_code, gudang in pasangan:
			for kunci, angka in mutasi_sle(item_code, gudang, periode_dari, periode_sampai).items():
				mutasi[kunci] += angka

		# Opening = sisa stok tiap item di gudang default-nya sehari sebelum
		# periode, bukan baris pemakaian dokumen COGS periode lalu. Gudang
		# transit ikut dijumlahkan karena barang yang sudah keluar lewat
		# Delivery Note tapi belum ditagih secara harga pokok masih persediaan;
		# mutasinya sengaja tidak ikut supaya penerimaan transit tidak terbaca
		# sebagai produksi.
		pasangan_saldo = pasangan + get_gudang_transit(
			company, [item_code for item_code, _gudang in pasangan]
		)
		for item_code, gudang in pasangan_saldo:
			qty_awal, nilai_awal = saldo_sle(item_code, gudang, add_days(periode_dari, -1))
			opening_qty += qty_awal
			opening_nilai += nilai_awal

		nilai[prefiks + "_opening"] = (opening_qty, opening_nilai)
		nilai[prefiks + "_purchase"] = (mutasi["pembelian_qty"], mutasi["pembelian_nilai"])

		# FFB Purchase tidak diambil dari Stock Ledger seperti Purchase CPO dan PK:
		# qty-nya TBS plasma yang ditimbang di PKS ditambah tonase Pengakuan
		# Pembelian TBS, nilainya dari akun pembelian TBS. Permintaan user
		# 7 September 2026, sumber pembeliannya dipindah dari Purchase Invoice ke
		# Pengakuan Pembelian TBS 18 September 2026.
		if prefiks == "tbs":
			nilai["tbs_purchase"] = (
				qty_pembelian_tbs(company, unit, periode_dari, periode_sampai),
				nilai_pembelian_tbs(company, periode_dari, periode_sampai),
			)
		# Production dan Closing ketiganya dari dokumen sumber, bukan mutasi
		# Stock Ledger. Closing dinegatifkan karena rantai di hitung()
		# menjumlahkan, tidak mengurangkan.
		cfg = SUMBER_PRODUK[prefiks]

		# Opening TBS dibaca dari dokumen sumber, bukan dari Stock Ledger: atas
		# permintaan user, Closing bulan lalu harus jadi Opening bulan ini, sama
		# seperti Total TBS Restan di Data TBS diwarisi hari berikutnya jadi
		# restan awal. Yang dicari dokumen terakhir sebelum periode ini tanpa
		# dibatasi satu bulan ke belakang — kalau bulan sebelumnya kebetulan tidak
		# punya dokumen submitted, Opening tidak boleh jatuh ke nol. Nilainya nol
		# karena hitung() mengisi amount Opening TBS dari rate Stock Entry.
		if cfg.get("opening_dari_sumber"):
			nilai[prefiks + "_opening"] = (
				sumber_terakhir(
					prefiks, cfg["closing"], company, unit,
					AWAL_MULA, add_days(periode_dari, -1),
				),
				0,
			)

		if prefiks == "tbs":
			# TBS Production tidak diambil dari dokumen sumber seperti CPO dan PK:
			# qty-nya tonase Receive bertipe TBS Internal yang ditimbang di PKS,
			# netto 1. Field tbs_olah di Data TBS adalah TBS yang diolah pabrik,
			# bukan yang masuk. Permintaan user 10 September 2026, disaring ke
			# Timbangan saja dan ke receive_type TBS Internal 11 September 2026.
			# Data TBS tetap jadi sumber Closing dan Opening TBS.
			qty_produksi = qty_produksi_tbs_timbangan(
				company, unit, periode_dari, periode_sampai
			)
		else:
			hitung_produksi = sumber_total if cfg["produksi_total"] else sumber_terakhir
			qty_produksi = hitung_produksi(
				prefiks, cfg["produksi"], company, unit, periode_dari, periode_sampai
			)

		nilai[prefiks + "_production"] = (qty_produksi, 0)
		hitung_closing = sumber_total if cfg["closing_total"] else sumber_terakhir
		nilai[prefiks + "_closing"] = (
			-hitung_closing(prefiks, cfg["closing"], company, unit, periode_dari, periode_sampai),
			0,
		)
		if not ada_dokumen_sumber(prefiks, company, unit, periode_dari, periode_sampai):
			peringatan.append(
				"{0}: belum ada {1} yang disubmit untuk {2} sampai {3} di company "
				"{4}{5}, jadi Production dan Closing Stock-nya nol.".format(
					produk,
					cfg["doctype"],
					periode_dari,
					periode_sampai,
					company,
					" unit {0}".format(unit) if unit else "",
				)
			)

		if prefiks == "tbs":
			# Penjualan TBS ke pihak ketiga dinolkan dulu atas permintaan user;
			# qty-nya masih bisa diisi manual di grid dan tetap ikut dihitung.
			nilai["tbs_sold"] = (0, 0)
		else:
			# Stock Adjustment juga dinolkan dulu; mutasi Stock Reconciliation
			# tetap dihitung di mutasi_sle kalau nanti mau dipakai lagi.
			nilai[prefiks + "_adjustment"] = (0, 0)

	qty_eksternal, nilai_eksternal = pembelian_tbs_eksternal(
		company, unit, periode_dari, periode_sampai
	)
	qty_plasma, nilai_plasma = pembelian_tbs_plasma(company, unit, periode_dari, periode_sampai)
	qty_internal, nilai_internal = stok_tbs_internal(company, unit, periode_sampai)

	rincian = []
	for kode, produk, label in BARIS:
		qty, amount = nilai.get(kode, (0, 0))
		rincian.append({
			"kode": kode,
			"produk": produk,
			"baris": label,
			"qty": flt(qty),
			"amount": flt(amount, 2),
			"rate": (flt(amount) / flt(qty)) if flt(qty) else 0,
		})

	return {
		"rincian": rincian,
		"biaya_kebun": total_biaya(
			company, "Kebun", periode_dari, periode_sampai, kecuali_voucher=("Perhitungan KUD",)
		),
		# Nilai pembelian TBS masuk dua kali dengan sengaja: sekali lewat baris FFB
		# Purchase, yang mengalir ke Available lalu Internal Consumption, sekali lagi
		# di sini. Keduanya jadi dasar alokasi ke CPO dan PK. Ditanyakan dan
		# ditegaskan user 7 September 2026.
		"biaya_mill": (
			total_biaya(company, "Mill", periode_dari, periode_sampai)
			+ nilai_pembelian_tbs(company, periode_dari, periode_sampai)
		),
		"harga_rata_cpo": harga_rata_jual(company, get_item_produk("CPO"), periode_dari, periode_sampai),
		"harga_rata_pk": harga_rata_jual(company, get_item_produk("Palm Kernel"), periode_dari, periode_sampai),
		"saldo_gl_tbs": saldo_akun(company, setelan and setelan.akun_persediaan_tbs, periode_sampai),
		"saldo_gl_cpo": saldo_akun(company, setelan and setelan.akun_persediaan_cpo, periode_sampai),
		"saldo_gl_pk": saldo_akun(company, setelan and setelan.akun_persediaan_pk, periode_sampai),
		"qty_tbs_internal": qty_internal,
		"nilai_tbs_internal": nilai_internal,
		"qty_tbs_eksternal": qty_eksternal,
		"nilai_tbs_eksternal": nilai_eksternal,
		"qty_tbs_plasma": qty_plasma,
		"nilai_tbs_plasma": nilai_plasma,
		"peringatan": peringatan,
	}


# ---------------------------------------------------------------------------
# Revaluasi HPP: job background dan pengaman Stock Entry
# ---------------------------------------------------------------------------

def proses_revaluasi(nama):
	"""Dijalankan worker untuk dokumen yang baru disubmit (revaluasi) atau baru
	dibatalkan (pemulihan). Galatnya ditangkap dan dicatat di dokumen, bukan
	dibiarkan hilang di log worker, supaya tombol Jalankan Ulang muncul."""
	doc = frappe.get_doc("COGS Mill dan Kebun", nama)
	doc.set_status_revaluasi("Berjalan")
	frappe.db.commit()

	try:
		if doc.docstatus == 1:
			catatan = doc.terapkan_revaluasi()
			status = "Selesai"
		else:
			doc.pulihkan_revaluasi()
			catatan = None
			status = "Dipulihkan"
	except Exception as e:
		frappe.db.rollback()
		doc.log_error("Revaluasi HPP COGS Mill dan Kebun gagal")
		doc.set_status_revaluasi(
			"Gagal", (strip_html(str(e)) or "Lihat Error Log.")[:1000]
		)
		frappe.db.commit()
		doc.notify_update()
		return

	doc.set_status_revaluasi(status, catatan)
	frappe.db.commit()
	doc.notify_update()


def jaga_stock_entry_produksi(doc, method=None):
	"""Stock Entry produksi di periode yang HPP-nya sudah direvaluasi tidak boleh
	bertambah atau dibatalkan. Stock Entry baru tidak akan pernah diganti
	rate-nya, dan yang dibatalkan membawa pergi rate yang sudah diganti —
	nilai yang sudah dibagi COGS itu bergeser tanpa ketahuan.

	Dipasang di before_submit dan before_cancel Stock Entry. Hitung Ulang Data
	TBS dan Sounding membatalkan lalu membuat ulang Stock Entry-nya, jadi ikut
	tertahan di sini, dan memang itu maksudnya.
	"""
	doctypes = {cfg["doctype"] for cfg in SUMBER_PRODUK.values()}
	if doc.get("reference_doctype") not in doctypes or not doc.get("references"):
		return

	unit = frappe.db.get_value(doc.reference_doctype, doc.references, "unit")
	cogs = frappe.db.sql("""
		select name
		from `tabCOGS Mill dan Kebun`
		where docstatus = 1 and revaluasi_hpp = 1 and company = %(company)s
			and %(tanggal)s between periode_dari and periode_sampai
			and (ifnull(unit, '') = '' or unit = %(unit)s)
		limit 1
	""", {"company": doc.company, "tanggal": doc.posting_date, "unit": unit})

	if cogs:
		frappe.throw(
			"HPP periode ini sudah direvaluasi oleh COGS Mill dan Kebun <b>{0}</b>, jadi "
			"Stock Entry produksi {1} <b>{2}</b> tidak bisa diubah lagi. Batalkan COGS itu "
			"lebih dulu, lalu submit ulang sesudahnya.".format(
				cogs[0][0], doc.reference_doctype, doc.references
			),
			title="Periode Sudah Direvaluasi",
		)
