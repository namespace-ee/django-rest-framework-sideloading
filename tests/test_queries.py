"""What a sideload costs: one query, sources shared between fields, and what the view already loaded reused."""

from unittest import mock

import pytest
from django.db import connection
from django.db.models import Count, Prefetch
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import serializers

from drf_sideloading.fields import SideloadField
from drf_sideloading.filters import BaseSideloadFilter
from drf_sideloading.serializers import SideLoadableSerializer
from tests.models import (
    Brand,
    Category,
    Partner,
    PartnerProxy,
    PreferredPartner,
    Product,
    ProductMetadata,
    Supplier,
    Tag,
)
from tests.serializers import PartnerSerializer, ProductMetadataSerializer, SupplierSerializer
from tests.serializers import suppliers as supplier_queryset
from tests.utils import names, tables
from tests.viewsets import CategoryViewSet, ProductViewSet

BOTH = {"main": "supplier", "backup": "backup_supplier"}


def name_serializer(model, *extra):
    meta = type("Meta", (), {"model": model, "fields": ["name", *extra]})
    return type(f"{model.__name__}NameSerializer", (serializers.ModelSerializer,), {"Meta": meta})


ProductName, CategoryName, SupplierName = name_serializer(Product), name_serializer(Category), name_serializer(Supplier)


def get(api, sideload, fields, view=ProductViewSet, queryset=None, pk=None, **params):
    """
    A GET of the view with a sideloading serializer of the given SideloadFields, and the tables of its queries. The
    primary objects render only their names, so the only other queries are the sideloads'.
    """
    model = view.queryset.model
    primary = f"{model.__name__.lower()}s" if model is Product else "categories"
    attrs = {primary: name_serializer(model)(many=True), "Meta": type("Meta", (), {"primary": primary}), **fields}
    patches = [
        mock.patch.object(view, "sideloading_serializer_class", type("Sideloads", (SideLoadableSerializer,), attrs))
    ]
    patches.append(mock.patch.object(view, "serializer_class", name_serializer(model)))
    if queryset is not None:
        patches.append(mock.patch.object(view, "queryset", queryset))
    basename = model.__name__.lower()
    path = reverse(f"{basename}-list") if pk is None else reverse(f"{basename}-detail", args=[pk])
    with patches[0], patches[1], patches[2] if len(patches) > 2 else mock.MagicMock():
        with CaptureQueriesContext(connection) as queries:
            response = api.get(path, {"sideload": sideload, **params} if sideload else params)
    assert response.status_code == 200, response.json()
    return response.json(), tables(queries)


def test_each_sideload_is_one_query(api, data):
    fields = {
        "categories": SideloadField(CategoryName, source="category"),
        "suppliers": SideloadField(SupplierSerializer, source="supplier", queryset=supplier_queryset),
        "partners": SideloadField(PartnerSerializer),
        "metadata": SideloadField(ProductMetadataSerializer),
    }
    body, queried = get(api, "categories,suppliers,partners,metadata", fields)
    assert queried == ["tests_product", "tests_category", "tests_supplier", "tests_partner", "tests_productmetadata"]
    assert names(body["partners"]) == {"Partner1", "Partner2", "Partner3", "Partner4"}
    assert len(body["metadata"]) == 4


def test_the_sources_of_a_multi_source_sideload_are_one_query(api, data):
    fields = {"suppliers": SideloadField(SupplierName, source=BOTH)}
    body, queried = get(api, "suppliers", fields)
    assert queried == ["tests_product", "tests_supplier"]
    assert names(body["suppliers"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}
    body, queried = get(api, "suppliers[backup]", fields, search="Product1")
    assert names(body["suppliers"]) == {"Supplier4"}


def test_a_source_given_to_several_fields_is_loaded_once(api, data):
    # the same lookups and queryset: the fields share what a source loaded, whichever loads it first
    fields = {
        "combined": SideloadField(SupplierName, source=BOTH),
        "main": SideloadField(SupplierName, source="supplier"),
        "backup": SideloadField(SupplierName, source="backup_supplier"),
    }
    body, queried = get(api, "combined,main,backup", fields)
    assert queried == ["tests_product", "tests_supplier"]
    assert names(body["main"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}
    assert names(body["backup"]) == {"Supplier2", "Supplier3", "Supplier4"}

    fields = {
        "main": SideloadField(SupplierName, source="supplier"),
        "backup": SideloadField(SupplierName, source="backup_supplier"),
        "combined": SideloadField(SupplierName, source=BOTH),
    }
    body, queried = get(api, "main,backup,combined", fields)
    assert queried == ["tests_product", "tests_supplier", "tests_supplier"]
    assert names(body["combined"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}


def test_querysets_declared_apart_are_loaded_apart(api, data):
    fields = {
        "main": SideloadField(SupplierName, source="supplier", queryset=Supplier.objects.all()),
        "also_main": SideloadField(SupplierName, source="supplier", queryset=Supplier.objects.all()),
    }
    _, queried = get(api, "main,also_main", fields)
    assert queried == ["tests_product", "tests_supplier", "tests_supplier"]


def test_a_nested_lookup_loads_nothing_on_the_way(api, data):
    fields = {
        "suppliers": SideloadField(SupplierName, source="products__supplier"),
        "partners": SideloadField(PartnerSerializer, source="products__partners"),
    }
    body, queried = get(api, "suppliers,partners", fields, view=CategoryViewSet)
    assert queried == ["tests_category", "tests_supplier", "tests_partner"]
    assert names(body["suppliers"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}
    assert names(body["partners"]) == {"Partner1", "Partner2", "Partner3", "Partner4"}


def test_nested_sources_of_one_sideload_are_one_query(api, data):
    fields = {
        "suppliers": SideloadField(
            SupplierName, source={"main": "products__supplier", "backup": "products__backup_supplier"}
        )
    }
    body, queried = get(api, "suppliers", fields, view=CategoryViewSet)
    assert queried == ["tests_category", "tests_supplier"]
    assert names(body["suppliers"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}
    body, _ = get(api, "suppliers[backup]", fields, view=CategoryViewSet)
    assert names(body["suppliers"]) == {"Supplier2", "Supplier3", "Supplier4"}


def test_the_field_queryset_prefetches_run_once_for_all_sources(api, data):
    with_products = name_serializer(Supplier, "products")
    queryset = Supplier.objects.prefetch_related("products")
    _, queried = get(api, "suppliers", {"suppliers": SideloadField(with_products, source=BOTH, queryset=queryset)})
    assert queried == ["tests_product", "tests_supplier", "tests_product"]


def test_nothing_to_sideload_makes_no_query(api, data):
    fields = {"suppliers": SideloadField(SupplierName, source=BOTH), "partners": SideloadField(PartnerSerializer)}
    body, queried = get(api, "suppliers,partners", fields, search="nothing")
    assert queried == ["tests_product"]
    assert body["suppliers"] == body["partners"] == []


def test_detail(api, data):
    fields = {"suppliers": SideloadField(SupplierName, source=BOTH)}
    body, queried = get(api, "suppliers", fields, pk=data.products[0].pk)
    assert queried == ["tests_product", "tests_supplier"]
    assert names(body["suppliers"]) == {"Supplier1", "Supplier4"}


#######################################################################
# A sideload without filtering reuses what the view has loaded in full #
#######################################################################

LOADED = Product.objects.order_by("pk").select_related("supplier").prefetch_related("partners", "category__products")
REUSABLE = {
    "partners": SideloadField(PartnerSerializer),
    "suppliers": SideloadField(SupplierName, source="supplier"),  # select_related()
    "categories": SideloadField(CategoryName, source="category"),  # on the way of a prefetch
    "category_products": SideloadField(ProductName, source="category__products"),  # a nested prefetch
}


def test_what_the_view_loaded_is_reused(api, data):
    _, view_queries = get(api, None, {}, queryset=LOADED)
    body, queried = get(api, ",".join(REUSABLE), REUSABLE, queryset=LOADED)
    assert queried == view_queries
    assert names(body["partners"]) == {"Partner1", "Partner2", "Partner3", "Partner4"}
    assert names(body["suppliers"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}
    assert names(body["categories"]) == {"Category"}
    assert names(body["category_products"]) == {"Product1", "Product2", "Product3", "Product4"}

    _, view_queries = get(api, None, {}, queryset=LOADED, pk=data.products[0].pk)
    body, queried = get(api, ",".join(REUSABLE), REUSABLE, queryset=LOADED, pk=data.products[0].pk)
    assert queried == view_queries
    assert names(body["partners"]) == {"Partner1", "Partner2", "Partner4"}


# deprecated in Django 6.1, until 7.0 a view may still use it
@pytest.mark.filterwarnings("ignore:Calling select_related\\(\\) with no arguments")
def test_all_foreign_keys_of_select_related_are_reused(api, data):
    queryset = Product.objects.select_related()
    _, view_queries = get(api, None, {}, queryset=queryset)
    _, queried = get(api, "suppliers,categories", REUSABLE, queryset=queryset)
    assert queried == view_queries


def test_a_filtered_prefetch_of_the_view_isnt_reused(api, data):
    queryset = Product.objects.prefetch_related(Prefetch("partners", queryset=Partner.objects.filter(name="Partner1")))
    _, view_queries = get(api, None, {}, queryset=queryset)
    body, queried = get(api, "partners", REUSABLE, queryset=queryset)
    assert queried == [*view_queries, "tests_partner"]
    assert names(body["partners"]) == {"Partner1", "Partner2", "Partner3", "Partner4"}


class PartnerWithCount(serializers.ModelSerializer):
    count = serializers.IntegerField()

    class Meta:
        model = Partner
        fields = ["name", "count"]


class NotPartner1(BaseSideloadFilter):
    def filter_sideload_queryset(self, request, queryset):
        return queryset.exclude(name="Partner1")


def test_a_sideload_that_narrows_isnt_reused(api, data):
    _, view_queries = get(api, None, {}, queryset=LOADED)
    narrowing = {
        "filtered": SideloadField(PartnerSerializer, source="partners", filter_backends=[NotPartner1]),
        "prefetched": SideloadField(PartnerSerializer, source=Prefetch("partners", queryset=Partner.objects.all())),
        "field_filtered": SideloadField(
            PartnerSerializer, source="partners", queryset=Partner.objects.filter(pk__gt=0)
        ),
        "annotated": SideloadField(
            PartnerWithCount, source="partners", queryset=Partner.objects.annotate(count=Count("products"))
        ),
        "select_related": SideloadField(SupplierSerializer, source="supplier", queryset=supplier_queryset),
    }
    for name, field in narrowing.items():
        body, queried = get(api, name, {name: field}, queryset=LOADED)
        assert queried == [*view_queries, queried[-1]] and queried[-1] in ("tests_partner", "tests_supplier"), name
    assert names(get(api, "filtered", narrowing, queryset=LOADED)[0]["filtered"]) == {
        "Partner2",
        "Partner3",
        "Partner4",
    }


def test_a_sideload_with_a_method_isnt_reused(api, data):
    class Sideloads(SideLoadableSerializer):
        products = ProductName(many=True)
        partners = SideloadField(PartnerSerializer)

        class Meta:
            primary = "products"

        def get_partners_queryset(self, queryset):
            return queryset.exclude(name="Partner4")

    with (
        mock.patch.object(ProductViewSet, "sideloading_serializer_class", Sideloads),
        mock.patch.object(ProductViewSet, "serializer_class", ProductName),
        mock.patch.object(ProductViewSet, "queryset", LOADED),
    ):
        response = api.get(reverse("product-list"), {"sideload": "partners"})
    assert names(response.json()["partners"]) == {"Partner1", "Partner2", "Partner3"}


@pytest.mark.xfail(strict=True, reason="review F5")
def test_a_nested_lookup_ending_in_a_foreign_key_to_another_field(api, data):
    # each brand's number is the other brand's primary key
    first = Brand.objects.create(number=2, name="Brand1")
    Brand.objects.create(number=1, name="Brand2")
    Product.objects.filter(pk=data.products[0].pk).update(brand=first)
    brands = name_serializer(Brand)
    body, _ = get(api, "brands", {"brands": SideloadField(brands, source="products__brand")}, view=CategoryViewSet)
    assert names(body["brands"]) == {"Brand1"}
    body, _ = get(api, "brands", {"brands": SideloadField(brands, source="brand")})
    assert names(body["brands"]) == {"Brand1"}


@pytest.mark.xfail(strict=True, reason="review F6")
def test_a_missing_reverse_one_to_one_is_reused_as_missing(api, data):
    ProductMetadata.objects.filter(product=data.products[0]).delete()
    fields = {"metadata": SideloadField(ProductMetadataSerializer)}
    for queryset in (Product.objects.select_related("metadata"), Product.objects.prefetch_related("metadata")):
        _, view_queries = get(api, None, {}, queryset=queryset)
        body, queried = get(api, "metadata", fields, queryset=queryset)
        assert len(body["metadata"]) == 3
        assert queried == view_queries


@pytest.mark.xfail(strict=True, reason="review F6")
def test_a_plain_lookup_through_a_filtered_prefetch_isnt_reused(api, data):
    filtered = Prefetch("partners", queryset=Partner.objects.filter(name="Partner1"))
    for queryset in (
        Product.objects.prefetch_related(filtered, "partners__products"),
        Product.objects.prefetch_related(Prefetch("category__products", queryset=Product.objects.none())),
    ):
        fields = {
            "partners": SideloadField(PartnerSerializer),
            "category_products": SideloadField(ProductName, source="category__products"),
        }
        body, _ = get(api, "partners,category_products", fields, queryset=queryset)
        assert names(body["partners"]) == {"Partner1", "Partner2", "Partner3", "Partner4"}
        assert names(body["category_products"]) == {"Product1", "Product2", "Product3", "Product4"}


@pytest.mark.xfail(strict=True, reason="review F6")
def test_reused_objects_must_be_of_the_sideloads_model(api, data):
    preferred = PreferredPartner.objects.create(name="Preferred", discount=5)
    data.products[1].partners.add(preferred)

    class PartnerProxySerializer(serializers.ModelSerializer):
        shout = serializers.ReadOnlyField()

        class Meta:
            model = PartnerProxy
            fields = ["name", "shout"]

    fields = {
        "preferred": SideloadField(name_serializer(PreferredPartner, "discount"), source="partners"),
        "proxies": SideloadField(PartnerProxySerializer, source="partners"),
    }
    body, _ = get(api, "preferred,proxies", fields, queryset=Product.objects.prefetch_related("partners"))
    assert body["preferred"] == [{"name": "Preferred", "discount": 5}]
    assert {partner["shout"] for partner in body["proxies"]} == {
        "PARTNER1",
        "PARTNER2",
        "PARTNER3",
        "PARTNER4",
        "PREFERRED",
    }


@pytest.mark.xfail(strict=True, reason="review F6")
def test_the_field_querysets_prefetches_apply_to_reused_objects(api, data):
    first_products = Prefetch("products", queryset=Product.objects.filter(name="Product1"))
    field = SideloadField(
        name_serializer(Partner, "products"),
        source="partners",
        queryset=Partner.objects.prefetch_related(first_products),
    )
    body, _ = get(api, "partners", {"partners": field}, queryset=Product.objects.prefetch_related("partners__products"))
    products = {partner["name"]: partner["products"] for partner in body["partners"]}
    assert products == {
        "Partner1": [data.products[0].pk],
        "Partner2": [data.products[0].pk],
        "Partner3": [],
        "Partner4": [data.products[0].pk],
    }


@pytest.mark.xfail(strict=True, reason="review F6")
def test_a_queryset_of_another_manager_isnt_reused(api, data):
    active, inactive = Tag.objects.create(name="Active"), Tag.all_objects.create(name="Inactive", active=False)
    data.products[0].tags.add(active, inactive)
    field = SideloadField(name_serializer(Tag), source="tags", queryset=Tag.all_objects.all())
    body, _ = get(api, "tags", {"tags": field}, queryset=Product.objects.prefetch_related("tags"))
    assert names(body["tags"]) == {"Active", "Inactive"}


@pytest.mark.xfail(strict=True, reason="review F6")
def test_objects_with_deferred_fields_arent_reused(api, data):
    queryset = Product.objects.select_related("supplier").only("name", "supplier__id")
    _, queried = get(api, "suppliers", REUSABLE, queryset=queryset)
    assert queried.count("tests_supplier") == 1
