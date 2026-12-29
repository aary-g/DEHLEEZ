from django import forms


class RupeesField(forms.DecimalField):
    """Accepts rupees with up to two decimals and returns whole paise."""

    widget = forms.NumberInput(attrs={"inputmode": "decimal"})

    def __init__(self, **kwargs):
        super().__init__(max_digits=12, decimal_places=2, **kwargs)

    def clean(self, value):
        amount = super().clean(value)
        return None if amount is None else int(amount * 100)
