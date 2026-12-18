[![Package Index](https://badge.fury.io/py/drf-sideloading.svg)](https://badge.fury.io/py/drf-sideloading)
[![CI](https://github.com/namespace-ee/django-rest-framework-sideloading/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/namespace-ee/django-rest-framework-sideloading/actions/workflows/build.yml)
[![License is MIT](https://img.shields.io/github/license/mashape/apistatus.svg?maxAge=2592000)](https://github.com/namespace-ee/django-rest-framework-sideloading/blob/main/LICENSE)
[![Code style Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

# Django REST framework sideloading

Sideloading lets a client ask for the objects related to the ones it requests in the same response, each related
model once, next to them, instead of making a request for each:

```http
GET /api/products/?sideload=categories,partners
```

```json
{
  "products": [
    {"id": 1, "name": "Product 1", "category": 1, "partners": [1, 2]},
    {"id": 2, "name": "Product 2", "category": 1, "partners": [2]}
  ],
  "categories": [{"id": 1, "name": "Category 1"}],
  "partners": [{"id": 1, "name": "Partner 1"}, {"id": 2, "name": "Partner 2"}]
}
```

Without the `sideload` parameter, the view responds as it always does.

Upgrading from 2.x? Sideloads are now declared as `SideloadField`s, and `Meta.prefetches` is gone. See
[Upgrading from 2.x](#upgrading-from-2x).

## Supported versions

| Django       | Python           | Django REST framework |
| ------------ | ---------------- | --------------------- |
| 5.2 LTS      | 3.11 – 3.14      | 3.16+                 |
| 6.0          | 3.12 – 3.14      | 3.16+                 |
| 6.1          | 3.12 – 3.15      | 3.18+                 |

## Installation

```shell
pip install "drf-sideloading>=3"
```

It needs no entry in `INSTALLED_APPS`. To document the `sideload` parameter with
[drf-spectacular](https://github.com/tfranzel/drf-spectacular), install the `spectacular` extra:
`pip install "drf-sideloading[spectacular]>=3"`, and see [API schema](#api-schema).

## Quickstart

With these models, and ordinary `ModelSerializer`s for them:

```python
class Category(models.Model):
    name = models.CharField(max_length=100)


class Partner(models.Model):
    name = models.CharField(max_length=100)


class Product(models.Model):
    name = models.CharField(max_length=100)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="products")
    partners = models.ManyToManyField(Partner, related_name="products")
```

1. Write a sideloading serializer: a field with `many=True` for the objects the view returns, named in
   `Meta.primary`, and a `SideloadField` for each relation a client may sideload.

    ```python
    from drf_sideloading.fields import SideloadField
    from drf_sideloading.serializers import SideloadableSerializer


    class ProductSideloadableSerializer(SideloadableSerializer):
        products = ProductSerializer(many=True)
        categories = SideloadField(CategorySerializer, source="category")
        partners = SideloadField(PartnerSerializer)

        class Meta:
            primary = "products"
    ```

   A `SideloadField`'s `source` is the lookup from the primary model, as in `prefetch_related()`; without it, the
   field's name is the lookup, as for `partners`.

2. Add `SideloadableRelationsMixin` to the view, before its DRF classes, and set `sideloading_serializer_class`:

    ```python
    from rest_framework import viewsets

    from drf_sideloading.mixins import SideloadableRelationsMixin


    class ProductViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
        queryset = Product.objects.prefetch_related("partners")
        serializer_class = ProductSerializer
        sideloading_serializer_class = ProductSideloadableSerializer
    ```

3. Request `GET /api/products/?sideload=categories,partners`, and get the response above.

A project to run and try is in [the example project](#example-project).

Two things to know from the start:

- **Sideloads return every related object** of the primary objects, whatever the user may see through those models'
  own endpoints. To limit them to what the user may see, add [filter backends](#filter-backends), for example as
  the project's default.
- **The primary objects are rendered by the sideloading serializer's primary field**, `products` above, not by the
  view's `serializer_class` or `get_serializer_class()`, when the request sideloads. Give it the serializer the view
  uses, or the response changes shape with `?sideload=`.

## Requests and responses

- The response has the primary objects and each requested sideload, in the order the fields are declared. Each
  sideload lists distinct objects; their order isn't guaranteed, so sort them on the client if it matters. A
  sideload with nothing to list is `[]`.
- A paginated list sideloads the relations of its page. The pagination wraps the sideloading response:
  `{"count": 12, "next": "...", "previous": null, "results": {"products": [...], "categories": [...]}}`.
- A detail request sideloads the relations of its one object. Its primary objects are still a list:
  `GET /api/products/1/?sideload=categories` responds with `{"products": [{...}], "categories": [...]}`.
- A [multi-source sideload](#sideloadfield) returns the objects of all its sources. The client can select some of
  them by their keys: `?sideload=suppliers[primary]`, or `suppliers[primary,secondary]`.
- The parameter is one comma-separated value. Repeated, `?sideload=a&sideload=b`, only the last one counts.
- `GET` and `HEAD` requests of the `list` and `retrieve` actions sideload; writes never do.
- A request the parameter can't serve is refused with a 400 response, `{"sideload": ["<message>"]}`:

  | Request | Message |
  | ------- | ------- |
  | `?sideload=nope` | `'nope' is not one of the available choices.` |
  | `?sideload=partners[primary]` | `'partners' is not a multi source field.` |
  | `?sideload=suppliers[]` | `'suppliers' source can not be empty.` |
  | `?sideload=suppliers[nope]` | `'suppliers' sources nope are not defined.` |

## SideloadField

```python
SideloadField(serializer_class, *, source=None, queryset=None, filter_backends=None)
```

- `serializer_class`: a `ModelSerializer` class. Its `Meta.model` is the model the sideload loads.
- `source`: where the objects are, from the primary model. The field's name by default.
  - A lookup: a foreign key (`"category"`), a reverse or many-to-many relation (`"partners"`), or a nested path
    (`"category__products"`). A reverse relation can be named by its accessor too, `"note_set"` as well as
    `"note"`.
  - `Prefetch(lookup, queryset=...)`: the lookup's objects, narrowed by the `Prefetch`'s queryset. Its `to_attr` is
    ignored.
  - A dict of those: a multi-source sideload, its objects from all of them. The keys are what the client selects
    with brackets.
- `queryset`: the queryset the objects come from, with what their serializer needs, such as `select_related()` or
  `prefetch_related()`. The model's default manager by default. A manager, `Supplier.objects`, works too.
- `filter_backends`: the [filter backends](#filter-backends) that limit what the sideload may return. `None` uses the
  project's default, and `[]` uses none.

```python
from django.db.models import Prefetch

supplier_queryset = Supplier.objects.select_related("address")


class ProductSideloadableSerializer(SideloadableSerializer):
    products = ProductSerializer(many=True)
    primary_suppliers = SideloadField(SupplierSerializer, source="primary_supplier", queryset=supplier_queryset)
    suppliers = SideloadField(
        SupplierSerializer,
        source={"primary": "primary_supplier", "secondary": "secondary_suppliers"},
        queryset=supplier_queryset,
    )
    active_partners = SideloadField(
        PartnerSerializer, source=Prefetch("partners", queryset=Partner.objects.filter(is_active=True))
    )

    class Meta:
        primary = "products"
```

## Limiting what a sideload returns

| To limit a sideload to | Use |
| ---------------------- | --- |
| objects matching a fixed filter, with what their serializer needs loaded | the field's `queryset` |
| objects of one source matching a fixed filter | a `Prefetch` source |
| what depends on the request or the time | [methods of the sideloading serializer](#narrowing-per-request) |
| what the user may see, the same rule for many fields | [filter backends](#filter-backends) |

They add up: the field's `queryset`, then `get_<field>_queryset()`, then the filter backends. Each source is narrowed
further by its `Prefetch` queryset and its `get_<field>_<source key>_queryset()`.

### Filter backends

A filter backend limits which objects a sideload may return; most often, to what the user may see.

```python
from drf_sideloading.filters import BaseSideloadFilter


class ReadableFilter(BaseSideloadFilter):
    def filter_sideload_queryset(self, request, queryset, view):
        return queryset.filter(organization=request.user.organization)


class ProductSideloadableSerializer(SideloadableSerializer):
    products = ProductSerializer(many=True)
    partners = SideloadField(PartnerSerializer, filter_backends=[ReadableFilter])

    class Meta:
        primary = "products"
```

- `filter_sideload_queryset()` gets the request, the field's queryset as declared (the model's default manager if it
  has none) without its prefetches, and the view. A backend that doesn't implement it raises `NotImplementedError`.
- It isn't a DRF filter backend: those, and django-filter's, filter the view's own queryset.
- It runs once per request for each declared queryset and list of backends. Its result is a subquery inside each query
  that loads such a sideload, so it adds no query of its own.

To use the same backends on many fields, make them the default of a `SideloadField` subclass:

```python
class ReadableSideloadField(SideloadField):
    filter_backends = [ReadableFilter]
```

Or make them the project's default, for every `SideloadField` that doesn't set its own; a field with
`filter_backends=[]` then opts out:

```python
REST_FRAMEWORK_SIDELOADING = {
    "DEFAULT_FILTER_BACKENDS": ["myproject.sideloading.ReadableFilter"],
}
```

### Narrowing per request

A queryset declared on a field is built once, when the class is. Narrowing that depends on the request or on the
time goes in methods of the sideloading serializer, called for each request with `self.context["request"]` at hand:

- `get_<field>_queryset(self, queryset)` narrows the whole sideload. It gets the field's queryset.
- `get_<field>_<source key>_queryset(self, queryset)` narrows one source of a multi-source sideload. It gets the
  source's `Prefetch` queryset, or the field's queryset.

```python
from django.utils import timezone


class ProductSideloadableSerializer(SideloadableSerializer):
    products = ProductSerializer(many=True)
    partners = SideloadField(PartnerSerializer)
    suppliers = SideloadField(
        SupplierSerializer, source={"primary": "primary_supplier", "secondary": "secondary_suppliers"}
    )

    class Meta:
        primary = "products"

    def get_partners_queryset(self, queryset):
        return queryset.filter(contract_ends__gte=timezone.now())

    def get_suppliers_secondary_queryset(self, queryset):
        return queryset.filter(country=self.context["request"].user.country)
```

The view refuses names that would mean two things: a field `suppliers_primary` and the source `primary` of a field
`suppliers` would both be narrowed by `get_suppliers_primary_queryset()`.

To narrow many fields in one place, override `get_sideload_queryset(field, queryset)`, or
`get_sideload_source_queryset(field, queryset, source_key)`, which is called for every source (`source_key` is
`None` for a single-source sideload). Call `super()` to keep the per-field methods; `field.field_name`,
`field.model` and `field.sources` tell the fields apart. As such an override can narrow any field, a serializer with
one doesn't share sources between fields, or take them from what the view loaded (see [Performance](#performance)).

## The view

`SideloadableRelationsMixin` sideloads through `get_serializer()`, so DRF's own `list()` and `retrieve()`, pagination
included, work unchanged. It must come before the view's DRF classes: after them, its `get_serializer()` is never
called, and `?sideload=` is silently ignored.

- `sideloading_serializer_class`: the sideloading serializer.
- `get_sideloading_serializer_class(request)`: override it to choose one per request, for example per API version.
- `sideloading_query_param_name`: the query parameter, `"sideload"` by default.
- `sideloading_actions`: the actions that sideload, `("list", "retrieve")` by default. Add an extra action that
  renders with `get_serializer()` to have it sideload too. A `GenericAPIView` without actions, `ListAPIView` or
  `RetrieveAPIView` for example, sideloads on every GET or HEAD.

The sideloading serializer gets the view's `get_serializer_context()`, and the primary serializer gets the view's
other `get_serializer()` arguments.

```python
class ProductViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    sideloading_serializer_class = ProductSideloadableSerializer

    def get_sideloading_serializer_class(self, request=None):
        if request.version == "1.0":
            return OldProductSideloadableSerializer
        return super().get_sideloading_serializer_class(request=request)
```

### Setup errors

A setup that can't work raises `ImproperlyConfigured`, with what to change, when the view is first created: on its
first request, or in a test that requests it. That includes a source that isn't a path of relations to its
serializer's model, a queryset of another model or a sliced one, method names that mean two things, and a 2.x setup.
A sideloading serializer chosen per request is checked when it is first used, and an unknown
`REST_FRAMEWORK_SIDELOADING` setting raises when a sideloading request reads the settings. `manage.py check` doesn't
run these checks: a test that requests each sideloading view does.

## Performance

After the view has loaded its page of primary objects, which are left as they are, each requested sideload costs:

- one query for its foreign key sources, by their ids on the page;
- one query for each other source, reverse, many-to-many or nested, as a subquery from the page: a nested lookup,
  `category__products`, loads the products without the categories;
- no query for a source the view loaded in full with `prefetch_related()` or `select_related()`, when the sideload
  doesn't narrow its objects: no filter backends, `Prefetch` queryset, methods or filtered `queryset`;
- and its queryset's `prefetch_related()` lookups, once for all its objects.

Fields that load the same source with the same queryset object, or none, and the same filter backends and methods,
share what it loaded: declare a queryset
once and give it to every field of that model, as `supplier_queryset` [above](#sideloadfield). Prefetch what the
primary serializer needs in the view's queryset, as for any view.

A nested lookup's subquery joins through the models on its way without their default managers: objects reached
through rows a default manager hides, soft-deleted ones for example, are sideloaded too. Narrow the sideload's queryset
to leave them out.

## Testing

Check what a sideloading request returns, and what it costs, as for any endpoint:

```python
from rest_framework.test import APITestCase


class ProductSideloadingTests(APITestCase):
    def test_sideloads(self):
        # the products, their partners and the categories: the partners are those the view prefetched
        with self.assertNumQueries(3):
            response = self.client.get("/api/products/", {"sideload": "categories,partners"})
        self.assertEqual(list(response.data), ["products", "categories", "partners"])
```

## API schema

With [drf-spectacular](https://github.com/tfranzel/drf-spectacular), make `SideloadingAutoSchema` the schema class, for
the project or for a view:

```python
REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_sideloading.schema.SideloadingAutoSchema",
}

# or
from drf_sideloading.schema import SideloadingAutoSchema


class ProductViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
    schema = SideloadingAutoSchema()
```

It is drf-spectacular's `AutoSchema`, and documents views without sideloading as that does. With a schema class of
your own, combine them: `class ProjectAutoSchema(SideloadingAutoSchema, MyAutoSchema)`.

It documents the `sideload` parameter on the actions that sideload, as one comma-separated value, with its choices and
the bracket form of each multi-source sideload.

By default the schema documents the responses without sideloads: OpenAPI describes one response per status code, not
one per query parameter. To document them as the plain response or the sideloaded one, turn it on:

```python
REST_FRAMEWORK_SIDELOADING = {
    "SCHEMA_INCLUDE_SIDELOADED_RESPONSES": True,
}
```

Each such response becomes a `oneOf`: the plain response, or an object with the primary objects and each sideload,
named after the sideloading serializer (`ProductSideloadable`). Code generated from the schema then gets a union type
and has to tell the two apart.

## Upgrading from 2.x

Keep `drf-sideloading<3` until your sideloads are converted. A 2.x setup stops the view with what to change, so your
tests, or a request to each sideloading view, list what's left (see [Setup errors](#setup-errors)). A few behaviours
change without an error: see [What else changes](#what-else-changes).

Declare each sideload as a `SideloadField` and delete `Meta.prefetches`:

```python
# 2.x
class ProductSideloadableSerializer(SideLoadableSerializer):
    products = ProductSerializer(many=True)
    categories = CategorySerializer(source="category", many=True)
    suppliers = SupplierSerializer(many=True)
    partners = PartnerSerializer(many=True)

    class Meta:
        primary = "products"
        prefetches = {
            "categories": "category",
            "suppliers": {"primary": "primary_supplier", "secondary": "secondary_suppliers"},
            "partners": Prefetch("partners", queryset=Partner.objects.select_related("country")),
        }


# 3.0
class ProductSideloadableSerializer(SideloadableSerializer):
    products = ProductSerializer(many=True)
    categories = SideloadField(CategorySerializer, source="category")
    suppliers = SideloadField(
        SupplierSerializer, source={"primary": "primary_supplier", "secondary": "secondary_suppliers"}
    )
    partners = SideloadField(PartnerSerializer, queryset=Partner.objects.select_related("country"))

    class Meta:
        primary = "products"
```

| 2.x | 3.0 |
| --- | --- |
| `CategorySerializer(source="category", many=True)` and its entry in `Meta.prefetches` | `SideloadField(CategorySerializer, source="category")` |
| A list of prefetches for one sideload, `["supplier", "supplier__address"]` | The sideload's lookup as `source`, and what its serializer needs on `queryset`: `source="supplier", queryset=Supplier.objects.select_related("address")` |
| A `Prefetch` whose queryset loads what the serializer needs | That queryset as the field's `queryset` |
| A `Prefetch` whose queryset filters, with or without `to_attr` | `source=Prefetch(lookup, queryset=...)`. The `Prefetch` queryset narrows the field's queryset, and `to_attr` is ignored |
| A multi-source sideload, a dict in `Meta.prefetches`: `{"primary": "primary_supplier", ...}`, or `{"primary": {"lookup": "primary_supplier"}, ...}` | `source={"primary": "primary_supplier", "secondary": "secondary_suppliers"}`, with the same keys for the client |
| `add_sideloading_prefetch_filter(source, queryset, request)` on the view | Filter backends on the fields, or `get_<field>_queryset()` on the sideloading serializer |
| `get_sideloading_serializer_context()` on the view | The view's `get_serializer_context()` |
| `SideLoadableSerializer` | `SideloadableSerializer`; the 2.x name still works |

A 2.x `add_sideloading_prefetch_filter()` that limited every sideload becomes a filter backend, the project's default:

```python
# 2.x
class ProductViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
    def add_sideloading_prefetch_filter(self, source, queryset, request):
        if hasattr(queryset, "readable"):
            return queryset.readable(user=request.user), True
        return queryset, False


# 3.0
class ReadableFilter(BaseSideloadFilter):
    def filter_sideload_queryset(self, request, queryset, view):
        return queryset.readable(user=request.user)


REST_FRAMEWORK_SIDELOADING = {
    "DEFAULT_FILTER_BACKENDS": ["myproject.sideloading.ReadableFilter"],
}
```

The default applies to every `SideloadField` that doesn't set its own backends; one whose model has no `readable()`
opts out with `filter_backends=[]`.

### What else changes


- Sideloads no longer touch the primary objects. In 2.x, the sideloads' prefetches were added to the view's queryset,
  so the primary serializer could use them. If it relied on that, prefetch what it needs in the view's
  `get_queryset()`.
- Sideloaded objects come from the field's queryset: the model's default manager unless set. In 2.x a foreign key
  went through the relation, which uses the base manager. With a default manager that filters, soft-deleted rows for
  example, those objects are no longer sideloaded.
- A nested lookup is a subquery that joins through the models on the way without their default managers. 2.x
  prefetched through them, so objects reached only through rows a default manager hides, soft-deleted ones for
  example, are now sideloaded too.
- A setup that can't work raises `ImproperlyConfigured`. Some of these raised `ValueError` in 2.x.
- The mixin no longer sets the view's schema class to its own: see [API schema](#api-schema).
- Requests and responses stay as they were. That includes detail responses, whose primary objects are still a list
  of one. Two details change: selections of the same sideload add up, `suppliers[primary],suppliers[secondary]`
  gives both, where in 2.x the last one won; and an unknown name with empty brackets, `nope[]`, is reported as an
  unknown name.

## Example project

The `example` directory holds a small project with the models of this README: products, categories, suppliers and
partners. It shows a multi-source sideload, nested lookups, a filter backend, narrowing per request, and a sideload
taken from what the view loaded. Its README lists requests to try. Set it up, with example data, and run it:

```shell
cd example
sh scripts/devsetup.sh
sh scripts/dev.sh
```

## Contributing

Contributions are welcome, and they are greatly appreciated! Every little bit helps, and credit will always be given.

This project uses [uv](https://docs.astral.sh/uv/) for dependency management and packaging.

#### Setup for contribution

```shell
uv sync
```

`uv` creates the virtualenv, installs the project with every development dependency from
`uv.lock`, and downloads a suitable Python interpreter if one is missing. There is no
`pip install` step and no virtualenv to activate — prefix commands with `uv run`.

### Test

```shell
$ make test          # or: uv run pytest tests/
```

#### Run tests against a specific Django version

```shell
$ uv run --python 3.12 --with 'Django>=6.0,<6.0.99' pytest tests/ -v
```

The full Python/Django matrix runs in CI on every pull request; see
[`.github/workflows/build.yml`](https://github.com/namespace-ee/django-rest-framework-sideloading/blob/main/.github/workflows/build.yml).

#### Lint

```shell
$ make lint          # ruff check + ruff format --check
$ make format        # apply the fixes
```

#### Release

Bump the version — this commits and tags — then push and publish a GitHub release. CI builds
the distributions and uploads them to PyPI via trusted publishing.

```shell
$ uv run bump-my-version bump patch  # or minor / major
$ git push --follow-tags
```

## License

[MIT](https://github.com/namespace-ee/django-rest-framework-sideloading/blob/main/LICENSE)

## Credits

- [Demur Nodia](https://github.com/demonno)
- [Tõnis Väin](https://github.com/tonisvain)
- [Madis Väin](https://github.com/madisvain)
- [Lenno Nagel](https://github.com/lnagel)
