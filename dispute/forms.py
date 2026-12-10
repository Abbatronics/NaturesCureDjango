from django import forms
from .models import Dispute

class DisputeForm(forms.ModelForm):
    class Meta:
        model = Dispute
        fields = ['order_number', 'order_total', 'product_name', 'reason', 'want', 'refund_method', 'bank_name', 'account_number', 'account_name', 'photo', 'comment']
        widgets = {
            'comment': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Explain what happened...'}),
        }