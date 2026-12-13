from django import forms

from core.forms import StyledModelForm
from purchases.models import Supplier
from sales.models import Customer

from .models import Account, Payment


class AccountForm(StyledModelForm):
    class Meta:
        model = Account
        fields = ["code", "name", "account_type", "parent", "is_active", "description"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["parent"].queryset = Account.objects.all()


class JournalEntryForm(forms.Form):
    date = forms.DateField(label="التاريخ", widget=forms.DateInput(attrs={"type": "date"}))
    description = forms.CharField(label="البيان", max_length=255)
    reference_number = forms.CharField(label="رقم المستند المرجعي", required=False, max_length=50)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class PaymentForm(forms.Form):
    payment_type = forms.ChoiceField(choices=Payment.TYPE_CHOICES, label="نوع الدفعة")
    party = forms.ChoiceField(choices=[], label="الطرف")
    date = forms.DateField(label="التاريخ", widget=forms.DateInput(attrs={"type": "date"}))
    amount = forms.DecimalField(label="المبلغ", min_value=0.01, max_digits=16, decimal_places=2)
    method = forms.ChoiceField(choices=Payment.METHOD_CHOICES, label="طريقة الدفع")
    account = forms.ModelChoiceField(queryset=Account.objects.none(), label="حساب الصندوق/البنك")
    notes = forms.CharField(label="ملاحظات", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [("customer:%s" % c.pk, f"عميل — {c.name}") for c in Customer.objects.all()]
        choices += [("supplier:%s" % s.pk, f"مورد — {s.name}") for s in Supplier.objects.all()]
        self.fields["party"].choices = choices
        accounts = Account.objects.filter(code__in=["1100", "1110", "1000", "1010"], is_active=True)
        if not accounts.exists():
            accounts = Account.objects.filter(account_type=Account.TYPE_ASSET, is_active=True)
        self.fields["account"].queryset = accounts
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")

    def clean(self):
        cleaned = super().clean()
        party = cleaned.get("party")
        payment_type = cleaned.get("payment_type")
        if party and payment_type:
            party_type, party_id = party.split(":", 1)
            if party_type != payment_type:
                self.add_error("party", "الطرف المختار لا يطابق نوع الدفعة.")
            else:
                cleaned["party_type"] = party_type
                cleaned["party_id"] = int(party_id)
                if party_type == Payment.TYPE_CUSTOMER:
                    party_obj = Customer.objects.filter(pk=party_id).first()
                else:
                    party_obj = Supplier.objects.filter(pk=party_id).first()
                if party_obj is None:
                    self.add_error("party", "الطرف غير موجود.")
                else:
                    cleaned["party_name"] = party_obj.name
                    cleaned["party_object"] = party_obj
        return cleaned
