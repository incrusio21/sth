import frappe
from frappe.utils import cint


def execute(terapkan=0):
	"""Kembalikan label field Nilai Bunga Transaksi Berulang ke "Nilai Bunga".

	nilai_bunga bertipe Currency dan dipakai sebagai nominal Rupiah (Total Kredit,
	jadwal leasing, jurnal Biaya Bunga Leasing), tapi di site labelnya tampil
	"Nilai Bunga (%)". Label itu tidak ada di transaksi_berulang.json, jadi
	asalnya Property Setter dari Customize Form; patch ini menghapusnya. Kalau
	tidak ada Property Setter, terjemahan "Nilai Bunga" ikut dicetak supaya
	sumber lainnya kelihatan.

	Default-nya uji coba; tulis dengan --kwargs "{'terapkan': 1}".
	"""
	setter = frappe.get_all(
		"Property Setter",
		filters={"doc_type": "Transaksi Berulang", "field_name": "nilai_bunga", "property": "label"},
		fields=["name", "value"],
	)
	for ps in setter:
		print(f"Property Setter {ps.name}: label = {ps.value!r}")

	if not setter:
		print("Tidak ada Property Setter label untuk nilai_bunga")
		for tr in frappe.get_all(
			"Translation", filters={"source_text": "Nilai Bunga"}, fields=["name", "language", "translated_text"]
		):
			print(f"Translation {tr.name} ({tr.language}): {tr.translated_text!r}")
		return

	if cint(terapkan):
		for ps in setter:
			frappe.delete_doc("Property Setter", ps.name, ignore_permissions=True)
		frappe.clear_cache(doctype="Transaksi Berulang")
		frappe.db.commit()

	print(f"{len(setter)} Property Setter {'dihapus' if cint(terapkan) else 'akan dihapus (uji coba)'}")
