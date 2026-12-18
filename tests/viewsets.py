from rest_framework import filters, pagination, versioning, viewsets
from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from drf_sideloading.mixins import SideloadableRelationsMixin
from tests.mixins import OtherMixin
from tests.models import Category, Partner, Product, Supplier
from tests.serializers import (
    CategorySerializer,
    CategorySideloadableSerializer,
    NewProductSideloadableSerializer,
    PartnerSerializer,
    ProductSerializer,
    ProductSideloadableSerializer,
    SupplierSerializer,
)


class ProductViewSet(SideloadableRelationsMixin, OtherMixin, viewsets.ModelViewSet):
    """
    A simple ViewSet for viewing and editing products.
    """

    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    sideloading_serializer_class = ProductSideloadableSerializer
    versioning_class = versioning.AcceptHeaderVersioning
    filter_backends = [
        filters.SearchFilter,
        # django_filters.rest_framework.DjangoFilterBackend,
    ]
    search_fields = ["name"]

    # filter_fields = ["confirmed"]

    def get_serializer_class(self):
        # if no super is called sideloading should still work
        return self.serializer_class

    def get_sideloading_serializer_class(self, request=None):
        # if no super is called sideloading should still work
        if self.request.version == "2.0.0":
            return NewProductSideloadableSerializer
        return super().get_sideloading_serializer_class(request=request)

    @action(detail=False)
    def names(self, request):
        """An extra action that renders with get_serializer(): it doesn't sideload"""
        return Response(self.get_serializer(self.filter_queryset(self.get_queryset()), many=True).data)


class PagedProductViewSet(ProductViewSet):
    queryset = Product.objects.order_by("pk")
    pagination_class = type("Pagination", (pagination.PageNumberPagination,), {"page_size": 2})


class ListOnlyProductViewSet(SideloadableRelationsMixin, OtherMixin, ListModelMixin, GenericViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    sideloading_serializer_class = ProductSideloadableSerializer


class RetreiveOnlyProductViewSet(SideloadableRelationsMixin, OtherMixin, RetrieveModelMixin, GenericViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    sideloading_serializer_class = ProductSideloadableSerializer


class ProductViewSetSideloadingBeforeViews(viewsets.ModelViewSet, SideloadableRelationsMixin, OtherMixin):
    queryset = Product.objects.all()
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
