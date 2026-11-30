import frappe

FIELD_HARI = "attendance_tidak_present_include_gaji_pokok"
CUSTOM_FIELDS = (
	"Salary Slip-" + FIELD_HARI,
	# centang Leave Type yang sempat dipasang lalu dibatalkan
	"Leave Type-hari_libur",
	"Leave Type-hari_sakit",
)
KONDISI_BUKAN_PKWT = 'employment_type not in ("PKWTT", "PKWT")'


def kondisi_asal(kondisi):
	"""Kebalikan gabung_kondisi() milik patch lama gaji_pokok_tanpa_allocation_pkwt."""
	kondisi = (kondisi or "").strip()
	if kondisi == KONDISI_BUKAN_PKWT:
		return ""

	akhiran = ") and " + KONDISI_BUKAN_PKWT
	if kondisi.startswith("(") and kondisi.endswith(akhiran):
		return kondisi[1 : -len(akhiran)]

	return kondisi


def cabut_baris_salary_structure():
	"""Hapus baris salinan PKWTT/PKWT dan pulihkan kondisi baris aslinya."""
	salinan = frappe.db.sql(
		"""
		select name, parent, idx from `tabSalary Detail`
		where parenttype = 'Salary Structure' and parentfield = 'earnings'
			and formula like %(field)s
		order by parent, idx desc
		""",
		{"field": f"%{FIELD_HARI}%"},
		as_dict=True,
	)

	structures = set()
	for row in salinan:
		frappe.db.delete("Salary Detail", row.name)
		# baris di bawahnya kembali naik satu
		frappe.db.sql(
			"""
			update `tabSalary Detail` set idx = idx - 1
			where parenttype = 'Salary Structure' and parentfield = 'earnings'
				and parent = %(parent)s and idx > %(idx)s
			""",
			{"parent": row.parent, "idx": row.idx},
		)
		structures.add(row.parent)

	asli = frappe.db.sql(
		"""
		select name, parent, `condition` from `tabSalary Detail`
		where parenttype = 'Salary Structure' and parentfield = 'earnings'
			and `condition` like %(kondisi)s
		""",
		{"kondisi": f"%{KONDISI_BUKAN_PKWT}%"},
		as_dict=True,
	)
	for row in asli:
		baru = kondisi_asal(row.condition)
		if baru != (row.condition or "").strip():
			frappe.db.set_value("Salary Detail", row.name, "condition", baru, update_modified=False)
			structures.add(row.parent)

	for name in structures:
		frappe.clear_document_cache("Salary Structure", name)

	print(f"Baris salinan GAJI POKOK PKWTT/PKWT dihapus: {len(salinan)}")
	print(f"Salary Structure dipulihkan: {', '.join(sorted(structures)) or '-'}")
	return structures


def slip_draft_terdampak(structures):
	"""Slip draft PKWTT/PKWT yang memakai Salary Structure yang dipulihkan.

	Hanya mereka yang kena baris salinan; slip lain tidak disentuh supaya nilainya
	tidak ikut bergeser karena dihitung ulang dengan data terkini.
	"""
	if not structures:
		return []

	return frappe.db.sql(
		"""
		select s.name from `tabSalary Slip` s
		join `tabEmployee` e on e.name = s.employee
		where s.docstatus = 0
			and e.employment_type in ('PKWTT', 'PKWT')
			and s.salary_structure in %(ss)s
		order by s.start_date, s.name
		""",
		{"ss": tuple(structures)},
		pluck=True,
	)


def execute():
	"""Cabut GAJI POKOK dua lapis PKWTT/PKWT dan field Attendance Tidak Present
	Include Gaji Pokok.

	Baris GAJI POKOK yang menambah field itu untuk PKWTT/PKWT ternyata salah;
	holiday_days tetap hanya dari Leave Type yang bukan LWP. Patch lama
	gaji_pokok_tanpa_allocation_pkwt sudah dikeluarkan dari patches.txt; site
	yang sempat menjalankannya dipulihkan di sini, begitu juga centang Hari
	Libur/Hari Sakit di Leave Type. Aman dijalankan ulang.
	"""
	structures = cabut_baris_salary_structure()
	slips = slip_draft_terdampak(structures)

	for name in CUSTOM_FIELDS:
		if frappe.db.exists("Custom Field", name):
			frappe.delete_doc("Custom Field", name, ignore_permissions=True)
			print(f"Custom Field {name} dihapus.")

	frappe.clear_cache(doctype="Salary Slip")
	frappe.clear_cache(doctype="Leave Type")
	from sth.overrides.salary_slip import LEAVE_CODE_MAP

	frappe.cache().delete_value(LEAVE_CODE_MAP)
	frappe.db.commit()

	berhasil, gagal = 0, []
	for name in slips:
		try:
			doc = frappe.get_doc("Salary Slip", name)
			doc.flags.ignore_permissions = True
			doc.save()
			frappe.db.commit()
			berhasil += 1
		except Exception as e:
			frappe.db.rollback()
			frappe.clear_last_message()
			gagal.append(f"{name}: {frappe.utils.strip_html(str(e))[:150]}")

	print(f"Salary Slip draft disimpan ulang: {berhasil} dari {len(slips)}")
	for g in gagal:
		print("   GAGAL", g)
