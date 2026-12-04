// Copyright (c) 2026, DAS and contributors
// For license information, please see license.txt

frappe.query_reports["Laporan Rekapitulasi PPN Pembelian TBS"] = {
	"filters": [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company"
		},
		{
			fieldname: "unit",
			label: __("Unit"),
			fieldtype: "Link",
			options: "Unit"
		},
		{
			fieldname: "doc_no",
			label: __("No. Dokumen"),
			fieldtype: "Link",
			options: "Purchase Invoice"
		},
		{
			fieldname: "supplier",
			label: __("Supplier"),
			fieldtype: "Link",
			options: "Supplier"
		},
		{
			fieldname: "from_date",
			label: __("Tanggal Dari"),
			fieldtype: "Date",
			reqd: 0
		},
		{
			fieldname: "to_date",
			label: __("Tanggal Sampai"),
			fieldtype: "Date",
			reqd: 0
		},
	]
};
