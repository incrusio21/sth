import frappe
from frappe.utils import cint, flt

# Commit tiap sekian slip supaya jalan yang terputus tidak mengulang dari nol.
COMMIT_TIAP = 50

# Field yang dibandingkan sebelum dan sesudah dihitung ulang.
DIBANDINGKAN = ("total_hari_dinas", "payment_days", "gross_pay", "total_deduction", "net_pay")


def get_slip_staff_up():
	return frappe.db.sql(
		"""
		select ss.name, ss.employee_name, {kolom}
		from `tabSalary Slip` ss
		join `tabEmployee` e on e.name = ss.employee
		where ss.docstatus = 0
			and ifnull(e.grade, '') not in ('', 'NON STAFF')
		order by ss.start_date, ss.name
		""".format(kolom=", ".join("ss." + f for f in DIBANDINGKAN)),
		as_dict=True,
	)


def tulis_tanpa_save(doc):
	"""Tulis slip yang sudah dihitung ulang langsung ke database.

	doc.save() menambah Version (history) dan menggeser modified. Di sini
	induk ditulis dengan db_update dan tiap tabel anak dengan
	update_child_table, yang juga menyisipkan baris baru dan menghapus baris
	yang sudah tidak ada. Tidak ada Version dan modified tidak berubah.
	"""
	doc.db_update()
	for df in doc.meta.get_table_fields():
		doc.update_child_table(df.fieldname, df)


def execute(terapkan=0):
	"""Hitung ulang Salary Slip draft staff up sesudah hari dinas masuk payment days.

	Sejak 32507c19, total_hari_dinas menghitung Attendance On Leave
	"Perjalanan Dinas" per hari (dulu jumlah Travel Request), dan payment days
	staff up (grade terisi dan bukan NON STAFF) = hari Present + hari dinas.
	Slip draft yang dibuat sebelum itu masih memegang angka lama, termasuk
	tunjangan makan, transport, dan komunikasi staf yang formulanya memakai
	total_hari_dinas.

	Slip dihitung ulang lewat validate (sama seperti waktu disimpan, termasuk
	PPh21), lalu hanya slip yang total_hari_dinas atau payment days-nya
	bergeser yang ditulis, tanpa doc.save() supaya tidak muncul di history
	dokumen. Slip Non Staf dan slip yang sudah submit tidak disentuh.

	Tidak didaftarkan di patches.txt. Jalankan sesudah 32507c19 terpasang dan
	server di-restart. Default-nya uji coba:

	    bench --site <site> execute sth.patches.hitung_ulang_hari_dinas_slip_draft.execute
	    bench --site <site> execute sth.patches.hitung_ulang_hari_dinas_slip_draft.execute \\
	        --kwargs "{'terapkan': 1}"
	"""
	terapkan = cint(terapkan)

	slips = get_slip_staff_up()
	if not slips:
		print("Tidak ada Salary Slip draft staff up, dilewati.")
		return

	print("{0} Salary Slip draft staff up dihitung ulang{1}.".format(
		len(slips), "" if terapkan else " (uji coba, tidak ditulis)"
	))

	berubah = []
	gagal = []
	titik = "hitung_ulang_hari_dinas"

	for d in slips:
		try:
			frappe.db.savepoint(titik)
			doc = frappe.get_doc("Salary Slip", d.name)
			doc.run_method("before_validate")
			doc.run_method("validate")

			selisih = {
				f: (flt(d.get(f), 2), flt(doc.get(f), 2))
				for f in DIBANDINGKAN
				if flt(d.get(f), 2) != flt(doc.get(f), 2)
			}
			# Hanya slip yang hari dinas / payment days-nya bergeser. Slip yang
			# angkanya berubah karena sebab lain (formula diganti, dsb.) dibiarkan.
			if not ({"total_hari_dinas", "payment_days"} & set(selisih)):
				frappe.db.rollback(save_point=titik)
				continue

			berubah.append((d, selisih))
			if terapkan:
				tulis_tanpa_save(doc)
			else:
				frappe.db.rollback(save_point=titik)
		except Exception as e:
			frappe.db.rollback(save_point=titik)
			if frappe.message_log:
				frappe.message_log.pop()
			gagal.append((d.name, frappe.utils.strip_html(str(e)).strip()))

		if terapkan and berubah and len(berubah) % COMMIT_TIAP == 0:
			frappe.db.commit()

	if terapkan:
		frappe.db.commit()

	print("")
	print("Selesai: {0} slip {1}, {2} gagal dihitung.".format(
		len(berubah), "ditulis ulang" if terapkan else "akan berubah", len(gagal)
	))

	for d, selisih in berubah[:100]:
		print("")
		print("{0}  {1}".format(d.name, d.employee_name))
		for f, (lama, baru) in selisih.items():
			print("  {0:18} {1:>16,.2f} -> {2:>16,.2f}".format(f, lama, baru))
	if len(berubah) > 100:
		print("")
		print("... dan {0} slip lain".format(len(berubah) - 100))

	if gagal:
		print("")
		print("Tidak bisa dihitung ulang, perlu dilihat sendiri:")
		for nama, sebab in gagal:
			print("  {0:45} {1}".format(nama, sebab[:150]))
