"""How a sideloading request behaves: what it returns, how sideloads are selected, and when a view sideloads."""

from unittest import mock

import pytest
from django.urls import reverse
from rest_framework import serializers, status
from rest_framework.filters import BaseFilterBackend
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.renderers import BrowsableAPIRenderer, JSONRenderer
from rest_framework.test import APIRequestFactory

from drf_sideloading.fields import SideloadField
from drf_sideloading.serializers import SideLoadableSerializer
from tests.models import Category, Product, ProductMetadata, SupplierMetadata
from tests.serializers import CategorySerializer, ProductSerializer
from tests.utils import names
from tests.viewsets import ProductViewSet

ALL = "categories,main_suppliers,backup_suppliers,partners,combined_suppliers,metadata"


def test_list_without_sideloading(api, data):
    response = api.get(reverse("product-list"))
    assert response.status_code == status.HTTP_200_OK
    assert [product["name"] for product in response.json()] == ["Product1", "Product2", "Product3", "Product4"]


def test_list_sideloads_every_relation(api, data):
    response = api.get(reverse("product-list"), {"sideload": ALL})
    assert response.status_code == status.HTTP_200_OK, response.json()
    body = response.json()
    assert list(body) == ["products", *ALL.split(",")]
    assert len(body["products"]) == 4
    assert names(body["categories"]) == {"Category"}
    assert names(body["main_suppliers"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}
    assert names(body["backup_suppliers"]) == {"Supplier2", "Supplier3", "Supplier4"}
    assert names(body["partners"]) == {"Partner1", "Partner2", "Partner3", "Partner4"}
    assert names(body["combined_suppliers"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}
    assert {metadata["properties"] for metadata in body["metadata"]} == {f"value {n}" for n in range(1, 5)}


def test_sideloaded_objects_are_rendered_with_their_serializer(api, data):
    response = api.get(reverse("product-list"), {"sideload": "main_suppliers"})
    supplier = next(s for s in response.json()["main_suppliers"] if s["name"] == "Supplier1")
    assert supplier == {
        "name": "Supplier1",
        "metadata": {"supplier": data.suppliers[0].pk, "properties": "Supplier1 metadata"},
    }


def test_list_sideloads_only_the_requested_relations(api, data):
    response = api.get(reverse("product-list"), {"sideload": "partners,main_suppliers"})
    assert response.status_code == status.HTTP_200_OK
    # in the order the fields are declared
    assert list(response.json()) == ["products", "main_suppliers", "partners"]


def test_detail_without_sideloading(api, data):
    response = api.get(reverse("product-detail", args=[data.products[0].pk]))
    assert response.status_code == status.HTTP_200_OK
    assert list(response.json()) == ["name", "category", "supplier", "partners", "metadata"]


def test_detail_sideloads_the_relations_of_one_object(api, data):
    response = api.get(reverse("product-detail", args=[data.products[0].pk]), {"sideload": ALL})
    assert response.status_code == status.HTTP_200_OK, response.json()
    body = response.json()
    assert [product["name"] for product in body["products"]] == ["Product1"]
    assert names(body["main_suppliers"]) == {"Supplier1"}
    assert names(body["backup_suppliers"]) == {"Supplier4"}
    assert names(body["combined_suppliers"]) == {"Supplier1", "Supplier4"}
    assert names(body["partners"]) == {"Partner1", "Partner2", "Partner4"}
    assert [metadata["properties"] for metadata in body["metadata"]] == ["value 1"]


def test_a_missing_one_to_one_relation_sideloads_nothing(api, data):
    ProductMetadata.objects.all().delete()
    for path in (reverse("product-list"), reverse("product-detail", args=[data.products[0].pk])):
        response = api.get(path, {"sideload": "metadata"})
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["metadata"] == []


def test_a_missing_one_to_one_relation_of_a_sideloaded_object_is_null(api, data):
    SupplierMetadata.objects.all().delete()
    response = api.get(reverse("product-list"), {"sideload": "main_suppliers"})
    assert response.status_code == status.HTTP_200_OK
    assert {supplier["metadata"] for supplier in response.json()["main_suppliers"]} == {None}


def test_the_view_filters_apply_to_the_primary_objects_and_so_to_their_sideloads(api, data):
    response = api.get(reverse("product-list"), {"sideload": "main_suppliers,backup_suppliers", "search": "Product1"})
    body = response.json()
    assert [product["name"] for product in body["products"]] == ["Product1"]
    assert names(body["main_suppliers"]) == {"Supplier1"}
    assert names(body["backup_suppliers"]) == {"Supplier4"}


def test_an_empty_sideload_parameter_sideloads_nothing(api, data):
    response = api.get(reverse("product-list"), {"sideload": ""})
    assert response.status_code == status.HTTP_200_OK
    assert isinstance(response.json(), list)


def test_an_unknown_sideload_is_refused(api, data):
    for sideload, name in [
        ("nonexistent", "nonexistent"),
        ("nonexistent,main_suppliers", "nonexistent"),
        ("@,123,categories,123,.unexisting,123,,,,main_suppliers,!@", "@"),
        ("products", "products"),
    ]:
        response = api.get(reverse("product-list"), {"sideload": sideload})
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.json() == {"sideload": [f"'{name}' is not one of the available choices."]}


def test_a_multi_source_sideload_loads_all_its_sources(api, data):
    response = api.get(reverse("product-list"), {"sideload": "combined_suppliers", "search": "Product1"})
    assert names(response.json()["combined_suppliers"]) == {"Supplier1", "Supplier4"}


def test_the_sources_of_a_multi_source_sideload_can_be_selected(api, data):
    for sideload, expected in [
        ("combined_suppliers[backup_supplier]", {"Supplier4"}),
        ("combined_suppliers[suppliers]", {"Supplier1"}),
        ("combined_suppliers[suppliers,backup_supplier]", {"Supplier1", "Supplier4"}),
        # selections of the same sideload add up
        ("combined_suppliers[suppliers],combined_suppliers[backup_supplier]", {"Supplier1", "Supplier4"}),
        ("combined_suppliers[suppliers],combined_suppliers", {"Supplier1", "Supplier4"}),
    ]:
        response = api.get(reverse("product-list"), {"sideload": sideload, "search": "Product1"})
        assert response.status_code == status.HTTP_200_OK, (sideload, response.json())
        assert names(response.json()["combined_suppliers"]) == expected, sideload


def test_a_wrong_source_selection_is_refused(api, data):
    for sideload, message in [
        ("combined_suppliers[nope]", "'combined_suppliers' sources nope are not defined."),
        ("combined_suppliers[]", "'combined_suppliers' source can not be empty."),
        ("partners[suppliers]", "'partners' is not a multi source field."),
    ]:
        response = api.get(reverse("product-list"), {"sideload": sideload})
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.json() == {"sideload": [message]}


def test_reverse_relations_and_their_relations(api, data):
    response = api.get(reverse("category-list"), {"sideload": "products,suppliers,partners"})
    body = response.json()
    assert list(body) == ["categories", "products", "suppliers", "partners"]
    assert names(body["products"]) == {"Product1", "Product2", "Product3", "Product4"}
    assert names(body["suppliers"]) == {"Supplier1", "Supplier2", "Supplier3", "Supplier4"}
    assert names(body["partners"]) == {"Partner1", "Partner2", "Partner3", "Partner4"}


def test_relations_of_a_reverse_relation_without_the_relation_itself(api, data):
    response = api.get(reverse("category-list"), {"sideload": "suppliers,partners"})
    assert list(response.json()) == ["categories", "suppliers", "partners"]


def test_a_paginated_list_sideloads_the_relations_of_its_page(api, data):
    response = api.get(reverse("pagedproduct-list"), {"sideload": "main_suppliers"})
    body = response.json()
    assert body["count"] == 4
    assert [product["name"] for product in body["results"]["products"]] == ["Product1", "Product2"]
    assert names(body["results"]["main_suppliers"]) == {"Supplier1", "Supplier2"}


def test_the_sideloading_serializer_can_differ_per_request(api, data):
    response = api.get(reverse("product-list"), {"sideload": "categories"}, HTTP_ACCEPT="application/json; version=1.0")
    assert list(response.json()) == ["products", "categories"]

    new = "application/json; version=2.0.0"
    response = api.get(reverse("product-list"), {"sideload": "categories"}, HTTP_ACCEPT=new)
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json() == {"sideload": ["'categories' is not one of the available choices."]}
    response = api.get(reverse("product-list"), {"sideload": "new_categories"}, HTTP_ACCEPT=new)
    assert list(response.json()) == ["products", "new_categories"]


def test_two_sideloads_of_the_same_source(api, data):
    class OldCategorySerializer(serializers.ModelSerializer):
        old_name = serializers.CharField(source="name")

        class Meta:
            model = Category
            fields = ["old_name"]

    class Sideloads(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        categories = SideloadField(CategorySerializer, source="category")
        old_categories = SideloadField(OldCategorySerializer, source="category")

        class Meta:
            primary = "products"

    with mock.patch.object(ProductViewSet, "sideloading_serializer_class", Sideloads):
        response = api.get(reverse("product-list"), {"sideload": "categories,old_categories"})
    assert response.json()["categories"] == [{"name": "Category"}]
    assert response.json()["old_categories"] == [{"old_name": "Category"}]


def test_only_list_and_retrieve_sideload(api, data):
    # an extra action renders normally and leaves the parameter alone
    response = api.get(reverse("product-names"), {"sideload": "categories"})
    assert response.status_code == status.HTTP_200_OK
    assert isinstance(response.json(), list)
    assert api.get(reverse("product-names"), {"sideload": "nope"}).status_code == status.HTTP_200_OK


def test_writing_doesnt_sideload(api, data):
    payload = {"name": "New product", "category": data.category.pk, "supplier": data.suppliers[0].pk, "partners": []}
    for path in (reverse("product-list"), reverse("product-list") + "?sideload=categories"):
        response = api.post(path, payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        assert list(response.json()) == ["name", "category", "supplier", "partners", "metadata"]


def test_the_browsable_api_checks_object_permissions_on_single_objects_only(api, data):
    checked = []

    class OnlyProducts(BasePermission):
        def has_object_permission(self, request, view, obj):
            checked.append(obj)
            assert isinstance(obj, Product), obj
            return True

    with (
        mock.patch.object(ProductViewSet, "renderer_classes", (BrowsableAPIRenderer, JSONRenderer)),
        mock.patch.object(ProductViewSet, "permission_classes", (OnlyProducts,)),
    ):
        for path in (reverse("product-list"), reverse("product-detail", args=[data.products[0].pk])):
            response = api.get(path, {"sideload": "categories"}, HTTP_ACCEPT="text/html")
            assert response.status_code == status.HTTP_200_OK
            assert b"&quot;categories&quot;" in response.content
    # never the list's objects: only the detail page's product, by get_object() and for its edit forms
    assert checked and all(obj == data.products[0] for obj in checked)


def test_a_view_with_only_one_of_list_and_retrieve(api, data):
    response = api.get(reverse("productlistonly-list"), {"sideload": "categories"})
    assert list(response.json()) == ["products", "categories"]
    assert api.get(f"/productlistonly/{data.products[0].pk}/", {"sideload": "categories"}).status_code == 404

    response = api.get(reverse("productretreiveonly-detail", args=[data.products[0].pk]), {"sideload": "categories"})
    assert list(response.json()) == ["products", "categories"]
    assert api.get("/productretreiveonly/", {"sideload": "categories"}).status_code == 404


def test_the_mixin_after_the_drf_classes_doesnt_sideload(api, data):
    # get_serializer() of the DRF classes comes first, so the mixin's is never called
    response = api.get(reverse("productwrongmixinorder-list"), {"sideload": "categories"})
    assert isinstance(response.json(), list)
    response = api.get(reverse("productwrongmixinorder-detail", args=[data.products[0].pk]), {"sideload": "categories"})
    assert list(response.json()) == ["name", "category", "supplier", "partners", "metadata"]


def test_a_view_whose_filtering_returns_a_list(api, data):
    class ListFilter(BaseFilterBackend):
        def filter_queryset(self, request, queryset, view):
            return list(queryset)

    with mock.patch.object(ProductViewSet, "filter_backends", [ListFilter]):
        assert api.get(reverse("product-list")).status_code == status.HTTP_200_OK
        response = api.get(reverse("product-list"), {"sideload": "partners"})
    assert names(response.json()["partners"]) == {"Partner1", "Partner2", "Partner3", "Partner4"}


def test_the_views_get_serializer_arguments_reach_the_primary_serializer(data):
    class NamesOnly(ProductSerializer):
        """DRF's dynamic fields pattern: the fields to render are an argument."""

        def __init__(self, *args, fields=None, **kwargs):
            super().__init__(*args, **kwargs)
            for name in set(self.fields) - set(fields or self.fields):
                self.fields.pop(name)

    class Sideloads(SideLoadableSerializer):
        products = NamesOnly(many=True)
        categories = SideloadField(CategorySerializer, source="category")

        class Meta:
            primary = "products"

    class View(ProductViewSet):
        serializer_class = NamesOnly
        sideloading_serializer_class = Sideloads

        def get_serializer(self, *args, **kwargs):
            return super().get_serializer(*args, fields=["name"], **kwargs)

    view = View.as_view({"get": "list"})
    for params in ({}, {"sideload": "categories"}):
        response = view(APIRequestFactory().get("/", params, HTTP_ACCEPT="application/json; version=1.0"))
        assert response.status_code == status.HTTP_200_OK
        products = response.data if not params else response.data["products"]
        assert [list(product) for product in products] == [["name"]] * 4


def test_the_browsable_api_shows_a_sideloaded_detail_page_the_forms_a_plain_one_shows(api, data):
    class ReadOnlyObjects(BasePermission):
        def has_object_permission(self, request, view, obj):
            return request.method in SAFE_METHODS

    path = reverse("product-detail", args=[data.products[0].pk])
    with (
        mock.patch.object(ProductViewSet, "renderer_classes", (BrowsableAPIRenderer, JSONRenderer)),
        mock.patch.object(ProductViewSet, "permission_classes", (ReadOnlyObjects,)),
    ):
        plain = api.get(path, HTTP_ACCEPT="text/html")
        sideloaded = api.get(path, {"sideload": "categories"}, HTTP_ACCEPT="text/html")
    assert b"deleteModal" not in plain.content
    assert b"deleteModal" not in sideloaded.content


def test_a_get_object_returning_none(api, data):
    path = reverse("product-detail", args=[data.products[0].pk])
    with mock.patch.object(ProductViewSet, "get_object", lambda self: None):
        plain = api.get(path)
        sideloaded = api.get(path, {"sideload": "categories"})
    assert sideloaded.status_code == plain.status_code


@pytest.mark.xfail(strict=True, reason="round 2 B8")
def test_head_reads_the_sideload_parameter_as_get_does(api, data):
    assert api.head(reverse("product-list"), {"sideload": "nope"}).status_code == status.HTTP_400_BAD_REQUEST
    assert api.head(reverse("product-list"), {"sideload": "categories"}).status_code == status.HTTP_200_OK
