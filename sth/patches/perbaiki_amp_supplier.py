"""Ubah "&amp;" / "&AMP;" jadi "&" di data Supplier yang sudah tersimpan.

Supplier baru sudah dibersihkan sendiri saat disimpan (sth.overrides.supplier.bersihkan_amp);
patch ini untuk yang terlanjur tersimpan. Hanya field teks polos (Data, Small Text, Text,
Long Text) di Supplier dan tabel anaknya. Text Editor/HTML tidak disentuh.

Default-nya uji coba (hanya menampilkan). Untuk menulis:
bench --site <site> execute sth.patches.perbaiki_amp_supplier.execute --kwargs "{'terapkan': 1}"
"""

import frappe

from sth.overrides.supplier import FIELD_TEKS_POLOS, ganti_amp


def execute(terapkan=0):
	doctypes = ["Supplier"] + [
		df.options for df in frappe.get_meta("Supplier").get_table_fields()
	]

	jumlah = 0
	for doctype in dict.fromkeys(doctypes):
		meta = frappe.get_meta(doctype)
		fields = [
			df.fieldname
			for df in meta.fields
			if df.fieldtype in FIELD_TEKS_POLOS and meta.has_field(df.fieldname)
		]
		if not fields:
			continue

		# collation tabel tidak peka huruf besar/kecil, jadi LIKE ini juga kena "&AMP;"
		kondisi = " or ".join(f"`{f}` like %(pola)s" for f in fields)
		filter_parent = "" if doctype == "Supplier" else " and parenttype = 'Supplier'"
		kolom = ", ".join(f"`{f}`" for f in fields)
		rows = frappe.db.sql(
			f"select name, {kolom} from `tab{doctype}` where ({kondisi}){filter_parent}",
			{"pola": "%&amp;%"},
			as_dict=True,
		)

		for row in rows:
			ubah = {}
			for f in fields:
				bersih = ganti_amp(row[f])
				if bersih != row[f]:
					ubah[f] = bersih
					print(f"{doctype} {row.name}.{f}: {row[f]!r} -> {bersih!r}")

			if ubah:
				jumlah += 1
				if terapkan:
					frappe.db.set_value(doctype, row.name, ubah, update_modified=False)

	if terapkan:
		frappe.db.commit()
		print(f"Selesai: {jumlah} baris diperbaiki.")
	else:
		print(f"Uji coba: {jumlah} baris akan diperbaiki. Jalankan dengan terapkan=1 untuk menulis.")
