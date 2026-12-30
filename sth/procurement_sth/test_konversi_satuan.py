# Copyright (c) 2026, DAS and contributors
# See license.txt

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from sth.procurement_sth import utils


class TestKonversiSatuan(FrappeTestCase):
	def isi(self, faktor_master, **baris):
		doc = SimpleNamespace(items=[frappe._dict({"idx": 1, "kode_barang": "303043", **baris})])
		with (
			patch.object(utils.frappe, "get_cached_value", return_value="BUTIR"),
			patch.object(utils.frappe.db, "get_value", return_value=faktor_master),
			patch.object(utils, "get_uom_conv_factor", return_value=None),
		):
			utils.isi_faktor_konversi(doc)
		return doc.items[0]

	def test_satuan_stok_selalu_faktor_satu(self):
		self.assertEqual(self.isi(200, satuan="BUTIR", jumlah=300).conversion_factor, 1)

	def test_satuan_kosong_jadi_satuan_stok(self):
		self.assertEqual(self.isi(None, jumlah=300).satuan, "BUTIR")

	def test_satu_setengah_kg_sama_dengan_300_butir(self):
		self.assertEqual(utils.jumlah_stok(self.isi(200, satuan="KG", jumlah=1.5)), 300)

	def test_satuan_tanpa_konversi_ditolak(self):
		self.assertRaises(frappe.ValidationError, self.isi, None, satuan="BOX", jumlah=1)

	def test_baris_lama_tanpa_faktor_dibaca_satu(self):
		self.assertEqual(utils.jumlah_stok(frappe._dict(jumlah=7, conversion_factor=0)), 7)
