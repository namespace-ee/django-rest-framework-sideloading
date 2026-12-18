[![Package Index](https://badge.fury.io/py/drf-sideloading.svg)](https://badge.fury.io/py/drf-sideloading)
[![CI](https://github.com/namespace-ee/django-rest-framework-sideloading/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/namespace-ee/django-rest-framework-sideloading/actions/workflows/build.yml)
[![License is MIT](https://img.shields.io/github/license/mashape/apistatus.svg?maxAge=2592000)](https://github.com/namespace-ee/django-rest-framework-sideloading/blob/main/LICENSE)
[![Code style Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

## Supported versions

Tested and supported:

| Django       | Python           | Django REST framework |
| ------------ | ---------------- | --------------------- |
| 5.2 LTS      | 3.10 – 3.14      | 3.16+                 |
| 6.0          | 3.12 – 3.14      | 3.16+                 |
| 6.1          | 3.12 – 3.15      | 3.18+                 |

# Django rest framework sideloading

DRF-sideloading is an extension to provide side-loading functionality of related resources. Side-loading allows related resources to be optionally included in a single API response minimizing requests to the API.

Upgrading from 2.x? Sideloads are now declared as `SideloadField`s, and `Meta.prefetches` is gone. See
[Upgrading from 2.x](#upgrading-from-2x).

## Quickstart

1. Install drf-sideloading:

    ```shell
    pip install drf-sideloading
    ```

    OpenAPI schema generation is optional. Install the `spectacular` extra to have the
    `sideload` query parameter documented by [drf-spectacular](https://github.com/tfranzel/drf-spectacular):

    ```shell
    pip install "drf-sideloading[spectacular]"
    ```

2. Write a sideloading serializer: the primary objects under `Meta.primary`, rendered by a serializer with
   `many=True`, and a `SideloadField` for each relation a client may sideload.

    ```python
    from drf_sideloading.fields import SideloadField
    from drf_sideloading.serializers import SideloadableSerializer


    class ProductSideloadableSerializer(SideloadableSerializer):
        products = ProductSerializer(many=True)
        categories = SideloadField(CategorySerializer, source="category")
        primary_suppliers = SideloadField(SupplierSerializer, source="primary_supplier")
        secondary_suppliers = SideloadField(SupplierSerializer)
        suppliers = SideloadField(
            SupplierSerializer,
            source={"primary": "primary_supplier", "secondary": "secondary_suppliers"},
        )
        partners = SideloadField(PartnerSerializer)

        class Meta:
            primary = "products"
    ```

3. Add `SideloadableRelationsMixin` to the view, before its DRF classes, and set `sideloading_serializer_class`.
   Everything else stays as in a regular view:

    ```python
    from drf_sideloading.mixins import SideloadableRelationsMixin


    class ProductViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
        queryset = Product.objects.all()
        serializer_class = ProductSerializer
        sideloading_serializer_class = ProductSideloadableSerializer
    ```

4. Ask for sideloads with the `sideload` query parameter:

    ```http
    GET /api/products/?sideload=categories,partners
    ```

    ```json
    {
      "products": [
        {"id": 1, "name": "Product 1", "category": 1, "primary_supplier": 1, "secondary_suppliers": [2, 3], "partners": [1, 2]}
      ],
      "categories": [
        {"id": 1, "name": "Category 1"}
      ],
      "partners": [
        {"id": 1, "name": "Partner 1"},
        {"id": 2, "name": "Partner 2"}
      ]
    }
    ```

   Without the parameter the view responds as it always does. A name that isn't a sideload is refused with a 400
   response: `{"sideload": ["'nope' is not one of the available choices."]}`.

## Requests and responses

- The response has the primary objects and each requested sideload, in the order the fields are declared.
  Each sideload lists distinct objects; their order is not guaranteed.
- A paginated list sideloads the relations of its page. The pagination wraps the sideloading response:
  `{"count": 12, "next": "...", "previous": null, "results": {"products": [...], "categories": [...]}}`.
- A detail request sideloads the relations of its one object. Its primary objects are still a list:
  `GET /api/products/1/?sideload=categories` responds with `{"products": [{...}], "categories": [...]}`.
- A multi-source sideload, such as `suppliers` above, returns the objects of all its sources. The client can select
  some of them by their keys: `?sideload=suppliers[primary]`, or `suppliers[primary,secondary]`.
- Only the `list` and `retrieve` actions sideload. Writes, and any `get_serializer()` call with `data`, never do.

## SideloadField

```python
SideloadField(serializer_class, *, source=None, queryset=None, filter_backends=None)
```

- `serializer_class`: a `ModelSerializer` class. Its `Meta.model` is the model the sideload loads.
- `source`: where the objects are, starting from the primary model. The field's name by default.
  - A lookup: a foreign key (`"category"`), a reverse or many-to-many relation (`"partners"`), or a nested path
    (`"category__products"`).
  - `Prefetch(lookup, queryset=...)`: the lookup's objects, narrowed by the `Prefetch`'s queryset. Its `to_attr`
    is ignored.
  - A dict of those: a multi-source sideload. The keys are what the client selects with brackets.
- `queryset`: the queryset the objects come from, with whatever their serializer needs, such as
  `select_related()` or `prefetch_related()`. The model's default manager by default.
- `filter_backends`: the filter backends that limit what the sideload may return. `None` uses the project's
  default, and `[]` uses none.

```python
suppliers = Supplier.objects.select_related("address").prefetch_related("certificates")


class ProductSideloadableSerializer(SideloadableSerializer):
    products = ProductSerializer(many=True)
    active_partners = SideloadField(
        PartnerSerializer, source=Prefetch("partners", queryset=Partner.objects.filter(is_active=True))
    )
    suppliers = SideloadField(
        SupplierSerializer,
        source={"primary": "primary_supplier", "secondary": "secondary_suppliers"},
        queryset=suppliers,
    )

    class Meta:
        primary = "products"
```

## Limiting what a sideload returns

### Filter backends

A filter backend limits which objects a sideload may return, like a view's filter backends limit what the view
returns. Most often that is permissions: the objects the user may see.

```python
from drf_sideloading.filters import BaseSideloadFilter


class ReadableFilter(BaseSideloadFilter):
    def filter_sideload_queryset(self, request, queryset, view):
        return queryset.filter(organization=request.user.organization)


class ProductSideloadableSerializer(SideloadableSerializer):
    products = ProductSerializer(many=True)
    partners = SideloadField(PartnerSerializer, filter_backends=[ReadableFilter])
```

`filter_sideload_queryset()` gets the request and a queryset of the sideloaded model's default manager. Its result
doesn't depend on the field, so it runs once per request for each model and list of backends. Every sideload of that
model shares it, as a subquery: what the backends cost, permission checks for example, is paid once per request,
without extra queries.

To use the same backends on many fields, make them the default of a `SideloadField` subclass:

```python
class ReadableSideloadField(SideloadField):
    filter_backends = [ReadableFilter]
```

Or make them the project's default, for every `SideloadField` that doesn't set its own:

```python
DRF_SIDELOADING = {
    "DEFAULT_FILTER_BACKENDS": ["myproject.sideloading.ReadableFilter"],
}
```

A field with `filter_backends=[]` then opts out.

### Narrowing per request

A queryset declared on a field is built once, when the class is. Narrowing that depends on the request or on the
time goes in methods of the sideloading serializer, called for each request with `self.context["request"]` at hand:

- `get_<field>_queryset(self, queryset)` narrows the whole sideload;
- `get_<field>_<source key>_queryset(self, queryset)` narrows one source of a multi-source sideload.

```python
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

To narrow many fields in one place, override `get_sideload_queryset(field, queryset)` or
`get_sideload_source_queryset(field, queryset, source_key)`, which is called for every source; `source_key` is `None`
for a single-source sideload.

A method's name can't mean two things: the view refuses a `get_<field>_<source key>_queryset()` that is also another
field's `get_<field>_queryset()`.

The narrowing adds up: the field's `queryset`, then `get_<field>_queryset()`, then the filter backends. Each source
is narrowed further by its `Prefetch` queryset and `get_<field>_<source key>_queryset()`.

## How sideloads are loaded

Sideloads are loaded after the view has loaded its page of primary objects, which are left as they are:

- **A query per sideload.** The query uses the field's queryset, limited by the filter backends. The foreign key
  sources of a multi-source sideload share one query, by their ids on the page; each other source (reverse,
  many-to-many or nested) has a query of its own, so that the database can use an index for each. The queryset's
  `prefetch_related()` lookups then run once, on the objects of all sources.
- **No objects on the way.** A foreign key's condition uses the ids already on the page. Any other lookup, reverse,
  many-to-many or nested, is a subquery from the page. So `category__products` loads the products without loading
  the categories. The subquery joins through the models on the way without their default managers: objects reached
  through rows that a default manager hides, soft-deleted ones for example, are sideloaded too. Narrow the
  sideload's queryset to leave them out.
- **Shared sources.** Fields that load the same source share what it loaded, once per response. A source is the same
  when it has the same lookup, the same queryset object (or none), and the same filter backends and methods. Declare
  a queryset once and give it to every field that loads that model, as `suppliers` in the example above.
- **What the view already loaded.** A sideload that doesn't narrow its objects takes them from the primary
  objects, with no query, when the view has loaded them in full: a plain `prefetch_related()` lookup, a step on its
  way, or a `select_related()` relation. Not narrowing means no filter backends, `Prefetch` queryset or methods, and
  a queryset and managers that add nothing to the objects: no filters, `select_related()`, annotations, deferred
  fields or ordering, and no `Prefetch` with a queryset among its prefetches. A relation the view loaded through a
  `Prefetch` with a queryset isn't loaded in full, and neither is anything below it.

If the primary serializer needs related objects, prefetch them in the view's `get_queryset()`, as for any view.

## The view

`SideloadableRelationsMixin` sideloads through `get_serializer()`. DRF's own `list()` and `retrieve()`, pagination
included, work unchanged. Put it before the view's DRF classes, so that its `get_serializer()` comes first.

- `sideloading_serializer_class`: the sideloading serializer.
- `get_sideloading_serializer_class(request)`: override it to choose one per request, for example per API version.
- `sideloading_query_param_name`: the query parameter, `"sideload"` by default.
- `sideloading_actions`: the actions that sideload, `("list", "retrieve")` by default. Add an extra action that
  renders with `get_serializer()` to have it sideload too. A view without actions, a generic `APIView`, sideloads on
  every GET.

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

A setup that can't work stops the view when it is created, with what to change: a source that isn't a path of
relations to its serializer's model, a queryset of another model or a sliced `Prefetch` queryset, method names that
mean two things, or a 2.x setup. A sideloading serializer chosen per request is checked when it is used.

## API schema

With [drf-spectacular](https://github.com/tfranzel/drf-spectacular), make `SideloadingAutoSchema` the schema class, for
the project or for a view:

```python
REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_sideloading.schema.SideloadingAutoSchema",
}


class ProductViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
    schema = SideloadingAutoSchema()
```

It is drf-spectacular's `AutoSchema`, and documents views without sideloading as that does. With a schema class of
your own, combine them: `class ProjectAutoSchema(SideloadingAutoSchema, MyAutoSchema)`.

It documents the `sideload` parameter on the actions that sideload, as one comma-separated value, with its choices and
the bracket form of each multi-source sideload.

Their responses stay documented as the plain ones: OpenAPI describes one response per status code, not one per query
parameter. To document them as the plain response or the sideloaded one, turn it on:

```python
DRF_SIDELOADING = {
    "SCHEMA_INCLUDE_SIDELOADED_RESPONSES": True,
}
```

Each such response becomes a `oneOf`: the plain response, or an object with the primary objects and each sideload,
named after the sideloading serializer (`ProductSideloadable`). Code generated from the schema then gets a union type
and has to tell the two apart.

## Upgrading from 2.x

3.0 breaks 2.x setups on purpose: rather than behave differently, a 2.x setup stops the view when it is created, or
when a sideloading serializer chosen per request is used, with what to change.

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
| A multi-source sideload: a dict of sources, or of `{"lookup": ...}` | `source={"primary": "primary_supplier", "secondary": "secondary_suppliers"}`, with the same keys for the client |
| `add_sideloading_prefetch_filter(source, queryset, request)` on the view | Filter backends on the fields, or `get_<field>_queryset()` on the sideloading serializer |
| `get_sideloading_serializer_context()` on the view | The view's `get_serializer_context()` |

What else changes:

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
- Requests and responses stay as they were. That includes detail responses, whose primary objects are still a list
  of one. Two details change: selections of the same sideload add up, `suppliers[primary],suppliers[secondary]`
  gives both, where in 2.x the last one won; and an unknown name with empty brackets, `nope[]`, is reported as an
  unknown name.

## Example Project

Directory `example` contains an example project using django rest framework sideloading library. You can set it up and run it locally using following commands:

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
[`.github/workflows/build.yml`](.github/workflows/build.yml).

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
