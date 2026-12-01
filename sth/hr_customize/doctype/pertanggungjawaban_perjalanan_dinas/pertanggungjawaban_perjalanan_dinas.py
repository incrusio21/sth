# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

# import frappe
from frappe.model.document import Document
import frappe
from frappe.model.mapper import get_mapped_doc
from sth.controllers.accounts_controller import AccountsController
from frappe import _
from frappe.utils import flt
class PertanggungjawabanPerjalananDinas(AccountsController):
	def validate(self):
		# self.set_missing_value()
		# status selisih menentukan akun party (credit_to / debit_to) yang divalidasi di
		# super().validate(), jadi dihitung lebih dulu, bukan baru di before_save
		self.set_status_selisih()
		self.validate_akun_selisih()
		super().validate()
		if self.sumber_pertanggungjawaban == "PDO":
			self.validate_pdo()
		else:
			self.validate_spd()

	def validate_spd(self):
		if not self.no_spd:
			return

		# hanya dokumen Submitted yang memblokir; Cancelled (2) dan Draft (0) diabaikan
		duplikat = frappe.db.get_value(
			"Pertanggungjawaban Perjalanan Dinas",
			{
				"no_spd": self.no_spd,
				"docstatus": 1,
				"name": ["!=", self.name],
			},
			"name",
		)
		if duplikat:
			frappe.throw(
				_("SPD {0} sudah dipertanggungjawabkan pada {1}.").format(self.no_spd, duplikat),
				title=_("Duplikasi Pertanggungjawaban"),
			)

	def validate_pdo(self):
		if not self.no_pdo:
			return

		duplikat = frappe.db.get_value(
			"Pertanggungjawaban Perjalanan Dinas",
			{
				"no_pdo": self.no_pdo,
				"docstatus": ["!=", 2],
				"name": ["!=", self.name],
			},
			"name",
		)
		if duplikat:
			frappe.throw(
				_("PDO {0} sudah dipertanggungjawabkan pada {1}.").format(self.no_pdo, duplikat),
				title=_("Duplikasi Pertanggungjawaban"),
			)

		for row in self.costings:
			if flt(row.jumlah_verifikasi_hrd) > flt(row.amount):
				frappe.throw(
					_("Baris {0}: Jumlah Verifikasi HRD tidak boleh melebihi Jumlah Pengajuan {1}.").format(
						row.idx, frappe.format_value(row.amount, {"fieldtype": "Currency"})
					)
				)

	def on_submit(self):
		# Sumber PDO tidak membuat jurnal sendiri, potongannya dijurnal saat Realisasi PDO
		if self.sumber_pertanggungjawaban == "PDO":
			return

		# biaya vs panjar tetap dijurnal walau tanpa selisih
		gl_entries = self.get_gl_entries()
		if gl_entries:
			self.make_gl_entry(gl_entries)

	def before_cancel(self):
		if self.sumber_pertanggungjawaban == "PDO" and self.realisasi_payment_entry:
			frappe.throw(
				_("Dokumen ini sudah dipakai pada Realisasi PDO {0}. Batalkan Payment Entry tersebut terlebih dahulu.").format(
					self.realisasi_payment_entry
				)
			)

	def on_cancel(self):
		super().on_cancel()
		if self.sumber_pertanggungjawaban == "PDO":
			return

		# membalik GL yang ada, termasuk jurnal lama sebelum perbaikan; tanpa GL tidak ada efek
		from erpnext.accounts.general_ledger import make_reverse_gl_entries

		make_reverse_gl_entries(voucher_type=self.doctype, voucher_no=self.name)

	@property
	def _party_account_field(self):
		# Akun party mengikuti arah selisih: Kurang Bayar jadi hutang ke karyawan (credit_to,
		# Payable), Lebih Bayar jadi piutang ke karyawan (debit_to, Receivable). Dipakai
		# validate_credit_to_acc dan update_voucher_outstanding di AccountsController.
		return "debit_to" if self.status_selisih == "Lebih Bayar" else "credit_to"

	@_party_account_field.setter
	def _party_account_field(self, value):
		# __init__ AccountsController mengisi nilai default; arahnya ditentukan property di atas
		pass

	def validate_akun_selisih(self):
		if self.sumber_pertanggungjawaban == "PDO" or self.status_selisih == "Tidak Ada Selisih":
			return

		if self.status_selisih == "Lebih Bayar" and not self.debit_to:
			self.debit_to = frappe.get_cached_value("Company", self.company, "default_ppd_debit_account")
		elif self.status_selisih == "Kurang Bayar" and not self.credit_to:
			self.credit_to = frappe.get_cached_value("Company", self.company, "default_ppd_credit_account")

		fieldname = self._party_account_field
		if not self.get(fieldname):
			frappe.throw(
				_("{0} wajib diisi untuk selisih {1}. Isi di dokumen ini atau atur {2} di Company {3}.").format(
					frappe.bold(self.meta.get_label(fieldname)),
					self.status_selisih,
					frappe.bold(
						_("Default PPD Debit Account")
						if fieldname == "debit_to"
						else _("Default PPD Credit Account")
					),
					self.company,
				),
				title=_("Akun Selisih Belum Diatur"),
			)

	def get_gl_entries(self):
		"""
		Debit biaya sebesar Jumlah Verifikasi HRD per baris, kredit Panjar sebesar uang muka,
		lalu selisihnya ke akun party karyawan:
		- Kurang Bayar (biaya > uang muka): kredit credit_to (Payable)
		- Lebih Bayar (biaya < uang muka): debit debit_to (Receivable)
		"""
		gl_entries = []
		cost_center = self.get("cost_center") or frappe.get_cached_value("Company", self.company, "cost_center")
		party_account = self.get(self._party_account_field)
		remarks = _("Pertanggungjawaban Perjalanan Dinas - {0}").format(self.name)

		for row in self.costings:
			nilai = flt(row.jumlah_verifikasi_hrd, row.precision("jumlah_verifikasi_hrd"))
			if not nilai:
				continue

			gl_entries.append(
				self.get_gl_dict(
					{
						"account": get_akun_expense_type(row.expense_type, self.company),
						"against": self.employee,
						"debit": nilai,
						"debit_in_account_currency": nilai,
						"cost_center": cost_center,
						"voucher_detail_no": row.name,
						"remarks": _("Pertanggungjawaban Perjalanan Dinas - {0} - {1}").format(
							row.expense_type, self.name
						),
					},
					item=row,
				)
			)

		uang_muka = flt(self.total_down_amount, self.precision("total_down_amount"))
		if uang_muka:
			gl_entries.append(
				self.get_gl_dict(
					{
						"account": self.advance_account,
						"against": self.employee,
						"credit": uang_muka,
						"credit_in_account_currency": uang_muka,
						"cost_center": cost_center,
						"remarks": remarks,
					},
					item=self,
				)
			)

		selisih = flt(self.total_selisih, self.precision("total_selisih"))
		if selisih:
			debit_or_credit = "debit" if self.status_selisih == "Lebih Bayar" else "credit"
			gl_entries.append(
				self.get_gl_dict(
					{
						"account": party_account,
						"against": self.advance_account,
						debit_or_credit: selisih,
						f"{debit_or_credit}_in_account_currency": selisih,
						"cost_center": cost_center,
						"party_type": "Employee",
						"party": self.employee,
						"against_voucher_type": self.doctype,
						"against_voucher": self.name,
						"remarks": remarks,
					},
					item=self,
				)
			)

		return gl_entries

	def before_save(self):
		self.set_status_selisih()
	
	def set_status_selisih(self):
		# total dihitung ulang di server supaya jurnal selalu balance dengan baris costings,
		# sama seperti calculate_realisasi_and_disetujui di JS
		self.total_claimed_amount = sum(flt(d.sanctioned_amount) for d in self.costings)
		self.total_sanctioned_amount = sum(flt(d.jumlah_verifikasi_hrd) for d in self.costings)

		if self.sumber_pertanggungjawaban == "PDO":
			# Tidak ada uang muka: seluruh realisasi jadi potongan saat Realisasi PDO
			self.total_down_amount = 0
			self.status_selisih = "Tidak Ada Selisih"
			self.total_selisih = 0
			self.grand_total = self.total_sanctioned_amount or 0
			self.outstanding_amount = 0
			return

		tda = self.total_down_amount or 0
		tsa = self.total_sanctioned_amount or 0

		if tsa < tda:
			self.status_selisih = "Lebih Bayar"
		elif tsa > tda:
			self.status_selisih = "Kurang Bayar"
		else:
			self.status_selisih = "Tidak Ada Selisih"

		self.total_selisih = abs(tsa - tda)
		self.grand_total = self.total_selisih
		self.outstanding_amount = self.total_selisih

	@frappe.whitelist()
	def get_data_perjalanan_dinas(self):
		if self.sumber_pertanggungjawaban == "PDO":
			self.get_data_pdo()
			return

		self.no_pdo = None
		travel = frappe.get_doc("Travel Request", self.no_spd)
		emp_advance = frappe.get_doc("Employee Advance", travel.get("custom_employee_advance"))

		if travel.tf == "Guest":
			self.guests = travel.table_dcyg

		self.get_data_employee(travel)
		self.itinerary = travel.itinerary

		# reset child table dulu
		self.costings = []

		for costing in travel.costings:
			self.append("costings", {
				"expense_type": costing.expense_type,
				"keterangan": '',
				"amount": costing.total_amount,
				"sanctioned_amount": 0
			})

		self.total_down_amount = emp_advance.get("advance_amount", 0) if emp_advance else 0
		self.advance_account = emp_advance.get("advance_account")

	def get_data_pdo(self):
		"""Tarik seluruh baris List Perjalanan Dinas dari PDO menjadi costings."""
		pdo = frappe.get_doc("Permintaan Dana Operasional", self.no_pdo)

		if not pdo.get("pdo_perjalanan_dinas"):
			frappe.throw(_("PDO {0} tidak memiliki data List Perjalanan Dinas.").format(pdo.name))

		# field yang hanya relevan untuk sumber SPD
		self.no_spd = None
		self.travel_for = None
		self.employee = None
		self.nik = None
		self.grade = None
		self.designation = None
		self.department = None
		self.itinerary = []
		self.guests = []
		self.advance_account = None
		self.total_down_amount = 0

		self.company = pdo.company
		self.cost_center = pdo.perjalanan_dinas_cost_center
		self.credit_to = pdo.perjalanan_dinas_credit_to

		self.costings = []

		for row in pdo.pdo_perjalanan_dinas:
			amount = row.revised_total or row.total or 0

			self.append("costings", {
				"expense_type": row.type,
				"pengguna": row.employee,
				"description": row.needs,
				"amount": amount,
				"sanctioned_amount": 0,
				"jumlah_verifikasi_hrd": 0,
				"pdo_child_name": row.name,
			})

		self.total_claimed_amount = 0
		self.total_sanctioned_amount = 0

	def get_data_employee(self, travel):
		employee = frappe.get_doc("Employee", travel.get("employee"))
		designation = frappe.get_doc("Designation", employee.designation)
		department = frappe.get_doc("Department", employee.department)

		self.travel_for = travel.get("tf")
		self.employee = employee.get("name")
		self.employee = employee.get("name")
		self.nik = employee.get("name")
		self.grade = employee.get("grade")
		self.designation = designation.get("designation_name")
		self.department = employee.get("department")
		self.department_name = department.get("department_name")
		self.company = employee.get("company")
  
def get_akun_expense_type(expense_type, company):
	akun = frappe.db.get_value(
		"Expense Claim Account",
		{"parenttype": "Expense Claim Type", "parent": expense_type, "company": company},
		"default_account",
	)
	if not akun:
		frappe.throw(
			_("Default Account untuk Expense Claim Type {0} di Company {1} belum diatur.").format(
				frappe.bold(expense_type), company
			)
		)

	return akun


@frappe.whitelist()
def make_payment_entry(source_name, target_doc=None):
	def post_process(source, target):
		employee = frappe.db.get_value("Employee", source.employee, "*")
		company = frappe.db.get_value("Company", source.company, "*")

		if source.status_selisih == "Lebih Bayar":
			# karyawan mengembalikan kelebihan uang muka: piutang (debit_to) dilunasi, akun
			# bank penerima (paid_to) dipilih user
			target.payment_type = "Receive"
			target.paid_from = source.debit_to
			target.paid_to = None
		elif source.status_selisih == "Kurang Bayar":
			target.payment_type = "Pay"
			target.paid_from = source.salary_account
			target.paid_to = source.credit_to
	
		target.party_type = "Employee"
		target.party = employee.name
		target.party_name = employee.employee_name
		target.no_rekening = employee.bank_ac_no
		target.nama_bank = employee.nama_bank
		target.unit = employee.unit
		target.no_rekening_tujuan = employee.bank_ac_no
		target.bank_tujuan = employee.bank_name
		target.paid_amount = source.outstanding_amount
		target.paid_from_account_currency = "IDR"
		target.paid_to_account_currency = "IDR"
		target.received_amount = source.outstanding_amount
		target.append("references", {
			"reference_doctype": "Pertanggungjawaban Perjalanan Dinas",
			"reference_name": source.name,
			"total_amount": source.grand_total,
			"outstanding_amount": source.outstanding_amount,
			"allocated_amount": source.outstanding_amount
		})

	doclist = get_mapped_doc(
		"Pertanggungjawaban Perjalanan Dinas",
		source_name,
		{
			"Pertanggungjawaban Perjalanan Dinas": {
				"doctype": "Payment Entry",
				# paid_from / paid_to diisi di post_process sesuai arah selisih
				"field_no_map": ["credit_to", "debit_to", "salary_account"],
			}
		},
		target_doc,
		post_process,
	)
 
	return doclist

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_available_spd(doctype, txt, searchfield, start, page_len, filters):
	return frappe.db.sql(
		"""
		SELECT tr.name, tr.employee_name
		FROM `tabTravel Request` tr
		WHERE tr.custom_employee_advance IS NOT NULL
			AND tr.custom_employee_advance != ''
			AND tr.name LIKE %(txt)s
			AND NOT EXISTS (
				SELECT 1
				FROM `tabPertanggungjawaban Perjalanan Dinas` p
				WHERE p.no_spd = tr.name
					AND p.docstatus = 1
					AND p.name != %(current)s
			)
		ORDER BY tr.name DESC
		LIMIT %(start)s, %(page_len)s
		""",
		{
			"txt": f"%{txt}%",
			"current": (filters or {}).get("current") or "",
			"start": start,
			"page_len": page_len,
		},
	)