"""Impor master data ASOE dari "MASTER DATA ASOE Ver1.xlsx".

Hanya sheet yang tampil yang dibaca; sheet tersembunyi dilewati. Excel-nya tidak
disimpan di repo (sheet user berisi NIK karyawan), jadi path-nya diberikan saat
menjalankan:

	bench --site <site> execute sth.patches.impor_master_asoe.execute \
		--kwargs "{'berkas': '/path/MASTER DATA ASOE Ver1.xlsx'}"

Default-nya uji coba: semua ditulis lalu di-rollback, kecuali kendaraan (cost
center VRA-nya commit sendiri, jadi di uji coba hanya dicek). Tulis dengan
tambahan 'terapkan': 1.

Yang dikerjakan, berurutan:
1. Divisi TRAKSI-ASOE, KANTOR-ASOE, MILL-ABAM. Kode Excel "TRAKSI/KANTOR/MILL"
   tidak dipakai apa adanya karena KANTOR sudah milik TPRE; polanya mengikuti
   unit lain (TRAKSI-ASBE, MILL-TPRM).
2. 55 Blok yang sudah ada diganti nama ke kode Excel (keputusan user 10 Des
   2026). Pasangannya dicocokkan lewat luas dan jumlah pokok, dicek ulang di
   sini sebelum rename. Deskripsi dan Cost Center Blok ikut diganti karena Cost
   Center Blok dinamai dari Deskripsi. Link di SPB/Timbangan ikut lewat
   rename_doc.
3. Dua Blok TBM baru masuk sebagai Draft: Tahun Tanam di Excel kosong, dan
   Blok tidak boleh TBM tanpa Tahun Tanam.
4. TPH, Kemandoran, Gudang.
5. Divisi dan Kemandoran Employee yang NIK-nya (no_ktp) ketemu. Jabatan tidak
   disentuh: Excel dan produksi berbeda di beberapa orang, produksi dianggap benar.
6. Kendaraan yang belum ada.
"""

import frappe
import openpyxl
from frappe.utils import cint, flt

COMPANY = "PT. GLOBALINDO AGRO LESTARI"

# Kode divisi Excel -> (nama Divisi di sth, unit, flag)
DIVISI_BARU = {
	"TRAKSI": ("TRAKSI-ASOE", "ASOE", "traksi"),
	"KANTOR": ("KANTOR-ASOE", "ASOE", "kantor"),
	"MILL": ("MILL-ABAM", "ABAM", "mill"),
}

# Blok lama -> kode Excel, dicocokkan dari luas_areal & jumlah_pokok.
GANTI_BLOK = [
	("ASOE01A07a", "ASOEA07a"),
	("ASOE01A07b", "ASOEA07k"),
	("ASOE01A07c", "ASOEA07j"),
	("ASOE01A07d", "ASOEA07h"),
	("ASOE01A07e", "ASOEA07g"),
	("ASOE01B07a", "ASOEA07f"),
	("ASOE01B07b", "ASOEA07e"),
	("ASOE01B07c", "ASOEA07d"),
	("ASOE01B07d", "ASOEA07c"),
	("ASOE01C08a", "ASOEA08b"),
	("ASOE01C15a", "ASOEA15i"),
	("ASOE02C10a", "ASOEB10a"),
	("ASOE02C11a", "ASOEB11e"),
	("ASOE02D13a", "ASOEB13d"),
	("ASOE02D13b", "ASOEB13c"),
	("ASOE02D13c", "ASOEB13b"),
	("ASOE03E07a", "ASOEC07a"),
	("ASOE03E07b", "ASOEC07b"),
	("ASOE03E07C", "ASOEC07c"),
	("ASOE03E07d", "ASOEC07e"),
	("ASOE03E07e", "ASOEC07d"),
	("ASOE04F08a", "ASOED08a"),
	("ASOE09J18A", "ASOEE18a"),
	("ASOE10K08a", "ASOEI08a"),
	("ASOE10K09a", "ASOEI09b"),
	("ASOE10K09b", "ASOEI09c"),
	("ASOE10K09c", "ASOEI09d"),
	("ASOE11L09d", "ASOEJ09a"),
	("ASOE11L10a", "ASOEJ10b"),
	("ASOE11L10b", "ASOEJ10c"),
	("ASOE11L12a", "ASOEJ12d"),
	("ASOE13N09a", "ASOEF09a"),
	("ASOE13N10b", "ASOEF10b"),
	("ASOE13N10c", "ASOEF10c"),
	("ASOE13N10d", "ASOEF10d"),
	("ASOE13N10e", "ASOEF10e"),
	("ASOE13N10f", "ASOEF10f"),
	("ASOE13N10g", "ASOEF10g"),
	("ASOE13N10h", "ASOEF10h"),
	("ASOE13N10i", "ASOEF10i"),
	("ASOE13N10j", "ASOEF10j"),
	("ASOE13N10k", "ASOEF10k"),
	("ASOE14O10a", "ASOEG10a"),
	("ASOE14O10b", "ASOEG10b"),
	("ASOE14O10c", "ASOEG10c"),
	("ASOE14O10d", "ASOEG10d"),
	("ASOE14O10e", "ASOEG10e"),
	("ASOE15P10a", "ASOEH10a"),
	("ASOE15P10b", "ASOEH10b"),
	("ASOE15P10c", "ASOEH10c"),
	("ASOE15P10d", "ASOEH10d"),
	("ASOE15P10e", "ASOEH10e"),
	("ASOE15P10f", "ASOEH10f"),
	("ASOE15P10g", "ASOEH10g"),
	("ASOE15P11a", "ASOEH11i"),
]

# Jenis alat -> tipe_master, mengikuti mayoritas data yang sudah ada.
TIPE_MASTER = {
	"DT": "Dump Truck",
	"JP": "Kendaraan Umum",
	"TR": "Alat Berat",
	"GZ": "Mesin Dan Peralatan Workshop",
}


def execute(berkas, terapkan=0):
	terapkan = cint(terapkan)
	data = baca_excel(berkas)
	divisi = peta_divisi()
	try:
		buat_divisi(data["division"])
		ganti_nama_blok(data["block"])
		buat_blok_baru(data["block"], divisi)
		buat_tph(data["tph"], data["block"], divisi)
		kemandoran = buat_kemandoran(data["gang ok"], divisi)
		buat_gudang(data["warehouse"], divisi)
		isi_employee(data["user"], divisi, kemandoran)
	except Exception:
		frappe.db.rollback()
		raise

	if not terapkan:
		cek_kendaraan(data["vehicle"])
		frappe.db.rollback()
		print("\nUJI COBA - semua perubahan di atas di-rollback.")
		return

	frappe.db.commit()
	buat_kendaraan(data["vehicle"])
	frappe.db.commit()
	print("\nSELESAI - perubahan disimpan.")


def baca_excel(berkas):
	wb = openpyxl.load_workbook(berkas, data_only=True, read_only=True)
	hasil = {}
	for ws in wb.worksheets:
		if ws.sheet_state != "visible":
			continue
		baris = [r for r in ws.iter_rows(values_only=True) if any(c not in (None, "") for c in r)]
		# baris 1 judul, baris 2 header
		hasil[ws.title] = [[teks(c) for c in r] for r in baris[2:]]
	return hasil


def teks(nilai):
	if nilai is None:
		return None
	if isinstance(nilai, float) and nilai.is_integer():
		nilai = int(nilai)
	return str(nilai).strip() or None


def peta_divisi():
	peta = {k: v[0] for k, v in DIVISI_BARU.items()}
	for d in ("ASOE01", "ASOE02", "ASOE03"):
		peta[d] = d
	return peta


def nama_unit(unit):
	return frappe.get_cached_value("Unit", unit, "nama")


def buat_divisi(rows):
	for r in rows:
		kode, nama, deskripsi = r[3], r[4], r[5]
		if kode not in DIVISI_BARU:
			if not frappe.db.exists("Divisi", kode):
				frappe.throw(f"Divisi {kode} tidak ada di sth")
			continue
		nama_divisi, unit, flag = DIVISI_BARU[kode]
		if frappe.db.exists("Divisi", nama_divisi):
			print(f"Divisi {nama_divisi} sudah ada")
			continue
		doc = frappe.get_doc({
			"doctype": "Divisi",
			"divisi": nama_divisi,
			"unit": unit,
			"company": COMPANY,
			"estate": nama_unit(unit),
			"nama": nama,
			"deskripsi": deskripsi,
			"api_status": "Aktif",
			"plantation": 0 if flag == "mill" else 1,
			flag: 1,
		})
		doc.insert(ignore_permissions=True)
		print(f"Divisi {doc.name} dibuat")


def ganti_nama_blok(rows):
	excel = {r[3]: r for r in rows}
	abbr = frappe.get_cached_value("Company", COMPANY, "abbr")
	for lama, baru in GANTI_BLOK:
		r = excel.get(baru)
		if not r:
			frappe.throw(f"Kode {baru} tidak ada di sheet block")
		if frappe.db.exists("Blok", baru):
			print(f"Blok {baru} sudah ada, dilewati")
			continue
		b = frappe.db.get_value("Blok", lama, ["luas_areal", "jumlah_pokok", "divisi", "cost_center"], as_dict=True)
		if not b:
			frappe.throw(f"Blok {lama} tidak ada")
		if abs(flt(b.luas_areal) - flt(r[6])) > 0.011 or abs(flt(b.jumlah_pokok) - flt(r[7])) > 1.5 or b.divisi != r[2]:
			frappe.throw(f"Blok {lama} tidak cocok dengan {baru}: {b} vs {r}")

		frappe.rename_doc("Blok", lama, baru, force=True, show_alert=False)
		frappe.db.set_value("Blok", baru, {"blok": baru, "nama": r[4], "deskripsi": baru}, update_modified=False)

		cc_lama, cc_baru = f"{lama} - {abbr}", f"{baru} - {abbr}"
		if frappe.db.exists("Cost Center", cc_lama) and not frappe.db.exists("Cost Center", cc_baru):
			frappe.rename_doc("Cost Center", cc_lama, cc_baru, force=True, show_alert=False)
			frappe.db.set_value("Cost Center", cc_baru, "cost_center_name", baru, update_modified=False)
		if b.cost_center == cc_lama:
			frappe.db.set_value("Blok", baru, "cost_center", cc_baru, update_modified=False)
		print(f"Blok {lama} -> {baru}")


def buat_blok_baru(rows, divisi):
	lama = {baru for _, baru in GANTI_BLOK}
	for r in rows:
		kode = r[3]
		if kode in lama or frappe.db.exists("Blok", kode):
			continue
		doc = frappe.get_doc({
			"doctype": "Blok",
			"blok": kode,
			"nama": r[4],
			"deskripsi": r[5],
			"unit": "ASOE",
			"divisi": divisi[r[2]],
			"luas_areal": flt(r[6]),
			"jumlah_pokok": flt(r[7]),
			"tahun_tanam": r[8],
			"api_status": "Aktif",
		})
		doc.insert(ignore_permissions=True)
		print(f"Blok {doc.name} dibuat (Draft, status Excel {r[14]}, tahun tanam {r[8] or 'kosong'})")


def buat_tph(rows, blok_rows, divisi):
	blok = {(r[2], r[4]): r[3] for r in blok_rows}
	unit = nama_unit("ASOE")
	baru = 0
	for r in rows:
		kode = r[4]
		if frappe.db.exists("TPH", kode):
			continue
		kode_blok = blok.get((r[2], r[3]))
		if not kode_blok:
			frappe.throw(f"TPH {kode}: blok {r[3]} di {r[2]} tidak ada di sheet block")
		div = divisi[r[2]]
		frappe.get_doc({
			"doctype": "TPH",
			"kode": kode,
			"nama": r[5],
			"deskripsi": r[6],
			"blok": kode_blok,
			"divisi": div,
			"nama_divisi": frappe.get_cached_value("Divisi", div, "nama"),
			"kode_unit": "ASOE",
			"unit": unit,
			"status": "Aktif",
		}).insert(ignore_permissions=True)
		baru += 1
	print(f"TPH dibuat: {baru}")


def buat_kemandoran(rows, divisi):
	peta = {}
	for r in rows:
		kode, nama = r[4], r[5]
		peta[nama] = kode
		if frappe.db.exists("Kemandoran", kode):
			continue
		div = divisi[r[2]]
		frappe.get_doc({
			"doctype": "Kemandoran",
			"kode": kode,
			"nama": nama,
			"estate": nama_unit("ASOE"),
			"unit": "ASOE",
			"divisi": div,
			"nama_divisi": frappe.get_cached_value("Divisi", div, "nama"),
			"kelompok": r[3],
			"status": "Aktif",
		}).insert(ignore_permissions=True)
		print(f"Kemandoran {kode} dibuat")
	return peta


def buat_gudang(rows, divisi):
	abbr = frappe.get_cached_value("Company", COMPANY, "abbr")
	for r in rows:
		kode = r[5]
		if frappe.db.exists("Warehouse", {"warehouse_name": kode, "company": COMPANY}):
			print(f"Gudang {kode} sudah ada")
			continue
		doc = frappe.get_doc({
			"doctype": "Warehouse",
			"warehouse_name": kode,
			"company": COMPANY,
			"parent_warehouse": f"AllWarehouses-{abbr}",
			"unit": "ASOE",
			"divisi": divisi[r[2]],
		})
		doc.insert(ignore_permissions=True)
		print(f"Gudang {doc.name} dibuat ({r[6]})")


def isi_employee(rows, divisi, kemandoran):
	diisi, tidak_ketemu = 0, []
	for r in rows:
		if not r[4]:
			continue
		nik = r[7]
		emp = cari_employee(nik)
		if not emp:
			tidak_ketemu.append(f"{r[4]} {r[5]} ({nik})")
			continue
		nilai = {"divisi": divisi[r[2]]}
		if r[3]:
			nilai["kemandoran"] = kemandoran[r[3]]
		frappe.db.set_value("Employee", emp, nilai)
		diisi += 1
	print(f"Employee diisi divisi/kemandoran: {diisi}")
	for t in tidak_ketemu:
		print(f"  Employee tidak ketemu: {t}")


def cari_employee(nik):
	"""Cari Employee lewat no_ktp.

	Excel menyimpan NIK 16 digit sebagai angka, dan presisinya cuma 15 digit:
	digit terakhir jadi 0 (1271032904780001 -> 1271032904780000). Untuk NIK
	berakhiran 0 yang tidak ketemu persis, dicari lewat 15 digit awalnya, dan
	hanya dipakai kalau tepat satu Employee yang cocok.
	"""
	emp = frappe.db.get_value("Employee", {"no_ktp": nik, "company": COMPANY}, "name")
	if emp or not nik or len(nik) != 16 or not nik.endswith("0"):
		return emp

	kandidat = frappe.get_all(
		"Employee", {"no_ktp": ["like", nik[:15] + "_"], "company": COMPANY}, pluck="name"
	)
	if len(kandidat) == 1:
		print(f"  NIK {nik} terpotong di Excel, dicocokkan ke {kandidat[0]}")
		return kandidat[0]
	return None


def baris_kendaraan_baru(rows):
	for r in rows:
		if frappe.db.exists("Alat Berat Dan Kendaraan", r[2]):
			continue
		if r[6] not in TIPE_MASTER:
			frappe.throw(f"Kendaraan {r[2]}: tipe master untuk jenis {r[6]} belum ditentukan")
		yield r


def cek_kendaraan(rows):
	for r in baris_kendaraan_baru(rows):
		print(f"Kendaraan {r[2]} akan dibuat ({TIPE_MASTER[r[6]]}, plat {r[4] or '-'})")


def buat_kendaraan(rows):
	for r in baris_kendaraan_baru(rows):
		frappe.get_doc({
			"doctype": "Alat Berat Dan Kendaraan",
			"kode_item": r[2],
			"nama_item": r[3],
			"no_pol": r[4],
			"tipe_master": TIPE_MASTER[r[6]],
			"jenis_alat": r[6],
			"deskripsi": r[7],
			"pemilik": (r[9] or "").upper() or None,
			"unit": "ASOE",
			"company": COMPANY,
			"api_status": "Aktif",
			"kategori_api": "EPCS",
		}).insert(ignore_permissions=True)
		print(f"Kendaraan {r[2]} dibuat")
