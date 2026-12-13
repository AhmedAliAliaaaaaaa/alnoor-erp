from django import forms

from inventory.models import Product, Warehouse

from .models import BillOfMaterials


class ProductionOrderForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.none(), label="المنتج النهائي")
    quantity = forms.DecimalField(label="الكمية", min_value=0.01, max_digits=14, decimal_places=2)
    raw_warehouse = forms.ModelChoiceField(queryset=Warehouse.objects.none(), label="مستودع المواد الخام")
    finished_warehouse = forms.ModelChoiceField(queryset=Warehouse.objects.none(), label="مستودع المنتج النهائي")
    start_date = forms.DateField(label="تاريخ البدء", widget=forms.DateInput(attrs={"type": "date"}))
    due_date = forms.DateField(
        label="تاريخ الاستحقاق", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    notes = forms.CharField(label="ملاحظات", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(is_active=True, is_service=False)
        self.fields["raw_warehouse"].queryset = Warehouse.objects.filter(is_active=True)
        self.fields["finished_warehouse"].queryset = Warehouse.objects.filter(is_active=True)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class BOMForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.none(), label="المنتج النهائي")
    labor_cost_per_unit = forms.DecimalField(
        label="تكلفة العمل للوحدة", min_value=0, max_digits=14, decimal_places=2, initial=0
    )
    overhead_cost_per_unit = forms.DecimalField(
        label="تكاليف غير مباشرة للوحدة", min_value=0, max_digits=14, decimal_places=2, initial=0
    )
    notes = forms.CharField(label="ملاحظات", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        used = BillOfMaterials.objects.values_list("product_id", flat=True)
        self.fields["product"].queryset = Product.objects.filter(
            is_active=True, is_service=False
        ).exclude(pk__in=used)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class BOMLineForm(forms.Form):
    component = forms.ModelChoiceField(queryset=Product.objects.none(), label="المكوّن")
    quantity = forms.DecimalField(label="الكمية لكل وحدة", min_value=0.0001, max_digits=14, decimal_places=4)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["component"].queryset = Product.objects.filter(is_active=True, is_service=False)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")
