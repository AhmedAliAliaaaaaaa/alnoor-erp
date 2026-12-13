from django import forms

from core.forms import StyledModelForm

from .models import Supplier, SupplierProduct


class SupplierForm(StyledModelForm):
    class Meta:
        model = Supplier
        fields = [
            "name",
            "contact_person",
            "phone",
            "email",
            "address",
            "payment_terms_days",
            "is_active",
            "notes",
        ]


class SupplierProductForm(StyledModelForm):
    class Meta:
        model = SupplierProduct
        fields = ["product", "price", "lead_time_days"]


class PurchaseOrderForm(forms.Form):
    supplier = forms.ModelChoiceField(
        queryset=Supplier.objects.filter(is_active=True), label="المورد"
    )
    date = forms.DateField(label="التاريخ", widget=forms.DateInput(attrs={"type": "date"}))
    notes = forms.CharField(label="ملاحظات", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class ReceiptForm(forms.Form):
    warehouse = forms.ModelChoiceField(queryset=None, label="المستودع", empty_label="اختر المستودع")
    date = forms.DateField(label="تاريخ الاستلام", widget=forms.DateInput(attrs={"type": "date"}))
    notes = forms.CharField(label="ملاحظات", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        from inventory.models import Warehouse

        super().__init__(*args, **kwargs)
        self.fields["warehouse"].queryset = Warehouse.objects.filter(is_active=True)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class BillForm(forms.Form):
    date = forms.DateField(label="تاريخ فاتورة المورد", widget=forms.DateInput(attrs={"type": "date"}))
    notes = forms.CharField(label="ملاحظات", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")
