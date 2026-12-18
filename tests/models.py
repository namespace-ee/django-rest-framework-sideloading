from django.db import models


class Category(models.Model):
    name = models.CharField(max_length=255)


class Supplier(models.Model):
    name = models.CharField(max_length=255)


class SupplierMetadata(models.Model):
    supplier = models.OneToOneField(Supplier, related_name="metadata", on_delete=models.CASCADE)
    properties = models.CharField(max_length=255)


class Partner(models.Model):
    name = models.CharField(max_length=255)


class Product(models.Model):
    name = models.CharField(max_length=255)
    category = models.ForeignKey(Category, related_name="products", on_delete=models.CASCADE)
    supplier = models.ForeignKey(Supplier, related_name="products", on_delete=models.CASCADE)
    backup_supplier = models.ForeignKey(
        Supplier, related_name="backup_products", on_delete=models.CASCADE, null=True, blank=True
    )
    partners = models.ManyToManyField(Partner, related_name="products", blank=True)
    brand = models.ForeignKey(
        "Brand", to_field="number", related_name="products", on_delete=models.CASCADE, null=True, blank=True
    )
    tags = models.ManyToManyField("Tag", related_name="products", blank=True)


class ProductMetadata(models.Model):
    product = models.OneToOneField(Product, related_name="metadata", on_delete=models.CASCADE)
    properties = models.CharField(max_length=255)


class Brand(models.Model):
    """Referenced by its number, not by its primary key."""

    number = models.IntegerField(unique=True)
    name = models.CharField(max_length=255)


class ActiveManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(active=True)


class Tag(models.Model):
    """Its default manager hides the inactive tags."""

    name = models.CharField(max_length=255)
    active = models.BooleanField(default=True)

    objects = ActiveManager()
    all_objects = models.Manager()


class PreferredPartner(Partner):
    discount = models.IntegerField(default=0)


class PartnerProxy(Partner):
    class Meta:
        proxy = True

    @property
    def shout(self):
        return self.name.upper()


class Note(models.Model):
    """Its foreign key has no related_name: the reverse relation is note_set, its lookup note."""

    name = models.CharField(max_length=255)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
