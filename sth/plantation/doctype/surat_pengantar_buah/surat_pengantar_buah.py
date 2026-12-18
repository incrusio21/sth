# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import json
import re
import frappe
from frappe import _, unscrub
from frappe.model.meta import get_field_precision
from frappe.utils import cint, cstr, flt, format_date, getdate, now
from frappe.model.document import Document
from frappe.utils.synchronization import filelock

FIELD_BERAT = ("in_weight", "in_weight_internal", "out_weight", "out_weight_internal", "mill_cut")
FIELD_TIMBANG = FIELD_BERAT + ("in_time", "out_time", "in_time_internal", "out_time_internal")


class SuratPengantarBuah(Document):

	def validate(self):
		for row in self.details:
			if row.total_janjang and not row.qty:
				row.qty = row.total_janjang

		self.remove_input_pks()
		self.set_missing_value()
		self.validate_recap_panen()
		self.validate_recap_restan_new()
		self.calculate_janjang()
		self.hitung_persentase_dari_janjang()
		self.bagi_ulang_berat_timbang()

	def bagi_ulang_berat_timbang(self):
		"""SPB yang sudah ditimbang lalu blok/tanggal/janjangnya diubah kebun:
		baris barunya belum punya berat, padahal Rekap Timbangan Panen membaca
		total_weight per baris. Dibagi ulang di sini, sama seperti Timbangan."""
		if self.flags.set_berat_pabrik or not flt(self.total_weight):
			return

		self.bagi_berat_ke_baris(self.total_weight)
		if flt(self.total_janjang):
			self.bjr = flt(self.total_weight / self.total_janjang)
			if flt(self.total_weight_internal):
				self.bjr_internal = flt(self.total_weight_internal / self.total_janjang)

	def remove_input_pks(self):
		"""Data timbang tidak boleh diketik di form; hanya Timbangan (db_update)
		dan set_pabrik_weight yang mengisinya.

		Dulu dikosongkan di setiap save, sehingga SPB yang sudah ditimbang lalu
		disimpan kebun (mengisi blok/tanggal panen) kehilangan berat masuk dan
		keluar. Kini dokumen yang sudah ada memakai nilai di database.
		"""
		if self.flags.set_berat_pabrik:
			return

		sebelum = None
		if not self.is_new():
			sebelum = self.get_doc_before_save() or frappe.db.get_value(
				self.doctype, self.name, FIELD_TIMBANG, as_dict=True
			)

		for field in FIELD_TIMBANG:
			self.set(field, sebelum.get(field) if sebelum else (0 if field in FIELD_BERAT else ""))

	def set_missing_value(self):
		# Dulu dibandingkan dengan "External", yang tidak ada di opsi Select-nya,
		# sehingga SPB kendaraan eksternal mencari platnya di Alat Berat Dan
		# Kendaraan lewat field kendaraan yang kosong dan no_polisi-nya selalu
		# kosong. Kiriman API tidak disentuh: kendaraan eksternal hanya diisi
		# lewat form.
		if self.tipe_kendaraan == "Eksternal":
			if not spb_dari_api(self.owner):
				self.no_polisi = get_plat_driver(self.kendaraan_eksternal)
		else:
			self.no_polisi = frappe.get_value("Alat Berat Dan Kendaraan", self.kendaraan, "no_pol")

		set_recap_panen_in_details(self.details)

	def validate_recap_restan_new(self):
		posting = getdate(self.posting_date)
		spb_period = (posting.year, posting.month)

		def get_period(row):
			if not row.panen_date:
				frappe.throw(
					_("Row #{0}: Harvest Date is required.").format(row.idx),
					title=_("Missing Harvest Date")
				)
			d = getdate(row.panen_date)
			return (d.year, d.month)

		non_restan_rows = [d for d in self.details if get_period(d) == spb_period]
		non_restan = {d.blok: d.recap_panen for d in non_restan_rows}
		first_recap = non_restan_rows[0].recap_panen if non_restan_rows else None

		for r in self.details:
			if get_period(r) == spb_period:
				r.is_restan = 0
				r.recap_panen_new = None
				continue

			r.is_restan = 1
			new_recap = non_restan.get(r.blok) or first_recap
			if not new_recap:
				frappe.throw(
					_("Row #{0}: No non-restan Harvest Recap found. "
					"Please add at least one non-restan entry first.").format(r.idx),
					title=_("Missing Harvest Recap")
				)

			r.recap_panen_new = new_recap

	def on_update(self):
		turunkan_kendaraan_eksternal(self)

	def validate_recap_panen(self):
		cek_panen_belum_dibayar(d.recap_panen for d in self.details)

	def calculate_janjang(self):
		# Stub dari Security Check Point belum punya rincian blok; totalnya
		# hitungan pos, dan dibiarkan sampai rinciannya datang lewat API SPB.
		if not self.details:
			return

		total_janjang = 0.0
		total_brondolan = 0.0
		for d in self.details:

			if not d.blok_restan:
				d.qty_restan = 0

			d.total_janjang = (d.qty or 0) + d.qty_restan

			total_janjang += d.total_janjang
			total_brondolan += flt(d.brondolan_terkirim)

			d.total_weight = 0.0

		self.total_janjang = total_janjang
		self.total_brondolan = total_brondolan

	def hitung_persentase_dari_janjang(self):
		"""Porsi janjang tiap baris dalam persen, dasar pembagian beratnya.

		Dihitung ulang tiap kali disimpan, tidak pernah diisi tangan — janjang yang
		datang belakangan lewat API jadi tetap terikut, tidak meninggalkan pembagian
		yang basi.

		Baris terakhir menyerap sisa pembulatan supaya jumlahnya persis 100 —
		tiga baris sama besar kalau tidak begitu cuma berjumlah 99,999.
		"""
		if not self.details:
			return

		# SPB dari Security Check Point belum punya janjang sama sekali
		if not self.total_janjang:
			for d in self.details:
				d.persentase = 0
			return

		presisi = self.details[0].precision("persentase")
		terbagi = 0.0

		for d in self.details[:-1]:
			d.persentase = flt(flt(d.total_janjang) * 100 / self.total_janjang, presisi)
			terbagi += d.persentase

		self.details[-1].persentase = flt(100 - terbagi, presisi)

	def bagi_berat_ke_baris(self, total_weight):
		"""Bagi berat ke baris-baris menurut porsi janjangnya.

		Satu-satunya tempat berat dipecah ke baris, dipakai jalur timbang pabrik
		maupun jalur Timbangan.

		Porsinya dihitung di tempat dari total_janjang seluruh baris details,
		bukan dari field persentase yang tersimpan. persentase baru ditulis ulang
		waktu dokumennya divalidasi, sedangkan pembagian ini juga dipanggil dari
		Timbangan lewat db_update yang tidak lewat validate — janjang yang datang
		belakangan lewat API karena itu bisa meninggalkan persentase yang basi.

		Janjang dihitung apa adanya dari isi tabel, tanpa memandang baris itu
		membawa blok panen, blok restan, atau dua-duanya: total_janjang tiap baris
		sudah menjumlahkan qty dan qty_restan. Baris berjanjang yang terakhir
		menyerap sisa pembulatan supaya jumlah seluruh baris persis sama dengan
		beratnya.
		"""
		if not self.details:
			return

		presisi = get_field_precision(
			frappe.get_meta("SPB Timbangan Pabrik").get_field("total_weight")
		)

		for d in self.details:
			d.total_weight = 0.0

		berbagi = [d for d in self.details if flt(d.total_janjang)]
		total_janjang = sum(flt(d.total_janjang) for d in berbagi)
		if not total_janjang:
			return

		total_weight = flt(total_weight)
		terbagi = 0.0

		for d in berbagi[:-1]:
			d.total_weight = flt(total_weight * flt(d.total_janjang) / total_janjang, presisi)
			terbagi += d.total_weight

		berbagi[-1].total_weight = flt(total_weight - terbagi, presisi)

	def on_submit(self):
		self.update_transfered_bkm_panen()

	def on_cancel(self):
		self.update_transfered_bkm_panen()

	def update_transfered_bkm_panen(self):
		for d in self.details:
			for field in ("", "_restan"):
				if recap := d.get(f"recap_panen{field}"):
					doc = frappe.get_doc("Recap Panen by Blok", recap)
					doc.calculate_transfered_weight()

	def before_update_after_submit(self):
		if self.workflow_state != "Weighed":
			return
		
		self.weighed_cannot_update()

	def weighed_cannot_update(self):
		if not (self.out_weight and self.in_weight):
			frappe.throw("Set Weight before Save")

		doc_before = self._doc_before_save

		in_time_unchanged = doc_before.in_time == self.in_time
		out_time_unchanged = doc_before.out_time == self.out_time
		in_weight_unchanged = doc_before.in_weight == self.in_weight
		out_weight_unchanged = doc_before.out_weight == self.out_weight
		mill_cut_unchanged = doc_before.mill_cut == self.mill_cut
		
		in_time_internal_unchanged = doc_before.in_time_internal == self.in_time_internal
		out_time_internal_unchanged = doc_before.out_time_internal == self.out_time_internal
		in_weight_internal_unchanged = doc_before.in_weight_internal == self.in_weight_internal
		out_weight_internal_unchanged = doc_before.out_weight_internal == self.out_weight_internal
		
		if not (
			in_time_unchanged
			and out_time_unchanged
			and in_weight_unchanged
			and out_weight_unchanged
			and mill_cut_unchanged
			and in_time_internal_unchanged
			and out_time_internal_unchanged
			and in_weight_internal_unchanged
			and out_weight_internal_unchanged
		):
			frappe.throw("Weigh cannot be changed")
			
	@frappe.whitelist()
	def set_pabrik_weight(self, args):
		if isinstance(args, str):
			args = json.loads(args)
		
		self.update(args)
		self._calculate_weight()
		# remove_input_pks tidak boleh menimpa berat yang baru diisi di sini
		self.flags.set_berat_pabrik = True

		self.flags.ignore_validate_update_after_submit = True
		self.save()

	def _calculate_weight(self):
		self.calculate_total_weight()
		self.calculate_weight_in_blok()

	def calculate_total_weight(self):
		if self.out_weight and self.in_weight:
			self.total_weight = flt(self.in_weight - self.out_weight - self.mill_cut, self.precision("total_weight"))
			self.bjr = flt(self.total_weight / self.total_janjang, self.precision("bjr"))
		
		if self.total_weight < 0:
			frappe.throw("Out weight is greater than In weight")

		if self.out_weight_internal and self.in_weight_internal:
			self.total_weight_internal = flt(self.out_weight_internal - self.in_weight_internal, self.precision("total_weight_internal"))
			self.bjr_internal = flt(self.total_weight_internal / self.total_janjang, self.precision("bjr"))

		if self.total_weight_internal < 0:
			frappe.throw("Out weight is greater than In weight")

	def calculate_weight_in_blok(self):
		self.bagi_berat_ke_baris(self.total_weight)

@frappe.whitelist()
def create_or_update(**kwargs):
	args = kwargs
	trans_no = cstr(args.get("trans_no")).strip()

	if not trans_no:
		return _insert_spb(args)

	# Dua panggilan API dengan trans_no yang sama bisa masuk barengan. Tanpa lock
	# keduanya sama-sama melihat "belum ada" lalu masing-masing insert SPB baru.
	with filelock(_trans_no_lock_name(trans_no), timeout=60):
		# Mulai transaksi baru supaya baris yang baru saja di-commit oleh request
		# yang antre sebelum kita ikut terbaca (bukan snapshot lama).
		frappe.db.commit()

		existing_name = _get_spb_by_trans_no(trans_no)

		if not existing_name:
			doc = _insert_spb(args, catch_duplicate=True)

			if doc:
				# commit selagi lock masih dipegang, supaya request berikutnya
				# pasti melihat SPB ini dan masuk ke jalur update.
				frappe.db.commit()
				return doc

			existing_name = _get_spb_by_trans_no(trans_no)
			if not existing_name:
				frappe.throw(f"Failed to create Surat Pengantar Buah for Trans No {trans_no}")

		return _update_spb(existing_name, args)

def _trans_no_lock_name(trans_no):
	return "spb-trans-no-" + re.sub(r"[^A-Za-z0-9]+", "-", trans_no)[:64]

def _get_spb_by_trans_no(trans_no):
	return frappe.db.get_value("Surat Pengantar Buah", {"trans_no": trans_no}, "name")

def _insert_spb(args, catch_duplicate=False):
	def _insert():
		doc = frappe.get_doc(dict(args, doctype="Surat Pengantar Buah"))

		submit_after_insert = doc.docstatus == 1
		if submit_after_insert:
			doc.docstatus = 0

		doc.insert(ignore_permissions=True)

		if submit_after_insert:
			doc.submit()

		return doc

	if not catch_duplicate:
		return _insert()

	# Unique index pada trans_no adalah penjaga terakhir kalau lock tidak berlaku
	# (mis. worker jalan di node lain). Rollback ke savepoint supaya transaksi
	# request ini tetap bisa dipakai untuk jalur update.
	save_point = "spb_insert"
	frappe.db.sql(f"savepoint {save_point}")
	try:
		return _insert()
	except frappe.UniqueValidationError:
		frappe.db.sql(f"rollback to savepoint {save_point}")
		return None
	except frappe.DuplicateEntryError as e:
		frappe.db.sql(f"rollback to savepoint {save_point}")
		_tolak_nomor_spb_bentrok(args, e)
		return None

def _tolak_nomor_spb_bentrok(args, error):
	"""Sebut penyebabnya kalau yang kembar nomor dokumennya, bukan trans_no.

	Itu terjadi saat counter di tabSeries tertinggal dari nomor SPB yang sudah
	ada. Di site yang autoname-nya format:SPB-{#####}, counternya bernama kosong
	('') dan dipakai bersama doctype format lain, bukan 'SPB-'.

	Kenaikan counter ikut di-rollback, jadi kirim ulang mendapat nomor yang sama
	lagi sampai ada dokumen lain yang memajukan counter itu.
	"""
	doctype, nomor = (*error.args, None, None)[:2]
	trans_no = cstr(args.get("trans_no")).strip()

	# trans_no-nya ternyata sudah ada: biarkan pemanggil masuk ke jalur update.
	if doctype != "Surat Pengantar Buah" or _get_spb_by_trans_no(trans_no):
		return

	frappe.throw(
		f"SPB untuk Trans No {trans_no} gagal dibuat karena nomor dokumen {nomor} sudah dipakai SPB lain. "
		"Counter penomoran dokumen (tabSeries) tertinggal dari nomor yang sudah ada. "
		"Samakan counternya dulu, lalu kirim ulang.",
		title="Nomor SPB Bentrok",
	)

# Field yang tidak boleh ikut ditimpa args saat memperbarui SPB draft: identitas
# dokumen, penanda transaksi, dan detail yang punya jalur pembaruannya sendiri.
_SKIP_HEADER_FIELDS = {
	"doctype", "name", "owner", "creation", "modified", "modified_by",
	"naming_series", "amended_from", "trans_no", "docstatus", "details",
}

# Header yang masih boleh diperbaiki walau SPB-nya sudah submit. Stub yang dibuat
# Security Check Point memakai unit, divisi, dan nama supir seadanya milik pos
# penjagaan, dan itu tidak selalu kebun yang benar-benar memanen atau supir yang
# benar-benar jalan — kiriman SPB inilah yang tahu, tapi seringnya datang sesudah
# stub itu ikut tersubmit oleh timbangan. Nama supirnya diteruskan lagi ke
# verifikasi security oleh _resync_security_check_point.
_HEADER_AFTER_SUBMIT = ("unit", "divisi", "driver_name")

def _update_spb(existing_name, args):
	doc = frappe.get_doc("Surat Pengantar Buah", existing_name)
	details = args.get("details") or []

	if doc.docstatus == 0:
		# SPB draft bisa berasal dari stub yang dibuat Security Check Point, yang
		# baru berisi company/unit/divisi. Data panen yang sebenarnya baru datang
		# di panggilan ini, jadi header ikut diperbarui, bukan cuma detailnya.
		_apply_header(doc, args)
		_apply_details(doc, details)
		doc.save(ignore_permissions=True)

		if cint(args.get("docstatus")) == 1:
			doc.submit()
	else:
		# Dokumen sudah submit: hanya detail, totalnya, dan _HEADER_AFTER_SUBMIT
		# yang boleh disentuh, lewat db_set supaya tidak kena
		# validate_update_after_submit. validate tidak jalan di jalur ini, jadi
		# recap_panen diisi manual di sini.
		_apply_details(doc, details)
		set_recap_panen_in_details(doc.details)

		nilai = _header_after_submit(doc, args)

		# Tanpa rincian, total hitungan pos di stub yang dipertahankan —
		# sama dengan calculate_janjang di jalur draft.
		if doc.details:
			nilai.update({
				"total_janjang": sum(flt(d.total_janjang) for d in doc.details),
				"total_brondolan": sum(flt(d.brondolan_terkirim) for d in doc.details)
			})

		doc.update_child_table("details")

		if nilai:
			doc.db_set(nilai, notify=False)

	_resync_timbangan(doc.name)
	_ambil_koreksi_pos(doc)
	resync_kebun_timbangan(doc)
	_resync_spb_detail_timbangan(doc)
	_resync_security_check_point(doc)

	frappe.db.commit()

	return doc

def _header_after_submit(doc, args):
	"""Header yang ikut diperbarui walau SPB-nya sudah submit.

	Yang tidak disebut pemanggil, dan yang dikirim kosong, dilewati: tidak
	menyebut sebuah field bukan berarti minta dikosongkan. Security Check Point
	sendiri memanggil create_or_update tanpa divisi kalau posnya belum tahu.

	Nilainya ditulis lewat db_set di pemanggil, bukan doc.save(), supaya
	dokumen yang sudah submit tidak perlu dibatalkan dulu — sama seperti detail
	dan totalnya. Field lain sengaja tidak ikut: sesudah submit, angka timbangan
	dan kendaraannya sudah jadi pegangan orang lain.
	"""
	nilai = {}

	for field in _HEADER_AFTER_SUBMIT:
		value = args.get(field)

		if not value or value == doc.get(field):
			continue

		meta = doc.meta.get_field(field)

		# db_set melewati pemeriksaan Link, jadi kode yang tidak terdaftar akan
		# mendarat diam-diam di dokumen yang sudah submit. Di jalur draft
		# doc.save() yang menolaknya; di sini penolakannya dipasang sendiri.
		# Field Data seperti driver_name tidak punya master untuk diperiksa.
		if meta.fieldtype == "Link" and not frappe.db.exists(meta.options, value):
			frappe.throw(f"Could not find {meta.options}: {value}")

		nilai[field] = value

	return nilai

def _apply_header(doc, args):
	doc.update({
		key: value for key, value in args.items()
		if key not in _SKIP_HEADER_FIELDS and doc.meta.has_field(key)
	})

def _apply_details(doc, details):
	existing_by_harvest_no = {d.harvest_no: d for d in doc.details if d.harvest_no}

	for d in details:
		harvest_no = d.get("harvest_no")
		row = existing_by_harvest_no.get(harvest_no) or doc.append("details", {})

		row.update({
			"harvest_no": harvest_no,
			"blok": d.get("blok"),
			"panen_date": d.get("panen_date"),
			"total_janjang": flt(d.get("total_janjang")),
			"janjang_sisa": flt(d.get("janjang_sisa")),
			"brondolan_terkirim": flt(d.get("brondolan_terkirim")),
			"brondolan_sisa": flt(d.get("brondolan_sisa")),
		})

def _resync_timbangan(spb_name):
	"""Hitung ulang data timbang di SPB kalau truknya sudah pernah ditimbang.

	Berat, jam timbang, dan BJR diisi Timbangan saat submit. Untuk SPB yang
	dibuat otomatis dari Security Check Point, janjangnya baru datang sesudah
	itu — tanpa hitung ulang, BJR-nya tertinggal 0.
	"""
	timbangan = frappe.db.get_value("Timbangan", {"spb": spb_name, "docstatus": 1}, "name")
	if not timbangan:
		return

	frappe.get_doc("Timbangan", timbangan).update_spb_weight()

def _ambil_koreksi_pos(doc):
	"""Tarik kebun dan divisi yang sudah dibetulkan pos ke SPB ini.

	Pos penjagaan yang melihat truknya lewat, jadi dialah yang paling mungkin
	tahu kebun dan divisi pengirimnya. Field `kebun` dan `divisi` di Security
	Check Point boleh diubah bahkan sesudah submit justru untuk itu.

	Koreksi pos menang atas kiriman: kalau EPCS mengirim ulang SPB yang sama
	dengan unit lamanya, nilai di sini dikembalikan lagi ke yang sudah dibetulkan
	pos. Tanpa ini koreksinya cuma bertahan sampai kiriman berikutnya datang.

	Dijalankan sebelum resync_kebun_timbangan supaya yang turun ke tiket timbangan
	sudah nilai yang benar, bukan yang barusan ditimpa kiriman.

	Apa yang dihitung sebagai koreksi ditentukan koreksi_pos di Security Check
	Point — satu tempat, supaya arah ini dan arah sebaliknya tidak pernah menilai
	dengan cara berbeda.

	Yang dibaca cuma pos TBS Internal yang **sudah disubmit**, sejalan dengan arah
	sebaliknya yang cuma jalan dari on_update_after_submit: selama posnya draft,
	isinya masih seadanya dari lokasi pos dan belum jadi pernyataan siapa-siapa.
	Kalau posnya lebih dari satu — seharusnya tidak — yang terakhir dibuat dipakai.
	"""
	from sth.mill.doctype.security_check_point.security_check_point import koreksi_pos

	pos = frappe.get_all(
		"Security Check Point",
		filters={
			"spb": doc.name,
			"receive_type": "TBS Internal",
			"docstatus": 1,
		},
		fields=["name", "unit", "kebun", "divisi"],
		order_by="creation desc",
		limit_page_length=1,
	)

	if not pos:
		return

	koreksi = koreksi_pos(pos[0])
	beda = {field: value for field, value in koreksi.items() if doc.get(field) != value}

	if beda:
		doc.db_set(beda, notify=False)


def resync_kebun_timbangan(doc):
	"""Turunkan unit dan divisi SPB ke field kebun di Timbangan yang menempel padanya.

	Kebun di Timbangan ikut pos penjagaannya, dan `unit` di pos sendiri ikut lokasi
	posnya — pos itu berdiri di pabrik, jadi yang mendarat di sana selalu kode
	pabrik (TPRM, ASRM, ABAM), bukan kebun yang memanen. Karena itu tiket tidak
	membaca `unit` pos, dan unit SPB yang diturunkan ke sini.

	Unit SPB masih bisa berubah dari dua sisi: kiriman EPCS lewat
	_HEADER_AFTER_SUBMIT, dan koreksi pos lewat _ambil_koreksi_pos — yang menang
	kalau keduanya bicara. Apa pun sumbernya, perbaikannya diteruskan ke sini.

	Field `unit` di Timbangan sengaja tidak ikut disentuh: itu pabrik yang
	menimbang, dan COGS Mill dan Kebun, laporan penerimaan TBS mill, serta
	hitungan sortasi menyaring dengan arti itu.

	Lewat db.set_value, bukan doc.save(): timbangannya nyaris selalu sudah
	submit, dan kebun read-only dengan fetch_from, jadi menyimpan ulang lewat
	dokumen malah mengembalikannya ke unit pos penjagaan. Yang masih draft ikut
	ditulis, tapi nilainya memang baru pasti begitu dokumennya disubmit — selama
	draft, tiap penyimpanan menarik ulang isinya dari Security Check Point.

	Divisi kebunnya ikut diturunkan ke field `divisi_kebun`, dari sumber dan
	dengan alasan yang sama — divisi di SPB juga masih boleh diperbaiki sesudah
	submit lewat _HEADER_AFTER_SUBMIT.

	Yang sudah dibatalkan dilewati.
	"""
	nilai = {}

	if doc.unit:
		nilai["kebun"] = doc.unit
	if doc.divisi:
		nilai["divisi_kebun"] = doc.divisi

	if not nilai:
		return

	rows = frappe.get_all(
		"Timbangan",
		filters={
			"spb": doc.name,
			"docstatus": ["<", 2],
		},
		fields=["name", *nilai.keys()],
		limit_page_length=0,
	)

	for row in rows:
		beda = {field: value for field, value in nilai.items() if row.get(field) != value}

		if beda:
			frappe.db.set_value("Timbangan", row.name, beda)

def _resync_spb_detail_timbangan(doc):
	"""Turunkan rincian blok SPB ke tabel spb_detail Timbangan yang menempel padanya.

	Rincian itu yang dipakai Perhitungan KUD membagi netto satu tiket ke tahun
	tanam, dan satu-satunya yang pernah mengisinya adalah trigger `spb` di form
	Timbangan. Truk yang ditimbang duluan — SPB-nya masih stub dari pos penjagaan
	dan janjangnya baru datang di panggilan ini — karena itu tiketnya tetap kosong
	selamanya, persis alasan _resync_timbangan ada untuk BJR.

	Rincian yang sudah ada ikut ditulis ulang: sesudah SPB submit, kirimannya
	masih boleh memperbaiki blok dan janjang, dan salinan di tiket tidak boleh
	tertinggal beda dari sumbernya.

	Yang sudah dibatalkan dilewati.
	"""
	from sth.mill.doctype.timbangan.timbangan import sinkronkan_spb_detail

	rows = frappe.get_all(
		"Timbangan",
		filters={
			"spb": doc.name,
			"docstatus": ["<", 2],
		},
		fields=["name", "docstatus"],
		limit_page_length=0,
	)

	for row in rows:
		sinkronkan_spb_detail(row.name, row.docstatus, doc.name)

def _resync_security_check_point(doc):
	"""Turunkan nama supir SPB ke Security Check Point yang menempel padanya.

	Kiriman SPB inilah data terakhir soal supir — pos penjagaan mencatat siapa
	yang lewat, tapi supir pengganti hal biasa dan yang benar-benar jalan baru
	tegas di SPB. Yang dilihat orang justru verifikasi security-nya, jadi nama
	di sana ikut dibetulkan, bukan dibiarkan berbeda dengan SPB.

	Kebun dan divisi sengaja tidak ikut, walau sempat begitu: pos yang jadi
	sumber koreksi untuk keduanya, bukan kiriman SPB. Arahnya sekarang terbalik,
	lihat _ambil_koreksi_pos. Isian awal pos tetap datang dari SPB, tapi lewat
	fetch_from yang ber-fetch_if_empty — jadi yang kosong saja.

	Cuma TBS Internal: penerimaan lain tidak menempel ke SPB sama sekali — field
	spb di Security Check Point memang hanya muncul untuk penerimaan itu.

	Lewat db.set_value, bukan doc.save(): dokumennya banyak yang sudah submit,
	dan driver_name read-only ber-fetch_from, jadi menyimpan ulang lewat dokumen
	malah mengembalikan supirnya ke hasil pindaian QR.
	"""
	nilai = {}

	if doc.driver_name:
		nilai["driver_name"] = doc.driver_name

	if not nilai:
		return

	rows = frappe.get_all(
		"Security Check Point",
		filters={
			"spb": doc.name,
			"receive_type": "TBS Internal",
			"docstatus": ["<", 2],
		},
		fields=["name", *nilai.keys()],
		limit_page_length=0,
	)

	for row in rows:
		beda = {field: value for field, value in nilai.items() if row.get(field) != value}

		if beda:
			frappe.db.set_value("Security Check Point", row.name, beda)

def spb_dari_api(owner):
	return "api@sth" in cstr(owner)

def get_plat_driver(driver):
	"""No polisi kendaraan eksternal.

	kendaraan_eksternal menunjuk ke Driver yang dinamai naming series
	(HR-DRI-2026-02269), jadi yang dipakai sebagai no polisi plat yang dicatat di
	Driver itu, bukan nama dokumennya.
	"""
	if not driver:
		return None

	return frappe.db.get_value("Driver", driver, "custom_license_plate")

def get_kendaraan_eksternal(spb):
	"""No polisi, nama supir, dan transportir yang dibawa SPB kendaraan eksternal ke pos dan timbangan.

	None kalau SPB-nya bukan kendaraan eksternal atau kiriman API. spb boleh nama
	dokumen, boleh dokumennya sendiri.

	Nama supir diambil dari driver_name, yang diketik kerani dan bisa berbeda
	dengan nama di master Driver (supir pengganti); driver_eksternal cuma
	cadangan kalau driver_name kosong.
	"""
	if isinstance(spb, str):
		spb = frappe.db.get_value(
			"Surat Pengantar Buah",
			spb,
			["owner", "tipe_kendaraan", "kendaraan_eksternal", "driver_name", "driver_eksternal"],
			as_dict=True,
		)

	if not spb or spb.get("tipe_kendaraan") != "Eksternal" or spb_dari_api(spb.get("owner")):
		return None

	return frappe._dict(
		no_polisi=get_plat_driver(spb.get("kendaraan_eksternal")),
		driver_name=spb.get("driver_name") or spb.get("driver_eksternal"),
		transporter=get_transporter_driver(spb.get("kendaraan_eksternal")),
	)

def get_transporter_driver(driver):
	"""Nama supplier transportir pemilik kendaraan eksternal.

	Yang ditulis supplier_name, bukan kode suppliernya — termasuk ke field yang
	untuk Driver hasil pindaian QR berisi kode (transporter_name di Security
	Check Point, transportir di Timbangan). Driver tanpa transportir —
	tipe_driver kosong atau TBS — mengembalikan None, dan pos serta timbangannya
	dibiarkan apa adanya.
	"""
	if not driver:
		return None

	transporter = frappe.db.get_value("Driver", driver, "transporter")
	if not transporter:
		return None

	return frappe.db.get_value("Supplier", transporter, "supplier_name")

def turunkan_kendaraan_eksternal(spb, update_modified=True):
	"""Tulis no polisi, supir, dan transportir SPB kendaraan eksternal ke pos dan timbangannya.

	SPB eksternal biasanya masih draft waktu truknya sudah lewat pos dan
	ditimbang, jadi koreksinya datang sesudah kedua dokumen itu submit. Ditulis
	lewat db.set_value karena itu; Security Check Point dan Timbangan sendiri
	menarik nilai yang sama di validate-nya untuk dokumen yang baru dibuat.

	Yang kiriman API tidak disentuh, di sisi SPB maupun di sisi pos dan timbangan.
	Kembalikan jumlah dokumen yang berubah, per doctype.
	"""
	from sth.mill.doctype.security_check_point.security_check_point import scp_dari_api
	from sth.mill.doctype.timbangan.timbangan import timbangan_dari_api

	jumlah = {"Security Check Point": 0, "Timbangan": 0}

	spb_name = spb if isinstance(spb, str) else spb.get("name")
	data = get_kendaraan_eksternal(spb)
	if not data:
		return jumlah

	targets = {
		"Security Check Point": (
			{
				"no_polisi": data.no_polisi,
				"license_plate": data.no_polisi,
				"driver_name": data.driver_name,
				"transporter_name": data.transporter,
				"nama_transporter": data.transporter,
			},
			["owner", "trans_no"],
			scp_dari_api,
		),
		"Timbangan": (
			{"no_polisi": data.no_polisi, "driver_name": data.driver_name, "transportir": data.transporter},
			["owner", "api_ticket_number"],
			timbangan_dari_api,
		),
	}

	for doctype, (nilai, fields_asal, dari_api) in targets.items():
		nilai = {field: value for field, value in nilai.items() if value}
		if not nilai:
			continue

		rows = frappe.get_all(
			doctype,
			filters={"spb": spb_name, "docstatus": ["<", 2]},
			fields=["name", *fields_asal, *nilai.keys()],
			limit_page_length=0,
		)

		for row in rows:
			if dari_api(row):
				continue

			beda = {field: value for field, value in nilai.items() if row.get(field) != value}

			if beda:
				frappe.db.set_value(doctype, row.name, beda, update_modified=update_modified)
				jumlah[doctype] += 1

	return jumlah

def cek_panen_belum_dibayar(recap_panen):
	"""Tolak perubahan kalau BKM Panen di balik recap-recap ini sudah dibayar.

	Dipakai validate SPB dan update_tanggal_panen: memindahkan janjang antar
	recap menggeser BJR, dan BJR itu dasar upah yang sudah telanjur dibayarkan.
	"""
	# SPB bisa dibuat sebagai stub tanpa detail (mis. dari Security Check Point),
	# dan isin([]) menghasilkan "IN ()" yang bukan SQL valid di MariaDB.
	recap_panen = list({r for r in recap_panen if r})
	if not recap_panen:
		return

	rpb = frappe.qb.DocType("Recap Panen by Blok")
	voucher = frappe.qb.DocType("Rekap Panen Voucher")

	# BKM-nya diambil dari tabel voucher, bukan dari kolom voucher_no di header
	# recap. Kolom header itu sisa rancangan lama waktu satu recap berarti satu
	# BKM; sejak recap menampung banyak BKM, tidak ada lagi yang menulisnya.
	# Membacanya berarti dua kebocoran sekaligus: recap yang headernya kosong
	# tidak ikut terambil sehingga pemeriksaan ini diam sama sekali, dan recap
	# yang headernya terisi cuma diperiksa satu BKM dari sekian yang ditampung.
	query = (
		frappe.qb.from_(voucher)
		.inner_join(rpb)
		.on(rpb.name == voucher.parent)
		.select(rpb.kontanan, voucher.voucher_no)
		.where(
			(voucher.voucher_type == "Buku Kerja Mandor Panen") &
			(voucher.parent.isin(recap_panen))
		)
	).run(as_dict=True)

	kontanan = [r.voucher_no for r in query if r.kontanan]
	non_kontanan = [r.voucher_no for r in query if not r.kontanan]

	errors = []

	if kontanan:
		e_kontanan = frappe.db.exists("Pengajuan Panen Kontanan", {
			"bkm_panen": ["in", kontanan], 
			"docstatus": 1
		})
		if e_kontanan:
			errors.append("Some harvests already have submitted Kontanan")

	if non_kontanan:
		p_payment = frappe.db.exists("Employee Payment Log", {
			"voucher_type": "Buku Kerja Mandor Panen",
			"voucher_no": ["in", non_kontanan], 
			"is_paid": 1
		})
		if p_payment:
			errors.append("Some harvests have already been paid")

	if errors:
		frappe.throw("<br>".join(errors))

def set_recap_panen_in_details(details):
	"""Isi recap_panen tiap baris detail dari blok + tanggal panennya.

	Dipakai dua-duanya oleh validate dan oleh jalur API, supaya SPB yang masuk
	tanpa lewat form tetap nyambung ke Recap Panen by Blok — form punya trigger
	JS-nya, request API tidak.
	"""
	for d in details:
		_apply_recap(d)

		# Process restan recap if exists
		if d.blok_restan and d.panen_date_restan:
			_apply_recap(d, suffix="_restan")

def _apply_recap(detail, suffix=""):
	"""Sambungkan satu baris detail ke recap-nya. Hanya link-nya, bukan qty.

	Satu blok di tanggal yang sama bisa dipecah jadi beberapa baris detail, dan
	pembagian janjangnya datang dari pengirim. get_recap_panen() mengembalikan
	sisa janjang blok itu untuk dipakai form (satu baris, diisi manual); kalau
	nilai itu ikut ditulis ke tiap baris, Recap Panen by Blok menjumlahkan qty
	semua baris yang menunjuk dirinya dan totalnya jadi berlipat saat submit.
	"""
	blok = detail.get(f"blok{suffix}")
	panen_date = detail.get(f"panen_date{suffix}")

	recap_panen = get_recap_panen(blok, panen_date).get("recap_panen")
	if not recap_panen:
		return

	detail.set(f"recap_panen{suffix}", recap_panen)

def sambungkan_recap_ke_detail_spb(blok, panen_date, recap_panen):
	"""Pasang recap ke baris SPB yang blok dan tanggal panennya sama.

	Arah kebalikan dari _apply_recap: di sana SPB yang mencari recap waktu
	dirinya disimpan, di sini recap yang menyusul mencari barisnya. Recap Panen
	by Blok lahir dari BKM Panen, dan BKM sering baru masuk berhari-hari sesudah
	SPB-nya tersimpan — di saat SPB disimpan recapnya belum ada, jadi barisnya
	ditinggal kosong dan selama ini tidak pernah ada yang menengoknya lagi.

	Divisi sengaja tidak ikut disaring. Divisi BKM tidak selalu sama dengan
	divisi blok yang dipanen, sementara divisi recap ikut master Blok — hampir
	separuh BKM Panen berbeda divisi dari bloknya, jadi menyamakan divisi justru
	membuat sebagian besar baris tidak pernah ketemu. Blok dan tanggal panen
	sudah menunjuk satu recap, sama seperti yang dipakai get_recap_panen.

	Yang sudah tertaut tidak ditimpa: tautan lama bisa saja menunjuk recap yang
	sekarang dipakai dokumen lain, dan memindahkannya diam-diam menggeser janjang
	yang sudah dihitung. Baris restan ikut diperiksa karena punya pasangan blok
	dan tanggalnya sendiri.

	Ditulis lewat db.set_value, bukan doc.save(), karena SPB-nya nyaris selalu
	sudah disubmit waktu BKM-nya datang.

	Kembaliannya jumlah baris yang tersambung.
	"""
	if not (blok and panen_date and recap_panen):
		return 0

	terisi = 0

	for kolom_blok, kolom_tanggal, kolom_recap in (
		("blok", "panen_date", "recap_panen"),
		("blok_restan", "panen_date_restan", "recap_panen_restan"),
	):
		baris = frappe.db.sql_list("""
			SELECT d.name
			FROM `tabSPB Timbangan Pabrik` d
			INNER JOIN `tabSurat Pengantar Buah` s ON s.name = d.parent
			WHERE s.docstatus < 2
				AND d.{kolom_blok} = %(blok)s
				AND d.{kolom_tanggal} = %(panen_date)s
				AND IFNULL(d.{kolom_recap}, '') = ''
		""".format(
			kolom_blok=kolom_blok, kolom_tanggal=kolom_tanggal, kolom_recap=kolom_recap
		), {"blok": blok, "panen_date": panen_date})

		for name in baris:
			frappe.db.set_value(
				"SPB Timbangan Pabrik", name, kolom_recap, recap_panen, update_modified=False
			)
			terisi += 1

	return terisi

def lepas_recap_dari_detail_spb(recap_panen):
	"""Lepas tautan baris SPB ke recap yang sebentar lagi dihapus.

	Recap Panen by Blok hidup mengikuti BKM Panen: begitu BKM terakhir yang
	mengisinya dibatalkan, recapnya ikut dihapus. Frappe menolak menghapus
	dokumen yang masih ditunjuk dokumen lain, jadi tanpa dilepas dari sini
	pembatalan BKM-nya berhenti dengan LinkExistsError.

	Melepasnya tidak menghilangkan apa-apa: yang ditunjuk memang akan lenyap,
	dan tautannya terpasang lagi sendiri lewat sambungkan_recap_ke_detail_spb
	begitu ada BKM baru untuk blok dan tanggal itu.

	Kembaliannya jumlah baris yang dilepas.
	"""
	if not recap_panen:
		return 0

	terlepas = 0

	for kolom_recap in ("recap_panen", "recap_panen_restan"):
		baris = frappe.db.sql_list("""
			SELECT name FROM `tabSPB Timbangan Pabrik` WHERE {kolom_recap} = %(recap_panen)s
		""".format(kolom_recap=kolom_recap), {"recap_panen": recap_panen})

		for name in baris:
			frappe.db.set_value(
				"SPB Timbangan Pabrik", name, kolom_recap, "", update_modified=False
			)
			terlepas += 1

	return terlepas

@frappe.whitelist()
def update_tanggal_panen(spb, details, timpa=0):
	"""Ganti tanggal panen baris-baris SPB, termasuk yang sudah submit.

	`details` berisi daftar baris yang diubah, dikenali lewat `name` baris atau
	`harvest_no`, dengan `panen_date` dan/atau `panen_date_restan` barunya:

		[{"harvest_no": "H-001", "panen_date": "2026-09-20"}]

	Baris yang tanggalnya sudah terisi ditolak kecuali `timpa` diisi. Tanpa itu
	pemanggil yang cuma mau menambal baris kosong — pengiriman yang tanggal
	panennya tidak ikut terkirim — bisa diam-diam menggeser tanggal baris lain
	yang sudah benar, lengkap dengan pindah recap dan hitung ulang janjangnya.
	Mengirim tanggal yang sama dengan yang sudah ada tetap dianggap bukan
	perubahan, jadi pemanggil yang mengulang kiriman tidak perlu `timpa`.

	Tanggal panen menentukan Recap Panen by Blok yang ditunjuk baris itu, jadi
	recap_panen ikut diambil ulang untuk tanggal barunya — sama dengan
	_apply_recap, tapi di sini recap lama dikosongkan kalau recap untuk tanggal
	baru belum ada: tautan lama sudah pasti salah blok-tanggalnya. Begitu BKM-nya
	masuk, sambungkan_recap_ke_detail_spb memasangnya lagi.

	Sesudah SPB submit, janjang yang terkirim ke recap lama dan recap baru
	dihitung ulang; recap baru yang jadi melebihi janjang panennya menggagalkan
	seluruh perubahan. Salinan baris ini di Rekap Timbangan Panen ikut dipindah,
	lalu berat dan BJR recap lama dan barunya diturunkan lagi ke BKM Panen.

	Ditulis lewat db, bukan doc.save(): panen_date tidak allow_on_submit, dan
	validate SPB tidak perlu jalan ulang untuk urusan tanggal saja.
	"""
	if isinstance(details, str):
		details = json.loads(details)
	if isinstance(details, dict):
		details = [details]
	if not details:
		frappe.throw(_("Rincian tanggal panen wajib diisi."))

	timpa = cint(timpa)

	doc = frappe.get_doc("Surat Pengantar Buah", spb)
	doc.check_permission("write")

	if doc.docstatus == 2:
		frappe.throw(_("Surat Pengantar Buah {0} sudah dibatalkan.").format(doc.name))

	by_name = {d.name: d for d in doc.details}
	by_harvest_no = {d.harvest_no: d for d in doc.details if d.harvest_no}

	recap_terdampak = set()
	# (blok, tanggal lama) -> (tanggal baru, recap baru), untuk Rekap Timbangan Panen
	pindah_rekap = {}
	perubahan = []

	for args in details:
		row = by_name.get(args.get("name")) or by_harvest_no.get(args.get("harvest_no"))
		if not row:
			frappe.throw(_("Baris {0} tidak ada di Surat Pengantar Buah {1}.").format(
				args.get("name") or args.get("harvest_no"), doc.name
			))

		for suffix in ("", "_restan"):
			kolom_tanggal = f"panen_date{suffix}"
			if kolom_tanggal not in args:
				continue

			if not args[kolom_tanggal]:
				frappe.throw(_("Tanggal panen baris {0} tidak boleh kosong.").format(row.idx))

			baru = getdate(args[kolom_tanggal])
			lama = getdate(row.get(kolom_tanggal)) if row.get(kolom_tanggal) else None
			if baru == lama:
				continue

			if lama and not timpa:
				frappe.throw(_(
					"Tanggal panen baris {0}{1} sudah terisi {2}, tidak sama dengan {3} "
					"yang dikirim. Kirim timpa=1 kalau memang mau diganti."
				).format(
					row.idx,
					_(" (restan)") if suffix else "",
					format_date(lama),
					format_date(baru),
				))

			blok = row.get(f"blok{suffix}")
			recap_lama = row.get(f"recap_panen{suffix}")
			recap_baru = get_recap_panen(blok, baru).get("recap_panen") if blok else None

			row.set(kolom_tanggal, baru)
			row.set(f"recap_panen{suffix}", recap_baru or "")
			recap_terdampak.update(r for r in (recap_lama, recap_baru) if r)

			# Rekap Timbangan Panen cuma menyalin blok dan tanggal panen utama
			if not suffix and blok:
				key = (blok, lama)
				if pindah_rekap.get(key, (baru, recap_baru)) != (baru, recap_baru):
					frappe.throw(_(
						"Blok {0} tanggal {1} dipindah ke dua tanggal berbeda dalam satu SPB."
					).format(blok, format_date(lama) if lama else "-"))

				pindah_rekap[key] = (baru, recap_baru)

			perubahan.append(_("Baris {0} blok {1}{2}: {3} → {4}{5}").format(
				row.idx,
				blok or "-",
				" (restan)" if suffix else "",
				format_date(lama) if lama else "-",
				format_date(baru),
				"" if recap_baru else _(" (recap belum ada)"),
			))

	if not perubahan:
		return {"updated": 0}

	cek_panen_belum_dibayar(recap_terdampak)

	doc.update_child_table("details")
	# modified ikut naik supaya sinkronisasi inkremental lewat modified_after melihatnya
	doc.db_set("modified", now(), update_modified=False, notify=False)

	if doc.docstatus == 1:
		for recap in recap_terdampak:
			frappe.get_doc("Recap Panen by Blok", recap).calculate_transfered_weight()

	_pindahkan_rekap_timbangan(doc, pindah_rekap)

	doc.add_comment("Info", _("Tanggal panen diubah:") + "<br>" + "<br>".join(perubahan))

	return {"updated": len(perubahan), "details": perubahan}

@frappe.whitelist()
def pasang_tanggal_panen(harvest_no, panen_date, spb=None, timpa=0):
	"""Pasang tanggal panen ke baris SPB yang dikenali lewat harvest_no saja.

	Pengirimnya cukup tahu nomor harvest dan tanggal panennya; SPB-nya dicari di
	sini, lalu pemasangannya — tanggal, recap_panen, janjang terkirim, dan Rekap
	Timbangan Panen — diserahkan ke update_tanggal_panen.

	harvest_no hampir selalu menunjuk satu baris, tapi ada yang terkirim ke dua
	SPB yang sama-sama hidup. Untuk itu `spb` wajib disebut, bukan dipasang ke
	semuanya: janjang yang sama akan terhitung dua kali di recap barunya.

	`timpa` diteruskan apa adanya: tanpa itu baris yang tanggalnya sudah terisi
	ditolak update_tanggal_panen, bukan diganti.
	"""
	harvest_no = cstr(harvest_no).strip()
	if not harvest_no:
		frappe.throw(_("Parameter harvest_no wajib diisi."))
	if not panen_date:
		frappe.throw(_("Parameter panen_date wajib diisi."))

	filters = {
		"parenttype": "Surat Pengantar Buah",
		"harvest_no": harvest_no,
		"docstatus": ["<", 2],
	}
	if spb:
		filters["parent"] = spb

	rows = frappe.get_all(
		"SPB Timbangan Pabrik", filters=filters, fields=["name", "parent"], limit_page_length=0
	)

	if not rows:
		frappe.throw(_("Harvest No {0} tidak ditemukan di Surat Pengantar Buah{1}.").format(
			harvest_no, f" {spb}" if spb else ""
		))

	if len({r.parent for r in rows}) > 1:
		frappe.throw(_(
			"Harvest No {0} ada di lebih dari satu Surat Pengantar Buah: {1}. Sebutkan spb-nya."
		).format(harvest_no, ", ".join(sorted({r.parent for r in rows}))))

	hasil = update_tanggal_panen(
		rows[0].parent,
		[{"name": r.name, "panen_date": panen_date} for r in rows],
		timpa=timpa,
	)
	hasil["spb"] = rows[0].parent

	return hasil

def _pindahkan_rekap_timbangan(doc, pindah_rekap):
	"""Ikutkan tanggal panen dan recap baru ke baris Rekap Timbangan Panen.

	Rekap timbangan mengelompokkan SPB menurut tanggal SPB, bukan tanggal panen,
	jadi barisnya tetap di rekap yang sama; yang berubah cuma tanggal panen dan
	recap yang ditunjuknya. Untuk rekap yang sudah submit, berat recap lama dan
	baru dihitung ulang dan BJR-nya diturunkan ke BKM Panen.
	"""
	from sth.plantation.doctype.rekap_timbangan_panen.rekap_timbangan_panen import (
		hitung_ulang_bjr_recap,
	)

	recap_dihitung = set()

	for (blok, lama), (baru, recap_baru) in pindah_rekap.items():
		# Baris rekap dikenali lewat SPB + blok + tanggal panen; kalau masih ada baris
		# SPB lain dengan blok dan tanggal lama yang sama, tidak jelas mana yang pindah.
		tersisa = any(
			d.blok == blok and (getdate(d.panen_date) if d.panen_date else None) == lama
			for d in doc.details
		)

		rows = frappe.get_all(
			"Timbangan Panen Details",
			filters={
				"parenttype": "Rekap Timbangan Panen",
				"surat_pengantar_buah": doc.name,
				"blok": blok,
				"panen_date": lama or ["is", "not set"],
				"docstatus": ["<", 2],
			},
			fields=["name", "docstatus", "recap_panen"],
			limit_page_length=0,
		)

		if rows and tersisa:
			frappe.throw(_(
				"Blok {0} tanggal {1} sudah masuk Rekap Timbangan Panen dan masih dipakai "
				"baris lain di SPB ini. Pindahkan semua barisnya sekaligus."
			).format(blok, format_date(lama) if lama else "-"))

		for r in rows:
			frappe.db.set_value(
				"Timbangan Panen Details",
				r.name,
				{"panen_date": baru, "recap_panen": recap_baru or ""},
				update_modified=False,
			)

			if r.docstatus == 1:
				recap_dihitung.update(x for x in (r.recap_panen, recap_baru) if x)

	if recap_dihitung:
		cek_panen_belum_dibayar(recap_dihitung)
		hitung_ulang_bjr_recap(recap_dihitung)

@frappe.whitelist()
def get_recap_panen(blok, posting_date):
	filters = {
		"blok": blok, "posting_date": posting_date
	}
	ress = {}
	try:
		recap_panen = frappe.get_value("Recap Panen by Blok", filters, [
			"name", "jumlah_janjang", "transfered_janjang"
		], as_dict=1)

		if not recap_panen:
			message = "Recap Panen by Blok not Found for Filters"
			for key, value in filters.items():
				message += f"<br>{unscrub(key)}: {value}"
				
			frappe.throw(message)
		
		ress = { 
			"recap_panen": recap_panen.name,
			"qty": flt(recap_panen.jumlah_janjang - recap_panen.transfered_janjang)
		}
	except:
		ress = {}

	return ress