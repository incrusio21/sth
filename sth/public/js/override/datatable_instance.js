// desk.bundle (frappe.DataTable: dialog Get Items From, preview ledger) dan
// report.bundle (window.DataTable: Report View, Query Report) masing-masing
// membawa salinan frappe-datatable sendiri, dan tiap salinan menomori tabelnya
// dari 1. Nomor itu dipakai sebagai class pembatas CSS (.dt-instance-N), jadi
// dua tabel dari salinan berbeda bisa memakai class yang sama dan lebar serta
// perataan kolomnya saling menimpa: isi Report View bergeser dari headernya.
// Penomoran salinan report digeser jauh supaya tidak pernah bertemu. Salinan
// ketiga (data import) tidak terjangkau dari sini, tapi ia juga mulai dari 1,
// jadi salinan desk ikut digeser.
const JARAK_NOMOR = 100000;

[frappe.DataTable, window.DataTable]
	.filter((kelas, i, semua) => kelas && semua.indexOf(kelas) === i)
	.forEach((kelas, i) => {
		kelas.instances = (kelas.instances || 0) + JARAK_NOMOR * (i + 1);
	});
