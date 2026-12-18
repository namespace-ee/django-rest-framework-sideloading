"""A sideloading setup that can't work is refused when the view is created, with what to change."""

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Prefetch
from rest_framework import serializers, viewsets

from drf_sideloading.fields import SideloadField
from drf_sideloading.mixins import SideloadableRelationsMixin
from drf_sideloading.serializers import SideloadableSerializer
from tests.models import Partner, PartnerProxy, PreferredPartner, Product, Supplier
from tests.serializers import CategorySerializer, ProductSerializer
from tests.utils import name_serializer


def view_with(sideloading_serializer_class, **attrs):
    attrs = {"queryset": Product.objects.all(), "serializer_class": ProductSerializer, **attrs}
    attrs["sideloading_serializer_class"] = sideloading_serializer_class
    return type("View", (SideloadableRelationsMixin, viewsets.ReadOnlyModelViewSet), attrs)


def sideloads(meta=None, **fields):
    namespace = {"products": ProductSerializer(many=True), **fields}
    if meta is not False:
        namespace["Meta"] = type("Meta", (), meta or {"primary": "products"})
    return type("Sideloads", (SideloadableSerializer,), namespace)


def refused(sideloading_serializer_class, **attrs):
    with pytest.raises(ImproperlyConfigured) as error:
        view_with(sideloading_serializer_class, **attrs)()
    return str(error.value)


def test_a_valid_setup():
    view_with(sideloads(categories=SideloadField(CategorySerializer, source="category")))()


def test_the_primary_field_must_be_name_serializer():
    assert "Meta.primary" in refused(sideloads(meta=False))
    assert "Meta.primary" in refused(sideloads(meta={"ordering": []}))
    assert "'items' is not one of its fields" in refused(sideloads(meta={"primary": "items"}))


def test_the_primary_field_must_have_many():
    message = refused(sideloads(meta={"primary": "product"}, product=ProductSerializer()))
    assert "the primary field, must be set as many=True" in message


def test_meta_prefetches_of_2x_are_refused():
    message = refused(sideloads(meta={"primary": "products", "prefetches": {"categories": "category"}}))
    assert "Meta.prefetches is not supported since drf-sideloading 3.0" in message


def test_a_serializer_with_many_as_a_sideload_is_refused():
    message = refused(sideloads(categories=CategorySerializer(source="category", many=True)))
    assert "SideloadField(CategorySerializer, source=...) in place of CategorySerializer(many=True)" in message


def test_a_sideload_must_be_a_sideload_field():
    assert "Sideloads.count must be a SideloadField" in refused(sideloads(count=serializers.IntegerField()))


def test_a_sideload_needs_a_model_serializer():
    class Plain(serializers.Serializer):
        name = serializers.CharField()

    assert "Plain must be a ModelSerializer" in refused(sideloads(plain=SideloadField(Plain, source="category")))


def test_a_sideload_field_takes_a_serializer_class():
    with pytest.raises(ImproperlyConfigured, match="takes a serializer class"):
        SideloadField(CategorySerializer(), source="category")


def test_the_sideloading_serializer_must_be_a_sideloadable_serializer():
    assert "must be a SideloadableSerializer subclass" in refused(CategorySerializer)


def test_view_methods_of_2x_are_refused():
    for method in ("add_sideloading_prefetch_filter", "get_sideloading_serializer_context"):
        message = refused(
            sideloads(categories=SideloadField(CategorySerializer, source="category")),
            **{method: lambda self, *args: None},
        )
        assert f"{method}() is not supported since drf-sideloading 3.0" in message


def test_a_sideloadable_serializer_with_many_is_refused():
    with pytest.raises(TypeError, match="can't be used with many=True"):
        sideloads(categories=SideloadField(CategorySerializer, source="category"))([], many=True)


def test_a_source_must_lead_to_the_serializers_model():
    message = refused(sideloads(categories=SideloadField(CategorySerializer, source="supplier")))
    assert "Sideloads.categories: its source 'supplier' leads to Supplier, not to Category" in message
    message = refused(
        sideloads(suppliers=SideloadField(name_serializer(Supplier), source={"main": "supplier", "b": "category"}))
    )
    assert "Sideloads.suppliers: its source 'category' leads to Category, not to Supplier" in message


def test_a_misspelled_source_is_refused():
    message = refused(sideloads(categories=SideloadField(CategorySerializer, source="categroy")))
    assert "Sideloads.categories: its source 'categroy' is not a relation of Product" in message
    message = refused(sideloads(names=SideloadField(CategorySerializer, source="name")))
    assert "Sideloads.names: its source 'name' is not a relation of Product" in message


def test_a_parent_child_or_proxy_model_of_the_source_is_accepted():
    view_with(sideloads(preferred=SideloadField(name_serializer(PreferredPartner), source="partners")))()
    view_with(sideloads(proxies=SideloadField(name_serializer(PartnerProxy), source="partners")))()


def test_the_querysets_must_be_of_the_serializers_model():
    field = SideloadField(CategorySerializer, source="category", queryset=Supplier.objects.all())
    assert "Sideloads.categories: its queryset is of Supplier, not of Category" in refused(sideloads(categories=field))
    field = SideloadField(CategorySerializer, source=Prefetch("category", queryset=Supplier.objects.all()))
    assert "Sideloads.categories: its source 'category' has a queryset of Supplier" in refused(
        sideloads(categories=field)
    )


def test_a_sliced_prefetch_source_is_refused():
    field = SideloadField(name_serializer(Partner), source=Prefetch("partners", queryset=Partner.objects.all()[:2]))
    assert "can't be sliced" in refused(sideloads(partners=field))


def test_method_names_that_collide_are_refused():
    both = {"main": "supplier", "backup": "backup_supplier"}
    message = refused(
        sideloads(
            suppliers=SideloadField(name_serializer(Supplier), source=both),
            suppliers_main=SideloadField(name_serializer(Supplier), source="supplier"),
        )
    )
    assert "get_suppliers_main_queryset() would narrow both Sideloads.suppliers_main and the source 'main'" in message
    message = refused(sideloads(sideload=SideloadField(CategorySerializer, source="category")))
    assert "Sideloads.sideload: its name is taken" in message


def test_more_view_methods_of_2x_are_refused():
    for method in ("get_sideloadable_page", "get_sideloadable_queryset", "add_sideloading_prefetches"):
        message = refused(
            sideloads(categories=SideloadField(CategorySerializer, source="category")),
            **{method: lambda self, *args: None},
        )
        assert f"{method}() is not supported since drf-sideloading 3.0" in message


def test_a_2x_sideloading_serializer_chosen_per_request_gets_the_upgrade_message(api, data):
    from unittest import mock

    from django.urls import reverse

    from tests.viewsets import ProductViewSet

    old = sideloads(categories=CategorySerializer(source="category", many=True))
    for sideload in ("categories", "categories[a]"):
        with mock.patch.object(ProductViewSet, "get_sideloading_serializer_class", lambda self, request=None: old):
            with pytest.raises(ImproperlyConfigured, match="since drf-sideloading 3.0 a sideload is a SideloadField"):
                api.get(reverse("product-list"), {"sideload": sideload})


def test_a_field_queryset_must_be_of_the_model_or_a_child_and_not_sliced():
    message = refused(
        sideloads(
            pp=SideloadField(name_serializer(PreferredPartner), source="partners", queryset=Partner.objects.all())
        )
    )
    assert "Sideloads.pp: its queryset is of Partner, not of PreferredPartner" in message
    message = refused(
        sideloads(partners=SideloadField(name_serializer(Partner), queryset=Partner.objects.order_by("pk")[:2]))
    )
    assert "Sideloads.partners: its queryset can't be sliced" in message
    # a child's queryset gives the parent's serializer children, which it can render
    view_with(sideloads(partners=SideloadField(name_serializer(Partner), queryset=PreferredPartner.objects.all())))()


def test_a_manager_is_taken_as_its_queryset(api, data):
    from unittest import mock

    from django.urls import reverse

    from tests.viewsets import ProductViewSet

    serializer_class = sideloads(partners=SideloadField(name_serializer(Partner), queryset=Partner.objects))
    with mock.patch.object(ProductViewSet, "sideloading_serializer_class", serializer_class):
        response = api.get(reverse("product-list"), {"sideload": "partners"})
    assert len(response.json()["partners"]) == 4


def test_methods_of_other_mixins_are_not_taken_for_2x_ones():
    class Other:
        def initialize_serializer(self):
            pass

        def filter_related_objects(self):
            pass

        def get_source_from_prefetch(self):
            pass

    sideloading = sideloads(categories=SideloadField(CategorySerializer, source="category"))
    attrs = {"queryset": Product.objects.all(), "serializer_class": ProductSerializer}
    view = type("View", (SideloadableRelationsMixin, Other, viewsets.ReadOnlyModelViewSet), attrs)
    view.sideloading_serializer_class = sideloading
    view()


def test_an_unknown_setting_is_refused(api, data):
    from django.test import override_settings
    from django.urls import reverse

    with override_settings(REST_FRAMEWORK_SIDELOADING={"DEFAULT_FILTER_BACKEND": []}):
        with pytest.raises(ImproperlyConfigured, match="DEFAULT_FILTER_BACKEND"):
            api.get(reverse("product-list"), {"sideload": "categories"})


def test_a_setup_is_checked_once(api, data):
    from unittest import mock

    from django.urls import reverse

    from tests.viewsets import ProductViewSet

    serializer_class = sideloads(categories=SideloadField(CategorySerializer, source="category"))
    with (
        mock.patch.object(ProductViewSet, "sideloading_serializer_class", serializer_class),
        mock.patch.object(
            SideloadField, "_check_sources", autospec=True, side_effect=SideloadField._check_sources
        ) as checks,
    ):
        for _ in range(3):
            api.get(reverse("product-list"), {"sideload": "categories"})
            api.get(reverse("product-list"))
    assert checks.call_count == 1


def test_the_2x_name_of_the_serializer_still_works():
    from drf_sideloading.serializers import SideLoadableSerializer

    assert SideLoadableSerializer is SideloadableSerializer
    view_with(
        type(
            "Old",
            (SideLoadableSerializer,),
            {"products": ProductSerializer(many=True), "Meta": type("Meta", (), {"primary": "products"})},
        )
    )()
