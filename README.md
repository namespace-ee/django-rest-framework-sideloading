[![Package Index](https://badge.fury.io/py/drf-sideloading.svg)](https://badge.fury.io/py/drf-sideloading)
[![CI](https://github.com/namespace-ee/django-rest-framework-sideloading/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/namespace-ee/django-rest-framework-sideloading/actions/workflows/build.yml)
[![License is MIT](https://img.shields.io/github/license/mashape/apistatus.svg?maxAge=2592000)](https://github.com/namespace-ee/django-rest-framework-sideloading/blob/main/LICENSE)
[![Code style Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

## Supported versions

Only Django and Python versions that upstream still supports are tested and supported:

| Django       | Python           | Django REST framework |
| ------------ | ---------------- | --------------------- |
| 5.2 LTS      | 3.10 – 3.14      | 3.16+                 |
| 6.0          | 3.12 – 3.14      | 3.16+                 |
| 6.1          | 3.12 – 3.14      | 3.16+                 |

# Django rest framework sideloading

DRF-sideloading is an extension to provide side-loading functionality of related resources. Side-loading allows related resources to be optionally included in a single API response minimizing requests to the API.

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

2. Import `SideloadableRelationsMixin`:

    ```python
    from drf_sideloading.mixins import SideloadableRelationsMixin
    ```

3. Write your SideLoadableSerializer:

    `Meta.primary` names the serializer of the view's own objects. Every other field is a `SideloadField`.

    ```python
    from drf_sideloading.fields import SideloadField
    from drf_sideloading.serializers import SideLoadableSerializer


    class ProductSideloadableSerializer(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        categories = SideloadField(CategorySerializer, source="category")
        partners = SideloadField(PartnerSerializer)
        suppliers = SideloadField(
            SupplierSerializer,
            source={"primary": "primary_supplier", "secondary": "secondary_suppliers"},
            queryset=Supplier.objects.select_related("metadata"),
        )

        class Meta:
            primary = "products"
    ```

    - `source` is the lookup from the primary model to the related objects, such as `category` or `products__supplier`.
      It defaults to the field name.
    - Several lookups make a multi source field, whose sources the client can select by key. Use a dict of lookups by key,
      or a list such as `source=["created_by", "sender"]` when the lookups are their own keys.
    - `queryset` is where the related objects are loaded from. Use it to filter them, and to load what their
      serializer needs. It defaults to all objects of the serializer's model.
    - A source that needs a queryset of its own is a `Prefetch`:

    ```python
    suppliers = SideloadField(
        SupplierSerializer,
        source={
            "primary": "primary_supplier",
            "active": Prefetch("secondary_suppliers", queryset=Supplier.objects.filter(is_active=True)),
        },
    )
    ```

    Sideloads are loaded separately from the relations of the primary objects. They don't conflict with the prefetches
    of the view's `get_queryset()`, and don't change how the primary objects are serialized.

    All foreign keys of a field are loaded with one query, no matter how many sources are selected. Each to-many relation,
    and each source with a queryset of its own, takes a query.

4. Limit what is sideloaded:

    Override `filter_queryset()` to limit the sideloaded objects by the request, for example to those the user may see:

    ```python
    class VisibleSideloadField(SideloadField):
        def filter_queryset(self, queryset):
            return super().filter_queryset(queryset).visible_to(self.context["request"].user)


    class ProductSideloadableSerializer(SideLoadableSerializer):
        products = ProductSerializer(many=True)
        categories = SideloadField(CategorySerializer, source="category")  # the same for everyone
        suppliers = VisibleSideloadField(SupplierSerializer, source="primary_supplier")
    ```

    The filter is the same for every source of the field. It doesn't apply to the relations that a lookup passes through:
    `products__supplier` also sideloads the suppliers of products that the user may not see.

5. Configure sideloading in ViewSet:

    Include the **SideloadableRelationsMixin** before the DRF classes and define the **sideloading_serializer_class**.
    Everything else stays just like a regular ViewSet.

    ```python
    from drf_sideloading.mixins import SideloadableRelationsMixin


    class ProductViewSet(SideloadableRelationsMixin, viewsets.ModelViewSet):
        """
        A simple ViewSet for viewing and editing products.
        """

        queryset = Product.objects.all()
        serializer_class = ProductSerializer
        sideloading_serializer_class = ProductSideloadableSerializer

        def get_sideloading_serializer_class(self, request=None):
            # optional: sideload differently depending on the request
            if self.request.version < "1.0.0":
                return OldProductSideloadableSerializer
            return super().get_sideloading_serializer_class(request=request)
    ```

    The mixin overrides `get_serializer()` for `list` and `retrieve` requests that ask for sideloads. A view that
    overrides these methods supports sideloading as long as it calls `get_serializer()`.

6. Enjoy your API with sideloading support

   Example request and response when sideloading everything

    ```http
    GET /api/products/?sideload=categories,partners,suppliers
    ```

    ```json
    {
      "products": [
        {
          "id": 1,
          "name": "Product 1",
          "category": 1,
          "primary_supplier": 1,
          "secondary_suppliers": [2, 3],
          "partners": [1, 2]
        }
      ],
      "categories": [
        {"id": 1, "name": "Category1"}
      ],
      "partners": [
        {"id": 1, "name": "Partner1"},
        {"id": 2, "name": "Partner2"}
      ],
      "suppliers": [
        {"id": 1, "name": "Supplier1"},
        {"id": 2, "name": "Supplier2"},
        {"id": 3, "name": "Supplier3"}
      ]
    }
    ```

    The client can select the sources of a multi source field. Without the brackets, all sources are sideloaded.

    ```http
    GET /api/products/?sideload=suppliers[primary]
    GET /api/products/?sideload=categories,suppliers[primary,secondary]
    ```

    The keys in the brackets are those declared in `source`; any other key is answered with `400`. Selections of the same
    field add up: `suppliers[primary],suppliers[secondary]` equals `suppliers[primary,secondary]`.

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
