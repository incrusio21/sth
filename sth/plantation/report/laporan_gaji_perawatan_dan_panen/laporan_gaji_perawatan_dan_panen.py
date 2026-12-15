# import frappe
# from frappe import _
# from frappe.utils import getdate
# import json

# def execute(filters=None):
# 	columns = get_columns(filters)
# 	data = get_data(filters)
# 	return columns, data

# def get_columns(filters):
# 	columns = [
# 		{
# 			"label": _("No Transaksi"),
# 			"fieldname": "voucher_no",
# 			"fieldtype": "Dynamic Link",
# 			"options": "voucher_type",
# 			"width": 160,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Blok"),
# 			"fieldname": "blok",
# 			"fieldtype": "Data",
# 			"width": 120,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("NIK"),
# 			"fieldname": "nik",
# 			"fieldtype": "Data",
# 			"width": 120,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("ID Karyawan"),
# 			"fieldname": "employee",
# 			"fieldtype": "Link",
# 			"options": "Employee",
# 			"width": 150,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Nama Karyawan"),
# 			"fieldname": "employee_name",
# 			"fieldtype": "Data",			
# 			"width": 280,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Nomor Rekening"),
# 			"fieldname": "norek_karyawan",
# 			"fieldtype": "Data",			
# 			"width": 150,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Tanggal"),
# 			"fieldname": "posting_date",
# 			"fieldtype": "Date",
# 			"width": 120,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Kegiatan"),
# 			"fieldname": "kegiatan",
# 			"fieldtype": "Data",
# 			"width": 350,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Hasil Kerja"),
# 			"fieldname": "hasil_kerja_qty",
# 			"fieldtype": "Float",
# 			"width": 100,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Brondolan (KG)"),
# 			"fieldname": "brondolan",
# 			"fieldtype": "Float",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Total Tonase"),
# 			"fieldname": "total_tonase",
# 			"fieldtype": "Float",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Satuan"),
# 			"fieldname": "satuan",
# 			"fieldtype": "Data",
# 			"width": 80,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Basis"),
# 			"fieldname": "basis",
# 			"fieldtype": "Float",
# 			"width": 80,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Rupiah/Satuan"),
# 			"fieldname": "rupiah_satuan",
# 			"fieldtype": "Currency",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Rp Premi"),
# 			"fieldname": "rp_premi",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Kondisi"),
# 			"fieldname": "kondisi",
# 			"fieldtype": "Data",
# 			"width": 100,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Tipe"),
# 			"fieldname": "tipe",
# 			"fieldtype": "Data",
# 			"width": 80,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("P.Upah"),
# 			"fieldname": "p_upah",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("P.Premi"),
# 			"fieldname": "p_premi",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Total"),
# 			"fieldname": "total",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Voucher Type"),
# 			"fieldname": "voucher_type",
# 			"fieldtype": "Link",
# 			"options":"DocType",
# 			"width": 120,
# 			"hidden": 1
# 		}
# 	]
# 	return columns

# def get_data(filters):
# 	conditions = get_conditions(filters)
	
# 	# query = """
# 	# 	SELECT 
# 	# 		epl.voucher_no,
# 	# 		epl.voucher_type,
# 	# 		epl.voucher_detail_no,
# 	# 		epl.employee,
# 	# 		epl.posting_date,
# 	# 		epl.component_type,
# 	# 		epl.amount
# 	# 	FROM 
# 	# 		`tabEmployee Payment Log` epl
# 	# 	WHERE 
# 	# 		epl.status = "Approved"
# 	# 		AND epl.voucher_type IN ('Buku Kerja Mandor Perawatan', 'Buku Kerja Mandor Panen')
# 	# 		{conditions}
# 	# 	ORDER BY 
# 	# 		epl.employee,epl.voucher_type DESC, epl.posting_date, epl.voucher_no
# 	# """.format(conditions=conditions,debug=1)
# 	query = """
# 		SELECT 
# 			epl.voucher_no,
# 			epl.voucher_type,
# 			epl.voucher_detail_no,
# 			epl.employee,
# 			epl.posting_date,
# 			epl.component_type,
# 			epl.amount
# 		FROM 
# 			`tabEmployee Payment Log` epl
# 		WHERE 
# 			epl.status = "Approved"
# 			AND epl.voucher_type IN ('Buku Kerja Mandor Perawatan')
# 			{conditions}
# 		ORDER BY 
# 			epl.employee,epl.voucher_type DESC, epl.posting_date, epl.voucher_no
# 	""".format(conditions=conditions,debug=1)
	
# 	epl_data = frappe.db.sql(query, filters, as_dict=1)

# 	voucher_dict = {}
# 	for row in epl_data:
# 		# key = row.voucher_no
# 		key = f"{row.voucher_no}-{row.employee}"
# 		if key not in voucher_dict:
# 			voucher_dict[key] = {
# 				'voucher_no': row.voucher_no,
# 				'voucher_type': row.voucher_type,
# 				'employee': row.employee,
# 				'posting_date': row.posting_date,
# 				'p_upah': 0,
# 				'p_premi': 0
# 			}
		
# 		if row.component_type == 'Upah':
# 			voucher_dict[key]['p_upah'] = row.amount
# 		elif row.component_type == 'Premi':
# 			voucher_dict[key]['p_premi'] = row.amount

# 		if row.voucher_type == 'Buku Kerja Mandor Perawatan':
# 			# voucher_detail_doc = frappe.get_doc("Detail BKM Hasil Kerja Perawatan", row.voucher_detail_no)
# 			voucher_dict[key]['total_tonase'] = 0
# 		elif row.voucher_type == 'Buku Kerja Mandor Panen':
# 			voucher_detail_doc = frappe.get_doc("Detail BKM Hasil Kerja Panen", row.voucher_detail_no)
# 			voucher_dict[key]['total_tonase'] = voucher_detail_doc.get('qty', 0)
	
# 	data = []
# 	employee_totals = {}
	
# 	for voucher_no, voucher_data in voucher_dict.items():
		
# 		if not voucher_data.get('voucher_type') or not voucher_data.get('voucher_no'):
# 			continue
			
# 		voucher_doc = frappe.get_doc(voucher_data.get('voucher_type'), voucher_data.get('voucher_no'))
		
# 		if not voucher_data.get('employee'):
# 			continue
			
# 		employee_doc = frappe.get_doc("Employee", voucher_data['employee'])
		
# 		kegiatan_doc = None
# 		if voucher_doc.get('kegiatan'):
# 			try:
# 				kegiatan_doc = frappe.get_doc("Kegiatan", voucher_doc.kegiatan)
# 			except:
# 				kegiatan_doc = None
		
# 		row = {
# 			'voucher_no': voucher_data.get('voucher_no'),
# 			'blok': voucher_doc.get('blok', ''),
# 			'nik': employee_doc.get('no_ktp', ''),
# 			'employee': voucher_data['employee'],
# 			'norek_karyawan': employee_doc.get('bank_ac_no', ''),
# 			'employee_name': employee_doc.get('employee_name', ''),
# 			'posting_date': voucher_data['posting_date'],
# 			'kegiatan': voucher_doc.get('kegiatan_account', ''),
# 			'hasil_kerja_qty': voucher_doc.get('hasil_kerja_qty', 0) if voucher_data['voucher_type'] == 'Buku Kerja Mandor Perawatan' else voucher_doc.get('weight_total', 0) ,
# 			'brondolan': voucher_doc.get('hasil_kerja_qty_brondolan', 0) if voucher_data['voucher_type'] == 'Buku Kerja Mandor Panen' else 0,
# 			'total_tonase': voucher_data['total_tonase'],
# 			'satuan': kegiatan_doc.get('uom', '') if kegiatan_doc else '',
# 			'basis': voucher_doc.get('volume_basis', 0),
# 			'rupiah_satuan': voucher_doc.get('rupiah_basis', 0),
# 			'rp_premi': voucher_doc.get('rupiah_premi', 0) if voucher_data['voucher_type'] == 'Buku Kerja Mandor Perawatan' else 0,
# 			'kondisi': voucher_doc.get('status_panen', '') if voucher_data['voucher_type'] == 'Buku Kerja Mandor Panen' else '',
# 			'tipe': 'Manual' if voucher_data['voucher_type'] == 'Buku Kerja Mandor Panen' and voucher_doc.get('manual_hk') == 1 else '',
# 			'p_upah': voucher_data['p_upah'],
# 			'p_premi': voucher_data['p_premi'],
# 			'total': voucher_data['p_upah'] + voucher_data['p_premi'],
# 			'voucher_type':voucher_data.get('voucher_type')
# 		}
		
# 		data.append(row)
		
# 		employee = voucher_data['employee']
# 		if employee not in employee_totals:
# 			employee_totals[employee] = {
# 				'total_tonase': 0,
# 				'p_upah': 0,
# 				'p_premi': 0,
# 				'total': 0
# 			}
		
# 		employee_totals[employee]['voucher_type'] = row['voucher_type']
# 		employee_totals[employee]['total_tonase'] += row['total_tonase']
# 		employee_totals[employee]['satuan'] = row['satuan']
# 		employee_totals[employee]['p_upah'] += row['p_upah']
# 		employee_totals[employee]['p_premi'] += row['p_premi']
# 		employee_totals[employee]['total'] += row['total']
		
	
# 	final_data = []
# 	current_employee = None
# 	current_employee_name = ""
	
# 	for row in sorted(data, key=lambda x: x['employee']):
# 		if current_employee != row['employee']:
# 			if current_employee:
# 				final_data.append({
# 					'voucher_no': '',
# 					'blok': '',
# 					'nik': '',
# 					'employee_name': f"<b>Total {current_employee_name}</b>",
# 					'posting_date': '',
# 					'kegiatan': '',
# 					'hasil_kerja_qty': None,
# 					'brondolan': None,
# 					'satuan': '' if employee_totals[current_employee]['voucher_type'] == "Buku Kerja Mandor Perawatan" else employee_totals[current_employee]['satuan'],
# 					'basis': None,
# 					'rupiah_satuan': None,
# 					'rp_premi': None,
# 					'kondisi': '',
# 					'tipe': '',
# 					'total_tonase': None if employee_totals[current_employee]['voucher_type'] == "Buku Kerja Mandor Perawatan" else employee_totals[current_employee]['total_tonase'],
# 					'p_upah': employee_totals[current_employee]['p_upah'],
# 					'p_premi': employee_totals[current_employee]['p_premi'], 
# 					'total': employee_totals[current_employee]['total'], 
# 				})
# 			current_employee = row['employee']
# 			current_employee_name = frappe.get_doc("Employee", row['employee']).get('employee_name', '')
		
# 		final_data.append(row)
	
# 	if current_employee:
# 		final_data.append({
# 			'voucher_no': '',
# 			'blok': '',
# 			'nik': '',
# 			'employee_name': f"<b>Total {current_employee_name}</b>",
# 			'posting_date': '',
# 			'kegiatan': '',
# 			'hasil_kerja_qty': None,
# 			'brondolan': None,
# 			'satuan': '' if employee_totals[current_employee]['voucher_type'] == "Buku Kerja Mandor Perawatan" else employee_totals[current_employee]['satuan'],
# 			'basis': None,
# 			'rupiah_satuan': None,
# 			'rp_premi': None,
# 			'kondisi': '',
# 			'tipe': '',
# 			'total_tonase': None if employee_totals[current_employee]['voucher_type'] == "Buku Kerja Mandor Perawatan" else employee_totals[current_employee]['total_tonase'],
# 			'p_upah': employee_totals[current_employee]['p_upah'],
# 			'p_premi': employee_totals[current_employee]['p_premi'], 
# 			'total': employee_totals[current_employee]['total'], 
# 		})
	
# 	return final_data

# def get_conditions(filters):
# 	conditions = []
	
# 	if filters.get("bulan"):
# 		bulan_map = {
# 			"Januari": 1, "Februari": 2, "Maret": 3, "April": 4,
# 			"Mei": 5, "Juni": 6, "Juli": 7, "Agustus": 8,
# 			"September": 9, "Oktober": 10, "November": 11, "Desember": 12
# 		}
# 		month_num = bulan_map.get(filters.get("bulan"))
# 		if month_num:
# 			conditions.append(f"MONTH(epl.posting_date) = {month_num}")
	
# 	if filters.get("tahun"):
# 		conditions.append("YEAR(epl.posting_date) = %(tahun)s")
	
# 	if filters.get("employee"):
# 		conditions.append("epl.employee = %(employee)s")

# 	if filters.get("bkm") and filters.get("bkm") != "All":
# 		bkm_map = {
# 			"Panen": "Buku Kerja Mandor Panen",
# 			"Perawatan": "Buku Kerja Mandor Perawatan"
# 		}
# 		voucher_type = bkm_map.get(filters.get("bkm"))
# 		if voucher_type:
# 			conditions.append("epl.voucher_type = %(voucher_type_filter)s")
# 			filters["voucher_type_filter"] = voucher_type
	
# 	return " AND " + " AND ".join(conditions) if conditions else ""

# import frappe
# from frappe import _
# from frappe.utils import getdate
# import json

# def execute(filters=None):
# 	columns = get_columns(filters)
# 	data = get_data(filters)
# 	return columns, data

# def get_columns(filters):
# 	columns = [
# 		{
# 			"label": _("No Transaksi"),
# 			"fieldname": "voucher_no",
# 			"fieldtype": "Dynamic Link",
# 			"options": "voucher_type",
# 			"width": 160,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Blok"),
# 			"fieldname": "blok",
# 			"fieldtype": "Data",
# 			"width": 120,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("NIK"),
# 			"fieldname": "nik",
# 			"fieldtype": "Data",
# 			"width": 120,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("ID Karyawan"),
# 			"fieldname": "employee",
# 			"fieldtype": "Link",
# 			"options": "Employee",
# 			"width": 150,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Nama Karyawan"),
# 			"fieldname": "employee_name",
# 			"fieldtype": "Data",			
# 			"width": 280,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Nomor Rekening"),
# 			"fieldname": "norek_karyawan",
# 			"fieldtype": "Data",			
# 			"width": 150,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Tanggal"),
# 			"fieldname": "posting_date",
# 			"fieldtype": "Date",
# 			"width": 120,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Kegiatan"),
# 			"fieldname": "kegiatan",
# 			"fieldtype": "Data",
# 			"width": 350,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Hasil Kerja"),
# 			"fieldname": "hasil_kerja_qty",
# 			"fieldtype": "Float",
# 			"width": 100,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Brondolan (KG)"),
# 			"fieldname": "brondolan",
# 			"fieldtype": "Float",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Total Tonase"),
# 			"fieldname": "total_tonase",
# 			"fieldtype": "Float",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Satuan"),
# 			"fieldname": "satuan",
# 			"fieldtype": "Data",
# 			"width": 80,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Basis"),
# 			"fieldname": "basis",
# 			"fieldtype": "Float",
# 			"width": 80,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Rupiah/Satuan"),
# 			"fieldname": "rupiah_satuan",
# 			"fieldtype": "Currency",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Rp Premi"),
# 			"fieldname": "rp_premi",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Kondisi"),
# 			"fieldname": "kondisi",
# 			"fieldtype": "Data",
# 			"width": 100,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Tipe"),
# 			"fieldname": "tipe",
# 			"fieldtype": "Data",
# 			"width": 80,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("P.Upah"),
# 			"fieldname": "p_upah",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("P.Premi"),
# 			"fieldname": "p_premi",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Total"),
# 			"fieldname": "total",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Voucher Type"),
# 			"fieldname": "voucher_type",
# 			"fieldtype": "Link",
# 			"options":"DocType",
# 			"width": 120,
# 			"hidden": 1
# 		}
# 	]
# 	return columns

# def get_data(filters):
# 	bkm_filter = filters.get("bkm") or "All"

# 	data = []
# 	employee_totals = {}

# 	if bkm_filter in ("All", "Perawatan"):
# 		data += get_perawatan_data(filters)

# 	if bkm_filter in ("All", "Panen"):
# 		data += get_panen_data(filters)

# 	for row in data:
# 		employee = row['employee']
# 		if employee not in employee_totals:
# 			employee_totals[employee] = {
# 				'total_tonase': 0,
# 				'p_upah': 0,
# 				'p_premi': 0,
# 				'total': 0
# 			}

# 		employee_totals[employee]['voucher_type'] = row['voucher_type']
# 		employee_totals[employee]['total_tonase'] += row['total_tonase']
# 		employee_totals[employee]['satuan'] = row['satuan']
# 		employee_totals[employee]['p_upah'] += row['p_upah']
# 		employee_totals[employee]['p_premi'] += row['p_premi']
# 		employee_totals[employee]['total'] += row['total']

# 	final_data = []
# 	current_employee = None
# 	current_employee_name = ""

# 	def build_subtotal_row(employee):
# 		return {
# 			'voucher_no': '',
# 			'blok': '',
# 			'nik': '',
# 			'employee_name': f"<b>Total {current_employee_name}</b>",
# 			'posting_date': '',
# 			'kegiatan': '',
# 			'hasil_kerja_qty': None,
# 			'brondolan': None,
# 			'satuan': '' if employee_totals[employee]['voucher_type'] == "Buku Kerja Mandor Perawatan" else employee_totals[employee]['satuan'],
# 			'basis': None,
# 			'rupiah_satuan': None,
# 			'rp_premi': None,
# 			'kondisi': '',
# 			'tipe': '',
# 			'total_tonase': None if employee_totals[employee]['voucher_type'] == "Buku Kerja Mandor Perawatan" else employee_totals[employee]['total_tonase'],
# 			'p_upah': employee_totals[employee]['p_upah'],
# 			'p_premi': employee_totals[employee]['p_premi'],
# 			'total': employee_totals[employee]['total'],
# 		}

# 	for row in sorted(data, key=lambda x: x['employee']):
# 		if current_employee != row['employee']:
# 			if current_employee:
# 				final_data.append(build_subtotal_row(current_employee))
# 			current_employee = row['employee']
# 			current_employee_name = row['employee_name']

# 		final_data.append(row)

# 	if current_employee:
# 		final_data.append(build_subtotal_row(current_employee))

# 	return final_data

# def get_perawatan_data(filters):
# 	conditions = get_conditions_epl(filters)

# 	query = """
# 		SELECT 
# 			epl.voucher_no,
# 			epl.voucher_type,
# 			epl.voucher_detail_no,
# 			epl.employee,
# 			epl.posting_date,
# 			epl.component_type,
# 			epl.amount
# 		FROM 
# 			`tabEmployee Payment Log` epl
# 		WHERE 
# 			epl.status = "Approved"
# 			AND epl.voucher_type IN ('Buku Kerja Mandor Perawatan')
# 			{conditions}
# 		ORDER BY 
# 			epl.employee, epl.posting_date, epl.voucher_no
# 	""".format(conditions=conditions)

# 	epl_data = frappe.db.sql(query, filters, as_dict=1)

# 	voucher_dict = {}
# 	for row in epl_data:
# 		key = f"{row.voucher_no}-{row.employee}"
# 		if key not in voucher_dict:
# 			voucher_dict[key] = {
# 				'voucher_no': row.voucher_no,
# 				'voucher_type': row.voucher_type,
# 				'employee': row.employee,
# 				'posting_date': row.posting_date,
# 				'p_upah': 0,
# 				'p_premi': 0
# 			}

# 		if row.component_type == 'Upah':
# 			voucher_dict[key]['p_upah'] = row.amount
# 		elif row.component_type == 'Premi':
# 			voucher_dict[key]['p_premi'] = row.amount

# 		voucher_dict[key]['total_tonase'] = 0

# 	data = []

# 	for voucher_key, voucher_data in voucher_dict.items():
# 		if not voucher_data.get('voucher_type') or not voucher_data.get('voucher_no'):
# 			continue

# 		voucher_doc = frappe.get_doc(voucher_data.get('voucher_type'), voucher_data.get('voucher_no'))
# 		voucher_doc_detail = frappe.db.get_value("Detail BKM Hasil Kerja Perawatan", {
# 			"parent": voucher_data.get("voucher_no"),
# 			"employee": voucher_data.get("employee")
#     }, "*", as_dict=True)

# 		if not voucher_data.get('employee'):
# 			continue

# 		employee_doc = frappe.get_doc("Employee", voucher_data['employee'])

# 		kegiatan_doc = None
# 		if voucher_doc.get('kegiatan'):
# 			try:
# 				kegiatan_doc = frappe.get_doc("Kegiatan", voucher_doc.kegiatan)
# 			except Exception:
# 				kegiatan_doc = None

# 		row = {
# 			'voucher_no': voucher_data.get('voucher_no'),
# 			'blok': voucher_doc.get('blok', ''),
# 			'nik': employee_doc.get('no_ktp', ''),
# 			'employee': voucher_data['employee'],
# 			'norek_karyawan': employee_doc.get('bank_ac_no', ''),
# 			'employee_name': employee_doc.get('employee_name', ''),
# 			'posting_date': voucher_data['posting_date'],
# 			'kegiatan': voucher_doc.get('kegiatan_account', ''),
# 			'hasil_kerja_qty': voucher_doc_detail.get('qty'),
# 			'brondolan': 0,
# 			'total_tonase': voucher_data['total_tonase'],
# 			'satuan': kegiatan_doc.get('uom', '') if kegiatan_doc else '',
# 			'basis': voucher_doc.get('volume_basis', 0),
# 			'rupiah_satuan': voucher_doc.get('rupiah_basis', 0),
# 			'rp_premi': voucher_doc.get('rupiah_premi', 0),
# 			'kondisi': '',
# 			'tipe': '',
# 			'p_upah': voucher_data['p_upah'],
# 			'p_premi': voucher_data['p_premi'],
# 			'total': voucher_data['p_upah'] + voucher_data['p_premi'],
# 			'voucher_type': voucher_data.get('voucher_type')
# 		}

# 		data.append(row)

# 	return data

# def get_conditions_epl(filters):
# 	conditions = []

# 	if filters.get("bulan"):
# 		bulan_map = {
# 			"Januari": 1, "Februari": 2, "Maret": 3, "April": 4,
# 			"Mei": 5, "Juni": 6, "Juli": 7, "Agustus": 8,
# 			"September": 9, "Oktober": 10, "November": 11, "Desember": 12
# 		}
# 		month_num = bulan_map.get(filters.get("bulan"))
# 		if month_num:
# 			conditions.append(f"MONTH(epl.posting_date) = {month_num}")

# 	if filters.get("tahun"):
# 		conditions.append("YEAR(epl.posting_date) = %(tahun)s")

# 	if filters.get("employee"):
# 		conditions.append("epl.employee = %(employee)s")

# 	return " AND " + " AND ".join(conditions) if conditions else ""

# def get_panen_data(filters):
# 	conditions = get_conditions_panen(filters)

# 	# query = """
# 	# 	SELECT
# 	# 		bkmp.name as voucher_no,
# 	# 		dbhkp.blok as blok,
# 	# 		e.no_ktp as nik,
# 	# 		dbhkp.employee as employee,
# 	# 		e.employee_name as employee_name,
# 	# 		e.bank_ac_no as norek_karyawan,
# 	# 		bkmp.posting_date as posting_date,
# 	# 		bkmp.kegiatan_account as kegiatan,
# 	# 		dbhkp.jumlah_janjang as hasil_kerja_qty,
# 	# 		bkmp.hasil_kerja_qty_brondolan as brondolan,
# 	# 		0 as total_tonase,
# 	# 		k.uom as satuan,
# 	# 		bkmp.volume_basis as basis,
# 	# 		bkmp.rupiah_basis as rupiah_satuan,
# 	# 		0 as rp_premi,
# 	# 		bkmp.status_panen as kondisi,
# 	# 		IF(bkmp.manual_hk = 1, 'Manual', '') AS tipe,
# 	# 		0 as p_upah,
# 	# 		0 as p_premi,
# 	# 		0 as total,
# 	# 		'Buku Kerja Mandor Panen' as voucher_type
# 	# 	FROM `tabDetail BKM Hasil Kerja Panen` as dbhkp
# 	# 	JOIN `tabBuku Kerja Mandor Panen` as bkmp ON bkmp.name = dbhkp.parent
# 	# 	JOIN `tabEmployee` as e ON e.name = dbhkp.employee
# 	# 	JOIN `tabKegiatan` as k ON k.name = bkmp.kegiatan
# 	# 	WHERE bkmp.docstatus = 1
# 	# 	{conditions}
# 	# 	ORDER BY e.employee_name
# 	# """.format(conditions=conditions)

# 	# query = """
# 	# 	SELECT
# 	# 		epl_upah.name as log_name,
# 	# 		epl_upah.amount as log_amount,
# 	# 		epl_upah.name as log_name,
# 	# 		epl_upah.amount as log_amount,
# 	# 		bkmp.name as voucher_no,
# 	# 		dbhkp.blok as blok,
# 	# 		e.no_ktp as nik,
# 	# 		dbhkp.employee as employee,
# 	# 		e.employee_name as employee_name,
# 	# 		e.bank_ac_no as norek_karyawan,
# 	# 		bkmp.posting_date as posting_date,
# 	# 		bkmp.kegiatan_account as kegiatan,
# 	# 		dbhkp.jumlah_janjang as hasil_kerja_qty,
# 	# 		bkmp.hasil_kerja_qty_brondolan as brondolan,
# 	# 		dbhkp.qty as total_tonase,
# 	# 		k.uom as satuan,
# 	# 		bkmp.volume_basis as basis,
# 	# 		bkmp.rupiah_basis as rupiah_satuan,
# 	# 		0 as rp_premi,
# 	# 		bkmp.status_panen as kondisi,
# 	# 		IF(bkmp.manual_hk = 1, 'Manual', '') AS tipe,
# 	# 		IFNULL(SUM(epl_upah.amount), 0) AS p_upah,
# 	# 		IFNULL(SUM(epl_premi.amount), 0) AS p_premi,
			
# 	# 		IFNULL(SUM(epl_upah.amount), 0) + IFNULL(SUM(epl_premi.amount), 0) AS total,
# 	# 		'Buku Kerja Mandor Panen' as voucher_type
# 	# 	FROM `tabDetail BKM Hasil Kerja Panen` as dbhkp
# 	# 	JOIN `tabBuku Kerja Mandor Panen` as bkmp ON bkmp.name = dbhkp.parent
# 	# 	JOIN `tabEmployee` as e ON e.name = dbhkp.employee
# 	# 	JOIN `tabKegiatan` as k ON k.name = bkmp.kegiatan
# 	# 	LEFT JOIN `tabEmployee Payment Log` as epl_upah
# 	# 		ON epl_upah.employee = e.name
# 	# 		AND epl_upah.voucher_type = 'Buku Kerja Mandor Panen'
# 	# 		AND epl_upah.status = 'Approved'
# 	# 		AND epl_upah.component_type = 'Upah'
# 	# 		AND epl_upah.voucher_no = bkmp.name

# 	# 	LEFT JOIN `tabEmployee Payment Log` as epl_premi
# 	# 		ON epl_premi.employee = e.name
# 	# 		AND epl_premi.voucher_type = 'Buku Kerja Mandor Panen'
# 	# 		AND epl_premi.status = 'Approved'
# 	# 		AND epl_premi.component_type = 'Premi'
# 	# 		AND epl_premi.voucher_no = bkmp.name
# 	# 	WHERE bkmp.docstatus = 1
# 	# 	{conditions}
# 	# 	GROUP BY e.employee_name, dbhkp.blok
# 	# 	ORDER BY e.employee_name;
# 	# """.format(conditions=conditions)

# 	query = """
# 		SELECT
# 			bkmp.name as voucher_no,
# 			dbhkp.blok as blok,
# 			e.no_ktp as nik,
# 			dbhkp.employee as employee,
# 			e.employee_name as employee_name,
# 			e.bank_ac_no as norek_karyawan,
# 			bkmp.posting_date as posting_date,
# 			bkmp.kegiatan_account as kegiatan,
# 			dbhkp.jumlah_janjang as hasil_kerja_qty,
# 			bkmp.hasil_kerja_qty_brondolan as brondolan,
# 			dbhkp.qty as total_tonase,
# 			k.uom as satuan,
# 			bkmp.volume_basis as basis,
# 			bkmp.rupiah_basis as rupiah_satuan,
# 			0 as rp_premi,
# 			bkmp.status_panen as kondisi,
# 			IF(bkmp.manual_hk = 1, 'Manual', '') AS tipe,
# 			dbhkp.amount AS p_upah,
# 			0 AS p_premi,
			
# 			dbhkp.amount AS total,
# 			'Buku Kerja Mandor Panen' as voucher_type
# 		FROM `tabDetail BKM Hasil Kerja Panen` as dbhkp
# 		JOIN `tabBuku Kerja Mandor Panen` as bkmp ON bkmp.name = dbhkp.parent
# 		JOIN `tabEmployee` as e ON e.name = dbhkp.employee
# 		JOIN `tabKegiatan` as k ON k.name = bkmp.kegiatan
# 		WHERE bkmp.docstatus = 1
# 		{conditions}
# 		ORDER BY e.employee_name;
# 	""".format(conditions=conditions)

# 	rows = frappe.db.sql(query, filters, as_dict=1)

# 	data = []
# 	for row in rows:
# 		data.append({
# 			'voucher_no': row.voucher_no,
# 			'blok': row.blok or '',
# 			'nik': row.nik or '',
# 			'employee': row.employee,
# 			'norek_karyawan': row.norek_karyawan or '',
# 			'employee_name': row.employee_name or '',
# 			'posting_date': row.posting_date,
# 			'kegiatan': row.kegiatan or '',
# 			'hasil_kerja_qty': row.hasil_kerja_qty or 0,
# 			'brondolan': row.brondolan or 0,
# 			'total_tonase': row.total_tonase or 0,
# 			'satuan': row.satuan or '',
# 			'basis': row.basis or 0,
# 			'rupiah_satuan': row.rupiah_satuan or 0,
# 			'rp_premi': row.rp_premi or 0,
# 			'kondisi': row.kondisi or '',
# 			'tipe': row.tipe or '',
# 			'p_upah': row.p_upah or 0,
# 			'p_premi': row.p_premi or 0,
# 			'total': row.total or 0,
# 			'voucher_type': row.voucher_type
# 		})

# 	return data

# def get_conditions_panen(filters):
# 	conditions = []

# 	if filters.get("bulan"):
# 		bulan_map = {
# 			"Januari": 1, "Februari": 2, "Maret": 3, "April": 4,
# 			"Mei": 5, "Juni": 6, "Juli": 7, "Agustus": 8,
# 			"September": 9, "Oktober": 10, "November": 11, "Desember": 12
# 		}
# 		month_num = bulan_map.get(filters.get("bulan"))
# 		if month_num:
# 			conditions.append(f"MONTH(bkmp.posting_date) = {month_num}")

# 	if filters.get("tahun"):
# 		conditions.append("YEAR(bkmp.posting_date) = %(tahun)s")

# 	if filters.get("employee"):
# 		conditions.append("dbhkp.employee = %(employee)s")

# 	return " AND " + " AND ".join(conditions) if conditions else ""

# OLD
# import frappe
# from frappe import _
# from frappe.utils import add_days, cint, get_last_day, getdate

# BULAN_MAP = {
# 	"Januari": 1, "Februari": 2, "Maret": 3, "April": 4,
# 	"Mei": 5, "Juni": 6, "Juli": 7, "Agustus": 8,
# 	"September": 9, "Oktober": 10, "November": 11, "Desember": 12
# }


# def execute(filters=None):
# 	filters = frappe._dict(filters or {})
# 	columns = get_columns(filters)
# 	data = get_data(filters)
# 	return columns, data


# def get_columns(filters):
# 	columns = [
# 		{
# 			"label": _("No Transaksi"),
# 			"fieldname": "voucher_no",
# 			"fieldtype": "Dynamic Link",
# 			"options": "voucher_type",
# 			"width": 160,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Blok"),
# 			"fieldname": "blok",
# 			"fieldtype": "Data",
# 			"width": 120,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("NIK"),
# 			"fieldname": "nik",
# 			"fieldtype": "Data",
# 			"width": 120,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("ID Karyawan"),
# 			"fieldname": "employee",
# 			"fieldtype": "Link",
# 			"options": "Employee",
# 			"width": 150,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Nama Karyawan"),
# 			"fieldname": "employee_name",
# 			"fieldtype": "Data",
# 			"width": 280,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Nomor Rekening"),
# 			"fieldname": "norek_karyawan",
# 			"fieldtype": "Data",
# 			"width": 150,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Tanggal"),
# 			"fieldname": "posting_date",
# 			"fieldtype": "Date",
# 			"width": 120,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Kode Kegiatan"),
# 			"fieldname": "kode_kegiatan",
# 			"fieldtype": "Data",
# 			"width": 100,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Kegiatan"),
# 			"fieldname": "kegiatan",
# 			"fieldtype": "Data",
# 			"width": 350,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Hasil Kerja"),
# 			"fieldname": "hasil_kerja_qty",
# 			"fieldtype": "Float",
# 			"width": 100,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Brondolan (KG)"),
# 			"fieldname": "brondolan",
# 			"fieldtype": "Float",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Total Tonase"),
# 			"fieldname": "total_tonase",
# 			"fieldtype": "Float",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Satuan"),
# 			"fieldname": "satuan",
# 			"fieldtype": "Data",
# 			"width": 80,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Basis"),
# 			"fieldname": "basis",
# 			"fieldtype": "Float",
# 			"width": 80,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Rupiah/Satuan"),
# 			"fieldname": "rupiah_satuan",
# 			"fieldtype": "Currency",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Rp Premi"),
# 			"fieldname": "rp_premi",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Premi Brondolan"),
# 			"fieldname": "premi_brondolan",
# 			"fieldtype": "Currency",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Kondisi"),
# 			"fieldname": "kondisi",
# 			"fieldtype": "Data",
# 			"width": 100,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("Tipe"),
# 			"fieldname": "tipe",
# 			"fieldtype": "Data",
# 			"width": 80,
# 			"align": "left"
# 		},
# 		{
# 			"label": _("P.Upah"),
# 			"fieldname": "p_upah",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Subtotal Brondolan"),
# 			"fieldname": "subtotal_brondolan",
# 			"fieldtype": "Currency",
# 			"width": 150,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("P.Premi"),
# 			"fieldname": "p_premi",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Total"),
# 			"fieldname": "total",
# 			"fieldtype": "Currency",
# 			"width": 120,
# 			"align": "right"
# 		},
# 		{
# 			"label": _("Voucher Type"),
# 			"fieldname": "voucher_type",
# 			"fieldtype": "Link",
# 			"options": "DocType",
# 			"width": 120,
# 			"hidden": 1
# 		}
# 	]
# 	return columns


# def prepare_date_filters(filters):
# 	"""Hitung rentang tanggal sekali, lalu simpan di `filters`
# 	supaya bisa dipakai kedua query sebagai parameter.

# 	Rentang dibuat [date_start, date_end) (batas akhir eksklusif) sehingga
# 	tetap benar walaupun kolom posting_date bertipe Date maupun Datetime,
# 	dan MariaDB bisa memakai index (tidak membungkus kolom dengan MONTH()/YEAR()).
# 	"""
# 	tahun = cint(filters.get("tahun"))
# 	month_num = BULAN_MAP.get(filters.get("bulan"))

# 	filters["month_num"] = month_num
# 	filters["date_start"] = None
# 	filters["date_end"] = None

# 	if tahun and month_num:
# 		start = getdate(f"{tahun}-{month_num:02d}-01")
# 		filters["date_start"] = start
# 		filters["date_end"] = add_days(get_last_day(start), 1)
# 	elif tahun:
# 		filters["date_start"] = getdate(f"{tahun}-01-01")
# 		filters["date_end"] = getdate(f"{tahun + 1}-01-01")


# def build_conditions(filters, date_field, employee_field):
# 	conditions = []

# 	if filters.get("date_start"):
# 		conditions.append(f"{date_field} >= %(date_start)s AND {date_field} < %(date_end)s")
# 	elif filters.get("month_num"):
# 		# hanya bulan tanpa tahun: terpaksa memakai MONTH()
# 		conditions.append(f"MONTH({date_field}) = %(month_num)s")

# 	if filters.get("employee"):
# 		conditions.append(f"{employee_field} = %(employee)s")

# 	return " AND " + " AND ".join(conditions) if conditions else ""


# def get_conditions_epl(filters):
# 	return build_conditions(
# 		filters,
# 		"epl.posting_date",
# 		"epl.employee"
# 	)
 

# def get_conditions_employee(filters):
# 	conditions = []

# 	if filters.get("unit"):
# 		conditions.append("e.unit = %(unit)s")

# 	if filters.get("employment_type"):
# 		conditions.append("e.employment_type = %(employment_type)s")

# 	if filters.get("divisi"):
# 		conditions.append("e.divisi = %(divisi)s")

# 	return " AND " + " AND ".join(conditions) if conditions else ""


# def get_conditions_panen(filters):
# 	conditions = build_conditions(
# 		filters,
# 		"bkmp.posting_date",
# 		"dbhkp.employee"
# 	)

# 	if filters.get("unit"):
# 		conditions += " AND e.unit = %(unit)s"

# 	if filters.get("employment_type"):
# 		conditions += " AND e.employment_type = %(employment_type)s"

# 	if filters.get("divisi"):
# 		conditions += " AND e.divisi = %(divisi)s"

# 	return conditions


# def get_data(filters):
# 	prepare_date_filters(filters)

# 	bkm_filter = filters.get("bkm") or "All"

# 	data = []
# 	employee_totals = {}

# 	if bkm_filter in ("All", "Perawatan"):
# 		data += get_perawatan_data(filters)

# 	if bkm_filter in ("All", "Panen"):
# 		data += get_panen_data(filters)

# 	for row in data:
# 		employee = row['employee']
# 		if employee not in employee_totals:
# 			employee_totals[employee] = {
# 				'total_tonase': 0,
# 				'p_upah': 0,
# 				'p_premi': 0,
# 				'total': 0
# 			}

# 		employee_totals[employee]['voucher_type'] = row['voucher_type']
# 		employee_totals[employee]['total_tonase'] += row['total_tonase']
# 		employee_totals[employee]['satuan'] = row['satuan']
# 		employee_totals[employee]['p_upah'] += row['p_upah']
# 		employee_totals[employee]['p_premi'] += row['p_premi']
# 		employee_totals[employee]['total'] += row['total']

# 	final_data = []
# 	current_employee = None
# 	current_employee_name = ""

# 	def build_subtotal_row(employee):
# 		is_perawatan = employee_totals[employee]['voucher_type'] == "Buku Kerja Mandor Perawatan"
# 		return {
# 			'voucher_no': '',
# 			'blok': '',
# 			'nik': '',
# 			'employee_name': f"<b>Total {current_employee_name}</b>",
# 			'posting_date': '',
# 			'kegiatan': '',
# 			'hasil_kerja_qty': None,
# 			'brondolan': None,
# 			'satuan': '' if is_perawatan else employee_totals[employee]['satuan'],
# 			'basis': None,
# 			'rupiah_satuan': None,
# 			'rp_premi': None,
# 			'kondisi': '',
# 			'tipe': '',
# 			'total_tonase': None if is_perawatan else employee_totals[employee]['total_tonase'],
# 			'p_upah': employee_totals[employee]['p_upah'],
# 			'p_premi': employee_totals[employee]['p_premi'],
# 			'total': employee_totals[employee]['total'],
# 		}

# 	for row in sorted(data, key=lambda x: x['employee']):
# 		if current_employee != row['employee']:
# 			if current_employee:
# 				final_data.append(build_subtotal_row(current_employee))
# 			current_employee = row['employee']
# 			current_employee_name = row['employee_name']

# 		final_data.append(row)

# 	if current_employee:
# 		final_data.append(build_subtotal_row(current_employee))

# 	return final_data


# def get_perawatan_data(filters):
# 	"""Satu query JOIN menggantikan N+1 get_doc() di versi lama."""
# 	epl_conditions = get_conditions_epl(filters)
# 	employee_conditions = get_conditions_employee(filters)

# 	rows = frappe.db.sql("""
# 		SELECT
# 			agg.voucher_no,
# 			agg.voucher_type,
# 			agg.employee,
# 			agg.posting_date,
# 			agg.p_upah,
# 			agg.p_premi,
# 			bkm.blok,
# 			k.name AS kode_kegiatan,
# 			k.nm_kgt AS kegiatan,
# 			bkm.volume_basis AS basis,
# 			bkm.rupiah_basis AS rupiah_satuan,
# 			bkm.rupiah_premi AS rp_premi,
# 			e.no_ktp AS nik,
# 			e.bank_ac_no AS norek_karyawan,
# 			e.employee_name,
# 			k.uom AS satuan,
# 			det.qty AS hasil_kerja_qty

# 		FROM (
# 			SELECT
# 				epl.voucher_no,
# 				epl.voucher_type,
# 				epl.employee,
# 				MIN(epl.posting_date) AS posting_date,

# 				SUM(
# 					CASE
# 						WHEN epl.component_type = 'Upah'
# 						THEN epl.amount
# 						ELSE 0
# 					END
# 				) AS p_upah,

# 				SUM(
# 					CASE
# 						WHEN epl.component_type = 'Premi'
# 						THEN epl.amount
# 						ELSE 0
# 					END
# 					) AS p_premi

# 			FROM `tabEmployee Payment Log` epl

# 			WHERE epl.status = 'Approved'
# 				AND epl.voucher_type = 'Buku Kerja Mandor Perawatan'
# 				{epl_conditions}

# 			GROUP BY
# 				epl.voucher_no,
# 				epl.voucher_type,
# 				epl.employee

# 		) agg

# 		JOIN `tabBuku Kerja Mandor Perawatan` bkm
# 			ON bkm.name = agg.voucher_no

# 		JOIN `tabEmployee` e
# 			ON e.name = agg.employee
# 				{employee_conditions}

# 		LEFT JOIN `tabKegiatan` k
# 			ON k.name = bkm.kegiatan

# 		LEFT JOIN (
# 			SELECT
# 				parent,
# 				employee,
# 				SUM(qty) AS qty
# 			FROM `tabDetail BKM Hasil Kerja Perawatan`
# 			GROUP BY parent, employee
# 		) det
# 			ON det.parent = agg.voucher_no
# 			AND det.employee = agg.employee

# 		ORDER BY
# 			agg.employee,
# 			agg.posting_date,
# 			agg.voucher_no
# 	""".format(
# 			epl_conditions=epl_conditions,
# 			employee_conditions=employee_conditions
# 	), filters, as_dict=1)

# 	data = []
# 	for r in rows:
# 		p_upah = r.p_upah or 0
# 		p_premi = r.p_premi or 0

# 		data.append({
# 			'voucher_no': r.voucher_no,
# 			'blok': r.blok or '',
# 			'nik': r.nik or '',
# 			'employee': r.employee,
# 			'norek_karyawan': r.norek_karyawan or '',
# 			'employee_name': r.employee_name or '',
# 			'posting_date': r.posting_date,
# 			'kode_kegiatan': r.kode_kegiatan or '',
# 			'kegiatan': r.kegiatan or '',
# 			'hasil_kerja_qty': r.hasil_kerja_qty or 0,
# 			'brondolan': 0,
# 			'total_tonase': 0,
# 			'satuan': r.satuan or '',
# 			'basis': r.basis or 0,
# 			'rupiah_satuan': r.rupiah_satuan or 0,
# 			'rp_premi': r.rp_premi or 0,
# 			'kondisi': '',
# 			'tipe': '',
# 			'p_upah': p_upah,
# 			'p_premi': p_premi,
# 			'total': p_upah + p_premi,
# 			'voucher_type': r.voucher_type
# 		})

# 	return data


# def get_panen_data(filters):
# 	conditions = get_conditions_panen(filters)

# 	query = """
# 		SELECT
# 			bkmp.name as voucher_no,
# 			dbhkp.blok as blok,
# 			e.no_ktp as nik,
# 			dbhkp.employee as employee,
# 			e.employee_name as employee_name,
# 			e.bank_ac_no as norek_karyawan,
# 			bkmp.posting_date as posting_date,
# 			k.name AS kode_kegiatan,
# 			k.nm_kgt as kegiatan,
# 			dbhkp.jumlah_janjang as hasil_kerja_qty,
# 			dbhkp.qty_brondolan as brondolan,
# 			dbhkp.brondolan as premi_brondolan,
# 			dbhkp.brondolan_amount as subtotal_brondolan,
# 			dbhkp.qty as total_tonase,
# 			k.uom as satuan,
# 			bkmp.volume_basis as basis,
# 			bkmp.rupiah_basis as rupiah_satuan,
# 			0 as rp_premi,
# 			bkmp.status_panen as kondisi,
# 			IF(bkmp.manual_hk = 1, 'Manual', '') AS tipe,
# 			dbhkp.amount AS p_upah,
# 			0 AS p_premi,
# 			(dbhkp.amount + dbhkp.brondolan_amount) AS total,
# 			'Buku Kerja Mandor Panen' as voucher_type
# 		FROM `tabDetail BKM Hasil Kerja Panen` as dbhkp
# 		JOIN `tabBuku Kerja Mandor Panen` as bkmp ON bkmp.name = dbhkp.parent
# 		JOIN `tabEmployee` as e ON e.name = dbhkp.employee
# 		JOIN `tabKegiatan` as k ON k.name = bkmp.kegiatan
# 		WHERE bkmp.docstatus = 1
# 		{conditions}
# 		ORDER BY e.employee_name;
# 	""".format(conditions=conditions)

# 	rows = frappe.db.sql(query, filters, as_dict=1)

# 	data = []
# 	for row in rows:
# 		data.append({
# 			'voucher_no': row.voucher_no,
# 			'blok': row.blok or '',
# 			'nik': row.nik or '',
# 			'employee': row.employee,
# 			'norek_karyawan': row.norek_karyawan or '',
# 			'employee_name': row.employee_name or '',
# 			'posting_date': row.posting_date,
# 			'kode_kegiatan': row.kode_kegiatan or '',
# 			'kegiatan': row.kegiatan or '',
# 			'hasil_kerja_qty': row.hasil_kerja_qty or 0,
# 			'brondolan': row.brondolan or 0,
# 			'premi_brondolan': row.premi_brondolan or 0,
# 			'subtotal_brondolan': row.subtotal_brondolan or 0,
# 			'total_tonase': row.total_tonase or 0,
# 			'satuan': row.satuan or '',
# 			'basis': row.basis or 0,
# 			'rupiah_satuan': row.rupiah_satuan or 0,
# 			'rp_premi': row.rp_premi or 0,
# 			'kondisi': row.kondisi or '',
# 			'tipe': row.tipe or '',
# 			'p_upah': row.p_upah or 0,
# 			'p_premi': row.p_premi or 0,
# 			'total': row.total or 0,
# 			'voucher_type': row.voucher_type
# 		})

# 	return data
# OLD

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_last_day, getdate

BULAN_MAP = {
	"Januari": 1, "Februari": 2, "Maret": 3, "April": 4,
	"Mei": 5, "Juni": 6, "Juli": 7, "Agustus": 8,
	"September": 9, "Oktober": 10, "November": 11, "Desember": 12
}

CHUNK_SIZE = 1000


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(filters), get_data(filters)


def get_columns(filters):
	# (label, fieldname, fieldtype, width, align, options)
	spec = [
		("No Transaksi", "voucher_no", "Dynamic Link", 160, "left", "voucher_type"),
		("Blok", "blok", "Data", 120, "left", None),
		("NIK", "nik", "Data", 120, "left", None),
		("ID Karyawan", "employee", "Link", 150, "left", "Employee"),
		("Nama Karyawan", "employee_name", "Data", 280, "left", None),
		("Nomor Rekening", "norek_karyawan", "Data", 150, "left", None),
		("Tanggal", "posting_date", "Date", 120, "left", None),
		("Kode Kegiatan", "kode_kegiatan", "Data", 100, "left", None),
		("Kegiatan", "kegiatan", "Data", 350, "left", None),
		("Hasil Kerja", "hasil_kerja_qty", "Float", 100, "right", None),
		("Brondolan (KG)", "brondolan", "Float", 150, "right", None),
		("Total Tonase", "total_tonase", "Float", 150, "right", None),
		("Satuan", "satuan", "Data", 80, "left", None),
		("Basis", "basis", "Float", 80, "right", None),
		("Rupiah/Satuan", "rupiah_satuan", "Currency", 150, "right", None),
		("Rp Premi", "rp_premi", "Currency", 120, "right", None),
		("Premi Brondolan", "premi_brondolan", "Currency", 150, "right", None),
		("Kondisi", "kondisi", "Data", 100, "left", None),
		("Tipe", "tipe", "Data", 80, "left", None),
		("P.Upah", "p_upah", "Currency", 120, "right", None),
		("Subtotal Brondolan", "subtotal_brondolan", "Currency", 150, "right", None),
		("P.Premi", "p_premi", "Currency", 120, "right", None),
		("Total", "total", "Currency", 120, "right", None),
	]

	columns = []
	for label, fieldname, fieldtype, width, align, options in spec:
		col = {
			"label": _(label),
			"fieldname": fieldname,
			"fieldtype": fieldtype,
			"width": width,
			"align": align,
		}
		if options:
			col["options"] = options
		columns.append(col)

	columns.append({
		"label": _("Voucher Type"),
		"fieldname": "voucher_type",
		"fieldtype": "Link",
		"options": "DocType",
		"width": 120,
		"hidden": 1,
	})
	return columns


# --------------------------------------------------------------------------- #
# Filter helpers
# --------------------------------------------------------------------------- #

def prepare_date_filters(filters):
	"""Rentang tanggal [date_start, date_end) agar index posting_date bisa dipakai."""
	tahun = cint(filters.get("tahun"))
	month_num = BULAN_MAP.get(filters.get("bulan"))

	filters["month_num"] = month_num
	filters["date_start"] = None
	filters["date_end"] = None

	if tahun and month_num:
		start = getdate(f"{tahun}-{month_num:02d}-01")
		filters["date_start"] = start
		filters["date_end"] = add_days(get_last_day(start), 1)
	elif tahun:
		filters["date_start"] = getdate(f"{tahun}-01-01")
		filters["date_end"] = getdate(f"{tahun + 1}-01-01")


def build_conditions(filters, date_field, employee_field):
	conditions = []

	if filters.get("date_start"):
		conditions.append(f"{date_field} >= %(date_start)s AND {date_field} < %(date_end)s")
	elif filters.get("month_num"):
		# bulan tanpa tahun: terpaksa MONTH() (tidak bisa pakai index)
		conditions.append(f"MONTH({date_field}) = %(month_num)s")

	if filters.get("employee"):
		conditions.append(f"{employee_field} = %(employee)s")

	return " AND " + " AND ".join(conditions) if conditions else ""


def get_conditions_employee(filters):
	"""Dipakai bersama oleh Perawatan dan Panen (alias tabel: e)."""
	conditions = []

	if filters.get("unit"):
		conditions.append("e.unit = %(unit)s")
	if filters.get("employment_type"):
		conditions.append("e.employment_type = %(employment_type)s")
	if filters.get("divisi"):
		conditions.append("e.divisi = %(divisi)s")

	return " AND " + " AND ".join(conditions) if conditions else ""


def chunked(items, size=CHUNK_SIZE):
	items = list(items)
	for i in range(0, len(items), size):
		yield tuple(items[i:i + size])


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def get_data(filters):
	prepare_date_filters(filters)

	bkm_filter = filters.get("bkm") or "All"

	data = []
	if bkm_filter in ("All", "Perawatan"):
		data += get_perawatan_data(filters)
	if bkm_filter in ("All", "Panen"):
		data += get_panen_data(filters)

	# sort stabil: urutan dalam tiap karyawan tetap sama seperti sebelumnya
	data.sort(key=lambda r: r["employee"])

	final_data = []
	totals = None
	current_employee = None

	for row in data:
		if current_employee != row["employee"]:
			if totals:
				final_data.append(build_subtotal_row(totals))
			current_employee = row["employee"]
			totals = {
				"employee_name": row["employee_name"],
				"total_tonase": 0,
				"p_upah": 0,
				"p_premi": 0,
				"total": 0,
				"voucher_type": None,
				"satuan": "",
			}

		totals["voucher_type"] = row["voucher_type"]
		totals["satuan"] = row["satuan"]
		totals["total_tonase"] += row["total_tonase"]
		totals["p_upah"] += row["p_upah"]
		totals["p_premi"] += row["p_premi"]
		totals["total"] += row["total"]

		final_data.append(row)

	if totals:
		final_data.append(build_subtotal_row(totals))

	return final_data


def build_subtotal_row(t):
	is_perawatan = t["voucher_type"] == "Buku Kerja Mandor Perawatan"
	return {
		"voucher_no": "",
		"blok": "",
		"nik": "",
		"employee_name": f"<b>Total {t['employee_name']}</b>",
		"posting_date": "",
		"kegiatan": "",
		"hasil_kerja_qty": None,
		"brondolan": None,
		"satuan": "" if is_perawatan else t["satuan"],
		"basis": None,
		"rupiah_satuan": None,
		"rp_premi": None,
		"kondisi": "",
		"tipe": "",
		"total_tonase": None if is_perawatan else t["total_tonase"],
		"p_upah": t["p_upah"],
		"p_premi": t["p_premi"],
		"total": t["total"],
	}


# --------------------------------------------------------------------------- #
# Perawatan
# --------------------------------------------------------------------------- #

def get_perawatan_data(filters):
	"""
	Perubahan utama:
	- Filter karyawan (unit/employment_type/divisi) dipindah ke dalam agregasi,
	  jadi GROUP BY hanya memproses karyawan yang relevan.
	- Subquery `Detail BKM Hasil Kerja Perawatan` yang dulu di-GROUP BY untuk
	  SELURUH tabel kini hanya untuk voucher yang terpilih (WHERE parent IN ...).
	- Data BKM / Kegiatan diambil per batch lalu digabung di Python,
	  bukan JOIN besar.
	"""
	epl_conditions = build_conditions(filters, "epl.posting_date", "epl.employee")
	employee_conditions = get_conditions_employee(filters)

	agg_rows = frappe.db.sql(f"""
		SELECT
			epl.voucher_no,
			epl.voucher_type,
			epl.employee,
			e.employee_name,
			e.no_ktp AS nik,
			e.bank_ac_no AS norek_karyawan,
			MIN(epl.posting_date) AS posting_date,
			SUM(IF(epl.component_type = 'Upah', epl.amount, 0)) AS p_upah,
			SUM(IF(epl.component_type = 'Premi', epl.amount, 0)) AS p_premi
		FROM `tabEmployee Payment Log` epl
		JOIN `tabEmployee` e ON e.name = epl.employee
		WHERE epl.status = 'Approved'
			AND epl.voucher_type = 'Buku Kerja Mandor Perawatan'
			{epl_conditions}
			{employee_conditions}
		GROUP BY
			epl.voucher_no, epl.voucher_type, epl.employee,
			e.employee_name, e.no_ktp, e.bank_ac_no
	""", filters, as_dict=1)

	if not agg_rows:
		return []

	voucher_nos = {r.voucher_no for r in agg_rows}

	# --- header BKM ---
	bkm_map = {}
	for names in chunked(voucher_nos):
		for d in frappe.db.sql("""
			SELECT name, blok, kegiatan, volume_basis, rupiah_basis, rupiah_premi
			FROM `tabBuku Kerja Mandor Perawatan`
			WHERE name IN %(names)s
		""", {"names": names}, as_dict=1):
			bkm_map[d.name] = d

	# --- master kegiatan ---
	kegiatan_codes = {d.kegiatan for d in bkm_map.values() if d.kegiatan}
	kegiatan_map = {}
	for names in chunked(kegiatan_codes):
		for d in frappe.db.sql("""
			SELECT name, nm_kgt, uom
			FROM `tabKegiatan`
			WHERE name IN %(names)s
		""", {"names": names}, as_dict=1):
			kegiatan_map[d.name] = d

	# --- hasil kerja per (voucher, karyawan), hanya voucher terpilih ---
	det_map = {}
	for names in chunked(voucher_nos):
		for d in frappe.db.sql("""
			SELECT parent, employee, SUM(qty) AS qty
			FROM `tabDetail BKM Hasil Kerja Perawatan`
			WHERE parent IN %(names)s
			GROUP BY parent, employee
		""", {"names": names}, as_dict=1):
			det_map[(d.parent, d.employee)] = d.qty

	agg_rows.sort(key=lambda r: (r.employee, str(r.posting_date or ""), r.voucher_no))

	data = []
	for r in agg_rows:
		bkm = bkm_map.get(r.voucher_no)
		if not bkm:  # sama seperti INNER JOIN di versi lama
			continue

		keg = kegiatan_map.get(bkm.kegiatan) or {}
		p_upah = r.p_upah or 0
		p_premi = r.p_premi or 0

		data.append({
			"voucher_no": r.voucher_no,
			"blok": bkm.blok or "",
			"nik": r.nik or "",
			"employee": r.employee,
			"norek_karyawan": r.norek_karyawan or "",
			"employee_name": r.employee_name or "",
			"posting_date": r.posting_date,
			"kode_kegiatan": keg.get("name") or "",
			"kegiatan": keg.get("nm_kgt") or "",
			"hasil_kerja_qty": det_map.get((r.voucher_no, r.employee)) or 0,
			"brondolan": 0,
			"total_tonase": 0,
			"satuan": keg.get("uom") or "",
			"basis": bkm.volume_basis or 0,
			"rupiah_satuan": bkm.rupiah_basis or 0,
			"rp_premi": bkm.rupiah_premi or 0,
			"kondisi": "",
			"tipe": "",
			"p_upah": p_upah,
			"p_premi": p_premi,
			"total": p_upah + p_premi,
			"voucher_type": r.voucher_type,
		})

	return data


# --------------------------------------------------------------------------- #
# Panen
# --------------------------------------------------------------------------- #

def get_panen_data(filters):
	"""
	Perubahan: IFNULL langsung di SQL (tidak ada loop rebuild dict),
	ORDER BY dihapus (sorting dilakukan di get_data).
	"""
	conditions = build_conditions(filters, "bkmp.posting_date", "dbhkp.employee")
	conditions += get_conditions_employee(filters)

	rows = frappe.db.sql(f"""
		SELECT
			bkmp.name AS voucher_no,
			IFNULL(dbhkp.blok, '') AS blok,
			IFNULL(e.no_ktp, '') AS nik,
			dbhkp.employee AS employee,
			IFNULL(e.employee_name, '') AS employee_name,
			IFNULL(e.bank_ac_no, '') AS norek_karyawan,
			bkmp.posting_date AS posting_date,
			k.name AS kode_kegiatan,
			IFNULL(k.nm_kgt, '') AS kegiatan,
			IFNULL(dbhkp.jumlah_janjang, 0) AS hasil_kerja_qty,
			IFNULL(dbhkp.qty_brondolan, 0) AS brondolan,
			IFNULL(dbhkp.brondolan, 0) AS premi_brondolan,
			IFNULL(dbhkp.brondolan_amount, 0) AS subtotal_brondolan,
			IFNULL(dbhkp.qty, 0) AS total_tonase,
			IFNULL(k.uom, '') AS satuan,
			IFNULL(bkmp.volume_basis, 0) AS basis,
			IFNULL(bkmp.rupiah_basis, 0) AS rupiah_satuan,
			0 AS rp_premi,
			IFNULL(bkmp.status_panen, '') AS kondisi,
			IF(bkmp.manual_hk = 1, 'Manual', '') AS tipe,
			IFNULL(dbhkp.amount, 0) AS p_upah,
			0 AS p_premi,
			IFNULL(dbhkp.amount, 0) + IFNULL(dbhkp.brondolan_amount, 0) AS total,
			'Buku Kerja Mandor Panen' AS voucher_type
		FROM `tabBuku Kerja Mandor Panen` bkmp
		JOIN `tabDetail BKM Hasil Kerja Panen` dbhkp ON dbhkp.parent = bkmp.name
		JOIN `tabEmployee` e ON e.name = dbhkp.employee
		JOIN `tabKegiatan` k ON k.name = bkmp.kegiatan
		WHERE bkmp.docstatus = 1
			{conditions}
	""", filters, as_dict=1)

	rows.sort(key=lambda r: (r.employee, str(r.posting_date or ""), r.voucher_no))
	return rows