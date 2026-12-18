from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from tests.models import Category, Partner, Product, ProductMetadata, Supplier, SupplierMetadata


@pytest.fixture
def api():
    return APIClient(HTTP_ACCEPT="application/json")


@pytest.fixture
def data(db):
    """
    One category with four products. Each product has a supplier (Supplier1 to Supplier4) and metadata; the first
    three have backup suppliers (Supplier4, Supplier3, Supplier2) and partners.
    """
    category = Category.objects.create(name="Category")
    suppliers = [Supplier.objects.create(name=f"Supplier{number}") for number in range(1, 5)]
    for supplier in suppliers:
        SupplierMetadata.objects.create(supplier=supplier, properties=f"{supplier.name} metadata")
    partners = [Partner.objects.create(name=f"Partner{number}") for number in range(1, 5)]
    products = []
    for number, (supplier, backup) in enumerate(zip(suppliers, [suppliers[3], suppliers[2], suppliers[1], None]), 1):
        product = Product.objects.create(
            name=f"Product{number}", category=category, supplier=supplier, backup_supplier=backup
        )
        ProductMetadata.objects.create(product=product, properties=f"value {number}")
        products.append(product)
    products[0].partners.add(partners[0], partners[1], partners[3])
    products[1].partners.add(partners[1])
    products[2].partners.add(partners[2])
    return SimpleNamespace(category=category, suppliers=suppliers, partners=partners, products=products)
