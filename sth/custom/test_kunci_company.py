# Copyright (c) 2026, DAS and contributors
# See license.txt

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from sth.custom import kunci_company

PINDAH = "PT. TRIMITRA LESTARI"
TETAP = "PT. KALIMANTAN AGUNG LESTARI"


def dokumen(unit_options="Unit", **isi):
	doc = frappe._dict(isi)
	doc.meta = SimpleNamespace(get_field=lambda nama: SimpleNamespace(fieldtype="Link", options=unit_options))
	return doc


class TestKunciCompany(FrappeTestCase):
	def jalankan(self, doc, terkunci=(PINDAH,), terjadwal=False):
		with (
			patch.dict(frappe.local.conf, {"company_dikunci": list(terkunci), "company_dikunci_alamat": "alamat-baru"}),
			patch.object(kunci_company, "_pekerjaan_terjadwal", return_value=terjadwal),
			patch.object(kunci_company.frappe, "get_cached_value", return_value=PINDAH),
		):
			kunci_company.tolak_company_terkunci(doc)

	def test_company_pindah_ditolak_dengan_alamat_baru(self):
		with self.assertRaisesRegex(frappe.ValidationError, "alamat-baru"):
			self.jalankan(dokumen(company=PINDAH))

	def test_company_lain_tetap_bisa(self):
		self.jalankan(dokumen(company=TETAP))

	def test_site_tanpa_daftar_tidak_terpengaruh(self):
		self.jalankan(dokumen(company=PINDAH), terkunci=())

	def test_dokumen_tanpa_company_dibaca_dari_unit(self):
		self.assertRaises(frappe.ValidationError, self.jalankan, dokumen(unit="TPRE"))

	def test_unit_yang_bukan_link_unit_diabaikan(self):
		self.jalankan(dokumen(unit="KG", unit_options="UOM"))

	def test_company_dokumen_didahulukan_dari_unit(self):
		self.jalankan(dokumen(company=TETAP, unit="TPRE"))

	def test_pekerjaan_terjadwal_dilewati(self):
		self.jalankan(dokumen(company=PINDAH), terjadwal=True)
