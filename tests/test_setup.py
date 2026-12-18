"""A sideloading setup that can't work is refused when the view is created, with what to change."""

import pytest
from django.core.exceptions import ImproperlyConfigured
from rest_framework import serializers, viewsets

from drf_sideloading.fields import SideloadField
from drf_sideloading.mixins import SideloadableRelationsMixin
from drf_sideloading.serializers import SideLoadableSerializer
from tests.models import Product
from tests.serializers import CategorySerializer, ProductSerializer


def view_with(sideloading_serializer_class, **attrs):
    attrs = {"queryset": Product.objects.all(), "serializer_class": ProductSerializer, **attrs}
    attrs["sideloading_serializer_class"] = sideloading_serializer_class
    return type("View", (SideloadableRelationsMixin, viewsets.ReadOnlyModelViewSet), attrs)


def sideloads(meta=None, **fields):
    namespace = {"products": ProductSerializer(many=True), **fields}
    if meta is not False:
        namespace["Meta"] = type("Meta", (), meta or {"primary": "products"})
    return type("Sideloads", (SideLoadableSerializer,), namespace)


def refused(sideloading_serializer_class, **attrs):
    with pytest.raises(ImproperlyConfigured) as error:
        view_with(sideloading_serializer_class, **attrs)()
    return str(error.value)


def test_a_valid_setup():
    view_with(sideloads(categories=SideloadField(CategorySerializer, source="category")))()


def test_the_primary_field_must_be_named():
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
    assert "must be a SideLoadableSerializer subclass" in refused(CategorySerializer)


def test_view_methods_of_2x_are_refused():
    for method in ("add_sideloading_prefetch_filter", "get_sideloading_serializer_context"):
        message = refused(
            sideloads(categories=SideloadField(CategorySerializer, source="category")),
            **{method: lambda self, *args: None},
        )
        assert f"{method}() is not supported since drf-sideloading 3.0" in message


def test_a_sideloadable_serializer_with_many_is_refused():
    with pytest.raises(NotImplementedError):
        sideloads(categories=SideloadField(CategorySerializer, source="category"))([], many=True)
