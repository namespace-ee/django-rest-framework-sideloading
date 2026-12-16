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
    products = SideloadField(ProductSerializer)
    suppliers = SideloadField(SupplierSerializer, source="products__supplier")
    partners = SideloadField(PartnerSerializer, source="products__partners")

    class Meta:
        primary = "categories"


class ProductSideloadableSerializer(SideLoadableSerializer):
    products = ProductSerializer(many=True)
    categories = SideloadField(CategorySerializer, source="category")
    suppliers = SideloadField(SupplierSerializer, source="supplier")
    partners = SideloadField(PartnerSerializer)

    class Meta:
        primary = "products"
