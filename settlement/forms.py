from decimal import Decimal

from django import forms

from tenancies.fields import RupeesField


class ProposalForm(forms.Form):
    amount_paise = RupeesField(min_value=Decimal("0.01"))
    reason = forms.CharField(max_length=1000)


class ResponseForm(forms.Form):
    response = forms.CharField(max_length=1000)
