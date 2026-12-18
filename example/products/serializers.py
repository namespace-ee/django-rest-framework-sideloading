from rest_framework import serializers

from drf_sideloading.fields import SideloadField
from drf_sideloading.serializers import SideLoadableSerializer

from .models import Category, Partner, Product, Supplier


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"


class PartnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Partner
        fields = "__all__"


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = "__all__"


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = "__all__"


class CategorySideloadableSerializer(SideLoadableSerializer):
    categories = CategorySerializer(many=True)
    # ProductSerializer renders the products' partners
    products = SideloadField(ProductSerializer, queryset=Product.objects.prefetch_related("partners"))
    # nested lookups: the suppliers and partners of the categories' products, without loading the products
    suppliers = SideloadField(SupplierSerializer, source="products__supplier")
    partners = SideloadField(PartnerSerializer, source="products__partners")

    class Meta:
        primary = "categories"


class ProductSideloadableSerializer(SideLoadableSerializer):
    products = ProductSerializer(many=True)
    categories = SideloadField(CategorySerializer, source="category")
    suppliers = SideloadField(SupplierSerializer, source="supplier")
    # the view prefetches the partners, so this sideload takes them from the products without a query
    partners = SideloadField(PartnerSerializer)

    class Meta:
        primary = "products"
