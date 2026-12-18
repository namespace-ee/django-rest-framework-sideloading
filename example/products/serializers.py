from rest_framework import serializers

from drf_sideloading.fields import SideloadField
from drf_sideloading.serializers import SideloadableSerializer

from .filters import ActivePartnersFilter
from .models import Category, Partner, Product, Supplier


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name"]


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ["id", "name"]


class PartnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Partner
        fields = ["id", "name", "is_active"]


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ["id", "name", "category", "primary_supplier", "secondary_suppliers", "partners"]


class ProductSideloadableSerializer(SideloadableSerializer):
    products = ProductSerializer(many=True)
    # the view selects the categories with the products, so this sideload takes them from there, without a query
    categories = SideloadField(CategorySerializer, source="category")
    # a multi-source sideload: ?sideload=suppliers gives both, ?sideload=suppliers[secondary] one of them
    suppliers = SideloadField(
        SupplierSerializer, source={"primary": "primary_supplier", "secondary": "secondary_suppliers"}
    )
    # limited by a filter backend, and narrowed per request by get_partners_queryset()
    partners = SideloadField(PartnerSerializer, filter_backends=[ActivePartnersFilter])

    class Meta:
        primary = "products"

    def get_partners_queryset(self, queryset):
        # ?partner_name=... narrows the sideloaded partners
        name = self.context["request"].query_params.get("partner_name")
        return queryset.filter(name__icontains=name) if name else queryset


class CategorySideloadableSerializer(SideloadableSerializer):
    categories = CategorySerializer(many=True)
    products = SideloadField(
        ProductSerializer, queryset=Product.objects.prefetch_related("secondary_suppliers", "partners")
    )
    # nested lookups: the suppliers and partners of the categories' products, without loading the products
    suppliers = SideloadField(
        SupplierSerializer,
        source={"primary": "products__primary_supplier", "secondary": "products__secondary_suppliers"},
    )
    partners = SideloadField(PartnerSerializer, source="products__partners", filter_backends=[ActivePartnersFilter])

    class Meta:
        primary = "categories"
