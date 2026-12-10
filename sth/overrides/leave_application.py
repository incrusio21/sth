import frappe
from hrms.hr.doctype.leave_application.leave_application import LeaveApplication, get_leave_allocation_records, get_allocation_expiry_for_cf_leaves, get_leaves_for_period, get_remaining_leaves, get_leave_allocation_records, get_leaves_pending_approval_for_period, get_leave_approver, get_leave_balance_on
from datetime import date

from sth.hr_customize.kode_leave_type import KODE_CUTI, berkode
import datetime
from frappe.utils import (
	add_days,
	cint,
	cstr,
	date_diff,
	flt,
	formatdate,
	get_fullname,
	get_link_to_form,
	getdate,
	nowdate,
)


KRITERIA_WAJIB_LAMPIRAN = "Wajib Lampiran"
KRITERIA_TANPA_LAMPIRAN = "Tanpa Lampiran"


class LeaveApplication(LeaveApplication):
	def onload(self):
		# frappe.throw(str(frappe.session))
		pass

	def document_kriteria(self):
		"""Criteria Type Kriteria Dokumen Finance yang dipakai tab Upload File.

		Mengikuti centang Wajib Lampiran di Leave Type, bukan nama Leave Type,
		supaya tetap jalan walau Leave Type-nya di-rename.
		"""
		if self.leave_type and frappe.db.get_value("Leave Type", self.leave_type, "wajib_lampiran"):
			return KRITERIA_WAJIB_LAMPIRAN

		return KRITERIA_TANPA_LAMPIRAN

	def on_update(self):
		super().on_update()
		sinkron_kriteria_upload(self)

	def validate_dates_across_allocation(self):
		# Tipe Tanpa Allocation memang tidak punya Leave Allocation, jadi tidak
		# ada periode alokasi yang perlu dicocokkan.
		if is_tanpa_allocation(self.leave_type):
			return

		super().validate_dates_across_allocation()

	def validate_balance_leaves(self):
		if not is_tanpa_allocation(self.leave_type):
			return super().validate_balance_leaves()

		# Sama dengan HRMS minus cek saldo: total hari tetap dihitung, dan
		# pengajuan yang seluruhnya jatuh di hari libur tetap ditolak.
		if not (self.from_date and self.to_date):
			return

		from hrms.hr.doctype.leave_application.leave_application import get_number_of_leave_days

		self.total_leave_days = get_number_of_leave_days(
			self.employee,
			self.leave_type,
			self.from_date,
			self.to_date,
			self.half_day,
			self.half_day_date,
		)

		if self.total_leave_days <= 0:
			frappe.throw(
				frappe._(
					"The day(s) on which you are applying for leave are holidays. You need not apply for leave."
				)
			)


def kriteria_master(doctype, criteria_type):
	"""Baris Kriteria Dokumen Finance untuk doctype + Criteria Type, urut idx."""
	parent = frappe.db.get_value(
		"Kriteria Dokumen Finance", {"dokumen_finance": doctype, "criteria_type": criteria_type}, "name"
	)
	if not parent:
		return []

	fields = ["rincian_dokumen_finance", "mandatory"]
	if frappe.get_meta("Kriteria Satuan Dokumen Finance").has_field("mandatory_condition"):
		fields.append("mandatory_condition")

	return frappe.get_all(
		"Kriteria Satuan Dokumen Finance",
		filters={"parent": parent, "parenttype": "Kriteria Dokumen Finance"},
		fields=fields,
		order_by="idx",
	)


def sinkron_kriteria_upload(doc):
	"""Samakan daftar berkas Kriteria Upload Document dengan Leave Type sekarang.

	Kriteria Upload Document dibuat sekali oleh create_kriteria_upload_document
	(on_update "*") dan sesudahnya tidak pernah disentuh lagi, jadi Leave Type
	yang diganti dari Cuti ke Sakit (atau sebaliknya) tidak mengubah daftarnya.
	File yang sudah diupload tetap dipakai kalau nama berkasnya sama. File untuk
	berkas yang tidak ada di daftar baru dipertahankan sebagai baris tidak
	wajib supaya tidak hilang.
	"""
	nama = frappe.db.get_value(
		"Kriteria Upload Document", {"voucher_type": doc.doctype, "voucher_no": doc.name}, "name"
	)
	if not nama:
		# Belum ada: create_kriteria_upload_document yang membuatnya, sudah
		# memakai document_kriteria().
		return

	kud = frappe.get_doc("Kriteria Upload Document", nama)
	seharusnya = kriteria_master(doc.doctype, doc.document_kriteria())

	sekarang = [(row.rincian_dokumen_finance, row.mandatory) for row in kud.file_upload]
	if sekarang == [(row.rincian_dokumen_finance, row.mandatory) for row in seharusnya]:
		return

	file_lama = {row.rincian_dokumen_finance: row.upload_file for row in kud.file_upload if row.upload_file}

	baris = []
	for row in seharusnya:
		baris.append({
			"rincian_dokumen_finance": row.rincian_dokumen_finance,
			"mandatory": row.mandatory,
			"mandatory_condition": row.get("mandatory_condition"),
			"upload_file": file_lama.pop(row.rincian_dokumen_finance, None),
		})

	for rincian, upload_file in file_lama.items():
		baris.append({"rincian_dokumen_finance": rincian, "mandatory": 0, "upload_file": upload_file})

	if not baris:
		frappe.delete_doc("Kriteria Upload Document", kud.name, ignore_permissions=True)
		return

	kud.set("file_upload", baris)
	kud.save(ignore_permissions=True)


def is_tanpa_allocation(leave_type):
	if not leave_type or not frappe.get_meta("Leave Type").has_field("tanpa_allocation"):
		return False

	return bool(frappe.db.get_value("Leave Type", leave_type, "tanpa_allocation"))

@frappe.whitelist()
def get_leave_balance_on_custom(
	employee: str,
	leave_type: str,
	date: datetime.date,
	to_date: datetime.date | None = None,
	consider_all_leaves_in_the_allocation_period: bool = False,
	for_consumption: bool = False,
):
	if not to_date:
		to_date = nowdate()

	allocation_records = get_leave_allocation_records(employee, date, leave_type)
	allocation = allocation_records.get(leave_type, frappe._dict())

	end_date = allocation.to_date if cint(consider_all_leaves_in_the_allocation_period) else date
	cf_expiry = get_allocation_expiry_for_cf_leaves(employee, leave_type, to_date, allocation.from_date)

	leaves_taken = get_leaves_for_period(employee, leave_type, allocation.from_date, end_date)
	remaining_leaves = get_remaining_leaves(allocation, leaves_taken, date, cf_expiry)

	cuti_bersama = 0

	# Deduct cuti bersama from balance if leave type is Cuti
	if berkode(leave_type, KODE_CUTI) and allocation.get("from_date"):
		cuti_bersama = get_cuti_bersama_in_period(
			employee=employee,
			from_date=allocation.from_date,
			to_date=end_date
		)

	if for_consumption:
		return remaining_leaves - cuti_bersama
	else:
		return remaining_leaves.get("leave_balance") - cuti_bersama

def get_cuti_bersama_in_period(employee, from_date, to_date):
	holiday_list = frappe.db.get_value("Employee", employee, "holiday_list")
	if not holiday_list:
		return 0

	if isinstance(from_date, str):
		year_start = f"{from_date[:4]}-01-01"
	else:
		year_start = date(from_date.year, 1, 1)

	return frappe.db.count("Holiday", filters={
		"parent": holiday_list,
		"cuti_bersama": 1,
		"holiday_date": ["between", [year_start, to_date]]
	})

@frappe.whitelist()
def get_leave_details_custom(employee, date, for_salary_slip=False):
	allocation_records = get_leave_allocation_records(employee, date)
	leave_allocation = {}
	precision = cint(frappe.db.get_single_value("System Settings", "float_precision")) or 2

	for d in allocation_records:
		allocation = allocation_records.get(d, frappe._dict())
		to_date = date if for_salary_slip else allocation.to_date
		remaining_leaves = get_leave_balance_on(
			employee,
			d,
			date,
			to_date=to_date,
			consider_all_leaves_in_the_allocation_period=False if for_salary_slip else True,
		)

		leaves_taken = get_leaves_for_period(employee, d, allocation.from_date, to_date) * -1
		leaves_pending = get_leaves_pending_approval_for_period(employee, d, allocation.from_date, to_date)
		expired_leaves = allocation.total_leaves_allocated - (remaining_leaves + leaves_taken)
		cuti_bersama = 0
		if berkode(d, KODE_CUTI) and date:
			cuti_bersama = get_cuti_bersama_in_period(
				employee=employee,
				from_date=date,
				to_date=to_date
			)

		leave_allocation[d] = {
			"total_leaves": flt(allocation.total_leaves_allocated, precision),
			"expired_leaves": flt(expired_leaves, precision) if expired_leaves > 0 else 0,
			"leaves_taken": flt(leaves_taken, precision) + flt(cuti_bersama, precision),
			"leaves_pending_approval": flt(leaves_pending, precision),
			"remaining_leaves": flt(remaining_leaves, precision) - flt(cuti_bersama, precision),
		}
		

	# is used in set query
	lwp = frappe.get_list("Leave Type", filters={"is_lwp": 1}, pluck="name")

	# Tipe Tanpa Allocation selalu bisa dipilih walau Employee tidak punya alokasinya.
	tanpa_allocation = []
	if frappe.get_meta("Leave Type").has_field("tanpa_allocation"):
		tanpa_allocation = frappe.get_list("Leave Type", filters={"tanpa_allocation": 1}, pluck="name")

	return {
		"leave_allocation": leave_allocation,
		"leave_approver": get_leave_approver(employee),
		"lwps": lwp,
		"tanpa_allocation": tanpa_allocation,
	}
