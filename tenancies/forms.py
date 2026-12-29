from decimal import Decimal

from django import forms

from .fields import RupeesField
from .models import Role


class TenancyForm(forms.Form):
    property_label = forms.CharField(
        label="Property",
        max_length=120,
        widget=forms.TextInput(attrs={"placeholder": "Flat 4B, Lake View"}),
    )
    deposit_paise = RupeesField(label="Deposit (₹)", min_value=Decimal(0))
    role = forms.ChoiceField(label="I am the", choices=Role.choices, widget=forms.RadioSelect)
