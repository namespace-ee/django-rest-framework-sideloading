# Changelog

## 3.0.0 (unreleased)

Sideloads are declared with `SideloadField`, which has a `source` and a `queryset` of its own. The `?sideload=` parameter
and the response stay the same.

- Add `SideloadField.filter_queryset()` to limit the sideloaded objects by the request
- Sideloads no longer conflict with the prefetches of the view, and filtering them no longer changes the primary objects
- The order of the sideloaded objects is now defined: that of the primary objects they are related to
- Load all selected foreign keys of a multi source field with one query, instead of one for each source
- Selections of the same field add up: `users[created_by],users[sender]` equals `users[created_by,sender]`, and the
  `sideload` parameter can be repeated. Only the last one was used before
- Allow a space after the commas between source keys
- Document the source selection in the OpenAPI schema, and that the values are separated by commas
- Document a `SideloadField` as a list of its objects when drf-spectacular is installed

### Upgrading from 2.x

- Replace `SupplierSerializer(source="supplier", many=True)` with `SideloadField(SupplierSerializer, source="supplier")`.
  The primary field stays a serializer with `many=True`
- Remove `Meta.prefetches`:
  - the lookup of the sideloaded objects becomes the `source`, and a dict of them stays a dict. A list
    of lookups is enough when the keys equal the lookups
  - lookups nested under it go to the `queryset`: `["supplier", "supplier__metadata"]` becomes
    `source="supplier", queryset=Supplier.objects.prefetch_related("metadata")`
  - the queryset of a `Prefetch` becomes the `queryset` of the field; `to_attr` is not needed
- Replace `add_sideloading_prefetch_filter()` of the view with `SideloadField.filter_queryset()`
- Prefetch what the primary serializer needs in the view's `get_queryset()`. The prefetches of a sideload no longer
  serve the primary objects
- `get_sideloading_serializer()` and `get_sideloading_serializer_context()` are removed. The sideloading serializer gets
  the context of the view's `get_serializer_context()`
- A view that overrides `list()` or `retrieve()` and calls `get_serializer()` in them now supports sideloading
- A view without `ListModelMixin` or `RetrieveModelMixin` no longer gets a route for the missing action, so the response
  is `404` where the URL has no other methods, instead of `405`

A view or serializer that still uses `Meta.prefetches` or `add_sideloading_prefetch_filter()` raises an error.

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
