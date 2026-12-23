// Copyright (c) 2026, DAS and contributors
// For license information, please see license.txt

frappe.query_reports["Laporan Stock Gudang"] = {
	"filters": [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_default("company"),
		},
		{
			fieldname: "unit",
			label: __("Unit"),
			fieldtype: "Link",
			options: "Unit",
			get_query: function () {
				let company = frappe.query_report.get_filter_value("company");

				return {
					filters: {
						company: company,
						// mill: 1,
					},
				};
			},
		},
		{
			fieldname: "kelompok_barang",
			label: __("Kelompok Barang"),
			fieldtype: "Link",
			options: "Item Group",
			get_query: function () {
				return {
					filters: {
						is_group: 1,
					}
				}
			}
		},
		{
			fieldname: "gudang",
			label: __("Gudang"),
			fieldtype: "Link",
			options: "Warehouse",
			get_query: function () {
				let unit = frappe.query_report.get_filter_value("unit");

				return {
					filters: {
						unit: unit,
					},
				};
			},
		},
		{
			fieldname: "periode",
			label: __("Periode"),
			fieldtype: "Link",
			options: "Fiscal Year",
			reqd: 1,
			default: frappe.defaults.get_user_default("fiscal_year"),
		},
		{
			fieldname: "tanggal_cut_off",
			label: __("Tanggal Cut Off"),
			fieldtype: "Date",
		},
	]
};
