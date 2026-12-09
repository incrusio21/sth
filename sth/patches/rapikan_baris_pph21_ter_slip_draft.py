import frappe
from frappe.utils import cint, flt

from sth.hr_customize.pph21 import (
	KOMPONEN_GROSS_UP_DEFAULT,
	KOMPONEN_POTONGAN_DEFAULT,
	get_komponen_pph21_ter,
	get_komponen_structure,
)

# Commit tiap sekian slip supaya jalan yang terputus tidak mengulang dari nol.
COMMIT_TIAP = 200


def get_slip_draft():
	return frappe.db.sql(
		"""
		select name, employee, salary_structure, exchange_rate,
			gross_pay, total_deduction, net_pay
		from `tabSalary Slip`
		where docstatus = 0
		order by start_date, name
		""",
		as_dict=True,
	)


def get_baris_pph21(slips):
	"""Baris Salary Detail PPh21 TER semua slip draft, per (slip, tabel)."""
	komponen = get_komponen_pph21_ter("Earning") + get_komponen_pph21_ter("Deduction")
	baris = frappe.db.sql(
		"""
		select name, parent, parentfield, salary_component, abbr, amount, idx
		from `tabSalary Detail`
		where parenttype = 'Salary Slip' and docstatus = 0
			and parentfield in ('earnings', 'deductions')
			and salary_component in %(komponen)s
		order by parent, parentfield, idx
		""",
		{"komponen": komponen},
		as_dict=True,
	)

	nama_slip = {s.name for s in slips}
	hasil = {}
	for b in baris:
		if b.parent in nama_slip:
			hasil.setdefault((b.parent, b.parentfield), []).append(b)
	return hasil


def nama_asli(komponen):
	return frappe.db.get_value("Salary Component", komponen, "name") if komponen else None


def rencana_tabel(baris, komponen, amount=None):
	"""(baris dipertahankan, baris dibuang, nilai baru) untuk satu tabel.

	Satu baris dipertahankan: yang komponennya sama dengan komponen target,
	kalau tidak ada baris pertama. Hasilnya sama dengan yang dibuat
	sth.hr_customize.pph21.set_baris_pph21 saat slip disimpan.
	"""
	simpan = next((b for b in baris if b.salary_component.lower() == komponen.lower()), baris[0])
	buang = [b for b in baris if b is not simpan]
	return simpan, buang, flt(simpan.amount) if amount is None else flt(amount)


def execute(terapkan=0):
	"""Rapikan baris PPh21 TER Salary Slip draft langsung di database.

	Sampai PPh21 TER pindah ke sth, pph21_addons menambah baris gross up
	bernama tetap 'PPH21 TER Gross Up'. Sejak komponennya di-rename menjadi
	'PPH21 TER GROSS UP' (16 Nov 2026) nama itu tidak lagi sama persis di
	Python, jadi tiap slip disimpan ulang dari server barisnya bertambah, dan
	slip berstruktur 'PPH21 TER Gross Up-<unit>' memegang dua komponen gross up.

	Versi pertama patch ini menyimpan ulang tiap slip, dan itu terlalu lama.
	Sekarang hasil yang sama ditulis langsung ke Salary Detail:

	- per tabel disisakan satu baris PPh21 TER dengan komponen milik Salary
	  Structure slip (atau komponen default kalau strukturnya tidak memuat
	  PPh21), baris sejenis yang lain dihapus;
	- nilai baris gross up disamakan dengan baris potongan PPh21 TER, karena
	  calculate_tax selalu mengisi keduanya dengan angka yang sama;
	- gross_pay dan total_deduction disesuaikan dengan selisihnya. net_pay
	  tidak berubah: semua komponen PPh21 TER dicentang Not Include Net Pay.

	Baris gross up hanya disentuh kalau Salary Structure Assignment-nya gross
	up, sama seperti calculate_tax. Angka PPh-nya sendiri tidak dihitung
	ulang; itu terjadi waktu slip disimpan berikutnya.

	Tidak didaftarkan di patches.txt. Default-nya uji coba:

	    bench --site <site> execute sth.patches.rapikan_baris_pph21_ter_slip_draft.execute
	    bench --site <site> execute sth.patches.rapikan_baris_pph21_ter_slip_draft.execute \\
	        --kwargs "{'terapkan': 1}"
	"""
	terapkan = cint(terapkan)

	slips = get_slip_draft()
	baris_per_tabel = get_baris_pph21(slips)

	gross_up_default = nama_asli(KOMPONEN_GROSS_UP_DEFAULT)
	potongan_default = nama_asli(KOMPONEN_POTONGAN_DEFAULT)
	abbr = dict(frappe.db.sql("select name, salary_component_abbr from `tabSalary Component`"))
	gross_up_ssa = {
		(r.employee, r.salary_structure): cint(r.pph_21_gross_up)
		for r in frappe.db.sql(
			"""
			select employee, salary_structure, pph_21_gross_up
			from `tabSalary Structure Assignment`
			where docstatus = 1
			order by from_date
			""",
			as_dict=True,
		)
	}
	komponen_struktur = {}

	diubah = []
	for slip in slips:
		if slip.salary_structure not in komponen_struktur:
			komponen_struktur[slip.salary_structure] = get_komponen_structure(slip.salary_structure)
		gross_up, potongan = komponen_struktur[slip.salary_structure]

		perubahan = []
		selisih_earnings = selisih_deductions = 0
		nilai_potongan = None

		baris_d = baris_per_tabel.get((slip.name, "deductions"))
		if baris_d:
			target = potongan or potongan_default or baris_d[0].salary_component
			simpan, buang, nilai = rencana_tabel(baris_d, target)
			nilai_potongan = nilai
			selisih_deductions -= sum(flt(b.amount) for b in buang)
			perubahan.append(("deductions", target, simpan, buang, nilai))

		baris_e = baris_per_tabel.get((slip.name, "earnings"))
		if baris_e and gross_up_ssa.get((slip.employee, slip.salary_structure)):
			target = gross_up or gross_up_default or baris_e[0].salary_component
			simpan, buang, nilai = rencana_tabel(baris_e, target, nilai_potongan)
			selisih_earnings += nilai - sum(flt(b.amount) for b in baris_e)
			perubahan.append(("earnings", target, simpan, buang, nilai))

		perlu = any(
			buang or simpan.salary_component != target or flt(simpan.amount) != nilai
			for _, target, simpan, buang, nilai in perubahan
		)
		if not perlu:
			continue

		diubah.append((slip, perubahan, selisih_earnings, selisih_deductions))

		if not terapkan:
			continue

		for parentfield, target, simpan, buang, nilai in perubahan:
			for b in buang:
				frappe.db.delete("Salary Detail", {"name": b.name})
			frappe.db.set_value(
				"Salary Detail",
				simpan.name,
				{"salary_component": target, "abbr": abbr.get(target), "amount": nilai},
				update_modified=False,
			)
			if not buang:
				continue
			# idx dirapatkan lagi supaya urutan baris di form tidak bolong
			for i, nama in enumerate(
				frappe.get_all(
					"Salary Detail",
					filters={"parent": slip.name, "parenttype": "Salary Slip", "parentfield": parentfield},
					order_by="idx",
					pluck="name",
				),
				1,
			):
				frappe.db.set_value("Salary Detail", nama, "idx", i, update_modified=False)

		kurs = flt(slip.exchange_rate) or 1
		gross_pay = flt(slip.gross_pay) + selisih_earnings
		total_deduction = flt(slip.total_deduction) + selisih_deductions
		frappe.db.set_value(
			"Salary Slip",
			slip.name,
			{
				"gross_pay": gross_pay,
				"base_gross_pay": flt(gross_pay * kurs),
				"total_deduction": total_deduction,
				"base_total_deduction": flt(total_deduction * kurs),
			},
			update_modified=False,
		)

		if len(diubah) % COMMIT_TIAP == 0:
			frappe.db.commit()

	if terapkan:
		frappe.db.commit()

	print("{0} dari {1} Salary Slip draft {2}.".format(
		len(diubah), len(slips), "dirapikan" if terapkan else "perlu dirapikan (uji coba, tidak disimpan)"
	))

	for slip, perubahan, selisih_e, selisih_d in diubah[:100]:
		print("")
		print("{0}  gross pay {1:+,.2f}  total deduction {2:+,.2f}".format(slip.name, selisih_e, selisih_d))
		for parentfield, target, simpan, buang, nilai in perubahan:
			lama = ", ".join(
				"{0} {1:,.0f}".format(b.salary_component, flt(b.amount)) for b in [simpan] + buang
			)
			print("  {0}: {1} -> {2} {3:,.0f}".format(parentfield, lama, target, nilai))
	if len(diubah) > 100:
		print("")
		print("... dan {0} slip lain".format(len(diubah) - 100))
