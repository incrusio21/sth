# Copyright (c) 2025, DAS and Contributors
# License: GNU General Public License v3. See license.txt

import json
import re
from collections import Counter
import pprint

import frappe
from frappe import _, scrub
from frappe.utils import add_days, days_diff, flt, getdate, get_first_day_of_week, get_last_day_of_week, month_diff, now, rounded, formatdate, get_first_day, cint
from erpnext.accounts.utils import get_fiscal_year
from frappe.query_builder import Order
from frappe.query_builder.functions import Count, IfNull, Sum

from frappe.utils.data import date_diff
from hrms.hr.utils import validate_active_employee
from hrms.payroll.doctype.salary_slip.salary_slip import SalarySlip, get_salary_component_data
from hrms.payroll.doctype.payroll_entry.payroll_entry import get_salary_withholdings, get_start_end_dates
from hrms.payroll.doctype.payroll_period.payroll_period import (
	get_period_factor,
)
from hrms.payroll.doctype.salary_slip.salary_slip_loan_utils import (
	cancel_loan_repayment_entry,
	make_loan_repayment_entry,
	process_loan_interest_accrual_and_demand,
	set_loan_repayment,
)

from hrms.payroll.utils import sanitize_expression
from sth.hr_customize import get_premi_attendance_settings

from datetime import datetime, timedelta
from frappe.model.mapper import get_mapped_doc

LEAVE_CODE_MAP = "leave_code_map"

# status_code Leave Type. Slip mencari Leave Type lewat kode, bukan nama,
# supaya nama Leave Type bebas diganti.
KODE_PERJALANAN_DINAS = "PD"
KODE_CUTI = "C"
KODE_OFF_HARI_KE_7 = "L"


def leave_type_berkode(kode):
	"""Nama Leave Type ber-status_code `kode`. Minimal satu isi supaya isin() tetap sah."""
	return frappe.get_all("Leave Type", filters={"status_code": kode}, pluck="name") or [""]

# component_type Employee Payment Log beban perusahaan dari Daftar BPJS
BPJS_PERUSAHAAN = "BPJS Perusahaan"

class SalarySlip(SalarySlip):
	# def validate(self):
	# 	super().validate()
	# 	self.set_net_pay()

	def validate(self):
		self.check_salary_withholding()
		self.status = self.get_status()
		validate_active_employee(self.employee)
		self.validate_dates_custom()
		self.check_existing()

		if self.payroll_frequency:
			self.get_date_details()

		if not (len(self.get("earnings")) or len(self.get("deductions"))):
			self.get_emp_and_working_day_details()
		else:
			self.get_working_days_details(lwp=self.leave_without_pay)

		self.set_salary_structure_assignment()

		self.calculate_net_pay()

		self.set_pesangon_amount_from_periode()

		# pprint.pprint([row.salary_component for row in self.earnings])
		# pprint.pprint([row.salary_component for row in self.deductions])

		self.compute_year_to_date()
		self.compute_month_to_date()
		self.compute_component_wise_year_to_date()

		self.add_leave_balances()

		max_working_hours = frappe.db.get_single_value(
			"Payroll Settings", "max_working_hours_against_timesheet"
		)
		if max_working_hours:
			if self.salary_slip_based_on_timesheet and (self.total_working_hours > int(max_working_hours)):
				frappe.msgprint(
					_("Total working hours should not be greater than max working hours {0}").format(
						max_working_hours
					),
					alert=True,
				)

	def on_submit(self):
		super().on_submit()
		self.update_payment_related("Employee Payment Log", "payment_log_list")
		self.tandai_payment_log_terlewat()
		self.update_payment_related("Loan Repayment", "loan_repayment_list")
		self.update_pesangon_payment_status()

	def on_cancel(self):
		# super().on_submit()
		super().on_cancel()

		self.update_payment_related("Employee Payment Log", "payment_log_list", cancel=1)
		self.tandai_payment_log_terlewat(cancel=1)
		self.update_payment_related("Loan Repayment", "loan_repayment_list", cancel=1)
		self.update_pesangon_payment_status()

	def on_trash(self):
		"""Lepas lagi dokumen pembayarannya sebelum slip benar-benar dihapus.

		Payroll Entry tidak berhenti di cancel: on_cancel bawaan hrms lanjut
		memanggil delete_linked_salary_slips() yang menghapus tiap slipnya. Slip
		yang dibatalkan sebelum pelepasan di on_cancel terpasang masih ditaut
		Employee Payment Log, dan penghapusannya ditolak "is linked with" —
		cancel Payroll Entry-nya ikut gagal di tengah jalan.

		Pelepasan di sini menyaring lewat kolom salary_slip juga, jadi aman
		dijalankan ulang walau on_cancel sudah sempat melepasnya.
		"""
		if hasattr(super(), "on_trash"):
			super().on_trash()

		self.update_payment_related("Employee Payment Log", "payment_log_list", cancel=1)
		self.tandai_payment_log_terlewat(cancel=1)
		self.update_payment_related("Loan Repayment", "loan_repayment_list", cancel=1)

	def set_pesangon_amount_from_periode(self):
		from calendar import monthrange
		from frappe.utils import getdate, flt

		if self.tipe_salary != "Pesangon":
			return

		if not self.pesangon_doc:
			frappe.throw("Pesangon Document tidak ada")

		pesangon = frappe.get_doc("Pesangon", self.pesangon_doc)
		settings = frappe.get_single("Bonus and Allowance Settings")

		if not settings.earning_phk_component:
			frappe.throw("Earning PHK Component belum diset")
		if not settings.deduction_phk_component:
			frappe.throw("Deduction PHK Component belum diset")

		periode_slip = getdate(self.start_date).replace(day=1)
		last_day = monthrange(periode_slip.year, periode_slip.month)[1]
		self.start_date = periode_slip
		self.end_date = periode_slip.replace(day=last_day)

		row_match = None
		for row in pesangon.pesangon_periode:
			row_date = getdate(row.periode)
			if row_date.year == periode_slip.year and row_date.month == periode_slip.month and not row.is_paid:
				row_match = row
				break
		if not row_match:
			frappe.throw(f"Tidak ada periode Pesangon yang belum dibayar untuk {periode_slip.strftime('%B %Y')}")

		self.earnings = []
		self.deductions = []

		self.append("earnings", {
			"salary_component": settings.earning_phk_component,
			"amount": flt(row_match.amount)
		})
		self.pesangon_amount = flt(row_match.amount)

		total_pph = 0
		for row in pesangon.pph_21_detail:
			row_date = getdate(row.periode)
			if row_date.year == periode_slip.year and row_date.month == periode_slip.month:
				total_pph += flt(row.pph)

		assignment = frappe.get_all(
			"Salary Structure Assignment",
			filters={
				"employee": self.employee,
				"salary_structure": self.salary_structure,
				"docstatus": 1
			},
			fields=["pph_21_gross_up"],
			order_by="from_date desc",
			limit_page_length=1
		)
		# print(assignment)
		gross_up = assignment[0].pph_21_gross_up if assignment else 0

		if gross_up:
			self.append("earnings", {
				"salary_component": settings.deduction_phk_component,
				"amount": flt(total_pph)
			})
		
		self.append("deductions", {
			"salary_component": settings.deduction_phk_component,
			"amount": flt(total_pph)
		})

		self.gross_pay = self.get_component_totals("earnings", depends_on_payment_days=1)
		self.base_gross_pay = flt(flt(self.gross_pay) * flt(self.exchange_rate), self.precision("base_gross_pay"))
		self.set_net_pay()


	def update_pesangon_payment_status(self):

		from frappe.utils import getdate, flt

		if self.tipe_salary != "Pesangon" or not self.pesangon_doc:
			return

		pesangon = frappe.get_doc("Pesangon", self.pesangon_doc)
		periode_slip = getdate(self.start_date).replace(day=1)

		has_payment = frappe.db.sql("""
			SELECT pe.name
			FROM `tabPayment Entry Reference` ref
			JOIN `tabPayment Entry` pe ON pe.name = ref.parent
			WHERE ref.reference_doctype = 'Salary Slip'
			AND ref.reference_name = %s
			AND pe.docstatus = 1
			LIMIT 1
		""", self.name)

		total_unpaid = 0

		for row in pesangon.pesangon_periode:

			current_paid_status = row.is_paid

			if getdate(row.periode) == periode_slip:

				row.db_set("salary_slip", self.name)
				new_status = 1 if has_payment else 0
				row.db_set("is_paid", new_status)

				current_paid_status = new_status

			if not current_paid_status:
				total_unpaid += flt(row.amount)

		pesangon.db_set("outstanding_amount", total_unpaid)

	def validate_dates_custom(self):
		self.validate_from_to_dates("start_date", "end_date")

		if not self.joining_date:
			frappe.throw(
				_("Please set the Date Of Joining for employee {0}").format(
					frappe.bold(self.employee_name)
				)
			)

		if date_diff(self.end_date, self.joining_date) < 0:
			frappe.throw(_("Cannot create Salary Slip for Employee joining after Payroll Period"))

		#Skip validasi ini kalau tipe_salary = Pesangon
		if (
			self.tipe_salary != "Pesangon"
			and self.relieving_date
			and date_diff(self.relieving_date, self.start_date) < 0
		):
			frappe.throw(
				_("Cannot create Salary Slip for Employee who has left before Payroll Period")
			)

	def compute_year_to_date(self):
		year_to_date = 0
		period_start_date, period_end_date = self.get_year_to_date_period()

		salary_slip_sum = frappe.get_list(
			"Salary Slip",
			fields=["sum(net_pay) as net_sum", "sum(gross_pay) as gross_sum"],
			filters={
				"employee": self.employee,
				"start_date": [">=", period_start_date],
				"end_date": ["<", period_end_date],
				"name": ["!=", self.name],
				"docstatus": 1,
			},
		)

		year_to_date = flt(salary_slip_sum[0].net_sum) if salary_slip_sum else 0.0
		gross_year_to_date = flt(salary_slip_sum[0].gross_sum) if salary_slip_sum else 0.0

		year_to_date += self.net_pay
		gross_year_to_date += self.gross_pay
		self.year_to_date = year_to_date
		self.gross_year_to_date = gross_year_to_date

	def compute_month_to_date(self):
		month_to_date = 0
		first_day_of_the_month = get_first_day(self.start_date)
		salary_slip_sum = frappe.get_list(
			"Salary Slip",
			fields=["sum(net_pay) as sum"],
			filters={
				"employee": self.employee,
				"start_date": [">=", first_day_of_the_month],
				"end_date": ["<", self.start_date],
				"name": ["!=", self.name],
				"docstatus": 1,
			},
		)

		month_to_date = flt(salary_slip_sum[0].sum) if salary_slip_sum else 0.0

		month_to_date += self.net_pay
		self.month_to_date = month_to_date

	def compute_component_wise_year_to_date(self):
		period_start_date, period_end_date = self.get_year_to_date_period()

		ss = frappe.qb.DocType("Salary Slip")
		sd = frappe.qb.DocType("Salary Detail")

		for key in ("earnings", "deductions"):
			for component in self.get(key):
				year_to_date = 0
				component_sum = (
					frappe.qb.from_(sd)
					.inner_join(ss)
					.on(sd.parent == ss.name)
					.select(Sum(sd.amount).as_("sum"))
					.where(
						(ss.employee == self.employee)
						& (sd.salary_component == component.salary_component)
						& (ss.start_date >= period_start_date)
						& (ss.end_date < period_end_date)
						& (ss.name != self.name)
						& (ss.docstatus == 1)
					)
				).run()

				year_to_date = flt(component_sum[0][0]) if component_sum else 0.0
				year_to_date += component.amount
				component.year_to_date = year_to_date

	def get_year_to_date_period(self):
		if self.payroll_period:
			period_start_date = self.payroll_period.start_date
			period_end_date = self.payroll_period.end_date
		else:
			# get dates based on fiscal year if no payroll period exists
			fiscal_year = get_fiscal_year(date=self.start_date, company=self.company, as_dict=1)
			period_start_date = fiscal_year.year_start_date
			period_end_date = fiscal_year.year_end_date

		return period_start_date, period_end_date
	
	def add_leave_balances(self):
		self.set("leave_details", [])

		if frappe.db.get_single_value("Payroll Settings", "show_leave_balances_in_salary_slip"):
			from hrms.hr.doctype.leave_application.leave_application import get_leave_details

			leave_details = get_leave_details(self.employee, self.end_date, True)

			for leave_type, leave_values in leave_details["leave_allocation"].items():
				self.append(
					"leave_details",
					{
						"leave_type": leave_type,
						"total_allocated_leaves": flt(leave_values.get("total_leaves")),
						"expired_leaves": flt(leave_values.get("expired_leaves")),
						"used_leaves": flt(leave_values.get("leaves_taken")),
						"pending_leaves": flt(leave_values.get("leaves_pending_approval")),
						"available_leaves": flt(leave_values.get("remaining_leaves")),
					},
				)

	def check_existing(self):
		#custom chek exixsting untuk pesangon
		if not self.salary_slip_based_on_timesheet:

			ss = frappe.qb.DocType("Salary Slip")

			query = (
				frappe.qb.from_(ss)
				.select(ss.name)
				.where(
					(ss.start_date == self.start_date)
					& (ss.end_date == self.end_date)
					& (ss.docstatus != 2)
					& (ss.employee == self.employee)
					& (ss.name != self.name)
				)
			)

			if hasattr(self, "tipe_salary") and self.tipe_salary:
				query = query.where(ss.tipe_salary == self.tipe_salary)
			else:
				query = query.where(
					(ss.tipe_salary.isnull()) | (ss.tipe_salary == "")
				)

			if self.payroll_entry:
				query = query.where(ss.payroll_entry == self.payroll_entry)

			existing = query.run()

			if existing:
				frappe.throw(
					_("Salary Slip tipe {0} untuk employee {1} sudah ada pada periode {2} s.d {3}")
					.format(
						self.tipe_salary or "Normal",
						self.employee,
						self.start_date,
						self.end_date,
					)
				)

		else:
			for data in self.timesheets:
				if frappe.db.get_value("Timesheet", data.time_sheet, "status") == "Payrolled":
					frappe.throw(
						_("Salary Slip of employee {0} already created for time sheet {1}")
						.format(self.employee, data.time_sheet)
					)

	def get_date_details(self):
		if not self.end_date:
			date_details = get_start_end_dates(self.payroll_frequency, self.start_date or self.posting_date)
			self.start_date = date_details.start_date
			self.end_date = date_details.end_date

	@frappe.whitelist()
	def get_emp_and_working_day_details(self):
		"""First time, load all the components from salary structure"""
		if self.employee:
			self.set("earnings", [])
			self.set("deductions", [])
			if hasattr(self, "loans"):
				self.set("loans", [])

			if self.payroll_frequency:
				self.get_date_details()

			self.validate_dates_custom()

			# getin leave details
			self.get_working_days_details()
			struct = self.check_sal_struct()

			if struct:
				self.set_salary_structure_doc()
				self.salary_slip_based_on_timesheet = (
					self._salary_structure_doc.salary_slip_based_on_timesheet or 0
				)
				self.set_time_sheet()
				self.pull_sal_struct()

			process_loan_interest_accrual_and_demand(self)

	def set_time_sheet(self):
		if self.salary_slip_based_on_timesheet:
			self.set("timesheets", [])

			Timesheet = frappe.qb.DocType("Timesheet")
			timesheets = (
				frappe.qb.from_(Timesheet)
				.select(Timesheet.star)
				.where(
					(Timesheet.employee == self.employee)
					& (Timesheet.start_date.between(self.start_date, self.end_date))
					& ((Timesheet.status == "Submitted") | (Timesheet.status == "Billed"))
				)
			).run(as_dict=1)

			for data in timesheets:
				self.append("timesheets", {"time_sheet": data.name, "working_hours": data.total_hours})

	def check_sal_struct(self):
		#custom check sal structure pesangon
		ss = frappe.qb.DocType("Salary Structure")
		ssa = frappe.qb.DocType("Salary Structure Assignment")

		query = (
			frappe.qb.from_(ssa)
			.join(ss)
			.on(ssa.salary_structure == ss.name)
			.select(ssa.salary_structure)
			.where(
				(ssa.docstatus == 1)
				& (ss.docstatus == 1)
				& (ss.is_active == "Yes")
				& (ssa.employee == self.employee)
				& (
					(ssa.from_date <= self.start_date)
					| (ssa.from_date <= self.end_date)
					| (ssa.from_date <= self.joining_date)
				)
			)
		)

		if self.tipe_salary == "Pesangon":
			query = query.where(ss.is_pesangon_structure == 1)
		else:
			query = query.where((ss.is_pesangon_structure.isnull()) | (ss.is_pesangon_structure == 0))

		query = (
			query.orderby(ssa.from_date, order=Order.desc)
			.limit(1)
		)

		if not self.salary_slip_based_on_timesheet and self.payroll_frequency:
			query = query.where(ss.payroll_frequency == self.payroll_frequency)

		st_name = query.run()

		if st_name:
			self.salary_structure = st_name[0][0]
			return self.salary_structure
		else:
			self.salary_structure = None
			frappe.msgprint(
				_("No valid Salary Structure found for employee {0}").format(self.employee),
				title=_("Salary Structure Missing"),
			)

	def pull_sal_struct(self):
		from hrms.payroll.doctype.salary_structure.salary_structure import make_salary_slip

		if self.salary_slip_based_on_timesheet:
			self.salary_structure = self._salary_structure_doc.name
			self.hour_rate = self._salary_structure_doc.hour_rate
			self.base_hour_rate = flt(self.hour_rate) * flt(self.exchange_rate)
			self.total_working_hours = sum([d.working_hours or 0.0 for d in self.timesheets]) or 0.0
			wages_amount = self.hour_rate * self.total_working_hours

			self.add_earning_for_hourly_wages(self, self._salary_structure_doc.salary_component, wages_amount)

		make_salary_slip(self._salary_structure_doc.name, self)

	def add_earning_for_hourly_wages(self, doc, salary_component, amount):
		row_exists = False
		for row in doc.earnings:
			if row.salary_component == salary_component:
				row.amount = amount
				row_exists = True
				break

		if not row_exists:
			wages_row = {
				"salary_component": salary_component,
				"abbr": frappe.db.get_value(
					"Salary Component", salary_component, "salary_component_abbr", cache=True
				),
				"amount": self.hour_rate * self.total_working_hours,
				"default_amount": 0.0,
				"additional_amount": 0.0,
			}
			doc.append("earnings", wages_row)

	def set_salary_structure_assignment(self):
		self._salary_structure_assignment = frappe.db.get_value(
			"Salary Structure Assignment",
			{
				"employee": self.employee,
				"salary_structure": self.salary_structure,
				"from_date": ("<=", self.actual_start_date),
				"docstatus": 1,
			},
			"*",
			order_by="from_date desc",
			as_dict=True,
		)

		if not self._salary_structure_assignment:
			frappe.throw(
				_(
					"Please assign a Salary Structure for Employee {0} applicable from or before {1} first"
				).format(
					frappe.bold(self.employee_name),
					frappe.bold(formatdate(self.actual_start_date)),
				)
			)


	def check_salary_withholding(self):
		withholding = get_salary_withholdings(self.start_date, self.end_date, self.employee)
		if withholding:
			self.salary_withholding = withholding[0].salary_withholding
			self.salary_withholding_cycle = withholding[0].salary_withholding_cycle
		else:
			self.salary_withholding = None

	def update_payment_related(self, doctype, list_field, cancel=0):
		# list_field cuma hidup di memori, diisi calculate_net_pay() waktu validate.
		# Cancel tidak menjalankan validate, jadi list itu selalu kosong di sana dan
		# pelepasannya harus bersandar pada kolom salary_slip di dokumen tujuan.
		# Selama masih ikut berhenti di sini, Employee Payment Log tetap menaut slip
		# yang dibatalkan dan cancel-nya ditolak "is linked with".
		if not cancel and not self.get(list_field):
			return
		
		dt = frappe.qb.DocType(doctype)

		query = (
			frappe.qb.update(dt)
			.set(dt.is_paid, 0 if cancel else 1)
			.set(dt.salary_slip, "" if cancel else self.name)
			.set(dt.modified, now())
			.set(dt.modified_by, frappe.session.user)
			.where(
				(dt.salary_slip == self.name) if cancel
				else (dt.name.isin(self.get(list_field)))
			)
		)

		query.run()

	def tandai_payment_log_terlewat(self, cancel=0):
		# Log Pending yang dilewati set_employee_payment_doc. Penandanya dipasang
		# di dokumen log, bukan di slip, karena kolom inilah yang membuat log
		# periode lama ikut ditarik slip bulan berikutnya. Seperti
		# update_payment_related, pelepasannya bersandar pada kolom di log karena
		# payment_log_terlewat kosong waktu cancel.
		#
		# Yang dicatat slip pertama yang melewatinya, tidak ditimpa slip bulan
		# berikutnya yang melewatinya lagi. Kalau ditimpa, cancel slip bulan itu
		# menghapus penandanya padahal slip asalnya masih tersubmit — log-nya
		# lalu tidak terbawa ke mana pun lagi.
		if not cancel and not self.get("payment_log_terlewat"):
			return

		dt = frappe.qb.DocType("Employee Payment Log")
		(
			frappe.qb.update(dt)
			.set(dt.salary_slip_terlewat, "" if cancel else self.name)
			.set(dt.modified, now())
			.set(dt.modified_by, frappe.session.user)
			.where(
				(dt.salary_slip_terlewat == self.name) if cancel
				else (
					dt.name.isin(self.payment_log_terlewat)
					& (IfNull(dt.salary_slip_terlewat, "") == "")
				)
			)
		).run()

	def get_working_days_details(self, lwp=None, for_preview=0):
		super().get_working_days_details(lwp, for_preview)

		self.not_check_out = self._get_not_out_attendance_days()
		self.set_jumlah_hari_periode()

		self.calculate_holidays()
		self.calculate_cuti_allocation()
		emp_doc = frappe.get_cached_doc("Employee", self.employee)
		if emp_doc.custom_kriteria == "Satuan Hasil":
			self.calculate_hari_kegiatan()

	def set_jumlah_hari_periode(self):
		# total hari dalam periode; karyawan yang resign dihitung sampai relieving date
		end_date = getdate(self.end_date)
		relieving_date = frappe.get_cached_value("Employee", self.employee, "relieving_date")
		if relieving_date and getdate(relieving_date) < end_date:
			end_date = getdate(relieving_date)

		self.jumlah_hari_periode = max(date_diff(end_date, self.start_date) + 1, 0)

	def get_payment_days(self, include_holidays_in_total_working_days):
		#custom get payment days untuk pesangon
		if self.tipe_salary == "Pesangon":

			if self.joining_date and self.joining_date > getdate(self.end_date):
				return 0

			payment_days = date_diff(self.actual_end_date, self.actual_start_date) + 1

			if not cint(include_holidays_in_total_working_days):
				holidays = self.get_holidays_for_employee(
					self.actual_start_date,
					self.actual_end_date
				)
				payment_days -= len(holidays)

			return payment_days

		# selain Pesangon pakai logic asli
		return super().get_payment_days(include_holidays_in_total_working_days)

	def calculate_hari_kegiatan(self):
		unique_dates = set()
		
		bkm_configs = [
			{
				'parent_doctype': 'Buku Kerja Mandor Traksi',
				'detail_doctype': 'Detail BKM Hasil Kerja Traksi'
			},
			{
				'parent_doctype': 'Buku Kerja Mandor Perawatan',
				'detail_doctype': 'Detail BKM Hasil Kerja Perawatan'
			},
			{
				'parent_doctype': 'Buku Kerja Mandor Panen',
				'detail_doctype': 'Detail BKM Hasil Kerja Panen'
			}
		]
		
		for config in bkm_configs:
			detail_table = frappe.qb.DocType(config['detail_doctype'])
			parent_table = frappe.qb.DocType(config['parent_doctype'])
			
			query = (
				frappe.qb.from_(detail_table)
				.inner_join(parent_table)
				.on(detail_table.parent == parent_table.name)
				.select(parent_table.posting_date)
				.where(
					(detail_table.employee == self.employee)
					& (parent_table.posting_date.between(self.start_date, self.end_date))
					& (parent_table.docstatus == 1)  # Only submitted documents
				)
			)
			
			results = query.run()
			
			for row in results:
				if row[0] not in unique_dates:  
					unique_dates.add(row[0])
		
		self.hari_kegiatan = len(unique_dates)
	
	def calculate_cuti_allocation(self):
		self.total_attendance_cuti = self._get_cuti_attendance_days()
		if self.total_attendance_cuti == 0:
			self.total_cuti_dalam_alokasi = 0
			self.total_cuti_diluar_alokasi = 0
			return

		leave_allocation = self._get_cuti_allocation()
		if not leave_allocation:
			self.total_cuti_dalam_alokasi = 0
			self.total_cuti_diluar_alokasi = self.total_attendance_cuti
			return
		
		cuti_used_before = self._get_cuti_used_before_period(
			leave_allocation.get('from_date'),
			leave_allocation.get('to_date')
		)
		
		total_allocation = leave_allocation.get('total_leaves_allocated', 0)
		
		remaining_allocation = total_allocation - cuti_used_before
		
		if remaining_allocation >= self.total_attendance_cuti:
			self.total_cuti_dalam_alokasi = self.total_attendance_cuti
			self.total_cuti_diluar_alokasi = 0
		elif remaining_allocation > 0:
			self.total_cuti_dalam_alokasi = remaining_allocation
			self.total_cuti_diluar_alokasi = self.total_attendance_cuti - remaining_allocation
		else:
			self.total_cuti_dalam_alokasi = 0
			self.total_cuti_diluar_alokasi = self.total_attendance_cuti

	def _get_cuti_attendance_days(self) -> float:
		Attendance = frappe.qb.DocType("Attendance")
		query = (
			frappe.qb.from_(Attendance)
			.select(Count("*"))
			.where(
				(Attendance.attendance_date.between(self.actual_start_date, self.actual_end_date))
				& (Attendance.employee == self.employee)
				& (Attendance.docstatus == 1)
				& (Attendance.leave_type.isin(leave_type_berkode(KODE_CUTI)))
			)
		)
		
		return query.run()[0][0] or 0

	def _get_cuti_allocation(self) -> dict:
		LeaveAllocation = frappe.qb.DocType("Leave Allocation")
		query = (
			frappe.qb.from_(LeaveAllocation)
			.select(
				LeaveAllocation.name,
				LeaveAllocation.from_date,
				LeaveAllocation.to_date,
				LeaveAllocation.total_leaves_allocated
			)
			.where(
				(LeaveAllocation.employee == self.employee)
				& (LeaveAllocation.leave_type.isin(leave_type_berkode(KODE_CUTI)))
				& (LeaveAllocation.from_date <= self.end_date)
				& (LeaveAllocation.to_date >= self.start_date)
				& (LeaveAllocation.docstatus == 1)
			)
			.orderby(LeaveAllocation.from_date, order=frappe.qb.desc)
			.limit(1)
		)
		
		result = query.run(as_dict=True)
		return result[0] if result else None

	def _get_cuti_used_before_period(self, allocation_from_date, allocation_to_date) -> float:
		Attendance = frappe.qb.DocType("Attendance")
		query = (
			frappe.qb.from_(Attendance)
			.select(Count("*"))
			.where(
				(Attendance.attendance_date >= allocation_from_date)
				& (Attendance.attendance_date < self.start_date)
				& (Attendance.employee == self.employee)
				& (Attendance.docstatus == 1)
				& (Attendance.leave_type.isin(leave_type_berkode(KODE_CUTI)))
			)
		)
		
		return query.run()[0][0] or 0


	def calculate_holidays(self):
		from calendar import monthrange
		list_status_code_lwp = self.get_status_code_lwp()
		list_attendance = self._get_attendance_days(list_status_code_lwp)
		holidays = self.get_holidays_for_employee(self.actual_start_date, self.actual_end_date)

		self.holiday_days = 0
		self.total_kerja_di_hari_libur = 0
		hari_leave = 0
		week_start = week_end = None
		actual_start, actual_end = getdate(self.actual_start_date), getdate(self.actual_end_date)

		apakah_karyawan_tetap = 0 
		emp_doc = frappe.get_cached_doc("Employee", self.employee)
		self.employment_type = frappe.get_cached_doc("Employee", self.employee).employment_type
		if frappe.get_cached_doc("Employee", self.employee).employment_type == 'KARYAWAN TETAP':
			apakah_karyawan_tetap = 1

		self.total_attendance_present = self._get_present_attendance_days()
		self.total_calendar_days = frappe.utils.date_diff(self.end_date, self.start_date) + 1
		self.total_attendance_7th_day_off = (
			self._get_7th_day_off_attendance_days() if emp_doc.designation == "NS30" else 0
		)
		self.total_hari_dinas = self._get_dinas_days()

		end_date = getdate(self.actual_end_date)
		last_day_of_month = monthrange(end_date.year, end_date.month)[1]
		is_last_sunday_of_month = (
			end_date.day == last_day_of_month and 
			end_date.weekday() == 6  # Sunday = 6
		)

		for row in list_attendance:
			current_date = row
			# jika terdapat attendance di hari tersebut
			if status_code := list_attendance.get(current_date):
				att_exist = True
				# jika status code termasuk dalam lwp maka tambahkan sebagai hari libur
				if status_code in list_status_code_lwp:
					if status_code == "C":
						if apakah_karyawan_tetap == 1:
							self.holiday_days += 1
					else:
						self.holiday_days +=1



		if emp_doc.grade != "STAF":			
			for h in holidays:
				# jika tidak terdapat tanggal akhir atau 
				# holidays sudah tidak masuk dalam minggu terpilih
				if not week_end or h > week_end:
					# cek agar waktu mulai dan berakhir tidam melampaui bulan ini
					week_start = max(get_first_day_of_week(h), actual_start)
					
					week_end = min(get_last_day_of_week(h), actual_end)
				else:
					# skip krn holidays sudah di hitung untuk minggu ini
					continue
				
				current_week_holiday = 0
				att_exist = False
				allWeekOff = True 
				# cek tanggal pada minggu ini 
				# ada berapa holidays dan 
				# apakah ada att atau minggu libur
				current_date = week_start
				hari_libur = 0
				while current_date <= week_end:
					if current_date not in holidays:
						allWeekOff = False
					else:
						current_week_holiday += 1
					
					current_date = add_days(current_date, 1)
					if status_code := list_attendance.get(current_date):
						att_exist = True
				
				# jika seluruh hari dalam satu minggu libur 
				# atau terdapat attendance tambahkan holidays
				if allWeekOff:
					if emp_doc.designation != "NS30":
						self.holiday_days += current_week_holiday
						hari_leave += current_week_holiday
				elif att_exist :
					# untuk hari biasa yang membuat minggu kemarinnya menjadi holiday list
					if emp_doc.designation != "NS30":
						self.holiday_days += 1
						hari_leave += 1
		# else:

		self.total_attendance_present_non_libur = self.total_attendance_present
		jumlah_libur_dari_holiday_list = 0
		holiday_doc = frappe.get_doc("Holiday List", emp_doc.holiday_list)
		for satu_holiday in holiday_doc.holidays:
			for h in holidays:
				if satu_holiday.weekly_off == 0 and satu_holiday.holiday_date == h:
					jumlah_libur_dari_holiday_list += 1

					if status_code := list_attendance.get(satu_holiday.holiday_date):
						if status_code == "H":
							self.total_kerja_di_hari_libur += 1
							self.total_attendance_present_non_libur -= 1
				elif satu_holiday.holiday_date == h:
					if status_code := list_attendance.get(satu_holiday.holiday_date):
						if status_code == "H":
							self.total_kerja_di_hari_libur += 1
							self.total_attendance_present_non_libur -= 1

		self.holiday_days += jumlah_libur_dari_holiday_list
				
		date_of_joining = emp_doc.date_of_joining
		
		if emp_doc.grade == "STAF":
			days_before_joining = days_diff(date_of_joining, self.start_date) + 1 # 8
			original_days = days_diff(self.end_date, self.start_date) + 1 # 31
			total_working_days = original_days
			# print(total_working_days)
			total_sabtu_minggu = 0

			if getdate(self.start_date) <= getdate(date_of_joining) <= getdate(self.end_date):
				total_working_days = days_diff(self.end_date, date_of_joining) + 1 
				current_date = date_of_joining
			else:
				current_date = self.start_date
			
			while getdate(current_date) <= getdate(self.end_date):
				if current_date.weekday() == 5:
					total_sabtu_minggu += 1
				elif current_date.weekday() == 6:
					total_sabtu_minggu += 1
				
				current_date += timedelta(days=1)
			
			self.total_working_days = original_days
			self.payment_days = total_working_days
		else:
			# self.payment_days = self.total_working_days - self.absent_days
			self.payment_days = self.total_attendance_present
			# Staff up tetap dibayar saat perjalanan dinas (Attendance On Leave PD).
			# Cabang grade "STAF" di atas tidak pernah kena karena grade di master
			# bernama STAFF/SUPERVISOR/MANAGER/..., jadi staff up ikut cabang ini.
			if emp_doc.grade and emp_doc.grade != "NON STAFF":
				self.payment_days += self.total_hari_dinas
		

	def _get_not_out_attendance_days(self) -> float:
		Attendance = frappe.qb.DocType("Attendance")
		query = (
			frappe.qb.from_(Attendance)
			.select(Count("*"))
			.where(
				(Attendance.attendance_date.between(self.actual_start_date, self.actual_end_date))
				& (Attendance.employee == self.employee)
				& (Attendance.docstatus == 1)
				& (Attendance.status == "Present")
				& (Attendance.out_time.isnull())
			)
		)

		return query.run()[0][0]

	def _get_present_attendance_days(self) -> float:
		Attendance = frappe.qb.DocType("Attendance")
		query = (
			frappe.qb.from_(Attendance)
			.select(Count("*"))
			.where(
				(Attendance.attendance_date.between(self.actual_start_date, self.actual_end_date))
				& (Attendance.employee == self.employee)
				& (Attendance.docstatus == 1)
				& (Attendance.status == "Present")
			)
		)
		# print(query.run()[0][0])
		return query.run()[0][0]

	def _get_7th_day_off_attendance_days(self) -> float:
		from frappe.query_builder.functions import Count

		Attendance = frappe.qb.DocType("Attendance")
		query = (
			frappe.qb.from_(Attendance)
			.select(Count("*"))
			.where(
				(Attendance.attendance_date.between(self.actual_start_date, self.actual_end_date))
				& (Attendance.employee == self.employee)
				& (Attendance.docstatus == 1)
				& (
					(Attendance.status.isin(["7th Day Off", "OFF Hari Ke 7"]))
					| (Attendance.leave_type.isin(leave_type_berkode(KODE_OFF_HARI_KE_7)))
				)
			)
		)

		return query.run()[0][0]

	def _get_dinas_days(self) -> float:
		# Jumlah hari, bukan jumlah Travel Request: submit Travel Request membuat
		# Attendance PD per hari, dan PD juga bisa diinput langsung sebagai
		# Attendance tanpa Travel Request.
		# Dikenali dari kode PD (status_code Leave Type, atau Attendance kalau
		# leave type kosong), bukan nama Leave Type, supaya tidak bergantung pada
		# penulisan nama. Present dikecualikan karena sudah masuk hari hadir.
		Attendance = frappe.qb.DocType("Attendance")
		LeaveType = frappe.qb.DocType("Leave Type")
		query = (
			frappe.qb.from_(Attendance)
			.left_join(LeaveType)
			.on(Attendance.leave_type == LeaveType.name)
			.select(Count("*"))
			.where(
				(Attendance.attendance_date.between(self.actual_start_date, self.actual_end_date))
				& (Attendance.employee == self.employee)
				& (Attendance.docstatus == 1)
				& (Attendance.status != "Present")
				& (IfNull(LeaveType.status_code, Attendance.status_code) == KODE_PERJALANAN_DINAS)
			)
		)

		return query.run()[0][0]
	

	def _get_attendance_days(self, list_lwp) -> dict:
		"""Get attendance days with status codes from Leave Type"""
		Attendance = frappe.qb.DocType("Attendance")
		LeaveType = frappe.qb.DocType("Leave Type")
		
		query = (
			frappe.qb.from_(Attendance)
			.left_join(LeaveType)
			.on(Attendance.leave_type == LeaveType.name)
			.select(
				Attendance.attendance_date, 
				IfNull(LeaveType.status_code, Attendance.status_code)
			)
			.where(
				(Attendance.attendance_date.between(self.start_date, self.actual_end_date))
				& (Attendance.employee == self.employee)
				& (Attendance.docstatus == 1)
				& ((Attendance.status.isin(["Present","7th Day Off"])) | (IfNull(LeaveType.status_code, Attendance.status_code).isin(list_lwp))
			))
		)

		query = query.run()
		
		return {row[0]: row[1] for row in query}

	def get_status_code_lwp(self) -> list:
			
		def _get_leave_code_map():
			leave_type = frappe.qb.DocType("Leave Type")
			query = (
				frappe.qb.from_(leave_type)
				.select(leave_type.status_code)
				.where(
					(leave_type.is_lwp == 0)
				)
			).run()

			return [row[0] for row in query]

		return frappe.cache().get_value(LEAVE_CODE_MAP, _get_leave_code_map)
	
	def calculate_net_pay(self, skip_tax_breakup_computation: bool = False):
		
		# agar payment log selalu generate ulang
		self.payment_log_list = []
		self.payment_log_terlewat = []
		self.loan_repayment_list = []
		
		def set_gross_pay_and_base_gross_pay():
			self.gross_pay = self.get_component_totals("earnings", depends_on_payment_days=1)
			self.base_gross_pay = flt(
				flt(self.gross_pay) * flt(self.exchange_rate), self.precision("base_gross_pay")
			)

		if not getattr(self, "_employee_payment_log", None):
			self.set_employee_payment_doc()

		# tambahan untuk tutup buku. krn tidak terhubung dengan apapun
		self.set_addons_premi()
		self.set_harvest_incentive()

		# # hapus component against terlebih dahulu untuk d create ulang
		self.remove_flexibel_payment()
		self.calculate_employee_payment()


		# print(frappe.as_json(self.deductions))


		if self.salary_structure:
			self.calculate_component_amounts("earnings")

		# get remaining numbers of sub-period (period for which one salary is processed)
		if self.payroll_period:
			self.remaining_sub_periods = get_period_factor(
				self.employee,
				self.start_date,
				self.end_date,
				self.payroll_frequency,
				self.payroll_period,
				joining_date=self.joining_date,
				relieving_date=self.relieving_date,
			)[1]

		set_gross_pay_and_base_gross_pay()

		if self.salary_structure:
			self.calculate_component_amounts("deductions")

		set_loan_repayment(self)

		# BPJS
		# self.calculate_bpjs_component()
		# BPJS

		self.calculate_subsidy_loan()
		
		self.set_precision_for_component_amounts()
		self.set_net_pay()
		if not skip_tax_breakup_computation:
			self.compute_income_tax_breakup()

		
		# pprint.pprint([row.amount for row in self.earnings])
		# pprint.pprint([row.amount for row in self.deductions])
	
		# print("ini net {}".format(self.net_pay))

	def set_net_pay(self):
		self.total_deduction = self.get_component_totals("deductions")
		self.base_total_deduction = flt(
			flt(self.total_deduction) * flt(self.exchange_rate), self.precision("base_total_deduction")
		)

		gross_pay = 0

		# ngitung lagi gross pay karena bpjs nda boleh include
		for row in self.earnings:
			check_net_pay = frappe.get_doc("Salary Component", row.salary_component).not_include_net_pay
			if check_net_pay == 0:
				gross_pay += row.amount

		# self.net_pay = flt(self.gross_pay) - (
		# 	flt(self.total_deduction) + flt(self.get("total_loan_repayment"))
		# )

		self.net_pay = flt(gross_pay) - (
			flt(self.total_deduction) + flt(self.get("total_loan_repayment"))
		)

		self.rounded_total = rounded(self.net_pay)
		self.base_net_pay = flt(flt(self.net_pay) * flt(self.exchange_rate), self.precision("base_net_pay"))
		self.base_rounded_total = flt(rounded(self.base_net_pay), self.precision("base_net_pay"))
		if self.hour_rate:
			self.base_hour_rate = flt(
				flt(self.hour_rate) * flt(self.exchange_rate), self.precision("base_hour_rate")
			)
		# print("INI HARUSNYA")
		# print(self.net_pay)
		self.set_net_total_in_words()

	def set_salary_structure_doc(self) -> None:
		self._salary_structure_doc = frappe.get_cached_doc("Salary Structure", self.salary_structure)
		# sanitize condition and formula fields
		for table in ("earnings", "deductions"):
			for row in self._salary_structure_doc.get(table):
				row.condition = sanitize_expression(row.condition)
				row.formula = sanitize_expression(row.formula)

	@frappe.whitelist()
	def set_totals(self):
		self.gross_pay = 0.0
		if self.salary_slip_based_on_timesheet == 1:
			self.calculate_total_for_salary_slip_based_on_timesheet()
		else:
			self.total_deduction = 0.0
			if hasattr(self, "earnings"):
				for earning in self.earnings:
					self.gross_pay += flt(earning.amount, earning.precision("amount"))
			if hasattr(self, "deductions"):
				for deduction in self.deductions:
					self.total_deduction += flt(deduction.amount, deduction.precision("amount"))

			gross_pay = 0
			# ngitung lagi gross pay karena bpjs nda boleh include
			for row in self.earnings:
				check_net_pay = frappe.get_doc("Salary Component", row.salary_component).not_include_net_pay
				if check_net_pay == 0:
					gross_pay += row.amount

			# self.net_pay = (
			# 	flt(self.gross_pay) - flt(self.total_deduction) - flt(self.get("total_loan_repayment"))
			# )
			self.net_pay = (
				flt(gross_pay) - flt(self.total_deduction) - flt(self.get("total_loan_repayment"))
			)
		self.set_base_totals()

	def calculate_bpjs_component(self):	

		if not getattr(self, "_salary_structure_doc", None):
			self.set_salary_structure_doc()

		DaftarBPJS = frappe.qb.DocType("Daftar BPJS")
		SetUpBPJSPT = frappe.qb.DocType("Set Up BPJS PT")
		SetUpBPJSDetailTable = frappe.qb.DocType("Set Up BPJS Detail Table")
		SetUpBPJSPTTable = frappe.qb.DocType("Set Up BPJS PT Table")

		query = (
			frappe.qb.from_(DaftarBPJS)
			.inner_join(SetUpBPJSPT)
			.on(DaftarBPJS.set_up_bpjs == SetUpBPJSPT.name)
			.inner_join(SetUpBPJSDetailTable)
			.on(SetUpBPJSDetailTable.parent == DaftarBPJS.name)
			.inner_join(SetUpBPJSPTTable)
			.on(SetUpBPJSPTTable.parent == SetUpBPJSPT.name and SetUpBPJSPTTable.nama_program == SetUpBPJSDetailTable.program)
			.select(
				SetUpBPJSDetailTable.program, 
				SetUpBPJSPTTable.salary_component_karyawan, 
				SetUpBPJSPTTable.salary_component_perusahaan,
				SetUpBPJSDetailTable.beban_karyawan,
				SetUpBPJSDetailTable.beban_perusahaan
			)
			.where(
				(DaftarBPJS.start_periode.between(self.actual_start_date, self.actual_end_date))
				& (DaftarBPJS.end_periode.between(self.actual_start_date, self.actual_end_date))
				& (DaftarBPJS.docstatus == 1)
				& (SetUpBPJSDetailTable.employee == self.employee)
			)
		)
		query = query.run()

		for row in query:
			if row:
				if abs(row[3]):
					self.add_component_custom(
						row[1], 
						"earnings", 
						abs(row[3])
					)
				if abs(row[4]):
					self.add_component_custom(
						row[2], 
						"earnings", 
						abs(row[4])
					)
			
	def set_employee_payment_doc(self) -> None:
		# get structur first
		if not getattr(self, "_salary_structure_doc", None):
			self.set_salary_structure_doc()

		epl = frappe.qb.DocType("Employee Payment Log")
		emp_pl = (
			frappe.qb.from_(epl)
			.select(
				epl.name, epl.account, epl.salary_component,
				epl.type, epl.against_salary_component, epl.amount, epl.status,
				epl.component_type
			)
			.where(
				(epl.employee == self.employee)
				& (epl.company == self.company)
				& (
					epl.payroll_date.between(self.start_date, self.end_date)
					# log yang terlewat slip periode sebelumnya ikut ke slip ini
					| (
						(epl.payroll_date < self.start_date)
						& (IfNull(epl.salary_slip_terlewat, "") != "")
					)
				)
				& (epl.is_paid != 1)
			)
			.for_update()
		).run(as_dict=1)
		
		self._employee_payment = {}
		self._against_employee_payment = {}
		self._potongan_bpjs_perusahaan = {}
		# print(str(emp_pl))
		for pl in emp_pl:
			# Pending = upah BKM Panen yang BJR-nya belum datang, nilainya masih 0.
			# Dilewati, bukan ditolak: satu log tanpa timbangan tidak boleh
			# menahan gaji seluruh karyawan. Log-nya tetap is_paid 0 karena tidak
			# masuk payment_log_list, lalu ditandai salary_slip_terlewat waktu
			# slipnya disubmit. Penanda itu yang membawanya ke slip bulan
			# berikutnya, sampai BJR-nya datang dan ia terbayar.
			if pl.status == "Pending":
				self.payment_log_terlewat.append(pl.name)
				continue

			# throw jika status payment log belum approved (document belum fix)
			if pl.status != "Approved":
				frappe.throw("There are still Payment Logs for Employee {} that have not been Approved".format(self.employee))

			# set key berdasarkan component dan nama table
			key = (pl.salary_component, scrub(f"{pl.type}s"))
			self._employee_payment.setdefault(key, {
				"account": {},
				"amount": 0,
			})

			if pl.account:
				self._employee_payment[key]["account"].setdefault(pl.account, 0)                    
				self._employee_payment[key]["account"][pl.account] += pl.amount

			self._employee_payment[key]["amount"] += pl.amount

			if pl.against_salary_component:
				key_against = pl.against_salary_component
				self._against_employee_payment.setdefault(key_against, 0)
				self._against_employee_payment[key_against] += (
					pl.amount if pl.type == "deductions" else -pl.amount
				)

			if pl.component_type == BPJS_PERUSAHAAN:
				self._potongan_bpjs_perusahaan.setdefault(pl.salary_component, 0)
				self._potongan_bpjs_perusahaan[pl.salary_component] += pl.amount

			self.payment_log_list.append(pl.name)

	def set_addons_premi(self):
		if getdate(self.end_date) != getdate(self.actual_end_date):
			return

		designation = frappe.get_cached_doc("Designation", self.designation)

		# Filter baris Tutup Buku yang sesuai dengan company dan unit
		list_premi = [
			p for p in designation.premi
			if p.premi_type == "Tutup Buku"
			and (not p.company or p.company == self.company)
			and (not p.unit or p.unit == self.unit)
		]

		# Prioritas: Company + Unit > Company > Unit > Default
		if any(p.company and p.unit for p in list_premi):
			list_premi = [
				p for p in list_premi
				if p.company and p.unit
			]
		elif any(p.company for p in list_premi):
			list_premi = [
				p for p in list_premi
				if p.company
			]
		elif any(p.unit for p in list_premi):
			list_premi = [
				p for p in list_premi
				if p.unit
			]

		for premi in list_premi:
			salary_component = (
				premi.salary_component
				or get_premi_attendance_settings(premi.premi_type)
				or designation.salary_component
			)

			key = (salary_component, "earnings")
			self._employee_payment.setdefault(key, {
				"account": {},
				"amount": 0,
			})

			self._employee_payment[key]["amount"] += premi.amount or 0
	
	def set_harvest_incentive(self):
		from sth.plantation import get_plantation_settings

		plant_settings = get_plantation_settings()
		
		# check jumlah qty panen di tanggal terpilih
		detail_table = frappe.qb.DocType('Detail BKM Hasil Kerja Panen')
		parent_table = frappe.qb.DocType('Buku Kerja Mandor Panen')
		
		# check absensi bkm panen jika terdapat aturan incentive absent
		absent = plant_settings.get_incentive_absent()
		if absent.unit:
			self.absent_harvest_incentive(absent.unit, absent.salary_component, detail_table, parent_table)

		# check output bkm panen jika terdapat aturan incentive output
		output = plant_settings.get_incentive_output()
		if output.unit:
			self.output_harvest_incentive(output.unit, output.salary_component, detail_table, parent_table)
	
	def absent_harvest_incentive(self, unit_absent, salary_component, detail_table, parent_table):
		query = (
			frappe.qb.from_(detail_table)
			.inner_join(parent_table)
			.on(detail_table.parent == parent_table.name)
			.select(parent_table.unit)
			.where(
				(detail_table.employee == self.employee)
				& (parent_table.posting_date.between(self.start_date, self.end_date))
				& (parent_table.unit.isin(list(unit_absent.keys())))
				& (parent_table.docstatus == 1)  # Only submitted documents
			)
			.groupby(parent_table.unit, parent_table.posting_date)
		)
		
		harvested_unit = query.run()
		# skip jika pegawai tidak memiliki panen
		if not harvested_unit:
			return
		
		# dapatkan jumlah hari kerja setelah di kurangi hari libur
		payment_days = date_diff(self.actual_end_date, self.actual_start_date) + 1
		holidays = self.get_holidays_for_employee(self.actual_start_date, self.actual_end_date)
		payment_days -= len(holidays)

		unit_hk = Counter(unit[0] for unit in harvested_unit)
		incentive_value = 0

		# cari criteria sesuai unit
		for unit, criteria in unit_absent.items():
			absent = unit_hk.get(unit)
			if not absent:
				continue

			# soting_criteria berdasarkan max absent terkecil terlebih dahulu
			criteria.sort(key=lambda x: x["max_absent"])
			# check apah qty di tanggal terpilih telah memenuhi berat minimum
			for d in criteria:
				if absent < (payment_days - d["max_absent"]):
					continue

				incentive_value += d["value"]
				break

		# jika ada nilai insentif masukkan dalam pendapatan
		if not incentive_value:
			return

		if not salary_component:
			frappe.throw("Please set Salary Component for Incentive Absent first")

		key = (salary_component, "earnings")
		self._employee_payment.setdefault(key, {
			"account": {},
			"amount": 0,
		})

		self._employee_payment[key]["amount"] += incentive_value

	def output_harvest_incentive(self, unit_output, salary_component, detail_table, parent_table):
		query = (
			frappe.qb.from_(detail_table)
			.inner_join(parent_table)
			.on(detail_table.parent == parent_table.name)
			.select(parent_table.unit, Sum(detail_table.qty))
			.where(
				(detail_table.employee == self.employee)
				& (parent_table.posting_date.between(self.start_date, self.end_date))
				& (parent_table.tipe_panen == "Manual")
				& (parent_table.unit.isin(list(unit_output.keys())))
				& (parent_table.docstatus == 1)  # Only submitted documents
			)
			.groupby(parent_table.unit)
		)
		
		harvested_unit = frappe._dict(query.run())
		
		# skip jika pegawai tidak memiliki panen
		if not harvested_unit:
			return
		
		incentive_value = 0

		# cari criteria sesuai unit
		for unit, output in harvested_unit.items():
			criteria = unit_output.get(unit)
			if not criteria:
				continue
			
			criteria.sort(key=lambda x: x["min_output"], reverse=True)
			# check apah qty di tanggal terpilih telah memenuhi berat minimum
			for d in criteria:
				# print(output, d["min_output"]) 
				if flt(output, 2) < d["min_output"]:
					continue

				incentive_value += d["value"]
				break
		
		# jika ada nilai insentif masukkan dalam pendapatan
		if not incentive_value:
			return

		if not salary_component:
			frappe.throw("Please set Salary Component for Incentive Output first")

		key = (salary_component, "earnings")
		self._employee_payment.setdefault(key, {
			"account": {},
			"amount": 0,
		})

		self._employee_payment[key]["amount"] += incentive_value
		
	def remove_flexibel_payment(self):
		removed_component = []
		for component_type in ["earnings", "deductions"]:
			removed_component.extend(self.get(component_type, {"is_flexibel_payment": 1}))
		
		for d in removed_component:
			self.remove(d)

	def calculate_employee_payment(self):
		for (component, component_type), value in self._employee_payment.items():

			self.add_component_custom(
				component, 
				component_type, 
				abs(value["amount"]),
				{"account_rate": json.dumps(value["account"])}
			)

		for component, total_amount in self._against_employee_payment.items():
			print(self._against_employee_payment)
			component_type = "earnings" if total_amount > 0 else "deductions"
			self.add_component_custom(
				component,
				component_type,
				abs(total_amount)
			)

		self.potong_balik_bpjs_perusahaan()

	def potong_balik_bpjs_perusahaan(self):
		"""BPJS beban perusahaan dipotong balik di deductions dengan komponen yang sama.

		Beban perusahaan dibayar perusahaan ke BPJS, bukan ke karyawan. Di slip
		ia tampil di earnings sebagai beban, lalu di deductions sebesar yang sama
		sebagai yang disetor ke BPJS. Accrual Payroll Entry mendebit akun earning
		komponennya dan mengkredit Akun Potongan-nya (hutang BPJS) - lihat
		sth.accounting_sth.komponen_gaji.

		Baris potongannya ikut mengurangi net pay hanya kalau earning-nya ikut
		menambah net pay, jadi pasangan ini tidak pernah menggeser net pay.
		Komponen yang tidak dicentang "Not Include Net Pay", seperti JKK, selama
		ini masuk net pay karyawan; dengan pasangannya ia keluar lagi.
		"""
		for component, amount in self._potongan_bpjs_perusahaan.items():
			self.add_component_custom(component, "deductions", abs(amount))

			# dipasang di barisnya, bukan lewat add_struck: get_salary_component_data
			# memulangkan dict dari cache, dan mengubahnya menular ke baris earning
			# slip berikutnya yang dibuat di request yang sama
			ikut_net_pay = not cint(
				frappe.get_cached_value("Salary Component", component, "not_include_net_pay")
			)
			for row in self.deductions:
				if row.salary_component == component and not row.additional_salary:
					row.do_not_include_in_total = 0 if ikut_net_pay else 1
					row.exempted_from_income_tax = 0

	def calculate_subsidy_loan(self):
		self.add_repaymant_subsidy()
		if self.get("loans"):
			self.add_loans_monthly_subsidy()

	def add_repaymant_subsidy(self):
		lp = frappe.qb.DocType("Loan Repayment")

		query = (
			frappe.qb.from_(lp)
			.select(lp.name, lp.subsidy_component, lp.against_subsidy_component, lp.amount_paid)
			.where(
				(IfNull(lp.subsidy_component, "") != "")
				&(lp.applicant == self.employee)
				& (lp.company == self.company)
				& (lp.docstatus == 1)
				& (lp.is_paid == 0)
				& (lp.posting_date <= self.end_date)
			)
			.for_update()
		)

		subsidy_list = query.run(as_dict=True)

		subsidy_component, against_component = {}, {}

		for sc in subsidy_list:
			subsidy_component.setdefault(sc.subsidy_component, 0)
			against_component.setdefault(sc.against_subsidy_component, 0)

			subsidy_component[sc.subsidy_component] += sc.amount_paid
			against_component[sc.against_subsidy_component] += sc.amount_paid
			
			self.loan_repayment_list.append(sc.name)

		for component, total_amount in subsidy_component.items():
			self.add_component_custom(component, "earnings", total_amount)

		for component, total_amount in against_component.items():
			self.add_component_custom(component, "deductions", total_amount)
		
	def add_loans_monthly_subsidy(self):
		if self.payroll_frequency != "Monthly":
			return
		
		monthly_subsidy = {}
		for l in self.loans:
			if not l.monthly_subsidy_component:
				continue

			monthly_subsidy.setdefault(l.monthly_subsidy_component, 0)
			diff = month_diff(self.end_date, l.repayment_start_date)
			
			subsidy_amount = frappe.get_value('Monthly Subsidy', 
				{"from_month": ["<=", diff], "to_month": [">=", diff], "parent": l.loan},
				"subsidy_amount"
			) or 0

			monthly_subsidy[l.monthly_subsidy_component] += subsidy_amount
		
		for component, total_amount in monthly_subsidy.items():
			self.add_component_custom(component, "earnings", total_amount)

	def add_component_custom(self, component, component_type, total_amount, add_struck=None):
		struct_row = get_salary_component_data(component)

		if struct_row:
			struct_row.is_flexible_payment = 1

			if add_struck:
				struct_row.update(add_struck)

			self.update_component_row(
				struct_row, 
				flt(total_amount), 
				component_type,
				remove_if_zero_valued=True
			)

	def update_component_row(
		self,
		component_data,
		amount,
		component_type,
		additional_salary=None,
		is_recurring=0,
		data=None,
		default_amount=None,
		remove_if_zero_valued=None,
	):
		component_row = None
		for d in self.get(component_type):
			if d.salary_component != component_data.salary_component:
				continue

			if (not d.additional_salary and (not additional_salary or additional_salary.overwrite)) or (
				additional_salary and additional_salary.name == d.additional_salary
			):
				component_row = d
				break

		if additional_salary and additional_salary.overwrite:
			# Additional Salary with overwrite checked, remove default rows of same component
			self.set(
				component_type,
				[
					d
					for d in self.get(component_type)
					if d.salary_component != component_data.salary_component
					or (d.additional_salary and additional_salary.name != d.additional_salary)
					or d == component_row
				],
			)

		if not component_row:
			if not (amount or default_amount) and remove_if_zero_valued:
				return

			component_row = self.append(component_type)
			for attr in (
				"depends_on_payment_days",
				"salary_component",
				"abbr",
				"do_not_include_in_total",
				"is_tax_applicable",
				"is_flexible_benefit",
				"variable_based_on_taxable_salary",
				"exempted_from_income_tax",
				"is_flexible_payment",
				"against_employee_payment",
			):
				component_row.set(attr, component_data.get(attr))

		if additional_salary:
			if additional_salary.overwrite:
				component_row.additional_amount = flt(
					flt(amount) - flt(component_row.get("default_amount", 0)),
					component_row.precision("additional_amount"),
				)
			else:
				component_row.default_amount = 0
				component_row.additional_amount = amount

			component_row.is_recurring_additional_salary = is_recurring
			component_row.additional_salary = additional_salary.name
			component_row.deduct_full_tax_on_selected_payroll_date = (
				additional_salary.deduct_full_tax_on_selected_payroll_date
			)
		else:
			component_row.default_amount = default_amount or amount
			component_row.additional_amount = 0
			component_row.deduct_full_tax_on_selected_payroll_date = (
				component_data.deduct_full_tax_on_selected_payroll_date
			)

		component_row.amount = amount
		component_row.account_list_rate = component_data.get("account_rate") or "{}"

		self.update_component_amount_based_on_payment_days(component_row, remove_if_zero_valued)

		if data:
			data[component_row.abbr] = component_row.amount
			
	def get_data_for_eval(self):
		"""Returns data for evaluating formula"""
		data, default_data = super().get_data_for_eval()

		company = frappe.get_cached_doc("Company", self.company).as_dict()
		berapa_hari_senin_jumat_tanpa_libur = 0

		filters = { "company": self.company }
		data.natura_rate = default_data.natura_rate = frappe.get_value("Natura Price", {
			**filters, "valid_from": ["<=", self.end_date]}, "harga_beras", order_by="valid_from desc") or 0

		data.natura_multiplier = default_data.natura_multiplier = frappe.get_value("Natura Multiplier", {
			**filters, "pkp": data.pkp_status, "employment_type": data.employment_type }, "multiplier") or 0

		# cek apakah hari ump based on bulan / tidak
		employment_type = frappe.get_cached_doc("Employment Type", data.employment_type, ["hari_ump_ikut_jumlah_hari_1_bulan", "hari_ump"])
		
		emp_doc = frappe.get_cached_doc("Employee", self.employee)
		date_of_joining = emp_doc.date_of_joining
		
		base_total_hari = default_data.total_hari = days_diff(self.end_date, self.start_date) + 1 \
			if employment_type.hari_ump_ikut_jumlah_hari_1_bulan else \
			employment_type.hari_ump
		
		# if getdate(self.start_date) <= getdate(date_of_joining) <= getdate(self.end_date):
		# 	days_before_joining = days_diff(date_of_joining, self.start_date)
		# 	data.total_hari = default_data.total_hari = base_total_hari - days_before_joining
		# else:
		data.total_hari = default_data.total_hari = base_total_hari

	
		current_date = getdate(self.start_date)
		while (current_date) <= getdate(self.end_date):
			if (current_date).weekday() != 5 and (current_date).weekday() != 6:
				berapa_hari_senin_jumat_tanpa_libur += 1
				
			current_date += timedelta(days=1)

		# ubah ump_harian ke gaji pokok dibagi hari
		# print(data.base)
		# print(data.total_hari)
		data.ump_harian = default_data.ump_harian = flt(data.base) / (data.total_hari / 1)

		# data.bpjs_amount = default_data.bpjs_amount = flt(company.ump_bulanan) \
		data.custom_kriteria = default_data.custom_kriteria = emp_doc.custom_kriteria
		data.unit = emp_doc.unit

		data.berapa_hari_senin_jumat_tanpa_libur = default_data.berapa_hari_senin_jumat_tanpa_libur = berapa_hari_senin_jumat_tanpa_libur - self.holiday_days
	
		return data, default_data

	def add_structure_component(self, struct_row, component_type):
		if (
			self.salary_slip_based_on_timesheet
			and struct_row.salary_component == self._salary_structure_doc.salary_component
		):
			return

		amount = self.eval_condition_and_formula(struct_row, self.data)
		if self.gaji_pokok_habis_oleh_hari_kegiatan(struct_row):
			amount = 0

		if struct_row.statistical_component:
			# update statitical component amount in reference data based on payment days
			# since row for statistical component is not added to salary slip

			self.default_data[struct_row.abbr] = flt(amount)
			if struct_row.depends_on_payment_days:
				payment_days_amount = (
					flt(amount) * flt(self.payment_days) / cint(self.total_working_days)
					if self.total_working_days
					else 0
				)
				self.data[struct_row.abbr] = flt(payment_days_amount, struct_row.precision("amount"))

		else:
			# default behavior, the system does not add if component amount is zero
			# if remove_if_zero_valued is unchecked, then ask system to add component row
			remove_if_zero_valued = frappe.get_cached_value(
				"Salary Component", struct_row.salary_component, "remove_if_zero_valued"
			)

			default_amount = 0

			if (
				amount
				or (struct_row.amount_based_on_formula and amount is not None)
				or (not remove_if_zero_valued and amount is not None and not self.data[struct_row.abbr])
			):
				default_amount = self.eval_condition_and_formula(struct_row, self.default_data)
				if self.gaji_pokok_habis_oleh_hari_kegiatan(struct_row):
					default_amount = 0

				amount = round(amount,-1)
				self.update_component_row(
					struct_row,
					amount,
					component_type,
					data=self.data,
					default_amount=default_amount,
					remove_if_zero_valued=remove_if_zero_valued,
				)

	def gaji_pokok_habis_oleh_hari_kegiatan(self, struct_row):
		# Gaji Pokok Satuan Hasil = ump_harian * (total_attendance_present_non_libur
		# - hari_kegiatan - ...). hari_kegiatan menghitung semua tanggal BKM, termasuk
		# yang jatuh di hari libur, sedangkan hadir non libur tidak, jadi
		# hari_kegiatan bisa melampauinya dan Gaji Pokoknya minus. Kalau begitu
		# Gaji Pokoknya 0. Yang dikenai cuma rumus berbasis base (langsung atau lewat
		# ump_harian) yang mengurangkan hari_kegiatan; HKnE tetap dibayar.
		if flt(self.get("hari_kegiatan")) <= flt(self.get("total_attendance_present_non_libur")):
			return False

		formula = struct_row.formula or ""
		return bool(
			struct_row.amount_based_on_formula
			and re.search(r"\bhari_kegiatan\b", formula)
			and re.search(r"\b(base|ump_harian)\b", formula)
		)

@frappe.whitelist()
def debug():
	doc = frappe.get_doc("Salary Slip","Sal Slip/1509090411870002/00002")
	doc.deductions=[]
	doc.validate()

# @frappe.whitelist()
# def make_payment_entry(source_name, target_doc=None):
# 	def set_missing_values(source, target):
# 		payroll_entry = frappe.db.get_value(
# 			"Salary Slip",
# 			source_name,
# 			"payroll_entry"
# 		)
		
# 		if payroll_entry:
# 			payroll_payable_account = frappe.db.get_value(
# 				"Payroll Entry",
# 				payroll_entry,
# 				"payroll_payable_account"
# 			)
# 			payment_account = frappe.db.get_value(
# 				"Payroll Entry",
# 				payroll_entry,
# 				"payment_account"
# 			)
# 			target.paid_to = payroll_payable_account

# 			target.paid_from = payment_account
# 		else:
# 			# Fallback to default payroll payable account from company
# 			company = frappe.db.get_value("Salary Slip", source_name, "company")
# 			default_payroll_payable_account = frappe.db.get_value(
# 				"Company",
# 				company,
# 				"default_payroll_payable_account"
# 			)
# 			target.paid_to = default_payroll_payable_account
		
# 		target.payment_type = "Internal Transfer"
# 		target.source_exchange_rate = 1
# 		target.paid_amount = source.net_pay
# 		target.received_amount = source.net_pay
# 		target.reference_no = source.name
# 		target.reference_date = source.posting_date
# 		target.paid_from_account_currency = "IDR"
# 		target.paid_to_account_currency = "IDR"

# 		target.append("payment_voucher_salary_slip", {
# 			"salary_slip": source.name,
# 			"employee": source.employee,
# 			"employee_name": source.employee_name,
# 			"net_pay": source.net_pay
# 		})
	
# 	doclist = get_mapped_doc(
# 		"Salary Slip",
# 		source_name,
# 		{
# 			"Salary Slip": {
# 				"doctype": "Payment Entry",
# 				"field_map": {
# 					"name": "reference_no",
# 					"posting_date": "posting_date",
# 					"company": "company",
# 					"net_pay": "paid_amount"
# 				},
# 			}
# 		},
# 		target_doc,
# 		set_missing_values,
# 	)

# 	doclist.tipe_transfer = "Salary Slip"
	
# 	return doclist

@frappe.whitelist()
def make_payment_entry(source_name, target_doc=None):
	def set_missing_values(source, target):
		payroll_entry = frappe.db.get_value(
			"Salary Slip",
			source_name,
			"payroll_entry"
		)
		
		if payroll_entry:
			payroll_payable_account = frappe.db.get_value(
				"Payroll Entry",
				payroll_entry,
				"payroll_payable_account"
			)
			target.paid_to = payroll_payable_account
		else:
			company = frappe.db.get_value("Salary Slip", source_name, "company")
			default_payroll_payable_account = frappe.db.get_value(
				"Company",
				company,
				"default_payroll_payable_account"
			)
			target.paid_to = default_payroll_payable_account

		unit = frappe.db.get_value("Salary Slip", source_name, "unit")
		if unit:
			bank_account = frappe.db.get_value("Unit", unit, "bank_account")
			target.paid_from = bank_account
		else:
			target.paid_from = None  

		target.payment_type = "Internal Transfer"
		target.source_exchange_rate = 1
		target.paid_amount = source.net_pay
		target.received_amount = source.net_pay
		target.reference_no = source.name
		target.reference_date = source.posting_date
		target.paid_from_account_currency = "IDR"
		target.paid_to_account_currency = "IDR"

		target.append("payment_voucher_salary_slip", {
			"salary_slip": source.name,
			"employee": source.employee,
			"employee_name": source.employee_name,
			"net_pay": source.net_pay
		})
	
	doclist = get_mapped_doc(
		"Salary Slip",
		source_name,
		{
			"Salary Slip": {
				"doctype": "Payment Entry",
				"field_map": {
					"name": "reference_no",
					"posting_date": "posting_date",
					"company": "company",
					"net_pay": "paid_amount"
				},
			}
		},
		target_doc,
		set_missing_values,
	)

	doclist.tipe_transfer = "Salary Slip"
	
	return doclist

def test():
	doc = frappe.get_doc("Salary Slip", "Sal Slip/HR-EMP-00061/00004")
	doc.validate()
