import os
import uuid

from django.db import models


def bill_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()[:6]
    return 'bills/%s/%s%s' % (instance.bill.bill_date.strftime('%Y-%m') if instance.bill.bill_date else 'misc', uuid.uuid4().hex, ext)


class Bill(models.Model):
    KINDS = [('purchase', 'Purchase (stock)'), ('expense', 'Expense'), ('other', 'Other')]
    STATUS = [('unpaid', 'Unpaid'), ('partial', 'Part paid'), ('paid', 'Paid')]
    kind = models.CharField(max_length=10, choices=KINDS, default='purchase')
    party = models.CharField('Supplier / shop', max_length=120)
    bill_no = models.CharField('Bill number', max_length=60, blank=True, default='')
    bill_date = models.DateField()
    category = models.CharField(max_length=60, blank=True, default='')      # e.g. Courier, Packaging, Rent
    amount = models.DecimalField('Total amount', max_digits=12, decimal_places=2, default=0)
    gst_amount = models.DecimalField('GST included', max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=8, choices=STATUS, default='unpaid')
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    paid_on = models.DateField(null=True, blank=True)
    sku = models.ForeignKey('sku_manager.JewelrySKU', null=True, blank=True, on_delete=models.SET_NULL, related_name='bills')
    batch = models.ForeignKey('sku_manager.StockBatch', null=True, blank=True, on_delete=models.SET_NULL, related_name='bills')
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-bill_date', '-pk']

    def __str__(self):
        return '%s %s' % (self.party, self.bill_no)

    @property
    def due(self):
        return max(self.amount - self.paid_amount, 0)


class BillFile(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name='files')
    file = models.FileField(upload_to=bill_path, max_length=200)
    name = models.CharField(max_length=200)
    size = models.PositiveIntegerField(default=0)
    is_image = models.BooleanField(default=False)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['pk']

    def delete(self, *a, **kw):
        f = self.file
        super().delete(*a, **kw)
        try:
            f.delete(save=False)
        except Exception:
            pass
