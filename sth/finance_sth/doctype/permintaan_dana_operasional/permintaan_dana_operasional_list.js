frappe.listview_settings["Permintaan Dana Operasional"] = {
	onload: function (listview) {
		listview.page.add_inner_button("Preview", function () {
			preview_dialog();
		});
	},

	primary_action: function () {
		this.new_doctype_dialog();
	},

	new_doctype_dialog() {
		let fields = [
			{
				label: __("Company"),
				fieldname: "company",
				fieldtype: "Link",
				options: "Company",
				reqd: 1,
				default: frappe.user_defaults.company
			},
			{
				label: __("Unit"),
				fieldname: "unit",
				fieldtype: "Link",
				options: "Unit",
				reqd: 1,
				get_query() {
					const company = new_d.get_value("company");

					return {
						filters: {
							company: company
						}
					};
				}
			},
			{
				label: __("Fiscal Year"),
				fieldname: "fiscal_year",
				fieldtype: "Link",
				options: "Fiscal Year",
				reqd: 1,
				async onchange() {
					// Tahun mulai Fiscal Year dipakai filter Months di bawah.
					const fiscal_year = new_d.get_value("fiscal_year");
					fiscal_year_start = null;
					if (fiscal_year) {
						const { message } = await frappe.db.get_value("Fiscal Year", fiscal_year, "year_start_date");
						fiscal_year_start = message?.year_start_date ? frappe.datetime.str_to_obj(message.year_start_date).getFullYear() : null;
					}

					// Kosongkan Months hanya kalau bulannya tidak berlaku untuk Fiscal Year ini.
					const months = new_d.get_value("months");
					if (months && !is_month_allowed(month_numbers[months])) {
						new_d.set_value("months", "");
					}
				},
			},
			{
				label: __("Months"),
				fieldname: "months",
				fieldtype: "Link",
				options: "Months",
				reqd: 1,
				get_query() {
					// PDO diajukan untuk bulan setelah bulan berjalan. Untuk Fiscal Year
					// tahun depan semua bulan boleh, supaya di bulan Desember tetap bisa
					// mengajukan PDO Januari dan seterusnya.
					if (is_month_allowed(1)) {
						return {};
					}

					return {
						filters: {
							month_number: [">", new Date().getMonth() + 1]
						}
					};
				}
			},
		];

		let fiscal_year_start = null;
		let month_numbers = {};

		function is_month_allowed(month_number) {
			const today = new Date();
			if (fiscal_year_start && fiscal_year_start > today.getFullYear()) return true;
			return month_number > today.getMonth() + 1;
		}

		// Isi otomatis bulan depan beserta Fiscal Year-nya (Desember -> Januari tahun depan).
		async function set_next_month() {
			const next_month = frappe.datetime.add_months(frappe.datetime.get_today(), 1);
			const next_month_number = frappe.datetime.str_to_obj(next_month).getMonth() + 1;

			const [months, fiscal_years] = await Promise.all([
				frappe.db.get_list("Months", { fields: ["name", "month_number"], limit: 12 }),
				frappe.db.get_list("Fiscal Year", {
					fields: ["name", "year_start_date"],
					filters: [
						["year_start_date", "<=", next_month],
						["year_end_date", ">=", next_month],
						["disabled", "=", 0],
					],
					limit: 1,
				}),
			]);
			months.forEach((m) => (month_numbers[m.name] = m.month_number));

			const fiscal_year = fiscal_years[0];
			if (!fiscal_year) {
				frappe.show_alert({ message: __("Fiscal Year untuk {0} belum ada", [frappe.datetime.str_to_user(next_month)]), indicator: "orange" });
				return;
			}

			fiscal_year_start = frappe.datetime.str_to_obj(fiscal_year.year_start_date).getFullYear();
			await new_d.set_value("fiscal_year", fiscal_year.name);
			const month = months.find((m) => m.month_number === next_month_number);
			if (month) await new_d.set_value("months", month.name);
		}

		let new_d = new frappe.ui.Dialog({
			title: __("Create New Permintaan Dana Operasional"),
			fields: fields,
			primary_action_label: __("Create & Continue"),
			async primary_action(values) {
				if (!values.istable) values.editable_grid = 0;
				const res = await frappe.db.get_value("Company", values.company, "*")
				Object.assign(values, {
					"bahan_bakar_debit_to": res.message.default_pdo_bahan_bakar_account,
					"bahan_bakar_credit_to": res.message.default_pdo_credit_account,
					"perjalanan_dinas_credit_to": res.message.default_pdo_credit_account,
					"kas_credit_to": res.message.default_pdo_credit_account,
					"dana_cadangan_credit_to": res.message.default_pdo_credit_account,
					"non_pdo_credit_to": res.message.default_pdo_credit_account,
					"posting_date": frappe.datetime.get_today(),
					"required_by": frappe.datetime.get_today()
				})
				frappe.db
					.insert({
						doctype: "Permintaan Dana Operasional",
						...values,
						fields: [{ fieldtype: "Section Break" }],
					})
					.then((doc) => {
						frappe.set_route("Form", "Permintaan Dana Operasional", doc.name);
					});
			},
			secondary_action_label: __("Cancel"),
			secondary_action() {
				new_d.hide();
				if (frappe.get_route()[0] === "Form") {
					frappe.set_route("List", "Permintaan Dana Operasional");
				}
			},
		});
		new_d.show();
		set_next_month();
	},
};


function preview_dialog() {

	const PDO_PRINT_FORMAT = "PF Preview PDO";

	let d = new frappe.ui.Dialog({
		title: __("Preview Permintaan Dana Operasional"),
		fields: [
			{
				label: __("PDO ID"),
				fieldname: "pdo_id",
				fieldtype: "Link",
				options: "Permintaan Dana Operasional",
				reqd: 1
			}
		],

		// primary_action_label: __("Preview Print"),
		primary_action_label: __("Preview PDO"),
		primary_action(values) {

			let print_url = `${window.location.origin}/printview?doctype=Permintaan Dana Operasional&name=${values.pdo_id}&format=${encodeURIComponent(PDO_PRINT_FORMAT)}&no_letterhead=0&trigger_print=0`;
			// const print_url = `/app/preview-pdo?pdo_name=${values.pdo_id}`;

			window.open(print_url, "_blank");

			d.hide();
		}
	});

	d.show();
}
