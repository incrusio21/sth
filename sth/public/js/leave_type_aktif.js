// Leave Type bercentang Disabled tidak muncul lagi di pilihan leave_type.
// Leave Application punya filter sendiri di leave_application.js.
(() => {
	const leave_type_aktif = () => ({ filters: { disabled: 0 } });

	["Leave Allocation", "Compensatory Leave Request"].forEach((doctype) => {
		frappe.ui.form.on(doctype, {
			setup(frm) {
				frm.set_query("leave_type", leave_type_aktif);
			},
		});
	});

	frappe.ui.form.on("Leave Policy", {
		setup(frm) {
			frm.set_query("leave_type", "leave_policy_details", leave_type_aktif);
		},
	});
})();
