"""Isi Sebelum Retur dan Qty Retur saja di Sounding CPO dan Palm Kernel.

Tidak didaftarkan di patches.txt. Jalankan manual sesudah migrate:

    bench --site <site> execute sth.patches.hitung_retur_sounding.execute

Default-nya uji coba, mulai 1 Desember 2026. Tulis dengan

    --kwargs "{'terapkan': 1}"

Bisa ditambah 'sejak' dan 'unit'. Produksi, OER/KER, stock awal, dan Stock Entry
tidak disentuh; untuk menghitung ulang semuanya pakai
hitung_ulang_sounding_desember. Aturannya ada di isi_qty_retur_sounding_cpo dan
isi_qty_retur_sounding_pk.
"""

from sth.patches import isi_qty_retur_sounding_cpo, isi_qty_retur_sounding_pk

SEJAK = "2026-12-01"


def execute(terapkan=0, sejak=SEJAK, unit=None):
	for patch in (isi_qty_retur_sounding_cpo, isi_qty_retur_sounding_pk):
		print("== {0} sejak {1}".format(patch.DOCTYPE, sejak))
		patch.execute(terapkan=terapkan, sejak=sejak, unit=unit)
