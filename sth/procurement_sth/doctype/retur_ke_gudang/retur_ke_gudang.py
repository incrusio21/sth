# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import flt

from sth.procurement_sth.utils import (
	TOLERANSI_JUMLAH,
	faktor_konversi,
	isi_faktor_konversi,
	jumlah_stok,
)

class ReturKeGudang(Document):
	def validate(self):
		isi_faktor_konversi(self)
		self.validate_qty()

	def on_submit(self):
		self.create_ste()
		self.update_items_return(method="submit")
	
	def on_cancel(self):
		# Retur sebelum 278b0bd4 menyimpan nomornya di retur_ke_gudang, bukan references.
		ste_list = frappe.get_all(
			"Stock Entry",
			filters={"docstatus": 1},
			or_filters={"references": self.name, "retur_ke_gudang": self.name},
			pluck="name",
		)
		for name in ste_list:
			frappe.get_doc("Stock Entry", name).cancel()
		self.update_items_return(method="cancel")


	def validate_qty(self):
		for row in self.items:
			if flt(row.jumlah) == 0:
				frappe.throw(f"Jumlah barang {row.nama_barang} tidak boleh 0")
			
			# jumlah_maksimal ditarik dalam satuan baris pengeluarannya
			maksimal = flt(row.jumlah_maksimal) * faktor_konversi(self.baris_pengeluaran(row))
			if jumlah_stok(row) > maksimal + TOLERANSI_JUMLAH:
				frappe.throw(f"Jumlah barang melebihi maksimal yang dikembalikan")
			


	def baris_pengeluaran(self, row):
		return frappe.db.get_value(
			"Pengeluaran Barang Item", row.reference, ["jumlah_retur", "conversion_factor"], as_dict=True
		) or frappe._dict()

	def update_items_return(self,method):
		"""jumlah_retur dicatat dalam satuan baris pengeluarannya."""
		for row in self.items:
			pengeluaran = self.baris_pengeluaran(row)
			retur = jumlah_stok(row) / faktor_konversi(pengeluaran)
			arah = 1 if method == "submit" else -1
			jumlah_retur = flt(flt(pengeluaran.jumlah_retur) + arah * retur, 9)
			frappe.db.set_value("Pengeluaran Barang Item",row.reference,"jumlah_retur",jumlah_retur,update_modified=False)
		
		frappe.get_doc("Pengeluaran Barang",self.no_pengeluaran).update_return_percentage()

	@frappe.whitelist()
	def set_items(self):
		self.items = []

		if not self.validate_document_pengeluaran():
			return

		items = frappe.get_all("Pengeluaran Barang Item",{"parent":self.no_pengeluaran},["kode_barang","satuan","conversion_factor","(jumlah - jumlah_retur) as jumlah","(jumlah - jumlah_retur) as jumlah_maksimal","blok as kode_blok","name as reference","jumlah as jumlah_pengeluaran"])

		for row in items:
			child = self.append("items",row)
			child.nama_barang = frappe.db.get_value("Item",row.kode_barang,"item_name")

	def validate_document_pengeluaran(self):
		company,status,return_percent = frappe.db.get_value("Pengeluaran Barang",self.no_pengeluaran, ["pt_pemilik_barang","status","return_percentage"])
		if company != self.pemilik or status == "Closed" or return_percent == 100:
			return False
		return True

	def create_ste(self):
		def postprocess(source,target):
			target.stock_entry_type = "Material Receipt"

			update_fields = (
				"item_name",
				"stock_uom",
				"description",
				"expense_account",
				"cost_center",
				"conversion_factor",
				"barcode",
				"basic_rate"
			)

			for item in target.items:
				item_details = target.get_item_details(
					frappe._dict(
						{
							"item_code": item.item_code,
							"company": target.company,
							"project": target.project,
							"uom": item.uom,
						}
					),
					for_update=True,
				)

				for field in update_fields:
					if not item.get(field):
						item.set(field, item_details.get(field))
					if field == "conversion_factor" and item.uom == item_details.get("stock_uom"):
						item.set(field, item_details.get(field))

			target.run_method("set_missing_values")


		def update_item(source,target,source_parent):
			target.t_warehouse = source_parent.gudang
			

		mapper = {
			"Retur Ke Gudang": {
				"doctype": "Stock Entry",
				"field_map": {
					"name":"references",
					"doctype": "reference_doctype",
					"pemilik":"company",
					"tanggal": "posting_date"

				}
			},

			"Retur Items": {
				"doctype": "Stock Entry Detail",
				"field_map": {
					"kode_barang":"item_code",
					"nama_barang":"item_name",
					"jumlah": "qty",
					"satuan": "uom"
				},
				"postprocess": update_item
			}
		}

		doc = get_mapped_doc("Retur Ke Gudang",self.name,mapper,None,postprocess,True)

		source_doc = frappe.get_doc("Pengeluaran Barang",self.no_pengeluaran)

		for row in doc.items:
			for source_row in source_doc.items:
				if row.item_code == source_row.kode_barang:
					row.expense_account = source_row.account

		doc.insert()
		doc.submit()
