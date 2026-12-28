from decimal import Decimal

from django.db import models


class StockCount(models.Model):
    STATUS = [('open', 'Counting'), ('done', 'Finished')]
    name = models.CharField(max_length=120)
    status = models.CharField(max_length=6, choices=STATUS, default='open')
    other_label = models.CharField('Name of the extra column', max_length=30, default='Other')
    scope = models.CharField(max_length=200, blank=True, default='All products')
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    def totals(self):
        t = {'lines': 0, 'counted': 0, 'system': 0, 'good': 0, 'damaged': 0, 'other': 0, 'total': 0, 'diff': 0,
             'value_good': Decimal(0), 'value_damaged': Decimal(0), 'short': 0, 'extra': 0}
        for l in self.lines.all():
            t['lines'] += 1
            t['system'] += l.system_qty
            if l.counted:
                t['counted'] += 1
                t['good'] += l.good
                t['damaged'] += l.damaged
                t['other'] += l.other
                t['total'] += l.total
                t['diff'] += l.diff
                t['value_good'] += l.good * l.unit_cost
                t['value_damaged'] += l.damaged * l.unit_cost
                if l.diff < 0:
                    t['short'] += -l.diff
                elif l.diff > 0:
                    t['extra'] += l.diff
        t['pending'] = t['lines'] - t['counted']
        return t


class StockCountLine(models.Model):
    count = models.ForeignKey(StockCount, on_delete=models.CASCADE, related_name='lines')
    sku = models.ForeignKey('sku_manager.JewelrySKU', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    sku_code = models.CharField(max_length=100)
    name = models.CharField(max_length=120)
    box = models.CharField(max_length=60, blank=True, default='')
    system_qty = models.IntegerField(default=0)           # what the system said when the count started
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    good = models.PositiveIntegerField(default=0)         # counted, not damaged
    damaged = models.PositiveIntegerField(default=0)
    other = models.PositiveIntegerField(default=0)        # extra column (e.g. at repair, on display)
    counted = models.BooleanField(default=False)
    note = models.CharField(max_length=200, blank=True, default='')

    class Meta:
        ordering = ['box', 'sku_code']

    @property
    def total(self):
        return self.good + self.damaged + self.other

    @property
    def diff(self):
        return self.total - self.system_qty
