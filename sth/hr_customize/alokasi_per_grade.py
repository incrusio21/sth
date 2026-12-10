import frappe
from frappe.utils import add_years, getdate, today

from sth.hr_customize.kode_leave_type import KODE_CUTI, berkode, leave_type_berkode, leave_type_utama

POLICY = "HR-LPOL-2026-00003"
#GRADE_DIKECUALIKAN = "NON STAFF"
#TIPE_KARYAWAN = "PKWTT"

def alokasi_per_grade(tanggal=None, dry_run=1):
	"""Buat Leave Allocation Cuti sesuai grade untuk karyawan yang sudah 1 tahun bekerja.

	Hari per grade dibaca dari Leave Policy. Periode: dari 1 Jan (atau ulang tahun
	kerja pertama kalau lebih akhir) sampai 31 Des tahun itu. Karyawan yang sudah
	punya allocation Cuti yang beririsan dengan periode itu dilewati, jadi yang
	sudah ada tidak diubah. dry_run=1 hanya mencetak.
	"""
	tanggal = getdate(tanggal or today())
	dry_run = int(dry_run)
	awal_tahun = getdate(f"{tanggal.year}-01-01")
	akhir_tahun = getdate(f"{tanggal.year}-12-31")

	# Leave Type Cuti dicari lewat kode C, bukan nama.
	leave_type_cuti = leave_type_berkode(KODE_CUTI)
	policy = frappe.get_doc("Leave Policy", POLICY)
	hari_per_grade = {}
	for d in policy.leave_policy_details:
		if berkode(d.leave_type, KODE_CUTI) and d.grade:
			hari_per_grade[d.grade] = d.annual_allocation

	karyawan = frappe.get_all(
		"Employee",
		filters={"status": "Active", "grade": ("in", list(hari_per_grade))},
		#filters={"status": "Active", "grade": ("in", [g for g in hari_per_grade if g not in GRADE_DIKECUALIKAN]), "employment_type": TIPE_KARYAWAN,},
		fields=["name", "employee_name", "grade", "employment_type", "date_of_joining"],
	)

	dibuat = sudah_ada = belum_setahun = gagal = 0
	for emp in karyawan:
		if not emp.date_of_joining:
			belum_setahun += 1
			continue

		ulang_tahun = getdate(add_years(emp.date_of_joining, 1))
		if ulang_tahun > tanggal:
			belum_setahun += 1
			continue
		dari = max(awal_tahun, ulang_tahun)

		ada = frappe.db.exists(
			"Leave Allocation",
			{
				"employee": emp.name,
				"leave_type": ("in", leave_type_cuti),
				"docstatus": 1,
				"from_date": ("<=", akhir_tahun),
				"to_date": (">=", dari),
			},
		)
		if ada:
			sudah_ada += 1
			continue

		hari = hari_per_grade[emp.grade]
		if not dry_run:
			try:
				la = frappe.new_doc("Leave Allocation")
				la.employee = emp.name
				la.leave_type = leave_type_utama(KODE_CUTI)
				la.from_date = dari
				la.to_date = akhir_tahun
				la.new_leaves_allocated = hari
				la.carry_forward = 0
				la.description = f"Otomatis per grade: {emp.grade} ({POLICY})"
				la.insert(ignore_permissions=True)
				la.submit()
				frappe.db.commit()
			except Exception as e:
				frappe.db.rollback()
				gagal += 1
				print("GAGAL", emp.name, str(e)[:200])
				continue

		print("ALOKASI", emp.name, emp.employee_name, emp.grade, emp.employment_type, hari, "hari", dari, "s/d", akhir_tahun)
		dibuat += 1

	status = "akan dibuat" if dry_run else "dibuat"
	return f"{len(karyawan)} karyawan, {dibuat} allocation {status}, {sudah_ada} sudah punya, {belum_setahun} belum 1 tahun, {gagal} gagal"
