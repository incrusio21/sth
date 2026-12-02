import frappe
from frappe.utils import cint, flt

from sth.hr_customize.pph21 import get_komponen_pph21_ter, get_komponen_structure


def baris_pph21(doc, table, tipe):
	semua = {k.lower() for k in get_komponen_pph21_ter(tipe)}
	return [r for r in doc.get(table) if (r.salary_component or "").lower() in semua]


def perlu_dirapikan(doc):
	"""Ada baris PPh21 TER dobel, atau komponennya bukan milik Salary Structure slip."""
	gross_up, potongan = get_komponen_structure(doc.salary_structure)

	for table, tipe, komponen in (
		("earnings", "Earning", gross_up),
		("deductions", "Deduction", potongan),
	):
		baris = baris_pph21(doc, table, tipe)
		if len(baris) > 1:
			return True
		if baris and komponen and baris[0].salary_component != komponen:
			return True

	return False


def execute(terapkan=0):
	"""Simpan ulang Salary Slip draft yang baris PPh21 TER-nya dobel.

	Sampai PPh21 TER pindah ke sth, pph21_addons menambah baris gross up
	bernama tetap 'PPH21 TER Gross Up'. Sejak komponennya di-rename menjadi
	'PPH21 TER GROSS UP' (16 Nov 2026) nama itu tidak lagi sama persis di
	Python, jadi tiap slip disimpan ulang dari server baris barunya ditambahkan
	lagi, dan slip berstruktur 'PPH21 TER Gross Up-<unit>' punya dua komponen
	gross up sekaligus.

	sth.hr_customize.pph21.calculate_tax sekarang membuang baris sejenis yang
	bukan komponen Salary Structure slip, jadi cukup disimpan ulang. Hanya slip
	draft yang memang bermasalah yang disentuh.

	Jalankan sesudah pph21_addons dilepas dari site dan sth di-migrate. Tidak
	didaftarkan di patches.txt. Default-nya uji coba:

	    bench --site <site> execute sth.patches.rapikan_baris_pph21_ter_slip_draft.execute
	    bench --site <site> execute sth.patches.rapikan_baris_pph21_ter_slip_draft.execute \\
	        --kwargs "{'terapkan': 1}"
	"""
	terapkan = cint(terapkan)

	nama_slip = frappe.get_all(
		"Salary Slip", filters={"docstatus": 0}, pluck="name", order_by="start_date, name"
	)

	daftar = []
	for nama in nama_slip:
		doc = frappe.get_doc("Salary Slip", nama)
		if perlu_dirapikan(doc):
			daftar.append(nama)

	print("{0} dari {1} Salary Slip draft perlu dirapikan{2}.".format(
		len(daftar), len(nama_slip), "" if terapkan else " (uji coba, tidak disimpan)"
	))

	hasil, gagal = [], []
	titik = "rapikan_baris_pph21_ter"

	for nama in daftar:
		try:
			frappe.db.savepoint(titik)
			doc = frappe.get_doc("Salary Slip", nama)
			sebelum = [
				(r.salary_component, flt(r.amount))
				for r in baris_pph21(doc, "earnings", "Earning") + baris_pph21(doc, "deductions", "Deduction")
			]
			net_lama = flt(doc.net_pay)

			doc.flags.ignore_permissions = True
			if terapkan:
				doc.save()
			else:
				doc.run_method("validate")

			sesudah = [
				(r.salary_component, flt(r.amount))
				for r in baris_pph21(doc, "earnings", "Earning") + baris_pph21(doc, "deductions", "Deduction")
			]
			hasil.append((nama, sebelum, sesudah, net_lama, flt(doc.net_pay)))

			if not terapkan:
				frappe.db.rollback(save_point=titik)
		except Exception as e:
			frappe.db.rollback(save_point=titik)
			if frappe.message_log:
				frappe.message_log.pop()
			gagal.append((nama, frappe.utils.strip_html(str(e)).strip()))

	if terapkan:
		frappe.db.commit()

	for nama, sebelum, sesudah, net_lama, net_baru in hasil:
		print("")
		print("{0}  net pay {1:,.2f} -> {2:,.2f}".format(nama, net_lama, net_baru))
		print("  sebelum: {0}".format(", ".join("{0} {1:,.0f}".format(k, v) for k, v in sebelum)))
		print("  sesudah: {0}".format(", ".join("{0} {1:,.0f}".format(k, v) for k, v in sesudah)))

	print("")
	print("Selesai: {0} slip {1}, {2} gagal.".format(
		len(hasil), "disimpan ulang" if terapkan else "dihitung ulang", len(gagal)
	))
	for nama, sebab in gagal:
		print("  {0:45} {1}".format(nama, sebab[:150]))
