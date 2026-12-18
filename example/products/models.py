from django.db import models


class Category(models.Model):
    name = models.CharField(max_length=100)


class Supplier(models.Model):
    name = models.CharField(max_length=100)


class Partner(models.Model):
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)


class Product(models.Model):
    name = models.CharField(max_length=100)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="products")
    primary_supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name="primary_products")
    secondary_suppliers = models.ManyToManyField(Supplier, related_name="secondary_products", blank=True)
    partners = models.ManyToManyField(Partner, related_name="products", blank=True)
