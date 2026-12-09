# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

"""PPh21 TER Salary Slip, dipindahkan dari app pph21_addons.

Rumus pajaknya sama dengan pph21_addons (pph21_core.calculate_tax). Yang
berubah cara menentukan komponennya: dulu nama komponen ditulis tetap
('PPH21 TER Gross Up' dan 'PPH21 TER'), sekarang diambil dari Salary
Structure slip, karena tiap struktur memakai komponen gross up sendiri
(contoh 'PPH21 TER Gross Up-Opr Kebun').

Nama tetap itu juga yang membuat baris gross up dobel: komponennya di-rename
menjadi 'PPH21 TER GROSS UP' (16 Nov 2026), MariaDB tidak membedakan huruf
besar-kecil tapi Python iya, jadi tiap slip disimpan baris baru ditambahkan.
Baris komponen PPh21 TER sejenis yang bukan milik struktur sekarang dibuang.
"""

import math

import frappe
from frappe.utils import flt, getdate

# Dipakai kalau Salary Structure slip tidak memuat komponen PPh21 TER,
# sama seperti perilaku pph21_addons dulu.
KOMPONEN_POTONGAN_DEFAULT = "PPH21 TER"
KOMPONEN_GROSS_UP_DEFAULT = "PPH21 TER Gross Up"
# Potongan yang mengurangi bruto PPh21 TER (mis. potongan keterlambatan uang kehadiran).
KOMPONEN_PENGURANG_BRUTO = "POTONGAN UANG KEHADIRAN (D)"

PTKP = {
	"TK0": 54_000_000,
	"TK1": 58_500_000,
	"TK2": 63_000_000,
	"TK3": 67_500_000,
	"K0": 58_500_000,
	"K1": 63_000_000,
	"K2": 67_500_000,
	"K3": 72_000_000,
}


def get_komponen_pph21_ter(tipe="Deduction"):
	"""Komponen PPh21 TER dinamai sendiri-sendiri per Salary Structure, jadi dicari dari namanya.

	Potongan dan gross up dibedakan dari tipe komponen, karena
	'PPH21 TER Gross Up' ikut mengandung 'PPH21 TER'.

	Selalu mengembalikan list yang tidak kosong supaya aman dipakai di klausa IN.
	"""
	komponen = frappe.get_all(
		"Salary Component",
		filters={"name": ["like", "%PPH21 TER%"], "type": tipe},
		pluck="name",
	)

	return sorted(set(komponen)) or [""]


def get_komponen_pph21_ter_gross_up():
	return get_komponen_pph21_ter("Earning")


def calculate_ptkp(pkp, pkp_status):
	"""Penghasilan kena pajak setahun sesudah dikurangi PTKP, dibulatkan ribuan."""
	ptkp = PTKP[pkp_status]
	pkp = pkp - ptkp if pkp > ptkp else 0

	return round(pkp, -3)


def calculate_pajak(pkp, use_npwp=True):
	"""Tarif progresif pasal 17. Tanpa NPWP dikali 1,2."""
	pkp = math.floor(pkp / 1000) * 1000
	if not pkp:
		return 0

	if pkp <= 60_000_000:
		pajak = pkp * 0.05
	elif pkp <= 250_000_000:
		pajak = 3_000_000 + ((pkp - 60_000_000) * 0.15)
	elif pkp <= 500_000_000:
		pajak = 31_500_000 + ((pkp - 250_000_000) * 0.25)
	else:
		pajak = 94_000_000 + ((pkp - 500_000_000) * 0.3)

	return math.ceil(pajak) if use_npwp else math.ceil(pajak) * 1.2


def get_tarif_ter(golongan):
	return frappe.db.sql(
		"""
		SELECT dter.tarif_pajak, dter.batas_bawah, dter.batas_atas
		FROM `tabDetail TER` dter
		WHERE dter.parent IN (
			SELECT dgolter.parent
			FROM `tabDetail Golongan TER` dgolter
			WHERE dgolter.status_golongan = %s
		)
		""",
		golongan,
		as_dict=1,
	)


def calculate_tarif_pajak_ter(golongan, brutto_gaji, month, year, employee, year_to_date, doc, use_npwp=True):
	daftar_tarif = get_tarif_ter(golongan)
	tarif = next(
		(r for r in daftar_tarif if flt(r.batas_bawah) <= brutto_gaji <= flt(r.batas_atas)),
		None,
	)
	if not tarif:
		return None

	tarif_pajak = flt(tarif.tarif_pajak)
	pph21_ter = round(flt(brutto_gaji * (tarif_pajak / 100) / ((100 - tarif_pajak) / 100)))

	# gross up bisa mendorong bruto ke lapisan tarif berikutnya
	bruto_baru = brutto_gaji + pph21_ter
	for row in daftar_tarif:
		if flt(row.batas_bawah) <= bruto_baru <= flt(row.batas_atas) and flt(row.tarif_pajak) != tarif_pajak:
			tarif_luber = flt(row.tarif_pajak)
			pph21_ter = round(flt(brutto_gaji * (tarif_luber / 100) / ((100 - tarif_luber) / 100)))

	if month == 12:
		biaya_jabatan_akhir_tahun = frappe.get_value(
			"Salary Structure Assignment",
			{"employee": doc.employee, "salary_structure": doc.salary_structure},
			"biaya_jabatan_akhir_tahun",
		)
		if biaya_jabatan_akhir_tahun:
			year_to_date = min(flt(year_to_date * 0.05), 6_000_000)

		pph21 = calculate_pajak(calculate_ptkp(year_to_date, golongan), use_npwp)

		pph_terbayar = frappe.db.sql(
			"""
			SELECT SUM(sd.amount)
			FROM `tabSalary Detail` sd
			LEFT JOIN `tabSalary Slip` sp ON sd.parent = sp.name
			WHERE sp.employee = %(employee)s
				AND sd.salary_component IN %(komponen)s
				AND sp.end_date <= %(akhir_nov)s
				AND sp.end_date > %(awal_tahun)s
				AND sp.docstatus = 1
			""",
			{
				"employee": employee,
				"komponen": get_komponen_pph21_ter("Deduction"),
				"akhir_nov": f"{year}-11-30",
				"awal_tahun": f"{year}-01-01",
			},
		)
		pph_terbayar = flt(pph_terbayar[0][0]) if pph_terbayar else 0

		if pph21:
			pph21_ter = pph21 - pph_terbayar

	return pph21_ter if use_npwp else pph21_ter * 1.2


def komponen_default(nama, tipe, abbr):
	"""Nama asli komponen default; dibuat kalau belum ada, seperti pph21_addons dulu."""
	nama_asli = frappe.db.get_value("Salary Component", nama, "name")
	if nama_asli:
		return nama_asli

	doc = frappe.new_doc("Salary Component")
	doc.salary_component = nama
	doc.salary_component_abbr = abbr
	doc.type = tipe
	doc.depends_on_payment_days = 1 if tipe == "Earning" else 0
	doc.is_tax_applicable = 0
	doc.insert(ignore_permissions=True)

	return doc.name


def get_komponen_structure(salary_structure):
	"""(komponen gross up, komponen potongan) PPh21 TER dari Salary Structure."""
	gross_up = potongan = None

	if salary_structure:
		structure = frappe.get_cached_doc("Salary Structure", salary_structure)
		earning = {k.lower() for k in get_komponen_pph21_ter("Earning")}
		deduction = {k.lower() for k in get_komponen_pph21_ter("Deduction")}

		gross_up = next(
			(r.salary_component for r in structure.earnings if (r.salary_component or "").lower() in earning),
			None,
		)
		potongan = next(
			(r.salary_component for r in structure.deductions if (r.salary_component or "").lower() in deduction),
			None,
		)

	return gross_up, potongan


def set_baris_pph21(doc, table, komponen, semua_komponen, amount):
	"""Satu baris komponen PPh21 TER di tabel slip, dengan amount ini.

	Baris komponen PPh21 TER sejenis yang lain (beda huruf besar-kecil, atau
	komponen gross up struktur lain) dibuang supaya tidak ada yang dobel.
	"""
	semua = {k.lower() for k in semua_komponen}
	semua.add(komponen.lower())

	baris = None
	sisa = []
	for row in doc.get(table):
		nama = (row.salary_component or "").lower()
		if nama not in semua:
			sisa.append(row)
		elif nama == komponen.lower() and not baris:
			baris = row
			sisa.append(row)

	if len(sisa) != len(doc.get(table)):
		doc.set(table, sisa)

	if not baris:
		baris = doc.append(table, {"salary_component": komponen})
		baris.abbr = frappe.db.get_value("Salary Component", komponen, "salary_component_abbr")

	baris.salary_component = komponen
	baris.amount = amount


def calculate_tax(doc, method=None):
	"""PPh21 TER Salary Slip (hook validate). Dulu pph21_addons.doctype_function.pph21_core.calculate_tax."""
	if not doc.pkp_status:
		return

	akhir = getdate(doc.end_date)
	bruto_gaji = sum(flt(row.amount) for row in doc.earnings if row.is_tax_applicable == 1)
	pengurang_bruto = sum(
		flt(row.amount)
		for row in doc.deductions
		if row.salary_component in KOMPONEN_PENGURANG_BRUTO
	)
	bruto_gaji = max(bruto_gaji - pengurang_bruto, 0)
	nominal_pph21_ter = flt(calculate_tarif_pajak_ter(
		doc.pkp_status,
		bruto_gaji,
		akhir.month,
		akhir.year,
		doc.employee,
		doc.year_to_date,
		doc,
		doc.npwp != "",
	))

	gross_up, potongan = get_komponen_structure(doc.salary_structure)

	is_gross_up = frappe.get_value(
		"Salary Structure Assignment",
		{"employee": doc.employee, "salary_structure": doc.salary_structure},
		"pph_21_gross_up",
	)
	if is_gross_up:
		gross_up = gross_up or komponen_default(KOMPONEN_GROSS_UP_DEFAULT, "Earning", "pphtergu")
		set_baris_pph21(doc, "earnings", gross_up, get_komponen_pph21_ter("Earning"), nominal_pph21_ter)

	potongan = potongan or komponen_default(KOMPONEN_POTONGAN_DEFAULT, "Deduction", "pphter")
	set_baris_pph21(doc, "deductions", potongan, get_komponen_pph21_ter("Deduction"), nominal_pph21_ter)
