from django.db import models


class StickerDesign(models.Model):
    """One saved sticker: its size, how many sit side by side on the roll, and its text / image / line parts."""
    name = models.CharField(max_length=120)
    width_mm = models.DecimalField(max_digits=6, decimal_places=2, default=50)
    height_mm = models.DecimalField(max_digits=6, decimal_places=2, default=25)
    cols = models.PositiveSmallIntegerField(default=1)               # stickers across the roll
    gap_mm = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    elements = models.JSONField(default=list)                        # [{type: text|image|line|rect, x, y, w, h, ...}]
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.name} ({self.width_mm}x{self.height_mm} mm)'

    def as_dict(self):
        return {'id': self.pk, 'name': self.name, 'w': float(self.width_mm), 'h': float(self.height_mm),
                'cols': self.cols, 'gap': float(self.gap_mm), 'els': self.elements}
