# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import json
import frappe
from frappe import _
from frappe.utils import cstr, floor, flt, get_datetime, sbool
from frappe.query_builder.functions import IfNull

import erpnext
from erpnext.accounts.general_ledger import merge_similar_entries

from sth.controllers.buku_kerja_mandor import BukuKerjaMandorController
from sth.custom.api import fix_mandor_from_api, submit_after_insert


field_map = {
	"Transport": "premi_trans_amount",
	"Angkut": "premi_angkut_amount",
}

class BukuKerjaMandorTraksi(BukuKerjaMandorController):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)

		self.plantation_setting_def.extend([
			["salary_component", "bkm_traksi_component"],
			["premi_tbs_sc", "bkm_premi_traksi_tbs"],
			["premi_angkut_sc", "bkm_premi_traksi_angkut"],
			["premi_transport_sc", "bkm_premi_traksi_transport"],
		])
		
		self.kegiatan_fetch_fieldname = []
		self.skip_calculate_table = ["task"]

		self.fieldname_total.extend(["premi_angkut_amount", "premi_trans_amount"])

		self.payment_log_updater = [
            {
                "target_amount": "amount",
                "target_account": "kegiatan_account",
                "target_salary_component": "salary_component",
                "component_type": "Upah",
                "hari_kerja": True,
                "removed_if_zero": False,
            },
			{
				"target_amount": "premi_angkut_amount",
				"target_salary_component": "premi_angkut_sc",
                "component_type": "Premi Angkut",
				"removed_if_zero": True
			},
			{
				"target_amount": "premi_trans_amount",
				"target_salary_component": "premi_transport_sc",
                "component_type": "Premi Transport",
				"removed_if_zero": True
			},
        ]

		self._clear_fields = ["blok", "divisi", "batch", "project"]
		self._bkm_name = "Traksi"
		self._used_task = set()

	def before_insert(self):
		fix_mandor_from_api(self)

		# Data dari API kadang masuk dengan docstatus=1 langsung, sehingga
		# proses insert tidak pernah melewati siklus submit (on_submit tidak jalan).
		# Di sini docstatus dipaksa jadi draft dulu, lalu submit() dipanggil manual
		# di after_insert supaya validate/before_submit/on_submit tetap dieksekusi.
		if self.docstatus == 1:
			self.flags.submit_after_insert = True
			self.docstatus = 0

	def after_insert(self):
		if self.flags.get("submit_after_insert"):
			submit_after_insert(self)

	def validate(self):
		self.set_posting_datetime()
		self.set_salary_account()
		
		# jika merupakan document baru. nama sudah d update sebelum data update
		if self.flags.in_insert:
			self.update_task_details_name()
	
		# set data emloyee
		self.set_details_diffrence(raise_error=True)
		super().validate()

		self.update_kendaraan_field()

	def validate_used_task(self):
		# cek apakah butuh perhitungan ulang krn ada kegiatan yang belum terhitung
		re_calculate = False
		for hk in self.hasil_kerja:
			if not hk.kegiatan_list:
				hk.kegiatan_list = "\n".join(tk.name for tk in self.task)
				re_calculate = True

		if re_calculate:
			self.calculate()

	def calculate(self):
		if self.flags.re_calculate:
			self.validate_upah_kegiatan()
	
		get_details_kegiatan(self.task, self.company, self.unit)
		get_details_employee(self.hasil_kerja, self.posting_date)

		super().calculate()

		self.validate_used_task()

	def set_posting_datetime(self):
		posting_date = cstr(self.posting_date).split(" ")[0]
		self.posting_datetime = f"{posting_date} {self.posting_time}"
	
	def set_salary_account(self):
		self.salary_account = frappe.db.get_value(
			"Salary Component Account",
			{"parent": self.salary_component, "company": self.company},
			"account",
			cache=True,
		)

	def validate_upah_kegiatan(self):
		kategori_alat = frappe.get_cached_doc("Kategori Alat", self.jenis_alat).as_dict() \
			if self.tipe_master_kendaraan in ("Alat Berat") else {}

		kmhm_akhir = self.kmhm_awal
		for tk in self.task:
			tk.amount = flt(tk.hasil_kerja) * flt(tk.upah_hasil)
			tk.last_name = tk.name

			tk.premi_heavy_equipment = 0
			premi_unit = kategori_alat.get("premi")
			if premi_unit:
				selisih_kmhm = tk.kmhm_akhir - kmhm_akhir
				last_end = 0
				for premi in premi_unit:
					if premi.unit != (tk.unit or self.unit):
						continue
					
					# hentikan jika selisih sudah lebih kecil sama dengan 0
					if selisih_kmhm < (premi.start_time - last_end):
						break
					
					jumlah = premi.end_time if premi.end_time and selisih_kmhm > premi.end_time else selisih_kmhm
					
					tk.premi_heavy_equipment += flt(premi.amount * jumlah)
					selisih_kmhm -= jumlah
					last_end = premi.end_time

	@frappe.whitelist()
	def set_details_diffrence(self, kmhm_awal=None, raise_error=False):
		if not self.kendaraan:
			return

			
		kmhm_awal = self.kmhm_awal
		# if not kmhm_awal:
		# 	kmhm_awal = frappe.db.get_value("Alat Berat Dan Kendaraan", self.kendaraan, "kmhm_akhir", for_update=self.docstatus)
		
		self.kmhm_awal = kmhm_awal if not frappe.flags.in_import else self.task[0].kmhm_awal
	
		kmhm_akhir = kmhm_awal
		for tk in self.task:
			tk.kmhm_awal = kmhm_akhir

			if not tk.kmhm_akhir or tk.kmhm_akhir < kmhm_akhir:
				tk.kmhm_akhir = kmhm_akhir

			kmhm_akhir = tk.kmhm_akhir

		self.kmhm_akhir = kmhm_akhir
		if raise_error and (self.kmhm_akhir - self.kmhm_awal) <= 0:
			frappe.throw(f"KM/HM Akhir ({self.kmhm_akhir}) cannot less than or same with KM/HM Awal ({self.kmhm_awal})")

		self.validate_upah_kegiatan()

	def on_update(self):
		if not self.flags.in_insert:
			self.update_task_details_name(update=1)

	def update_task_details_name(self, update=0):
		# Buat mapping local name ke task name
		task_name = {tk.last_name or tk.get("localname") or tk.name: tk.name for tk in self.task}
		for hk in self.hasil_kerja:
			if not hk.kegiatan_list:
				new_kegiatan = list(task_name.values())
			else:
				# Parse kegiatan list
				old_kegiatan = [s.strip() for s in cstr(hk.kegiatan_list).replace(",", "\n").split("\n") if s.strip()]
				
				# Filter dan convert ke actual task names
				new_kegiatan = [task_name[k] for k in old_kegiatan if k in task_name]
			
			hk.kegiatan_list = "\n".join(new_kegiatan)


		if update:
			self.update_child_table("hasil_kerja")

	def get_kegiatan_attendance(self, emp):
		# Traksi tidak punya field kegiatan di header. Kegiatan operator/helper
		# ditunjuk kegiatan_list-nya (nama baris task), tanpa itu dianggap ikut
		# semua task. Mandor tidak punya kegiatan_list, jadi ikut semua task juga.
		#
		# kegiatan_list baru diterjemahkan ke nama baris task di on_update, yang
		# tidak dilewati kiriman API yang langsung disubmit. Jadi isinya bisa masih
		# last_name kiriman, dan keduanya diterima.
		kegiatan_task = {}
		for tk in self.task:
			kegiatan_task[tk.name] = tk.kegiatan
			if tk.last_name:
				kegiatan_task[tk.last_name] = tk.kegiatan

		task_dipilih = [s.strip() for s in cstr(emp.get("kegiatan_list")).replace(",", "\n").split("\n") if s.strip()]

		kegiatan = [kegiatan_task[t] for t in task_dipilih if t in kegiatan_task] or list(kegiatan_task.values())

		return list(dict.fromkeys(k for k in kegiatan if k))

	def on_submit(self):
		self.validate_hasil_kerja()
		super().on_submit()
		# self.make_gl_entry()

	def validate_hasil_kerja(self):
		if not self.hasil_kerja:
			frappe.throw(_("Plase Set Employee in Hasil Kerja before Submit"))
	def on_cancel(self):
		super().on_cancel()
		# self.make_gl_entry()
		self.update_kendaraan_field(cancel=1)

	def on_trash(self):
		self.update_kendaraan_field(cancel=1)

	def update_kendaraan_field(self, cancel=0):
		if not self.kendaraan:
			return
		
		# cek apakah terdapat future pemakaian kendaraan
		if not cancel and (future_bkm := frappe.get_value(
			"Buku Kerja Mandor Traksi",
			{"kendaraan": self.kendaraan, "docstatus": 1, "posting_datetime": [">", get_datetime(self.posting_datetime)]},
			"name",
			order_by="posting_datetime"
		)):
			frappe.throw(f"Document cannot be Submitted because Document {future_bkm} with a future date and time already exists.")

		from sth.plantation.doctype.alat_berat_dan_kendaraan.alat_berat_dan_kendaraan import sync_kmhm_akhir

		if cancel:
			# doc dibatalkan/dihapus, jangan ikut dihitung sebagai kandidat
			sync_kmhm_akhir(self.kendaraan, exclude=self.name)
		else:
			sync_kmhm_akhir(
				self.kendaraan,
				candidate_kmhm_akhir=self.kmhm_akhir,
				candidate_sort_dt=self.posting_datetime,
				exclude=self.name,
			)

	def make_gl_entry(self, gl_entries=None):
		from erpnext.accounts.general_ledger import make_gl_entries, make_reverse_gl_entries

		if not gl_entries:
			gl_entries = self.get_gl_entries()

		if self.docstatus == 1:
			make_gl_entries(
				gl_entries,
				merge_entries=False,
			)
		elif self.docstatus == 2:
			make_reverse_gl_entries(voucher_type=self.doctype, voucher_no=self.name)
			
	def get_gl_entries(self):
		gl_entries = []

		self._all_expense_account = set()

		self.make_upah_gl_entry(gl_entries)
		self.make_premi_gl_entry(gl_entries)

		# self.make_kegiatan_gl_entry(gl_entries)

		# if self._all_expense_account:
		# self.make_salary_gl_entry(gl_entries)

		# self.make_transit_gl_entry(gl_entries)
		# print(gl_entries)

		gl_entries = merge_similar_entries(gl_entries)

		return gl_entries

	def make_kegiatan_gl_entry(self, gl_entries):
		cost_center = erpnext.get_default_cost_center(self.company)

		for emp in self.hasil_kerja:
			# daftar gl entry kegiatan yang memiliki upah
			for t in self.get("task", {"name": ["in", emp.get_kegiatan_list() or []]}):
				if not t.amount:
					continue

				gl_entries.append(
					self.get_gl_dict(
						{
							"account": t.kegiatan_account,
							"against": self.salary_account,
							"debit": t.amount,
							"debit_in_account_currency": t.amount,
							"cost_center": self.get("cost_center") or cost_center,
						},
						item=self,
					)
				)

				self._all_expense_account.add(t.kegiatan_account)

	def make_upah_gl_entry(self, gl_entries):
		total_upah = 0
		total_upah = self.hasil_kerja_amount
		default_cost_center = erpnext.get_default_cost_center(self.company)
		from sth.accounting_sth.doctype.costing_bengkel.costing_bengkel import get_or_create_cost_center
		cost_center = get_or_create_cost_center(self.kendaraan, self.company) if self.kendaraan else default_cost_center

		if not total_upah:
			return

		single_doc = frappe.get_single("Plantation Settings")
		debit_account = next(
			(row.account for row in single_doc.plantation_settings_akun_transit_upah_bkm_traksi
			 if row.company == self.company),
			None,
		)

		if not debit_account:
			frappe.throw(
				frappe._(
					"Akun Transit BKM Traksi untuk company <b>{0}</b> tidak ditemukan. "
					"Pastikan akun tersebut sudah dipasang di Plantation Settings."
				).format(self.company)
			)

		kredit_account = next(
			(row.account for row in single_doc.plantation_settings_akun_upah_bkm_traksi
			 if row.company == self.company),
			None,
		)

		if not kredit_account:
			frappe.throw(
				frappe._(
					"Akun Kredit BKM Traksi untuk company <b>{0}</b> tidak ditemukan. "
					"Pastikan akun tersebut sudah dipasang di Plantation Settings."
				).format(self.company)
			)

		gl_entries.append(
			self.get_gl_dict(
				{
					"account": debit_account,
					"against": kredit_account,
					"debit": total_upah,
					"debit_in_account_currency": total_upah,
					"cost_center": cost_center,
					"remarks": f"BKM Traksi Transit - {self.name}",
				},
				item=self,
			)
		)

		

		gl_entries.append(
			self.get_gl_dict(
				{
					"account": kredit_account,
					"against": debit_account,
					"credit": total_upah,
					"credit_in_account_currency": total_upah,
					"cost_center": cost_center,
					"remarks": f"BKM Traksi Transit - {self.name}",
				},
				item=self,
			)
		)

	def make_premi_gl_entry(self, gl_entries):
		total_premi = 0
		total_premi = self.hasil_kerja_premi_tbs_amount + self.hasil_kerja_premi_angkut_amount + self.hasil_kerja_premi_trans_amount

		default_cost_center = erpnext.get_default_cost_center(self.company)
		from sth.accounting_sth.doctype.costing_bengkel.costing_bengkel import get_or_create_cost_center
		cost_center = get_or_create_cost_center(self.kendaraan, self.company) if self.kendaraan else default_cost_center

		if not total_premi:
			return

		single_doc = frappe.get_single("Plantation Settings")
		debit_account = next(
			(row.account for row in single_doc.plantation_settings_akun_transit_premi_bkm_traksi
			 if row.company == self.company),
			None,
		)

		if not debit_account:
			frappe.throw(
				frappe._(
					"Akun Transit BKM Traksi untuk company <b>{0}</b> tidak ditemukan. "
					"Pastikan akun tersebut sudah dipasang di Plantation Settings."
				).format(self.company)
			)

		kredit_account = next(
			(row.account for row in single_doc.plantation_settings_akun_kredit_bkm
			 if row.company == self.company),
			None,
		)

		if not kredit_account:
			frappe.throw(
				frappe._(
					"Akun Kredit BKM Traksi untuk company <b>{0}</b> tidak ditemukan. "
					"Pastikan akun tersebut sudah dipasang di Plantation Settings."
				).format(self.company)
			)

		gl_entries.append(
			self.get_gl_dict(
				{
					"account": debit_account,
					"against": kredit_account,
					"debit": total_premi,
					"debit_in_account_currency": total_premi,
					"cost_center": cost_center,
					"remarks": f"BKM Traksi Transit - {self.name}",
				},
				item=self,
			)
		)

		gl_entries.append(
			self.get_gl_dict(
				{
					"account": kredit_account,
					"against": debit_account,
					"credit": total_premi,
					"credit_in_account_currency": total_premi,
					"cost_center": cost_center,
					"remarks": f"BKM Traksi Transit - {self.name}",
				},
				item=self,
			)
		)

	def make_transit_gl_entry(self, gl_entries):
		if not self.grand_total:
			return

		single_doc = frappe.get_single("Plantation Settings")
		transit_account = next(
			(row.account for row in single_doc.plantation_settings_akun_transit_upah_bkm_traksi
			 if row.company == self.company),
			None,
		)

		if not transit_account:
			frappe.throw(
				frappe._(
					"Akun Transit BKM Traksi untuk company <b>{0}</b> tidak ditemukan. "
					"Pastikan akun tersebut sudah dipasang di Plantation Settings."
				).format(self.company)
			)

		cost_center = erpnext.get_default_cost_center(self.company)

		gl_entries.append(
			self.get_gl_dict(
				{
					"account": transit_account,
					"against": self.salary_account,
					"debit": self.grand_total,
					"debit_in_account_currency": self.grand_total,
					"cost_center": cost_center,
					"remarks": f"BKM Traksi Transit - {self.name}",
				},
				item=self,
			)
		)

		kredit_account = next(
			(row.account for row in single_doc.plantation_settings_akun_kredit_bkm
			 if row.company == self.company),
			None,
		)

		if not kredit_account:
			frappe.throw(
				frappe._(
					"Akun Kredit BKM Traksi untuk company <b>{0}</b> tidak ditemukan. "
					"Pastikan akun tersebut sudah dipasang di Plantation Settings."
				).format(self.company)
			)

		gl_entries.append(
			self.get_gl_dict(
				{
					"account": kredit_account,
					"against": transit_account,
					"credit": self.grand_total,
					"credit_in_account_currency": self.grand_total,
					"cost_center": cost_center,
					"remarks": f"BKM Traksi Transit - {self.name}",
				},
				item=self,
			)
		)

	def make_salary_gl_entry(self, gl_entries):
		single_doc = frappe.get_single("Plantation Settings")
		default_cost_center = erpnext.get_default_cost_center(self.company)
		from sth.accounting_sth.doctype.costing_bengkel.costing_bengkel import get_or_create_cost_center
		cost_center = get_or_create_cost_center(self.kendaraan, self.company) if self.kendaraan else default_cost_center

		kendaraan_dialokasi_account = next(
			(row.account for row in single_doc.plantation_settings_akun_transit_upah_bkm_traksi
			 if row.company == self.company),
			None,
		)

		if not kendaraan_dialokasi_account:
			frappe.throw(
				frappe._(
					"Akun Kredit BKM Traksi untuk company <b>{0}</b> tidak ditemukan. "
					"Pastikan akun tersebut sudah dipasang di Plantation Settings."
				).format(self.company)
			)

		gl_entries.append(
			self.get_gl_dict(
				{
					"account": kendaraan_dialokasi_account,
					"against": ",".join(self._all_expense_account),
					"debit": self.grand_total,
					"debit_in_account_currency": self.grand_total,
					"cost_center": cost_center		
				},
				item=self,
			)
		)

		kendaraan_dialokasi_account = next(
			(row.account for row in single_doc.plantation_settings_akun_upah_bkm_traksi
			 if row.company == self.company),
			None,
		)

		if not kendaraan_dialokasi_account:
			frappe.throw(
				frappe._(
					"Akun Kredit BKM Traksi untuk company <b>{0}</b> tidak ditemukan. "
					"Pastikan akun tersebut sudah dipasang di Plantation Settings."
				).format(self.company)
			)

		gl_entries.append(
			self.get_gl_dict(
				{
					"account": kendaraan_dialokasi_account,
					"against": ",".join(self._all_expense_account),
					"credit": self.grand_total,
					"credit_in_account_currency": self.grand_total,
					"cost_center": cost_center		
				},
				item=self,
			)
		)

	def custom_amount_value(self, item, precision):
		# centang jika upah sudah di berikan pada transaksi sebelumny 
		if item.upah_is_zero:
			item.amount = 0
			return
		
		# Hitung amount dasar
		amount = flt((item.base or 0)/item.total_hari)
		is_basic_salary = True
		item.premi_angkut_amount = item.premi_tbs_amount = \
			item.premi_trans_amount = item.tbs_amount = 0
		
		self._used_task = set()
		# looping task sesuai list yang terdaftar pada pegawai
		for t in self.get("task", {"name": ["in", item.get_kegiatan_list() or []]}):
			# ubah data string agar bsa di baca 
			kegiatan = json.loads(t.company_details).get(item.position or "Operator") or {}
			
			# hal bodoh untuk mengecek jika kegiatan menggunakan base salary atau upah kerja
			if t.upah_kegiatan:
				if is_basic_salary:
					amount = 0
					is_basic_salary = False

				amount += t.amount

			premi_amount  = 0
			if self.tipe_master_kendaraan in ("Alat Berat") and t.premi_heavy_equipment:
				premi_amount += flt(t.premi_heavy_equipment)
			else:
				premi_amount = flt((t.hasil_kerja or 0) * 
					self.set_premi_non_heavy_equipment(item, kegiatan), 
					precision
				)
			
			item.tbs_amount += t.amount if t.traksi_type == "TBS" else 0
			# get field traksi_type untuk d jumlahkan
			field = field_map.get(t.traksi_type)
			if field:
				item.set(field, item.get(field) + premi_amount)
					
			self._used_task.add(t.name)
		
		# if not self.get("manual_hk"):
		# 	item.hari_kerja = min(flt(item.qty / (item.volume_basis or 1)), 1)

		item.amount = amount			

	def set_premi_non_heavy_equipment(self, item, kegiatan):
		fields =  "holiday" if item.is_holiday else "workday"
		premi = flt(self.ump_bulanan / item.total_hari) \
			if kegiatan.get(f"ump_as_{fields}") else \
			kegiatan.get(fields)
			
		return premi or 0

	def update_value_after_amount(self, item, precision):
		# Hitung total + premi
		item.sub_total = flt(item.amount + item.premi_tbs_amount + item.premi_angkut_amount + item.premi_trans_amount, precision)
		
	@frappe.whitelist()
	def get_details_kendaraan(self):
		if not self.kendaraan or not self.get("hasil_kerja"):
			return
		
		detail_kendaraan = frappe.get_doc("Alat Berat Dan Kendaraan", self.kendaraan)
		self.jenis_alat = detail_kendaraan.jenis_alat

		get_details_employee(self.hasil_kerja, self.posting_date, detail_kendaraan.operator)
		self.set_details_diffrence(detail_kendaraan.kmhm_akhir)

@frappe.whitelist()
def get_details_employee(childrens, posting_date, new_employee=None):
	if isinstance(childrens, str):
		childrens = json.loads(childrens)
	
	emloyee_dict = {}
	for ch in childrens:
		# set employee baru jika ada
		if new_employee:
			ch.set("employee", new_employee)

		# simpan dalam variabel dict agar data dengan employee sama tidak perlu melakukan query lagi
		if not emloyee_dict.get(ch.get("employee")):
			employee = frappe.get_cached_doc("Employee", ch.get("employee")).as_dict()

			emloyee_dict.setdefault(ch.get("employee"), {
				"holiday_list": employee.holiday_list,
				"employment_type": employee.employment_type,
				"is_holiday": 1 if frappe.db.exists("Holiday", {"parent": employee.holiday_list, "holiday_date": posting_date}) else 0,
				"total_hari": frappe.get_value("Employment Type", employee.employment_type, "hari_ump"),
				"base": frappe.get_value("Salary Structure Assignment", {
					"employee": employee.name, "company": employee.company, "from_date": ["<=", posting_date], "docstatus": 1
				}, "base", order_by="from_date desc"),
			})

		ch.update(emloyee_dict.get(ch.get("employee")))

	return childrens

def _find_kegiatan_detail(details, kegiatan, unit=None, divisi=None, blok=None):
	# Prioritas: unit + divisi + blok -> unit + divisi -> unit -> tanpa unit
	values = (unit or "", divisi or "", blok or "")

	for depth in range(len(values), -1, -1):
		if not all(values[:depth]):
			continue
		key = (kegiatan, *values[:depth], *[""] * (len(values) - depth))
		if key in details:
			return details[key]

	return {}

@frappe.whitelist()
def get_details_kegiatan(childrens, company, unit, update_upah=True):
	childrens = frappe.parse_json(childrens)
	if not childrens:
		return childrens

	update_upah = sbool(update_upah)
	details = _get_kegiatan_details(company, {d.get("kegiatan") for d in childrens})

	for ch in childrens:
		kc = _find_kegiatan_detail(
			details,
			ch.get("kegiatan"),
			unit=ch.get("unit") or unit,
			divisi=ch.get("divisi"),
			blok=ch.get("blok"),
		)

		upah_kegiatan = not kc.get("use_basic_salary")
		upah = ch.get("upah_hasil")
		if update_upah:
			upah = kc.get("rupiah_basis", 0) if upah_kegiatan else 0

		ch.update({
			"upah_hasil": upah,
			"traksi_type": kc.get("traksi_type"),
			"kegiatan_account": kc.get("kegiatan_account"),
			"upah_kegiatan": upah_kegiatan,
			"amount": flt(upah) * flt(ch.get("hasil_kerja")),
			"company_details": json.dumps(kc.get("position", {})),
		})

	return childrens


def _get_kegiatan_details(company, kegiatan_list):
	kc = frappe.qb.DocType("Kegiatan Company")
	k = frappe.qb.DocType("Kegiatan")

	rows = (
		frappe.qb.from_(kc)
		.inner_join(k).on(kc.parent == k.name)
		.select(
			kc.parent,
			IfNull(kc.unit, "").as_("unit"),
			IfNull(kc.divisi, "").as_("divisi"),
			IfNull(kc.blok, "").as_("blok"),
			IfNull(kc.position, "Operator").as_("position"),
			k.traksi_type,
			kc.account,
			kc.use_basic_salary,
			kc.rupiah_basis,
			kc.volume_basis,
			kc.workday,
			kc.holiday,
			kc.workday_base,
			kc.holiday_base,
		)
		.where((kc.company == company) & kc.parent.isin(list(kegiatan_list)))
	).run(as_dict=True)

	result = {}
	for r in rows:
		data = result.setdefault((r.parent, r.unit, r.divisi, r.blok), {"position": {}})

		# posisi Operator dianggap kegiatan utama
		if r.position == "Operator":
			data.update(
				traksi_type=r.traksi_type,
				kegiatan_account=r.account,
				use_basic_salary=r.use_basic_salary,
				rupiah_basis=r.rupiah_basis,
			)

		data["position"][r.position] = {
			"volume_basis": r.volume_basis,
			"workday": r.workday,
			"holiday": r.holiday,
			"ump_as_workday": r.workday_base,
			"ump_as_holiday": r.holiday_base,
		}

	return result

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_unit_query(doctype, txt, searchfield, start, page_len, filters):

    user_permissions = frappe.get_all(
        "User Permission",
        filters={
            "user": frappe.session.user,
            "allow": "Unit"
        },
        pluck="for_value"
    )

    conditions = [
        "company = %(company)s",
        "(plantation = 1 OR mill = 1)",
        f"{searchfield} LIKE %(txt)s",
    ]

    values = {
        "company": filters.get("company"),
        "txt": f"%{txt}%",
        "start": start,
        "page_len": page_len,
    }

    if user_permissions:
        conditions.append("name IN %(units)s")
        values["units"] = tuple(user_permissions)

    return frappe.db.sql(f"""
        SELECT name
        FROM `tabUnit`
        WHERE {' AND '.join(conditions)}
        ORDER BY name
        LIMIT %(start)s, %(page_len)s
    """, values)