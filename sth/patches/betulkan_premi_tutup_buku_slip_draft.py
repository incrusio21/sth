import frappe
from frappe.utils import cint, flt

from sth.hr_customize import get_premi_attendance_settings


def komponen_premi(premi, designation):
	return premi.salary_component \
		or get_premi_attendance_settings(premi.premi_type) \
		or designation.salary_component


def premi_lama(slip, designation):
	"""Tambahan premi menurut syarat lama set_addons_premi (sebelum dibetulkan)."""
	hasil = {}
	for p in designation.premi:
		if p.company == slip.company and p.premi_type not in ("Tutup Buku"):
			continue
		komponen = komponen_premi(p, designation)
		hasil[komponen] = hasil.get(komponen, 0) + flt(p.amount)
	return hasil


def premi_baru(slip, designation):
	"""Tambahan premi menurut set_addons_premi yang sekarang."""
	pilih = [
		p for p in designation.premi
		if p.premi_type == "Tutup Buku" and p.company == slip.company
	] or [
		p for p in designation.premi
		if p.premi_type == "Tutup Buku" and not p.company
	]
	hasil = {}
	for p in pilih:
		komponen = komponen_premi(p, designation)
		hasil[komponen] = hasil.get(komponen, 0) + flt(p.amount)
	return hasil


def slip_terdampak():
	slips = frappe.get_all(
		"Salary Slip",
		filters={"docstatus": 0},
		fields=["name", "company", "designation"],
		order_by="start_date, name",
	)

	hasil = []
	for s in slips:
		# actual_end_date bukan kolom DB (dihitung saat validate), jadi slip yang
		# berhenti di tengah periode ikut terpilih. Tidak apa: di slip itu
		# set_addons_premi tidak menambah premi, baris yang dibuang dibangun
		# ulang dari Employee Payment Log saja.
		if not s.designation:
			continue

		designation = frappe.get_cached_doc("Designation", s.designation)
		lama, baru = premi_lama(s, designation), premi_baru(s, designation)
		if lama == baru:
			continue

		selisih = {
			k: flt(baru.get(k)) - flt(lama.get(k))
			for k in set(lama) | set(baru)
			if flt(baru.get(k)) != flt(lama.get(k))
		}
		hasil.append(frappe._dict(name=s.name, selisih=selisih))

	return hasil


def execute(terapkan=0):
	"""Simpan ulang Salary Slip draft yang premi tambahannya salah hitung.

	set_addons_premi dulu menjumlahkan semua baris premi Designation kecuali
	baris non-Tutup Buku milik company slip. Designation yang punya baris untuk
	dua company (KR04: TML dan APTP) jadi mendapat Premi Tutup Buku dua kali
	dan Premi Hari Biasa company lain ikut masuk ke Premi Kehadiran.

	Hanya slip draft yang tambahan preminya berbeda antara syarat lama dan baru
	yang disentuh. Baris earnings komponen yang berubah dibuang dulu sebelum
	disimpan: remove_flexibel_payment tidak pernah membuang apa pun (nama
	field-nya salah ketik), jadi komponen yang tidak lagi dapat premi akan
	tertinggal dengan angka lama. Saat disimpan, baris itu dibangun ulang dari
	Employee Payment Log ditambah premi yang benar.

	Tidak didaftarkan di patches.txt. Default-nya uji coba:

	    bench --site <site> execute sth.patches.betulkan_premi_tutup_buku_slip_draft.execute
	    bench --site <site> execute sth.patches.betulkan_premi_tutup_buku_slip_draft.execute \\
	        --kwargs "{'terapkan': 1}"
	"""
	terapkan = cint(terapkan)
	daftar = slip_terdampak()

	print("{0} Salary Slip draft terdampak{1}.".format(
		len(daftar), "" if terapkan else " (uji coba, tidak disimpan)"
	))

	berubah, gagal = [], []
	titik = "betulkan_premi_tutup_buku"

	for d in daftar:
		try:
			frappe.db.savepoint(titik)
			doc = frappe.get_doc("Salary Slip", d.name)
			sebelum = {
				r.salary_component: flt(r.amount)
				for r in doc.earnings if r.salary_component in d.selisih
			}
			net_lama = flt(doc.net_pay)

			doc.set("earnings", [
				r for r in doc.earnings if r.salary_component not in d.selisih
			])
			doc.flags.ignore_permissions = True
			if terapkan:
				doc.save()
			else:
				doc.run_method("validate")

			sesudah = {
				r.salary_component: flt(r.amount)
				for r in doc.earnings if r.salary_component in d.selisih
			}
			berubah.append((d.name, sebelum, sesudah, net_lama, flt(doc.net_pay)))

			if not terapkan:
				frappe.db.rollback(save_point=titik)
		except Exception as e:
			frappe.db.rollback(save_point=titik)
			if frappe.message_log:
				frappe.message_log.pop()
			gagal.append((d.name, frappe.utils.strip_html(str(e)).strip()))

	if terapkan:
		frappe.db.commit()

	for nama, sebelum, sesudah, net_lama, net_baru in berubah:
		print("")
		print("{0}  net pay {1:,.2f} -> {2:,.2f}".format(nama, net_lama, net_baru))
		for k in sorted(set(sebelum) | set(sesudah)):
			print("  {0:40} {1:>14,.2f} -> {2:>14,.2f}".format(
				k, flt(sebelum.get(k)), flt(sesudah.get(k))
			))

	print("")
	print("Selesai: {0} slip {1}, {2} gagal.".format(
		len(berubah), "disimpan ulang" if terapkan else "dihitung ulang", len(gagal)
	))
	for nama, sebab in gagal:
		print("  {0:45} {1}".format(nama, sebab[:150]))
