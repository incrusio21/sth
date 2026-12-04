frappe.ui.form.on('Daftar BPJS', {
	refresh: function(frm) {
		
	
		if (frm.doc.docstatus < 2)  {
			frm.add_custom_button(__('Get Employee'), function() {
				frm.disable_save();
				frappe.show_alert({
					message: __('Loading employees, please wait...'),
					indicator: 'blue'
				}, 5);
				
				frappe.call({
					doc: frm.doc,
					method: 'get_employee',
					freeze: true,
					freeze_message: __('Fetching employee data...'),
					callback: function(r) {
						frm.enable_save();
						frm.refresh_fields();
						frm.dirty()
						
						if (r.message) {
							frappe.show_alert({
								message: __('Successfully loaded {0} employee(s)', [r.message]),
								indicator: 'green'
							}, 5);
						}
					},
					error: function() {
						frm.enable_save();
						frappe.show_alert({
							message: __('Error loading employees'),
							indicator: 'red'
						}, 5);
					}
				});
			});
		}
		
		view_gl_entry(frm)
		buat_payment_voucher(frm)
		
	},
});

function view_gl_entry(frm){
	if(frm.doc.docstatus == 1){
		frm.add_custom_button(__('GL Entry'), () => {
			frappe.route_options = {
				voucher_no: frm.doc.name,
				voucher_type: frm.doc.jenis_bpjs,
				from_date: frm.doc.start_periode,
				to_date: frm.doc.end_periode,
				company: frm.doc.company
			};
			frappe.set_route('query-report', 'General Ledger');
		}, __('View'));
	}
}

// Pembayaran BPJS mengacu ke Daftar BPJS (sth.hr_customize.pembayaran_bpjs);
// Payment Entry baru mengisi rinciannya sendiri dari No Daftar BPJS.
function buat_payment_voucher(frm) {
	if (frm.doc.docstatus != 1) return;

	frm.add_custom_button(__('Payment Voucher'), () => {
		frappe.new_doc('Payment Entry', {
			payment_type: 'Internal Transfer',
			company: frm.doc.pt,
			tipe_transfer: 'Daftar BPJS',
			no_daftar_bpjs: frm.doc.name,
		});
	}, __('Create'));
}
