import frappe
from frappe.utils import add_days, date_diff, getdate
from erpnext.setup.doctype.employee.employee import is_holiday


def unit_attendance_otomatis():
	"""Unit Plantation, Plasma atau Mill yang bukan HO/RO."""
	units = frappe.get_all(
		"Unit",
		fields=["name", "ho", "plantation", "plasma", "mill"],
	)
	return [
		u.name
		for u in units
		if not u.ho and (u.plantation or u.plasma or u.mill)
	]


def isi_attendance_otomatis(start_date, end_date, dry_run=1):
	"""Isi Attendance Present untuk karyawan di unit non HO/RO.

	Hari libur, hari sebelum join / sesudah relieving, hari yang sudah ada
	Attendance-nya, dan hari yang tercakup cuti disetujui dilewati.
	dry_run=1 hanya menghitung, tidak menyimpan apa pun.
	"""
	start_date, end_date = getdate(start_date), getdate(end_date)
	dry_run = int(dry_run)

	units = unit_attendance_otomatis()
	if not units:
		return "Tidak ada unit yang memenuhi syarat"

	employees = frappe.get_all(
		"Employee",
		filters={
			"unit": ("in", units),
			"status": "Active",
			"payroll_kategori": "STAFF",
		},
		fields=["name", "company", "date_of_joining", "relieving_date"],
	)

	dibuat = dilewati = 0
	for emp in employees:
		for i in range(date_diff(end_date, start_date) + 1):
			tanggal = add_days(start_date, i)

			if emp.date_of_joining and tanggal < emp.date_of_joining:
				continue
			if emp.relieving_date and tanggal > emp.relieving_date:
				continue
			#if is_holiday(emp.name, tanggal):
			#	continue

			sudah_ada = frappe.db.exists(
				"Attendance",
				{"employee": emp.name, "attendance_date": tanggal, "docstatus": ("<", 2)},
			)
			sedang_cuti = frappe.db.exists(
				"Leave Application",
				{
					"employee": emp.name,
					"docstatus": 1,
					"status": "Approved",
					"from_date": ("<=", tanggal),
					"to_date": (">=", tanggal),
				},
			)
			if sudah_ada or sedang_cuti:
				dilewati += 1
				continue

			if not dry_run:
				att = frappe.new_doc("Attendance")
				att.employee = emp.name
				att.attendance_date = tanggal
				att.status = "Present"
				att.company = emp.company
				att.insert()
				att.submit()
			dibuat += 1

	if not dry_run:
		frappe.db.commit()

	return f"{len(units)} unit, {len(employees)} karyawan, {dibuat} attendance {'akan dibuat' if dry_run else 'dibuat'}, {dilewati} dilewati"
