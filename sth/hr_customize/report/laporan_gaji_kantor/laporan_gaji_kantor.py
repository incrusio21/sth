import frappe
from frappe import _
from frappe.utils import flt, getdate, today
from datetime import datetime, timedelta
import calendar

GRADE_DITAMPILKAN = "NON STAFF"

def execute(filters=None):
	columns = get_columns()
	data = get_data(filters)
	return columns, data

def get_columns():
	return [
		{
			"label": _("No Transaksi"),
			"fieldname": "no_transaksi",
			"fieldtype": "Link",
			"options": "Attendance",
			"width": 200,
			"align": "left"
		},
		{
			"label": _("Divisi"),
			"fieldname": "divisi",
			"fieldtype": "Data",
			"width": 150,
			"align": "left"
		},
		{
			"label": _("ID Karyawan"),
			"fieldname": "id_karyawan",
			"fieldtype": "Link",
			"width": 150,
			"options": "Employee"
		},
		{
			"label": _("Nama Karyawan"),
			"fieldname": "nama_karyawan",
			"fieldtype": "Data",
			"width": 350
		},
		{
			"label": _("Nomor Rekening"),
			"fieldname": "norek_karyawan",
			"fieldtype": "Data",
			"width": 150
		},
		{
			"label": _("Tanggal"),
			"fieldname": "tanggal",
			"fieldtype": "Date",
			"width": 120
		},
		{
			"label": _("Kegiatan"),
			"fieldname": "kegiatan",
			"fieldtype": "Data",
			"width": 420
		},
		{
			"label": _("Absensi"),
			"fieldname": "absensi",
			"fieldtype": "Data",
			"width": 100
		},
		{
			"label": _("Gaji Pokok"),
			"fieldname": "gaji_pokok",
			"fieldtype": "Currency",
			"width": 120
		},
		{
			"label": _("Premi Kehadiran"),
			"fieldname": "premi_kehadiran",
			"fieldtype": "Currency",
			"width": 150
		},
		{
			"label": _("Total"),
			"fieldname": "total",
			"fieldtype": "Currency",
			"width": 120
		}
	]

def get_data(filters):
	bulan_map = {
		"Januari": 1, "Februari": 2, "Maret": 3, "April": 4,
		"Mei": 5, "Juni": 6, "Juli": 7, "Agustus": 8,
		"September": 9, "Oktober": 10, "November": 11, "Desember": 12
	}
	month_num = bulan_map.get(filters.get("bulan"), 1)
	year = int(filters.get("tahun"))
	
	# Get all employees who have attendance in the selected month
	employee_list = get_employees_with_attendance(filters, month_num, year)
	
	if not employee_list:
		return []
	
	result = []
	
	# Process each employee
	for employee_id in employee_list:
		employee_data = process_employee(employee_id, filters, month_num, year)
		result.extend(employee_data)
	
	return result

def get_employees_with_attendance(filters, month_num, year):
	"""Get list of employees who have attendance in the selected month"""
	
	# If employee filter is provided, use only that employee
	if filters.get("employee"):
		employee_doc = frappe.get_doc("Employee", filters.get("employee"))

		if employee_doc.custom_kriteria == "Satuan Hasil":
			frappe.throw("""
				Employee dengan kriteria Satuan Hasil tidak boleh muncul di Laporan ini.
			""")

		# Validasi filter tambahan
		if employee_doc.grade != GRADE_DITAMPILKAN:
			return []

		if filters.get("unit") and employee_doc.unit != filters.get("unit"):
			return []

		if filters.get("employment_type") and employee_doc.employment_type != filters.get("employment_type"):
			return []

		if filters.get("divisi") and employee_doc.custom_divisi != filters.get("divisi"):
			return []

		return [filters.get("employee")]
	# if filters.get("employee"):
	# 	employee_doc = frappe.get_doc("Employee", filters.get("employee"))
	# 	if employee_doc.custom_kriteria == "Satuan Hasil":
	# 		frappe.throw(""" Employee dengan kriteria Satuan Hasil tidak boleh muncul di Laporan ini. """)

	# 	return [filters.get("employee")]
	
	# Otherwise, get all employees with attendance in that month
	query = """
		SELECT DISTINCT
			a.employee
		FROM
			`tabAttendance` a
		JOIN `tabEmployee` b
			ON a.employee = b.name
			AND b.custom_kriteria = "Non Satuan Hasil"
		WHERE
			a.docstatus = 1
			AND b.grade = %(grade)s
			AND MONTH(a.attendance_date) = %(month)s
			AND YEAR(a.attendance_date) = %(year)s
			AND (
				%(unit)s IS NULL
				OR b.unit = %(unit)s
			)
			AND (
				%(employment_type)s IS NULL
				OR b.employment_type = %(employment_type)s
			)
			AND (
				%(divisi)s IS NULL
				OR b.custom_divisi = %(divisi)s
			)

		ORDER BY
			a.employee
	"""

	employees = frappe.db.sql(query, {
		"month": month_num,
		"year": year,
		"grade": GRADE_DITAMPILKAN,
		"unit": filters.get("unit"),
		"employment_type": filters.get("employment_type"),
		"divisi": filters.get("divisi")
	}, as_dict=1)
	# query = """
	# 	SELECT DISTINCT 
	# 		a.employee
	# 	FROM 
	# 		`tabAttendance` a
	# 	JOIN `tabEmployee` b
	# 		ON a.employee = b.name AND b.custom_kriteria = "Non Satuan Hasil"
	# 	WHERE 
	# 		a.docstatus = 1
	# 		AND MONTH(a.attendance_date) = %(month)s
	# 		AND YEAR(a.attendance_date) = %(year)s
			
	# 	ORDER BY 
	# 		a.employee
	# """
	
	# employees = frappe.db.sql(query, {
	# 	"month": month_num,
	# 	"year": year
	# }, as_dict=1)
	
	return [emp.employee for emp in employees]

def process_employee(employee_id, filters, month_num, year):
	"""Process attendance and salary data for a single employee"""
	
	employee = frappe.get_doc("Employee", employee_id)
	ump_bulanan = frappe.get_doc("Company", employee.company).ump_bulanan 
	hari_ump = frappe.get_doc("Employment Type", employee.employment_type).hari_ump
	
	num_days = calendar.monthrange(year, month_num)[1]
	all_dates = [datetime(year, month_num, day).date() for day in range(1, num_days + 1)]

	# Get Employee Payment Log for Premi Kehadiran
	epl = frappe.qb.DocType("Employee Payment Log")
	emp_pl = (
			frappe.qb.from_(epl)
			.select(epl.posting_date, epl.amount)
			.where(
					(epl.employee == employee_id)
					& (epl.salary_component.like("%Premi Kehadiran%"))
					& (epl.posting_date.isin(all_dates))
			)
	).run(as_dict=1)

	# Get holidays for the employee
	holiday_query = """
		SELECT 
			holiday_date
		FROM 
			`tabHoliday`
		WHERE 
			MONTH(holiday_date) = %(month)s
			AND YEAR(holiday_date) = %(year)s
			AND parent IN (
				SELECT holiday_list 
				FROM `tabEmployee` 
				WHERE name = %(employee)s
			)
	"""	

	holidays = frappe.db.sql(holiday_query, {
		"employee": employee_id,
		"month": month_num,
		"year": year
	}, as_dict=1)
	
	holiday_dates = {getdate(h.holiday_date) for h in holidays}

	# Get attendance data
	# attendance_query = """
	# 	SELECT 
	# 		a.name as no_transaksi,
	# 		a.attendance_date as tanggal,
	# 		a.status_code as absensi
	# 	FROM 
	# 		`tabAttendance` a
	# 	WHERE 
	# 		a.docstatus = 1
	# 		AND a.employee = %(employee)s
	# 		AND MONTH(a.attendance_date) = %(month)s
	# 		AND YEAR(a.attendance_date) = %(year)s
	# 	ORDER BY 
	# 		a.attendance_date
	# """
	attendance_query = """
		SELECT 
			a.name as no_transaksi,
			a.attendance_date as tanggal,
			a.status_code as absensi,
			a.status as status,
			a.leave_type as leave_type,
			IFNULL(lt.is_lwp, 0) as is_lwp
		FROM 
			`tabAttendance` a
		LEFT JOIN `tabLeave Type` lt
			ON lt.name = a.leave_type
		WHERE 
			a.docstatus = 1
			AND a.employee = %(employee)s
			AND MONTH(a.attendance_date) = %(month)s
			AND YEAR(a.attendance_date) = %(year)s
		ORDER BY 
			a.attendance_date
	"""
	
	attendance_data = frappe.db.sql(attendance_query, {
		"employee": employee_id,
		"month": month_num,
		"year": year
	}, as_dict=1)

	attendance_dict = {getdate(row.tanggal): row for row in attendance_data}
	today_date = getdate(today())
	
	result = []
	total_gaji_pokok = 0
	total_premi_kehadiran = 0
	total_amount = 0
	
	# Process each date in the month
	for date in all_dates:
		# Cek apakah tanggal merupakan hari Minggu atau hari libur nasional
		is_hari_libur = date.weekday() == 6 or date in holiday_dates
		attendance_row = attendance_dict.get(date)
		
		if attendance_row:
			no_transaksi = attendance_row.no_transaksi
			absensi = attendance_row.absensi
		else:
			no_transaksi = ""
			if date.weekday() == 6:
				absensi = "MG"  
			elif date in holiday_dates:
				absensi = "LN" 
			else:
				absensi = ""

		# Default gaji pokok
		gaji_pokok = 0

		# Identifikasi hari Minggu atau libur nasional
		is_hari_libur = (
			date.weekday() == 6
			or date in holiday_dates
		)

		# Identifikasi kehadiran
		is_hadir = (
			attendance_row
			and (absensi or "").strip().upper() == "H"
		)

		# Cuti yang leave type-nya BUKAN Leave Without Pay tetap dibayar
		is_cuti_dibayar = bool(
			attendance_row
			and attendance_row.status == "On Leave"
			and attendance_row.leave_type
			and not attendance_row.is_lwp
		)

		# Ambil SSA terbaru
		ssa_list = frappe.get_all(
			"Salary Structure Assignment",
			filters={
				"employee": employee_id,
				"docstatus": 1
			},
			fields=["name", "employment_type", "base"],
			order_by="from_date desc",
			limit=1
		)

		ssa = frappe.get_doc(
			"Salary Structure Assignment",
			ssa_list[0].name
		) if ssa_list else None

		if ssa:
			# Ambil konfigurasi Employment Type
			employment_type = frappe.db.get_value(
				"Employment Type",
				ssa.employment_type,
				[
					"hari_ump_ikut_jumlah_hari_1_bulan",
					"hari_ump"
				],
				as_dict=True
			)

			if employment_type:
				ikut_jumlah_hari = employment_type.hari_ump_ikut_jumlah_hari_1_bulan

				# Tentukan pembagi gaji
				if ikut_jumlah_hari:
					pembagi = calendar.monthrange(year, month_num)[1]
				else:
					pembagi = employment_type.hari_ump

				# Identifikasi tipe karyawan
				is_pkwt_pkwtt = ssa.employment_type in ["PKWT", "PKWTT"]
				is_khl = ssa.employment_type == "KHL"
				# Tanggal yang belum dijalani tidak mendapat gaji pokok
				sudah_dijalani = date <= today_date

				# KHL dengan leave type "OFF HARI KE 7" tidak mendapat gaji pokok
				is_off_hari_ke_7 = bool(
					attendance_row
					and (attendance_row.leave_type or "").strip().upper() == "OFF HARI KE 7"
				)
				khl_off_hari_ke_7 = is_khl and is_off_hari_ke_7

				# Karyawan PKWT/PKWTT tetap mendapatkan gaji
				# pada hari Minggu/libur meskipun tidak masuk
				boleh_dapat_gaji = (
					not khl_off_hari_ke_7
					and sudah_dijalani
					and (
						is_hadir
						or is_cuti_dibayar
						or (is_hari_libur and is_pkwt_pkwtt)
					)
				)

				if pembagi and boleh_dapat_gaji:
					# Gaji pokok normal
					gaji_pokok = ssa.base / pembagi

					# PKWT/PKWTT masuk pada Minggu/libur = 2x
					if (
						is_hari_libur
						and is_hadir
						and is_pkwt_pkwtt
					):
						gaji_pokok *= 2
		# if absensi != "":
		# 	gaji_pokok = ump_bulanan / hari_ump 

		premi_kehadiran = 0
		for check_premi in emp_pl:
			if check_premi.posting_date == date:
				premi_kehadiran = check_premi.amount

		total = gaji_pokok + premi_kehadiran
		
		result.append({
			"no_transaksi": no_transaksi,
			"divisi": employee.custom_divisi or "",
			"id_karyawan": employee.name,
			"nama_karyawan": employee.employee_name,
			"norek_karyawan": employee.bank_ac_no,
			"tanggal": date,
			"kegiatan": "7111102-UPAH (NON-STAF) - KANTOR, UMUM DAN KEAMANAN",
			"absensi": absensi,
			"gaji_pokok": gaji_pokok,
			"premi_kehadiran": premi_kehadiran,
			"total": total
		})
		
		total_gaji_pokok += gaji_pokok
		total_premi_kehadiran += premi_kehadiran
		total_amount += total
	
	# Add total row for this employee
	result.append({
		"no_transaksi": "",
		"divisi": "",
		"id_karyawan": "",
		"nama_karyawan": f"<b>Total {employee.employee_name}</b>",
		"norek_karyawan": "",
		"tanggal": "",
		"kegiatan": "",
		"absensi": "",
		"gaji_pokok": total_gaji_pokok,
		"premi_kehadiran": total_premi_kehadiran,
		"total": total_amount
	})
	
	return result