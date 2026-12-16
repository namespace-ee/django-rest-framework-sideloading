from rest_framework import serializers

from drf_sideloading.fields import SideloadField
from drf_sideloading.serializers import SideLoadableSerializer
from tests.models import Category, Partner, Product, ProductMetadata, Supplier, SupplierMetadata


class SupplierMetadataSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierMetadata
        fields = ["supplier", "properties"]


class SupplierSerializer(serializers.ModelSerializer):
    metadata = SupplierMetadataSerializer(read_only=True)

    class Meta:
        model = Supplier
        fields = ["name", "metadata"]


class PartnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Partner
        fields = ["name"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["name"]


class ProductMetadataSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductMetadata
        fields = ["product", "properties"]


class ProductSerializer(serializers.ModelSerializer):
    metadata = ProductMetadataSerializer(read_only=True)

    class Meta:
        model = Product
        fields = ["name", "category", "supplier", "partners", "metadata"]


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
    main_suppliers = SideloadField(
        SupplierSerializer, source="supplier", queryset=Supplier.objects.select_related("metadata")
    )
    backup_suppliers = SideloadField(
        SupplierSerializer, source="backup_supplier", queryset=Supplier.objects.select_related("metadata")
    )
    partners = SideloadField(PartnerSerializer)
    combined_suppliers = SideloadField(
        SupplierSerializer,
        source={"suppliers": "supplier", "backup_supplier": "backup_supplier"},
        queryset=Supplier.objects.select_related("metadata"),
    )
    metadata = SideloadField(ProductMetadataSerializer)

    class Meta:
        primary = "products"


class NewProductSideloadableSerializer(SideLoadableSerializer):
    products = ProductSerializer(many=True)
    new_categories = SideloadField(CategorySerializer, source="category")
    new_main_suppliers = SideloadField(
        SupplierSerializer, source="supplier", queryset=Supplier.objects.select_related("metadata")
    )
    new_backup_suppliers = SideloadField(
        SupplierSerializer, source="backup_supplier", queryset=Supplier.objects.select_related("metadata")
    )
    new_partners = SideloadField(PartnerSerializer, source="partners")
    combined_suppliers = SideloadField(
        SupplierSerializer,
        source={"suppliers": "supplier", "backup_supplier": "backup_supplier"},
        queryset=Supplier.objects.select_related("metadata"),
    )
    metadata = SideloadField(ProductMetadataSerializer)

    class Meta:
        primary = "products"
