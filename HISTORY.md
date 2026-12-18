# Changelog

## 3.0.0 (unreleased)

Sideloads are declared as fields of the sideloading serializer. Each one loads with a single query after the page of
primary objects, limited by filter backends. 3.0 breaks 2.x setups on purpose: rather than behave differently, a 2.x
setup stops the view when it is created, or when a sideloading serializer chosen per request is used, with what to
change. See [Upgrading from 2.x](#upgrading-from-2x).

- `SideloadField(serializer_class, source=..., queryset=..., filter_backends=...)` declares a sideload: its
  serializer, where its objects are (a lookup, a `Prefetch`, or a dict of those for a multi-source sideload), and the
  queryset they come from
- Filter backends limit what a sideload may return
  - `BaseSideloadFilter.filter_sideload_queryset(request, queryset)`, set per field, on a `SideloadField` subclass,
    or as the project default in `DRF_SIDELOADING["DEFAULT_FILTER_BACKENDS"]`
  - they run once per request for each model and list of backends, and apply as a subquery, without extra queries
- Narrowing per request: `get_<field>_queryset()` and `get_<field>_<source key>_queryset()` on the sideloading
  serializer, or `get_sideload_queryset()` and `get_sideload_source_queryset()` for many fields at once
- Fewer queries
  - one query per sideload, a multi-source sideload included
  - reverse, many-to-many and nested lookups are subqueries from the page: the objects on the way aren't loaded
  - fields that load the same source share it, once per response
  - a sideload that doesn't narrow its objects takes them from what the view already loaded, without a query
- The mixin sideloads through `get_serializer()`, so DRF's own `list()` and `retrieve()`, pagination included, work
  unchanged. `sideloading_actions` sets which actions sideload: `list` and `retrieve` by default
- Setups that can't work stop the view when it is created: sources that aren't a path of relations to their
  serializer's model, querysets of another model, sliced `Prefetch` querysets and method names that mean two things
- The browsable API no longer checks object permissions on all the primary objects of a sideloaded response
- With drf-spectacular, the `sideload` parameter is documented only on the actions that sideload, next to the view's
  own parameters. `DRF_SIDELOADING["SCHEMA_INCLUDE_SIDELOADED_RESPONSES"]` documents their responses as the plain
  response or the sideloaded one
- Python 3.15 is supported, with Django 6.1

### Upgrading from 2.x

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
class ProductSideloadableSerializer(SideLoadableSerializer):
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
  of one. Two details change: selections of the same sideload add up, `suppliers[main],suppliers[backup]` gives both,
  where in 2.x the last one won; and an unknown name with empty brackets, `nope[]`, is reported as an unknown name.

## 2.3.1 (2026-12-15)

- fix detail-view (and unpaginated list) sideloading of `Prefetch` objects with `to_attr` raising a `FieldError` ([#62](https://github.com/namespace-ee/django-rest-framework-sideloading/issues/62))
  - sideloaded values are now collected from the prefetched objects, the same way as for paginated lists, instead of being queried again
  - the `Prefetch` queryset is no longer evaluated without being limited to the requested objects
  - as for paginated lists, the order of the sideloaded objects is not guaranteed: the model's `Meta.ordering` is no longer applied to them

## 2.3.0 (2026-09-01)

- Migrate packaging and development tooling to [uv](https://docs.astral.sh/uv/)
  - `pyproject.toml` is now the single source of project metadata and dependencies
  - removed `setup.py`, `setup.cfg`, `MANIFEST.in`, `tox.ini`, `runtests.py` and the `requirements*.txt` files
  - `hatchling` replaces `setuptools` as the build backend
  - `ruff` replaces `black` and `flake8`
  - `pytest` + `pytest-django` replace the hand-rolled `runtests.py` test runner
  - tests, linting and PyPI publishing (trusted publishing) run on GitHub Actions instead of Travis CI
- Narrow the supported versions to those still supported upstream
  - Django `5.2 -> 6.1` (Django `2.2 -> 5.1` are all end-of-life)
  - Python `3.10 -> 3.14` (Python `3.6 -> 3.9` are all end-of-life)
  - Django REST framework `3.16+`
- Declare `drf-spectacular` as an optional `spectacular` extra
  - it was imported by `drf_sideloading.schema` without being declared anywhere
  - the library detects it at import time and works with or without it

## 2.2.3 (2025-03-25)
- fix handling of invalid lookup values in detail views, returning 404 instead of an unhandled error

## 2.2.2 (2024-10-28)
- fix ReverseManyToOne reverse prefetch model selection

## 2.2.1 (2024-10-28)
- fix ReverseManyToOne through prefetch model selection

## 2.2.0 (2024-10-22)
- Support for Django 5
  - Django supported versions `5.0 -> 5.1`
  - Python supported versions `3.10 -> 3.12`
  - Django-rest-framework supported versions. `3.15`
- Add support for request dependant prefetch filtering
- refactored code for better readability
- prefetches from view are also used when determining sideloading prefetches
- Add support for drf_spectacular documentation
- Add prefetch related support for multi source fields

## 2.1.0 (2024-01-26)

- Support for Django 4
  - Django supported versions `4.0 -> 4.2`
  - Python supported versions `3.10 -> 3.11`
  - Django-rest-framework supported versions. `3.13 -> 3.14`
- Fix issue with prefetch ordering

## 2.0.1 (2021-12-16)

- Ensure that only allowed methods are sideloaded

## 2.0.0 (2021-12-10)

Major refactoring to allow for multi source fields.

- Add support for multi source fields
- Add support for detail view sideloading
- Dropped formless BrowsableAPIRenderer enforcement
- Raises error in case invalid fields are requested for sideloading

## 1.4.2 (2021-04-12)

- Add support for lists in filter_related_objects

## 1.4.1 (2021-04-09)

- Fix sideloadable prefetches

## 1.4.0 (2021-04-07)

- Python supported versions `3.6 -> 3.9`
- Django supported versions `2.2`, `3.1`, `3.2`
- Django-rest-framework supported versions. `3.9 -> 3.12`

## 1.3.1 (2021-04-07)

Added support for `django.db.models.Prefetch`

## 1.3.0 (2019-04-23)

Fix empty related fields sideloading bug

- Support for Django 2.2

## 1.2.0 (2018-10-29)

Completely refactored sideloading configuration via a custom serializer.

- Support for Django 2.1
- Support for Django-rest-framework 3.9

## 0.1.10 (2017-07-20)

- Support for Django 2.0

## 0.1.8 (2017-07-20)

- change sideloadable_relations dict
- always required to define 'serializer'
- key is referenced to url and serialized in as rendered json
- add `source` which specifies original model field name

## 0.1.0 (2017-07-20)

- First release on PyPI.
