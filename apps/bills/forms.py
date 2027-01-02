from django import forms
from django.db.models import Q

from .models import Bill

ALLOWED = {'pdf': b'%PDF', 'jpg': b'\xff\xd8', 'jpeg': b'\xff\xd8', 'png': b'\x89PNG', 'webp': b'RIFF'}
MAX_MB = 15


class BillForm(forms.ModelForm):
    class Meta:
        model = Bill
        fields = ['kind', 'party', 'bill_no', 'bill_date', 'category', 'amount', 'gst_amount', 'status', 'paid_amount',
                  'paid_on', 'sku', 'batch', 'notes']
        widgets = {'bill_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'paid_on': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'notes': forms.Textarea(attrs={'rows': 2})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields['sku'].queryset = self.fields['sku'].queryset.filter(
            Q(is_listed=True) | Q(pk=getattr(self.instance, 'sku_id', None))
        )
        self.fields['sku'].label = 'Product (optional)'
        self.fields['sku'].label_from_instance = lambda o: '%s - %s' % (o.sku, o.name)
        self.fields['batch'].label = 'Batch (optional)'
        self.fields['batch'].label_from_instance = lambda o: '%s (%s)' % (o.batch_no, o.sku.sku)
        self.fields['batch'].queryset = self.fields['batch'].queryset.filter(
            Q(sku__is_listed=True) | Q(pk=getattr(self.instance, 'batch_id', None))
        ).select_related('sku')
        for f in self.fields.values():
            f.widget.attrs['class'] = 'bl-in'

    def clean(self):
        d = super().clean()
        if d.get('batch') and not d.get('sku'):
            d['sku'] = d['batch'].sku
        if d.get('status') == 'paid' and d.get('amount') is not None:
            d['paid_amount'] = d['amount']
        if d.get('status') == 'unpaid':
            d['paid_amount'] = 0
        return d


def check_files(files):
    """Returns (good, errors). Accepts PDF, JPG, PNG, WEBP up to 15 MB; checks the real file header, not just the name."""
    good, errs = [], []
    for f in files:
        ext = f.name.rsplit('.', 1)[-1].lower() if '.' in f.name else ''
        head = f.read(12)
        f.seek(0)
        if ext not in ALLOWED or not head.startswith(ALLOWED[ext]):
            errs.append('%s: only PDF, JPG, PNG or WEBP files are allowed.' % f.name)
        elif f.size > MAX_MB * 1024 * 1024:
            errs.append('%s: bigger than %d MB.' % (f.name, MAX_MB))
        else:
            good.append((f, ext))
    return good, errs
