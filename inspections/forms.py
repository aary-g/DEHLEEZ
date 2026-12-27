from django import forms

from .models import Correction, Dispute, Item


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = ["room", "name", "condition", "note"]
        widgets = {
            "room": forms.TextInput(attrs={"list": "rooms", "placeholder": "Kitchen"}),
            "name": forms.TextInput(attrs={"placeholder": "Sink"}),
            "note": forms.Textarea(attrs={"rows": 2, "placeholder": "Small chip near the tap"}),
        }


class ItemUpdateForm(forms.ModelForm):
    version = forms.IntegerField(min_value=1)

    class Meta:
        model = Item
        fields = ["condition", "note"]


class DisputeForm(forms.ModelForm):
    class Meta:
        model = Dispute
        fields = ["reason"]


class CorrectionForm(forms.ModelForm):
    class Meta:
        model = Correction
        fields = ["text"]
