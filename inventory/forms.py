from django import forms

from core.forms import StyledModelForm

from .models import Category, Product, StockMovement, Warehouse


class ProductForm(StyledModelForm):
    class Meta:
        model = Product
        fields = [
            "sku",
            "name",
            "category",
            "unit",
            "cost_price",
            "sale_price",
            "reorder_level",
            "is_active",
            "is_service",
            "description",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class CategoryForm(StyledModelForm):
    class Meta:
        model = Category
        fields = ["name", "description"]


class WarehouseForm(StyledModelForm):
    class Meta:
        model = Warehouse
        fields = ["name", "code", "location", "is_active"]


class TransferForm(StyledModelForm):
    class Meta:
        model = StockMovement
        fields = ["product", "from_warehouse", "to_warehouse", "quantity", "reason"]
        widgets = {"reason": forms.TextInput()}

    from_warehouse = forms.ModelChoiceField(
        queryset=Warehouse.objects.filter(is_active=True), label="من مستودع"
    )
    to_warehouse = forms.ModelChoiceField(
        queryset=Warehouse.objects.filter(is_active=True), label="إلى مستودع"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(is_active=True, is_service=False)
        self.fields["quantity"].widget.attrs["min"] = "0.01"

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("from_warehouse") and cleaned.get("from_warehouse") == cleaned.get("to_warehouse"):
            self.add_error("to_warehouse", "يجب اختيار مستودع مختلف.")
        return cleaned


class AdjustmentForm(forms.Form):
    product = forms.ModelChoiceField(
        queryset=Product.objects.filter(is_active=True, is_service=False), label="المنتج"
    )
    warehouse = forms.ModelChoiceField(
        queryset=Warehouse.objects.filter(is_active=True), label="المستودع"
    )
    direction = forms.ChoiceField(choices=[(1, "زيادة"), (-1, "نقص"), ("", "—")], label="نوع التسوية")
    quantity = forms.DecimalField(label="الكمية", min_value=0.01, max_digits=16, decimal_places=2)
    reason = forms.CharField(label="سبب التسوية", max_length=255)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")
