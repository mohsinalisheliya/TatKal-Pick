from decimal import Decimal

from django.db import models

PLATFORMS = [('amazon', 'Amazon FBA'), ('flipkart', 'Flipkart Fulfilment'), ('meesho', 'Meesho Fulfilment')]
PLATFORM_NAME = dict(PLATFORMS)
PLATFORM_CODE = {'amazon': 'AMZ', 'flipkart': 'FLK', 'meesho': 'MSH'}


class FBPListing(models.Model):
    """One product as it is listed on one platform's fulfilment programme (the platform's own IDs and price)."""
    sku = models.ForeignKey('sku_manager.JewelrySKU', on_delete=models.CASCADE, related_name='fbp_listings')
    platform = models.CharField(max_length=10, choices=PLATFORMS)
    platform_sku = models.CharField('Seller SKU on the platform', max_length=100, blank=True, default='')
    product_id = models.CharField('ASIN / FSN / product ID', max_length=60, blank=True, default='')
    barcode = models.CharField('FNSKU / platform barcode', max_length=60, blank=True, default='')
    listing_url = models.URLField(blank=True, default='')
    price = models.DecimalField('Selling price on platform', max_digits=10, decimal_places=2, default=0)
    fee_percent = models.DecimalField('Platform fees %', max_digits=5, decimal_places=2, default=0)
    fixed_fee = models.DecimalField('Fixed fees per unit (fulfilment, shipping)', max_digits=8, decimal_places=2, default=0)
    reorder_level = models.PositiveIntegerField('Warn when at platform is', default=5)
    notes = models.TextField(blank=True, default='')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('sku', 'platform')]
        ordering = ['platform', 'sku__sku']

    def __str__(self):
        return f'{self.sku.sku} on {self.get_platform_display()}'

    @property
    def profit(self):
        """Estimated profit per unit = price - fees - what the item cost you."""
        fees = self.price * self.fee_percent / Decimal(100) + self.fixed_fee
        return (self.price - fees - (self.sku.purchase_price or 0)).quantize(Decimal('0.01'))


class FBPShipment(models.Model):
    STATUS = [('draft', 'Draft'), ('shipped', 'Sent'), ('received', 'Received'), ('closed', 'Closed'), ('cancelled', 'Cancelled')]
    code = models.CharField(max_length=30, unique=True)               # FBP-AMZ-0001
    platform = models.CharField(max_length=10, choices=PLATFORMS)
    status = models.CharField(max_length=10, choices=STATUS, default='draft')
    destination = models.CharField('Fulfilment centre', max_length=120, blank=True, default='')
    reference = models.CharField('Platform shipment ID', max_length=80, blank=True, default='')
    carrier = models.CharField(max_length=80, blank=True, default='')
    tracking = models.CharField(max_length=80, blank=True, default='')
    boxes = models.PositiveSmallIntegerField('Cartons', default=1)
    notes = models.TextField(blank=True, default='')
    ship_date = models.DateField('Shipping date', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.code

    @property
    def carton_codes(self):
        return ['%s-B%d' % (self.code, i) for i in range(1, self.boxes + 1)]

    @property
    def units(self):
        return sum(i.qty_sent for i in self.items.all())

    @property
    def total_value(self):
        return sum(b.value for b in self.box_rows.all())


class FBPShipmentItem(models.Model):
    shipment = models.ForeignKey(FBPShipment, on_delete=models.CASCADE, related_name='items')
    sku = models.ForeignKey('sku_manager.JewelrySKU', on_delete=models.PROTECT, related_name='fbp_items')
    qty_sent = models.PositiveIntegerField(default=1)
    qty_received = models.PositiveIntegerField(null=True, blank=True)   # what the platform counted
    sold = models.PositiveIntegerField(default=0)
    lost = models.PositiveIntegerField(default=0)                       # lost / damaged at the platform
    returned = models.PositiveIntegerField(default=0)                   # taken back to your warehouse
    allocations = models.JSONField(default=list, blank=True)            # [{batch, qty}] taken from your batches

    class Meta:
        ordering = ['pk']

    @property
    def base_qty(self):
        return self.qty_sent if self.qty_received is None else self.qty_received

    @property
    def at_platform(self):
        if self.shipment.status in ('draft', 'cancelled'):
            return 0
        return max(0, self.base_qty - self.sold - self.lost - self.returned)

    @property
    def ids(self):
        l = FBPListing.objects.filter(sku_id=self.sku_id, platform=self.shipment.platform).first()
        return ' / '.join(x for x in (l.platform_sku, l.product_id, l.barcode) if x) if l else ''

    @property
    def short(self):
        return 0 if self.qty_received is None else max(0, self.qty_sent - self.qty_received)


class FBPMovement(models.Model):
    KINDS = [('sold', 'Sold'), ('lost', 'Lost / damaged'), ('returned', 'Returned to warehouse')]
    item = models.ForeignKey(FBPShipmentItem, on_delete=models.CASCADE, related_name='movements')
    kind = models.CharField(max_length=10, choices=KINDS)
    qty = models.PositiveIntegerField()
    note = models.CharField(max_length=200, blank=True, default='')
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-at']


class FBPBox(models.Model):
    """One carton of a shipment: its courier AWB, the platform's box ID, how many pieces and their value."""
    shipment = models.ForeignKey(FBPShipment, on_delete=models.CASCADE, related_name='box_rows')
    number = models.PositiveSmallIntegerField()
    awb = models.CharField('AWB number', max_length=60, blank=True, default='')
    shipment_ref = models.CharField('Shipment ID', max_length=80, blank=True, default='')
    fba_box_id = models.CharField('FBA box ID', max_length=80, blank=True, default='')
    qty = models.PositiveIntegerField(default=0)
    unit_value = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        ordering = ['number']
        unique_together = [('shipment', 'number')]

    @property
    def code(self):
        return '%s-B%d' % (self.shipment.code, self.number)

    @property
    def value(self):
        return self.qty * self.unit_value
