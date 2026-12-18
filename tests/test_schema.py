import importlib.util

import pytest
from django.test import override_settings

from drf_sideloading.mixins import SideloadableRelationsMixin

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
    assert set(sideload["schema"]["items"]["enum"]) == {
        "backup_suppliers",
        "categories",
        "combined_suppliers",
        "main_suppliers",
        "metadata",
        "partners",
    }
    examples = {v["summary"]: v["value"] for v in sideload["examples"].values()}
    assert examples["Regular sideloading"] == "categories,main_suppliers"
    assert examples["Multi source sideloading for combined_suppliers"] == (
        "combined_suppliers[suppliers,backup_supplier]"
    )


def schema_of(view, prefix="product"):
    from drf_spectacular.generators import SchemaGenerator
    from rest_framework.routers import SimpleRouter

    router = SimpleRouter()
    router.register(prefix, view, basename=prefix)
    return SchemaGenerator(patterns=router.urls).get_schema(request=None, public=True)["paths"]


def parameter_names(paths, path, method="get"):
    return [parameter["name"] for parameter in paths[path][method].get("parameters", [])]


@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
@override_settings(REST_FRAMEWORK={"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"})
def test_only_the_actions_that_sideload_document_it():
    from tests.viewsets import ProductViewSet

    # without its versioning: an unversioned schema leaves out views with accept header versioning
    unversioned = {
        "versioning_class": None,
        "get_sideloading_serializer_class": SideloadableRelationsMixin.get_sideloading_serializer_class,
    }
    paths = schema_of(type("View", (ProductViewSet,), unversioned))
    assert "sideload" in parameter_names(paths, "/product/")
    assert "sideload" in parameter_names(paths, "/product/{id}/")
    assert "sideload" not in parameter_names(paths, "/product/names/")
    assert "sideload" not in parameter_names(paths, "/product/", "post")


@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
@override_settings(REST_FRAMEWORK={"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"})
def test_the_views_own_parameters_and_query_parameter_name_are_kept():
    from drf_spectacular.utils import OpenApiParameter, extend_schema

    from tests.viewsets import ListOnlyProductViewSet

    class View(ListOnlyProductViewSet):
        sideloading_query_param_name = "include"

        @extend_schema(parameters=[OpenApiParameter("color", str)])
        def list(self, request, *args, **kwargs):
            return super().list(request, *args, **kwargs)

    assert parameter_names(schema_of(View), "/product/") == ["color", "include"]


def response_schema(paths, path):
    return paths[path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]


SIDELOADED = {"$ref": "#/components/schemas/ProductSideloadable"}


@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
@override_settings(REST_FRAMEWORK={"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"})
def test_responses_are_the_plain_ones_by_default():
    from tests.viewsets import ListOnlyProductViewSet

    paths = schema_of(ListOnlyProductViewSet)
    assert response_schema(paths, "/product/") == {"type": "array", "items": {"$ref": "#/components/schemas/Product"}}


@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
@override_settings(
    REST_FRAMEWORK={"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"},
    DRF_SIDELOADING={"SCHEMA_INCLUDE_SIDELOADED_RESPONSES": True},
)
def test_sideloaded_responses_can_be_described():
    from drf_spectacular.generators import SchemaGenerator
    from rest_framework.routers import SimpleRouter

    from tests.viewsets import PagedProductViewSet, ProductViewSet

    unversioned = {
        "versioning_class": None,
        "get_sideloading_serializer_class": SideloadableRelationsMixin.get_sideloading_serializer_class,
    }
    router = SimpleRouter()
    router.register("product", type("View", (ProductViewSet,), unversioned), basename="product")
    router.register("paged", type("Paged", (PagedProductViewSet,), unversioned), basename="paged")
    schema = SchemaGenerator(patterns=router.urls).get_schema(request=None, public=True)
    paths = schema["paths"]

    product = {"$ref": "#/components/schemas/Product"}
    assert response_schema(paths, "/product/") == {"oneOf": [{"type": "array", "items": product}, SIDELOADED]}
    assert response_schema(paths, "/product/{id}/") == {"oneOf": [product, SIDELOADED]}
    paged = response_schema(paths, "/paged/")
    assert paged["oneOf"][0] == {"$ref": "#/components/schemas/PaginatedProductList"}
    assert paged["oneOf"][1]["properties"]["results"] == SIDELOADED
    # only the actions that sideload
    assert "oneOf" not in response_schema(paths, "/product/names/")

    sideloaded = schema["components"]["schemas"]["ProductSideloadable"]
    assert sideloaded["required"] == ["products"]
    assert sideloaded["properties"]["products"] == {"type": "array", "items": product}
    assert sideloaded["properties"]["categories"] == {
        "type": "array",
        "items": {"$ref": "#/components/schemas/Category"},
    }
    assert list(sideloaded["properties"]) == [
        "products",
        "categories",
        "main_suppliers",
        "backup_suppliers",
        "partners",
        "combined_suppliers",
        "metadata",
    ]

    if importlib.util.find_spec("jsonschema") is not None:
        from drf_spectacular.validation import validate_schema

        validate_schema(schema)


@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
@override_settings(REST_FRAMEWORK={"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"})
def test_the_sideloads_are_one_comma_separated_value():
    from tests.viewsets import ListOnlyProductViewSet

    sideload = next(
        p for p in schema_of(ListOnlyProductViewSet)["/product/"]["get"]["parameters"] if p["name"] == "sideload"
    )
    # ?sideload=categories,partners, not ?sideload=categories&sideload=partners
    assert sideload["style"] == "form"
    assert sideload["explode"] is False


@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
@override_settings(
    REST_FRAMEWORK={"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"},
    DRF_SIDELOADING={"SCHEMA_INCLUDE_SIDELOADED_RESPONSES": True},
)
def test_the_sideloaded_response_component_is_named_as_drf_spectacular_names_serializers():
    from drf_spectacular.utils import extend_schema_serializer

    from tests.serializers import ProductSideloadableSerializer
    from tests.viewsets import ListOnlyProductViewSet

    renamed = extend_schema_serializer(component_name="ProductsWithRelations")(
        type("ProductSideloadableSerializer", (ProductSideloadableSerializer,), {})
    )
    paths = schema_of(type("View", (ListOnlyProductViewSet,), {"sideloading_serializer_class": renamed}))
    assert response_schema(paths, "/product/")["oneOf"][1] == {"$ref": "#/components/schemas/ProductsWithRelations"}


@pytest.mark.xfail(strict=True, reason="round 2 B6")
@pytest.mark.skipif(not spectacular_installed, reason="requires drf-spectacular")
@override_settings(REST_FRAMEWORK={"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"})
def test_the_sideload_parameter_is_one_string_with_its_choices_described():
    from tests.viewsets import ListOnlyProductViewSet

    parameters = schema_of(ListOnlyProductViewSet)["/product/"]["get"]["parameters"]
    sideload = next(p for p in parameters if p["name"] == "sideload")
    # a list of names would split suppliers[primary,secondary] at its comma
    assert sideload["schema"] == {"type": "string"}
    for name in ("categories", "main_suppliers", "combined_suppliers"):
        assert f"`{name}`" in sideload["description"]
    assert "combined_suppliers[suppliers,backup_supplier]" in sideload["description"]
