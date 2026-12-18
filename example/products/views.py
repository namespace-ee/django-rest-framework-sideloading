from rest_framework import viewsets

from drf_sideloading.mixins import SideloadableRelationsMixin

from .models import Category, Partner, Product, Supplier
from .serializers import (
    CategorySerializer,
    CategorySideloadableSerializer,
    PartnerSerializer,
    ProductSerializer,
    ProductSideloadableSerializer,
    SupplierSerializer,
)


class ProductViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
    # what ProductSerializer renders, loaded with the products
    queryset = Product.objects.select_related("category").prefetch_related("secondary_suppliers", "partners")
    serializer_class = ProductSerializer
    sideloading_serializer_class = ProductSideloadableSerializer


class CategoryViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    sideloading_serializer_class = CategorySideloadableSerializer


class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer


class PartnerViewSet(viewsets.ModelViewSet):
    queryset = Partner.objects.all()
    serializer_class = PartnerSerializer
