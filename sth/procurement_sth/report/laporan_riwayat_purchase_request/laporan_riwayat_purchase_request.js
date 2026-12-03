// Copyright (c) 2025, DAS and contributors
// For license information, please see license.txt

frappe.query_reports["Laporan Riwayat Purchase Request"] = {
	"filters": [
		{
			fieldname: "no_pr_sr",
			label: __("No. PR / SR"),
			fieldtype: "Link",
			options: "Material Request"
		},
		{
			fieldname: "status_po",
			label: __("Status PO"),
			fieldtype: "Select",
			options: [
				"",
				"Draft",
				"On Hold",
				"To Receive and Bill",
				"To Bill",
				"To Receive",
				"Completed",
				"Cancelled",
				"Closed",
				"Delivered",
			]
		},
		{
			fieldname: "status_bayar_pe",
			label: __("Status Bayar"),
			fieldtype: "Select",
			options: [
				"",
				"Draft",
				"Submitted",
				"Cancelled",
			]
		},
		{
			fieldname: "company",
			label: __("Perusahaan"),
			fieldtype: "Link",
			options: "Company"
		},
		{
			fieldname: "item_code",
			label: __("Nama Barang"),
			fieldtype: "Link",
			options: "Item"
		},
		{
			fieldname: "supplier",
			label: __("Supplier"),
			fieldtype: "Link",
			options: "Supplier"
		},
		{
			fieldname: "close_po_sr",
			label: __("Close PO/SR"),
			fieldtype: "Check",
		},
		{
			fieldname: "close_pr_sr",
			label: __("Close PR/SR"),
			fieldtype: "Check",
		},
		{
			fieldname: "retur",
			label: __("Retur"),
			fieldtype: "Check",
		},
	]
};
