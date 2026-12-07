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
						render_ringkasan(frm);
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
		render_ringkasan(frm)

	},
});

// Ringkasan ikut berubah kalau baris detail disunting atau dihapus manual.
frappe.ui.form.on('Set Up BPJS Detail Table', {
	program: (frm) => render_ringkasan(frm),
	beban_karyawan: (frm) => render_ringkasan(frm),
	beban_perusahaan: (frm) => render_ringkasan(frm),
	set_up_bpjs_detail_table_remove: (frm) => render_ringkasan(frm),
});

// Total beban per program (JHT, JP, JKK, JKM untuk TK; satu program untuk KES)
// dari set_up_bpjs_detail_table. Dihitung di browser, tidak disimpan.
function render_ringkasan(frm) {
	const field = frm.get_field('ringkasan_html');
	if (!field) return;

	const rows = frm.doc.set_up_bpjs_detail_table || [];
	if (!rows.length) {
		field.$wrapper.html(`<div class="text-muted small">${__('Belum ada data. Klik Get Employee.')}</div>`);
		return;
	}

	const program = {};
	const karyawan = new Set();
	for (const row of rows) {
		const key = row.program || __('(Tanpa Program)');
		program[key] = program[key] || { karyawan: 0, perusahaan: 0 };
		program[key].karyawan += flt(row.beban_karyawan);
		program[key].perusahaan += flt(row.beban_perusahaan);
		if (row.employee) karyawan.add(row.employee);
	}

	const fmt = (v) => format_currency(v, frappe.defaults.get_default('currency'));
	const total = { karyawan: 0, perusahaan: 0 };
	const baris = Object.entries(program).map(([nama, v]) => {
		total.karyawan += v.karyawan;
		total.perusahaan += v.perusahaan;
		return `<tr>
			<td>${frappe.utils.escape_html(nama)}</td>
			<td class="text-right">${fmt(v.karyawan)}</td>
			<td class="text-right">${fmt(v.perusahaan)}</td>
			<td class="text-right">${fmt(v.karyawan + v.perusahaan)}</td>
		</tr>`;
	}).join('');

	field.$wrapper.html(`
		<div class="text-muted small" style="margin-bottom: 6px">
			${__('{0} karyawan', [karyawan.size])}
		</div>
		<table class="table table-bordered table-sm" style="margin-bottom: 0">
			<thead>
				<tr>
					<th>${__('Program')}</th>
					<th class="text-right">${__('Beban Karyawan')}</th>
					<th class="text-right">${__('Beban Perusahaan')}</th>
					<th class="text-right">${__('Total')}</th>
				</tr>
			</thead>
			<tbody>${baris}</tbody>
			<tfoot>
				<tr style="font-weight: 600">
					<td>${__('Total {0}', [frappe.utils.escape_html(frm.doc.jenis_bpjs || '')])}</td>
					<td class="text-right">${fmt(total.karyawan)}</td>
					<td class="text-right">${fmt(total.perusahaan)}</td>
					<td class="text-right">${fmt(total.karyawan + total.perusahaan)}</td>
				</tr>
			</tfoot>
		</table>
	`);
}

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
