// Copyright (c) 2025, DAS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Overtime Settings", {
	refresh(frm) {
        frm.set_query("unit", "component_details", (doc, cdt, cdn) => {
            let row = locals[cdt][cdn]

            return {
                filters: {
                    "company": row.company
                }
            }
        })
	},
});
