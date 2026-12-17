import importlib.util
import re

import pytest
from django.test import override_settings
from django.urls import path

from drf_sideloading.mixins import SideloadableRelationsMixin
from tests.serializers import ProductSideloadableSerializer
from tests.viewsets import ListOnlyProductViewSet

spectacular_installed = importlib.util.find_spec("drf_spectacular") is not None


def test_schema_support_follows_drf_spectacular_availability():
    """The library must import cleanly whether or not drf-spectacular is installed."""
    assert ("schema" in vars(SideloadableRelationsMixin)) is spectacular_installed


@pytest.mark.skipif(spectacular_installed, reason="drf-spectacular is installed")
def test_schema_module_is_not_imported_without_drf_spectacular():
    import sys

    assert "drf_sideloading.schema" not in sys.modules


@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
def test_mixin_uses_the_sideloading_schema():
    from drf_sideloading.schema import SideloadingAutoSchema

    assert isinstance(vars(SideloadableRelationsMixin)["schema"], SideloadingAutoSchema)


@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
@override_settings(REST_FRAMEWORK={"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"})
def test_sideload_parameter_is_documented():
    from drf_spectacular.generators import SchemaGenerator

    schema = SchemaGenerator().get_schema(request=None, public=True)
    parameters = schema["paths"]["/productlistonly/"]["get"]["parameters"]
    sideload = next(p for p in parameters if p["name"] == "sideload")

    assert sideload["in"] == "query"
    # the values are separated by commas: ?sideload=categories,main_suppliers
    assert sideload["explode"] is False
    names, selections = sideload["schema"]["items"]["anyOf"]
    assert set(names["enum"]) == {
        "backup_suppliers",
        "categories",
        "combined_suppliers",
        "main_suppliers",
        "metadata",
        "partners",
    }
    for value, valid in (
        ("combined_suppliers[suppliers]", True),
        ("combined_suppliers[suppliers,backup_supplier]", True),
        ("combined_suppliers[]", False),
        ("combined_suppliers[suppliers,]", False),
        ("combined_suppliers[other]", False),
        ("categories[suppliers]", False),
    ):
        assert bool(re.search(selections["pattern"], value)) is valid, value
    examples = {v["summary"]: v["value"] for v in sideload["examples"].values()}
    assert examples["Regular sideloading"] == ["categories", "main_suppliers"]
    assert examples["Multi source sideloading for combined_suppliers"] == [
        "combined_suppliers[suppliers,backup_supplier]"
    ]


@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
@override_settings(REST_FRAMEWORK={"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"})
def test_sideloads_are_described_as_lists_of_their_objects():
    from drf_spectacular.generators import SchemaGenerator
    from drf_spectacular.helpers import forced_singular_serializer
    from drf_spectacular.utils import extend_schema

    class DocumentedViewSet(ListOnlyProductViewSet):
        @extend_schema(responses=forced_singular_serializer(ProductSideloadableSerializer))
        def list(self, request, *args, **kwargs):
            return super().list(request, *args, **kwargs)

    patterns = [path("products/", DocumentedViewSet.as_view({"get": "list"}))]
    schemas = SchemaGenerator(patterns=patterns).get_schema(request=None, public=True)["components"]["schemas"]
    main_suppliers = schemas["ProductSideloadable"]["properties"]["main_suppliers"]

    assert main_suppliers["type"] == "array"
    assert main_suppliers["items"] == {"$ref": "#/components/schemas/Supplier"}
