from decimal import Decimal

from django import forms

from .models import Role


class TenancyForm(forms.Form):
    property_label = forms.CharField(
        label="Property",
        max_length=120,
        widget=forms.TextInput(attrs={"placeholder": "Flat 4B, Lake View"}),
    )
    deposit = forms.DecimalField(
        label="Deposit (₹)",
        min_value=Decimal(0),
        max_digits=12,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"inputmode": "decimal", "placeholder": "50000"}),
    )
    role = forms.ChoiceField(label="I am the", choices=Role.choices, widget=forms.RadioSelect)

    @property
    def deposit_paise(self):
        """The deposit as whole paise. Exact, because the field allows two decimals at most."""
        return int(self.cleaned_data["deposit"] * 100)
