from django import forms
from .models import Dispute

class DisputeForm(forms.ModelForm):
    class Meta:
        model = Dispute
        fields = ['order_number', 'order_total', 'product_name', 'reason', 'want', 'refund_method', 'bank_name', 'account_number', 'account_name', 'photo', 'comment']
        widgets = {
            'order_total': forms.NumberInput(attrs={'readonly': 'readonly'}),
            'product_name': forms.TextInput(attrs={'readonly': 'readonly'}),
            'comment': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Explain what happened...'}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('want') == 'refund' and cleaned.get('refund_method') == 'bank':
            for field in ['bank_name', 'account_number', 'account_name']:
                if not (cleaned.get(field) or '').strip():
                    self.add_error(field, 'Required for bank refund.')
            acct = (cleaned.get('account_number') or '').strip()
            if acct and (not acct.isdigit() or len(acct) != 10):
                self.add_error('account_number', 'Enter a valid 10-digit account number.')
        return cleaned