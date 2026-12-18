"""Limiting what a sideload returns: filter backends, the field's queryset, Prefetch sources and per-request methods."""

from unittest import mock

import pytest
from django.db import connection
from django.db.models import Count, Prefetch
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from drf_sideloading.fields import SideloadField
from drf_sideloading.filters import BaseSideloadFilter
from drf_sideloading.serializers import SideLoadableSerializer
from tests.models import Partner, Supplier, Tag
from tests.serializers import PartnerSerializer, ProductSerializer, SupplierSerializer
from tests.serializers import suppliers as supplier_queryset
from tests.utils import name_serializer, names, tables
from tests.viewsets import ProductViewSet

BOTH = {"main": "supplier", "backup": "backup_supplier"}


class HideSuppliers(BaseSideloadFilter):
    """Hides the suppliers named in the request's hide parameter, Supplier1 by default."""

    calls = []

    def filter_sideload_queryset(self, request, queryset):
        self.calls.append(queryset.model)
        return queryset.exclude(name__in=request.query_params.get("hide", "Supplier1").split(","))


class HidingSideloadField(SideloadField):
    filter_backends = [HideSuppliers]


def get(api, sideload, fields, **params):
    """GET /product/ with sideloading serializer of the given SideloadFields."""
    attrs = {"products": ProductSerializer(many=True), "Meta": type("Meta", (), {"primary": "products"}), **fields}
    serializer_class = type("Sideloads", (SideLoadableSerializer,), attrs)
    with mock.patch.object(ProductViewSet, "sideloading_serializer_class", serializer_class):
        response = api.get(reverse("product-list"), {"sideload": sideload, **params})
    assert response.status_code == 200, response.json()
    return response.json()


def test_filter_backends_limit_a_sideload(api, data):
    body = get(
        api,
        "suppliers",
        {"suppliers": SideloadField(SupplierSerializer, source="supplier", filter_backends=[HideSuppliers])},
    )
    assert names(body["suppliers"]) == {"Supplier2", "Supplier3", "Supplier4"}


def test_filter_backends_limit_every_source(api, data):
    field = SideloadField(SupplierSerializer, source=BOTH, filter_backends=[HideSuppliers])
    body = get(api, "suppliers", {"suppliers": field}, hide="Supplier1,Supplier4")
    assert names(body["suppliers"]) == {"Supplier2", "Supplier3"}


def test_a_subclass_can_set_the_filter_backends(api, data):
    body = get(api, "suppliers", {"suppliers": HidingSideloadField(SupplierSerializer, source="supplier")})
    assert names(body["suppliers"]) == {"Supplier2", "Supplier3", "Supplier4"}


@override_settings(DRF_SIDELOADING={"DEFAULT_FILTER_BACKENDS": ["tests.test_filters.HideSuppliers"]})
def test_the_project_default_filter_backends(api, data):
    fields = {
        "suppliers": SideloadField(SupplierSerializer, source="supplier"),
        "all_suppliers": SideloadField(SupplierSerializer, source="supplier", filter_backends=[]),
    }
    body = get(api, "suppliers,all_suppliers", fields)
    assert names(body["suppliers"]) == {"Supplier2", "Supplier3", "Supplier4"}
    assert names(body["all_suppliers"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}


def test_the_backends_run_once_per_request_and_add_no_query(api, data):
    fields = {
        "main_suppliers": HidingSideloadField(SupplierSerializer, source="supplier", queryset=supplier_queryset),
        "backup_suppliers": HidingSideloadField(
            SupplierSerializer, source="backup_supplier", queryset=supplier_queryset
        ),
    }
    HideSuppliers.calls.clear()
    with CaptureQueriesContext(connection) as queries:
        body = get(api, "main_suppliers,backup_suppliers", fields)
    assert HideSuppliers.calls == [Supplier]
    # one query per sideload: the backends' result is a subquery of each
    assert tables(queries).count("tests_supplier") == 2
    assert names(body["backup_suppliers"]) == {"Supplier2", "Supplier3", "Supplier4"}


def test_the_field_queryset_narrows_a_sideload(api, data):
    field = SideloadField(SupplierSerializer, source="supplier", queryset=Supplier.objects.exclude(name="Supplier2"))
    assert names(get(api, "suppliers", {"suppliers": field})["suppliers"]) == {"Supplier1", "Supplier3", "Supplier4"}


def test_a_prefetch_source_narrows_the_field_queryset(api, data):
    field = SideloadField(
        SupplierSerializer,
        source=Prefetch("supplier", queryset=Supplier.objects.exclude(name="Supplier3")),
        queryset=Supplier.objects.exclude(name="Supplier2"),
        filter_backends=[HideSuppliers],
    )
    assert names(get(api, "suppliers", {"suppliers": field})["suppliers"]) == {"Supplier4"}


def test_the_prefetch_sources_of_a_multi_source_sideload_are_narrowed_on_their_own(api, data):
    field = SideloadField(
        SupplierSerializer,
        source={
            "main": Prefetch("supplier", queryset=Supplier.objects.filter(name="Supplier1")),
            "backup": Prefetch("backup_supplier", queryset=Supplier.objects.filter(name="Supplier2")),
        },
    )
    body = get(api, "suppliers", {"suppliers": field})
    assert names(body["suppliers"]) == {"Supplier1", "Supplier2"}
    body = get(api, "suppliers[backup]", {"suppliers": field})
    assert names(body["suppliers"]) == {"Supplier2"}


def test_methods_narrow_a_sideload_per_request(api, data):
    class Sideloads(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        suppliers = SideloadField(SupplierSerializer, source=BOTH, queryset=supplier_queryset)

        class Meta:
            primary = "products"

        def get_suppliers_queryset(self, queryset):
            return queryset.exclude(name=self.context["request"].query_params["not"])

        def get_suppliers_backup_queryset(self, queryset):
            return queryset.filter(name="Supplier4")

    with mock.patch.object(ProductViewSet, "sideloading_serializer_class", Sideloads):
        response = api.get(reverse("product-list"), {"sideload": "suppliers", "not": "Supplier2"})
    # get_suppliers_queryset() hides Supplier2; the backup source keeps only Supplier4, the main one all
    assert names(response.json()["suppliers"]) == {"Supplier1", "Supplier3", "Supplier4"}


def test_a_field_with_its_own_methods_shares_nothing_with_one_without(api, data):
    class Sideloads(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        suppliers = SideloadField(SupplierSerializer, source="supplier", queryset=supplier_queryset)
        some_suppliers = SideloadField(SupplierSerializer, source="supplier", queryset=supplier_queryset)

        class Meta:
            primary = "products"

        def get_some_suppliers_queryset(self, queryset):
            return queryset.filter(name="Supplier1")

    with mock.patch.object(ProductViewSet, "sideloading_serializer_class", Sideloads):
        body = api.get(reverse("product-list"), {"sideload": "suppliers,some_suppliers"}).json()
    assert names(body["suppliers"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}
    assert names(body["some_suppliers"]) == {"Supplier1"}


def get_with(api, serializer_class, sideload):
    with mock.patch.object(ProductViewSet, "sideloading_serializer_class", serializer_class):
        response = api.get(reverse("product-list"), {"sideload": sideload})
    assert response.status_code == 200, response.json()
    return response.json()


def test_overriding_the_source_hook_narrows_every_source(api, data):
    class Sideloads(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        partners = SideloadField(PartnerSerializer)
        suppliers = SideloadField(SupplierSerializer, source=BOTH, queryset=supplier_queryset)

        class Meta:
            primary = "products"

        def get_sideload_source_queryset(self, field, queryset, source_key):
            return queryset.exclude(name__in=["Partner1", "Supplier1"])

    body = get_with(api, Sideloads, "partners,suppliers")
    assert names(body["partners"]) == {"Partner2", "Partner3", "Partner4"}
    assert names(body["suppliers"]) == {"Supplier2", "Supplier3", "Supplier4"}


def test_a_field_method_narrows_the_field_queryset_once(api, data):
    calls = []

    class Sideloads(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        partners = SideloadField(PartnerSerializer, queryset=Partner.objects.annotate(product_count=Count("products")))

        class Meta:
            primary = "products"

        def get_partners_queryset(self, queryset):
            calls.append(queryset)
            return queryset.filter(product_count__gte=2)

    assert names(get_with(api, Sideloads, "partners")["partners"]) == {"Partner2"}
    assert len(calls) == 1


def test_a_static_method_can_narrow_a_sideload(api, data):
    class Sideloads(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        partners = SideloadField(PartnerSerializer)

        class Meta:
            primary = "products"

        @staticmethod
        def get_partners_queryset(queryset):
            return queryset.filter(name="Partner1")

    assert names(get_with(api, Sideloads, "partners")["partners"]) == {"Partner1"}


@pytest.mark.xfail(strict=True, reason="round 2 B1")
def test_a_field_method_runs_once_with_a_prefetch_source_or_a_source_hook(api, data):
    calls = []
    annotated = Partner.objects.annotate(product_count=Count("products"))

    class WithPrefetch(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        partners = SideloadField(
            PartnerSerializer,
            source=Prefetch("partners", queryset=Partner.objects.exclude(name="Partner3")),
            queryset=annotated,
        )

        class Meta:
            primary = "products"

        def get_partners_queryset(self, queryset):
            calls.append(queryset)
            return queryset.filter(product_count__gte=1)

    class WithSourceHook(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        partners = SideloadField(PartnerSerializer, queryset=annotated)

        class Meta:
            primary = "products"

        def get_partners_queryset(self, queryset):
            calls.append(queryset)
            return queryset.filter(product_count__gte=2)

        def get_sideload_source_queryset(self, field, queryset, source_key):
            return super().get_sideload_source_queryset(field, queryset, source_key)

    assert names(get_with(api, WithPrefetch, "partners")["partners"]) == {"Partner1", "Partner2", "Partner4"}
    assert len(calls) == 1
    calls.clear()
    assert names(get_with(api, WithSourceHook, "partners")["partners"]) == {"Partner2"}
    assert len(calls) == 1


class AllObjects(BaseSideloadFilter):
    def filter_sideload_queryset(self, request, queryset, view=None):
        return queryset


@pytest.mark.xfail(strict=True, reason="round 2 B2")
def test_backends_and_source_narrowing_start_from_the_field_queryset(api, data):
    Tag.objects.create(name="Active")
    Tag.all_objects.create(name="Inactive", active=False)
    data.products[0].tags.add(*Tag.all_objects.all())

    class Sideloads(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        # the field's queryset includes the inactive tags; a backend or a source method keeps them
        tags = SideloadField(name_serializer(Tag), queryset=Tag.all_objects.all(), filter_backends=[AllObjects])
        tag_sources = SideloadField(name_serializer(Tag), source={"own": "tags"}, queryset=Tag.all_objects.all())
        # a source method gets the field's queryset, with its annotations
        busy_partners = SideloadField(
            PartnerSerializer,
            source={"own": "partners"},
            queryset=Partner.objects.annotate(product_count=Count("products")),
        )

        class Meta:
            primary = "products"

        def get_tag_sources_own_queryset(self, queryset):
            return queryset

        def get_busy_partners_own_queryset(self, queryset):
            return queryset.filter(product_count__gte=2)

    body = get_with(api, Sideloads, "tags,tag_sources,busy_partners")
    assert names(body["tags"]) == {"Active", "Inactive"}
    assert names(body["tag_sources"]) == {"Active", "Inactive"}
    assert names(body["busy_partners"]) == {"Partner2"}


@pytest.mark.xfail(strict=True, reason="round 2 B4")
def test_a_backend_must_implement_filter_sideload_queryset(api, data):
    class DrfStyle(BaseSideloadFilter):
        def filter_queryset(self, request, queryset, view):
            return queryset.none()

    fields = {"partners": SideloadField(PartnerSerializer, filter_backends=[DrfStyle])}
    with pytest.raises(NotImplementedError):
        get(api, "partners", fields)


@pytest.mark.xfail(strict=True, reason="round 2 P2")
def test_a_backends_distinct_is_left_out_of_its_subquery(api, data):
    class OnProducts(BaseSideloadFilter):
        def filter_sideload_queryset(self, request, queryset, view=None):
            return queryset.filter(products__name__startswith="Product").distinct()

    fields = {"partners": SideloadField(PartnerSerializer, filter_backends=[OnProducts])}
    with CaptureQueriesContext(connection) as queries:
        body = get(api, "partners", fields)
    assert names(body["partners"]) == {"Partner1", "Partner2", "Partner3", "Partner4"}
    sideload = next(
        query["sql"] for query in queries.captured_queries if '"tests_partner"."id" IN (SELECT' in query["sql"]
    )
    assert "DISTINCT" not in sideload
