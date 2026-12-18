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
    """
    A simple ViewSet for viewing and editing products.
    """

    queryset = Product.objects.prefetch_related("partners")
    serializer_class = ProductSerializer
    sideloading_serializer_class = ProductSideloadableSerializer


class CategoryViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
    """
    A more complex ViewSet with reverse relations.
    """

    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    sideloading_serializer_class = CategorySideloadableSerializer


class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer


class PartnerViewSet(viewsets.ModelViewSet):
    queryset = Partner.objects.all()
    serializer_class = PartnerSerializer
