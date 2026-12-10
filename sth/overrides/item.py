import frappe
from erpnext.stock.doctype.item.item import Item, validate_item_default_company_links
from frappe import _

from sth.controllers.item_default_unit import validate_baris_item_defaults

class Item(Item):    
	def validate_item_defaults(self):
		# Satu company boleh beberapa baris asal unitnya beda, lihat
		# sth/controllers/item_default_unit.py
		validate_baris_item_defaults(self.item_defaults)
		validate_item_default_company_links(self.item_defaults)

	def autoname(self):
		if not self.item_code:
			self.name = self.generate_item_code()
		else:
			self.name = self.item_code

	def validate_workflow(self):
		# Approved -> Butuh Persetujuan 1 dari persetujuan_ulang.kembali_ke_persetujuan_1
		# bukan aksi workflow pengguna, jadi tidak perlu ada transisinya
		if self.flags.kembali_ke_persetujuan_1:
			return

		super().validate_workflow()

	def generate_item_code(self):
		if not self.item_group:
			frappe.throw("Item Group is required to generate Item Code")
		
		# Get item_group name/code
		item_group_code = self.item_group
		
		# Find last item with this item_group prefix
		last_item = frappe.db.sql("""
			SELECT name 
			FROM `tabItem` 
			WHERE name LIKE %s 
			ORDER BY name DESC 
			LIMIT 1
		""", (item_group_code + "%",))
		
		if last_item:
			last_code = last_item[0][0]
			# Extract the numeric part after the item_group code
			last_number = int(last_code.replace(item_group_code, ''))
			new_number = last_number + 1
		else:
			new_number = 1
		
		return f"{item_group_code}{new_number}"

@frappe.whitelist()
def get_next_item_code(item_group):
	"""Generate next item code based on item_group without saving"""
	if not item_group:
		return ""
	
	# Find last item with this item_group prefix
	last_item = frappe.db.sql("""
		SELECT name 
		FROM `tabItem` 
		WHERE name LIKE %s 
		ORDER BY name DESC 
		LIMIT 1
	""", (item_group + "%",))
	
	if last_item:
		last_code = last_item[0][0]
		# Extract the numeric part after the item_group code
		try:
			last_number = int(last_code.replace(item_group, ''))
			new_number = last_number + 1
		except ValueError:
			# If can't parse number, start from 1
			new_number = 1
	else:
		new_number = 1
	
	return f"{item_group}{new_number}"


def validate_item_name(doc, method):

	if not doc.item_name:
		return
	
	existing_items = frappe.db.sql("""
		SELECT name 
		FROM `tabItem` 
		WHERE LOWER(item_name) = LOWER(%s) 
		AND name != %s
	""", (doc.item_name, doc.name or ''))
	
	if existing_items:
		frappe.throw(
			_("Item with name '{0}' already exists: {1}").format(
				doc.item_name, 
				existing_items[0][0]
			),
			title=_("Duplicate Item Name")
		)

def cek_status(self,method):

	if not self.is_new():
		old_doc = self.get_doc_before_save()
		old_state = old_doc.get("workflow_state") if old_doc else None
		new_state = self.get("workflow_state")
			
		if self.get("status") == "Non Aktif":
			self.disabled = 1
			if self.get("workflow_state") == "Approved":
				self.workflow_state = "Butuh Persetujuan 1"
		else:
			self.disabled = 0 



