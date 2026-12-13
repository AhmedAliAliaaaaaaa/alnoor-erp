from django import forms

from core.forms import StyledModelForm

from .models import Customer


class CustomerForm(StyledModelForm):
    class Meta:
        model = Customer
        fields = [
            "name",
            "contact_person",
            "phone",
            "email",
            "address",
            "payment_terms_days",
            "credit_limit",
            "is_active",
            "notes",
        ]


class QuoteForm(forms.Form):
    customer = forms.ModelChoiceField(
        queryset=Customer.objects.filter(is_active=True), label="العميل"
    )
    date = forms.DateField(label="تاريخ العرض", widget=forms.DateInput(attrs={"type": "date"}))
    valid_until = forms.DateField(
        label="صالح حتى", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    notes = forms.CharField(label="ملاحظات", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class DeliveryForm(forms.Form):
    warehouse = forms.ModelChoiceField(
        queryset=None, label="المستودع", empty_label="اختر المستودع"
    )
    date = forms.DateField(label="تاريخ التسليم", widget=forms.DateInput(attrs={"type": "date"}))
    notes = forms.CharField(label="ملاحظات", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        from inventory.models import Warehouse

        super().__init__(*args, **kwargs)
        self.fields["warehouse"].queryset = Warehouse.objects.filter(is_active=True)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")
