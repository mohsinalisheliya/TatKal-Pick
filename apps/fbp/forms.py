from django import forms

from .models import FBPListing


class ListingForm(forms.ModelForm):
    class Meta:
        model = FBPListing
        fields = ['sku', 'platform', 'platform_sku', 'product_id', 'barcode', 'listing_url', 'price', 'fee_percent',
                  'fixed_fee', 'reorder_level', 'notes', 'is_active']
        widgets = {'notes': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields['sku'].queryset = self.fields['sku'].queryset.filter(is_listed=True)
        self.fields['sku'].label = 'Product'
        self.fields['sku'].label_from_instance = lambda o: '%s - %s' % (o.sku, o.name)
        for n, f in self.fields.items():
            if n == 'is_active':
                f.widget.attrs['class'] = 'fb-chk'
            else:
                f.widget.attrs['class'] = 'fb-in'
