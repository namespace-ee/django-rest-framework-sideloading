from unittest import mock

from django.db import connection
from django.db.models import Prefetch
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework import generics
from rest_framework.permissions import BasePermission
from rest_framework.renderers import BrowsableAPIRenderer, JSONRenderer
from rest_framework.test import APIRequestFactory

from drf_sideloading.fields import SideloadField
from drf_sideloading.mixins import SideloadableRelationsMixin
from drf_sideloading.serializers import SideLoadableSerializer
from tests.models import Category, Partner, Product, Supplier
from tests.serializers import (
    CategorySerializer,
    PartnerSerializer,
    ProductSerializer,
    ProductSideloadableSerializer,
    SupplierSerializer,
)
from tests.viewsets import CategoryViewSet, ProductViewSet


class VisibleSideloadField(SideloadField):
    """What a project writes to sideload only the objects that the request may see."""

    def filter_queryset(self, queryset):
        hidden = self.context["request"].headers.get("X-Hidden", "").split(",")
        return super().filter_queryset(queryset).exclude(name__in=hidden)


class VisibleProductSideloadableSerializer(SideLoadableSerializer):
    products = ProductSerializer(many=True)
    categories = SideloadField(CategorySerializer, source="category")
    suppliers = VisibleSideloadField(SupplierSerializer, source="supplier")
    partners = VisibleSideloadField(PartnerSerializer)
    all_suppliers = VisibleSideloadField(
        SupplierSerializer,
        source={"main": "supplier", "backup": Prefetch("backup_supplier", queryset=Supplier.objects.order_by("name"))},
    )

    class Meta:
        primary = "products"


class VisibleCategorySideloadableSerializer(SideLoadableSerializer):
    categories = CategorySerializer(many=True)
    products = VisibleSideloadField(ProductSerializer)
    suppliers = VisibleSideloadField(SupplierSerializer, source="products__supplier")

    class Meta:
        primary = "categories"


class SideloadTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="Category")
        cls.acme = Supplier.objects.create(name="Acme")
        cls.globex = Supplier.objects.create(name="Globex")
        cls.partners = [Partner.objects.create(name=name) for name in ("Ann", "Bob")]
        cls.product1 = cls.create_product("Product1", cls.acme, cls.globex)
        cls.product2 = cls.create_product("Product2", cls.globex, None)

    @classmethod
    def create_product(cls, name, supplier, backup_supplier):
        product = Product.objects.create(
            name=name, category=cls.category, supplier=supplier, backup_supplier=backup_supplier
        )
        product.partners.set(cls.partners)
        return product

    def use_serializer(self, viewset, serializer_class):
        patcher = mock.patch.object(viewset, "sideloading_serializer_class", serializer_class)
        patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, path, sideload, **headers):
        response = self.client.get(path, {"sideload": sideload}, headers={"Accept": "application/json", **headers})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def names(self, objects):
        return [obj["name"] for obj in objects]


class FilterQuerysetTestCase(SideloadTestCase):
    def setUp(self):
        self.use_serializer(ProductViewSet, VisibleProductSideloadableSerializer)
        self.use_serializer(CategoryViewSet, VisibleCategorySideloadableSerializer)

    def test_list_and_detail_leave_out_hidden_objects(self):
        for path in ("/product/", f"/product/{self.product1.pk}/"):
            with self.subTest(path=path):
                data = self.get(path, "suppliers,partners", **{"X-Hidden": "Acme,Bob"})
                self.assertNotIn("Acme", self.names(data["suppliers"]))
                self.assertEqual(["Ann"], self.names(data["partners"]))

    def test_filter_follows_the_request(self):
        hidden = self.get("/product/", "suppliers", **{"X-Hidden": "Acme"})
        shown = self.get("/product/", "suppliers")
        self.assertEqual(["Globex"], self.names(hidden["suppliers"]))
        self.assertEqual(["Acme", "Globex"], self.names(shown["suppliers"]))

    def test_primary_objects_do_not_change(self):
        regular = self.client.get("/product/", headers={"Accept": "application/json"}).json()
        data = self.get("/product/", "suppliers,partners", **{"X-Hidden": "Acme,Ann,Bob"})
        self.assertEqual([], data["partners"])
        self.assertEqual(regular, data["products"])

    def test_every_source_is_filtered(self):
        data = self.get("/product/", "all_suppliers", **{"X-Hidden": "Globex"})
        self.assertEqual(["Acme"], self.names(data["all_suppliers"]))
        data = self.get("/product/", "all_suppliers[backup]", **{"X-Hidden": "Globex"})
        self.assertEqual([], data["all_suppliers"])

    def test_filter_applies_to_the_sideloaded_objects_only(self):
        data = self.get("/category/", "products,suppliers", **{"X-Hidden": "Product1"})
        self.assertEqual(["Product2"], self.names(data["products"]))
        # Acme is only related through the hidden product
        self.assertEqual(["Acme", "Globex"], self.names(data["suppliers"]))

    def test_hidden_objects_are_not_loaded(self):
        with CaptureQueriesContext(connection) as queries:
            self.get("/product/", "suppliers", **{"X-Hidden": "Acme"})
        supplier_queries = [q["sql"] for q in queries if 'FROM "tests_supplier"' in q["sql"]]
        self.assertEqual(1, len(supplier_queries))
        self.assertIn("Acme", supplier_queries[0])


class LoadingTestCase(SideloadTestCase):
    def setUp(self):
        self.use_serializer(ProductViewSet, VisibleProductSideloadableSerializer)

    def test_query_count_does_not_depend_on_the_number_of_objects(self):
        def count_queries():
            with CaptureQueriesContext(connection) as queries:
                self.get("/product/", "categories,partners")
            # metadata and the partners' ids are queried for each product, with or without sideloading
            return len([q for q in queries if 'FROM "tests_category"' in q["sql"] or '"_prefetch' in q["sql"]])

        before = count_queries()
        self.create_product("Product3", self.acme, None)
        self.assertEqual(2, before)
        self.assertEqual(before, count_queries())

    def test_objects_are_distinct_and_in_the_order_of_the_primary_objects(self):
        data = self.get("/product/", "all_suppliers")
        self.assertEqual(["Acme", "Globex"], self.names(data["all_suppliers"]))

    def test_filtered_prefetch_of_the_view_does_not_affect_the_sideload(self):
        prefetch = Prefetch("partners", queryset=Partner.objects.filter(name="Ann"))
        with mock.patch.object(ProductViewSet, "queryset", Product.objects.prefetch_related(prefetch)):
            data = self.get("/product/", "partners")
        self.assertEqual([[self.partners[0].pk]] * 2, [product["partners"] for product in data["products"]])
        self.assertEqual(["Ann", "Bob"], self.names(data["partners"]))

    def test_source_selection_errors(self):
        for sideload, message in (
            ("all_suppliers[]", "'all_suppliers' source can not be empty."),
            ("all_suppliers[main,]", "'all_suppliers' sources  are not defined."),
            ("all_suppliers[main,other]", "'all_suppliers' sources other are not defined."),
            ("suppliers[main]", "'suppliers' is not a multi source field."),
            ("products", "'products' is not one of the available choices."),
        ):
            with self.subTest(sideload=sideload):
                response = self.client.get("/product/", {"sideload": sideload}, headers={"Accept": "application/json"})
                self.assertEqual(400, response.status_code)
                self.assertEqual({"sideload": [message]}, response.json())


class MultiSourceTestCase(SideloadTestCase):
    """Product1 relates to Acme and Globex, Product2 to Initech and Umbrella; each source gives two of the four."""

    class CountingSideloadField(SideloadField):
        filtered = 0

        def filter_queryset(self, queryset):
            type(self).filtered += 1
            return queryset.exclude(name="Umbrella")

    class Serializer(SideLoadableSerializer):
        products = ProductSerializer(many=True)

        class Meta:
            primary = "products"

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        initech, umbrella = [Supplier.objects.create(name=name) for name in ("Initech", "Umbrella")]
        Product.objects.filter(pk=cls.product2.pk).update(supplier=initech, backup_supplier=umbrella)

    def setUp(self):
        self.CountingSideloadField.filtered = 0

    def sideload(self, sideload, viewset=ProductViewSet, primary=None, **field):
        field = {"serializer_class": SupplierSerializer, **field}
        base = self.Serializer if viewset is ProductViewSet else primary
        serializer_class = type("Sideloadable", (base,), {"related": self.CountingSideloadField(**field)})
        serializer_class.Meta = base.Meta
        path = "/product/" if viewset is ProductViewSet else "/category/"
        with mock.patch.object(viewset, "sideloading_serializer_class", serializer_class):
            with CaptureQueriesContext(connection) as queries:
                data = self.get(path, sideload)
        model = field["serializer_class"].Meta.model
        self.queries = [q["sql"] for q in queries if f'FROM "{model._meta.db_table}"' in q["sql"]]
        return self.names(data["related"])

    def test_selection(self):
        source = ["supplier", "backup_supplier"]
        for sideload, expected in (
            ("related", ["Acme", "Initech", "Globex"]),
            ("related[supplier]", ["Acme", "Initech"]),
            ("related[backup_supplier]", ["Globex"]),
            ("related[supplier,backup_supplier]", ["Acme", "Initech", "Globex"]),
            ("related[supplier, backup_supplier]", ["Acme", "Initech", "Globex"]),
            # selections add up
            ("related[supplier],related[backup_supplier]", ["Acme", "Initech", "Globex"]),
            ("related,related[supplier]", ["Acme", "Initech", "Globex"]),
            (["related[supplier]", "related[backup_supplier]"], ["Acme", "Initech", "Globex"]),
        ):
            with self.subTest(sideload=sideload):
                self.assertEqual(expected, self.sideload(sideload, source=source))

    def test_foreign_keys_share_one_query(self):
        self.sideload("related[supplier,backup_supplier]", source=["supplier", "backup_supplier"])
        self.assertEqual(1, len(self.queries))
        self.assertEqual(1, self.CountingSideloadField.filtered)

    def test_foreign_keys_at_the_end_of_a_path_share_one_query(self):
        class Primary(SideLoadableSerializer):
            categories = CategorySerializer(many=True)

            class Meta:
                primary = "categories"

        names = self.sideload(
            "related",
            viewset=CategoryViewSet,
            primary=Primary,
            source=["products__supplier", "products__backup_supplier"],
        )
        self.assertEqual(["Acme", "Initech", "Globex"], names)
        self.assertEqual(1, len(self.queries))

    def test_only_a_source_with_its_own_queryset_is_queried_separately(self):
        own = Prefetch("backup_supplier", queryset=Supplier.objects.filter(name__startswith="G"))
        names = self.sideload("related", source={"main": "supplier", "backup": "backup_supplier", "own": own})
        self.assertEqual(["Acme", "Initech", "Globex"], names)
        self.assertEqual(2, len(self.queries))

    def test_to_many_relations_are_queried_once_each(self):
        names = self.sideload("related", source=["partners"], serializer_class=PartnerSerializer)
        self.assertEqual(["Ann", "Bob"], names)
        self.assertEqual(1, len([sql for sql in self.queries if "_prefetch_related_val" in sql]))

    def test_nothing_is_queried_without_related_objects(self):
        Product.objects.update(backup_supplier=None)
        self.assertEqual([], self.sideload("related[backup_supplier]", source=["supplier", "backup_supplier"]))
        self.assertEqual([], self.queries)

    def test_source_can_not_be_empty(self):
        for source in ({}, []):
            with self.assertRaisesMessage(ValueError, "The source of a SideloadField can not be empty"):
                SideloadField(SupplierSerializer, source=source)


class ViewTestCase(SideloadTestCase):
    def test_generic_view_without_a_viewset(self):
        class ProductList(SideloadableRelationsMixin, generics.ListAPIView):
            queryset = Product.objects.order_by("pk")
            serializer_class = ProductSerializer
            sideloading_serializer_class = VisibleProductSideloadableSerializer

        response = ProductList.as_view()(APIRequestFactory().get("/", {"sideload": "suppliers"}))
        self.assertEqual(["products", "suppliers"], list(response.data))

    def test_detail_checks_object_permissions(self):
        class Denied(BasePermission):
            def has_object_permission(self, request, view, obj):
                return False

        with mock.patch.object(ProductViewSet, "permission_classes", [Denied]):
            response = self.client.get(
                f"/product/{self.product1.pk}/", {"sideload": "categories"}, headers={"Accept": "application/json"}
            )
        self.assertEqual(403, response.status_code)

    def test_browsable_api(self):
        self.use_serializer(ProductViewSet, VisibleProductSideloadableSerializer)
        with mock.patch.object(ProductViewSet, "renderer_classes", [JSONRenderer, BrowsableAPIRenderer]):
            for path in ("/product/", f"/product/{self.product1.pk}/"):
                with self.subTest(path=path):
                    response = self.client.get(path, {"sideload": "suppliers"}, headers={"Accept": "text/html"})
                    self.assertEqual(200, response.status_code)
                    self.assertContains(response, "Acme")


class SetupTestCase(TestCase):
    def test_sideloads_must_be_sideload_fields(self):
        class Serializer(SideLoadableSerializer):
            products = ProductSerializer(many=True)
            suppliers = SupplierSerializer(many=True)

            class Meta:
                primary = "products"

        with self.assertRaisesMessage(ValueError, "Sideloadable field 'suppliers' must be a SideloadField"):
            Serializer.check_setup()

    def test_meta_prefetches_is_refused(self):
        class Serializer(SideLoadableSerializer):
            products = ProductSerializer(many=True)

            class Meta:
                primary = "products"
                prefetches = {}

        with self.assertRaisesMessage(ValueError, "Meta.prefetches is not supported"):
            Serializer.check_setup()

    def test_prefetch_filter_of_the_view_is_refused(self):
        class View(SideloadableRelationsMixin, generics.ListAPIView):
            sideloading_serializer_class = ProductSideloadableSerializer

            def add_sideloading_prefetch_filter(self, source, queryset, request):
                return queryset.none(), True

        with self.assertRaisesMessage(ValueError, "override SideloadField.filter_queryset() instead"):
            View()
