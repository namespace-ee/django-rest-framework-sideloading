# Changelog

## 3.0.0 (unreleased)

Sideloads are declared as fields of the sideloading serializer, and limited by filter backends in the queries that
load them. See [Upgrading from 2.x](README.md#upgrading-from-2x) in the README.

### Breaking

- Sideloads are declared as `SideloadField(serializer_class, source=..., queryset=..., filter_backends=...)`.
  `Meta.prefetches` and `Serializer(many=True)` sideloads stop the view with what to change.
- The view methods `add_sideloading_prefetch_filter()`, `get_sideloading_serializer_context()` and the 2.x
  internals a view could override stop the view with what to replace them with.
- The mixin no longer overrides `list()` and `retrieve()`: it sideloads through `get_serializer()`.
- The mixin no longer sets the view's schema class: make `SideloadingAutoSchema` the project's
  `DEFAULT_SCHEMA_CLASS`, or a view's schema.
- Setups that can't work raise `ImproperlyConfigured`; some raised `ValueError`.
- Without an error:
  - sideloads no longer add their prefetches to the view's queryset, which the primary serializer may have used;
  - sideloaded objects come from the field's queryset, the default manager unless set, where a foreign key went
    through the base manager;
  - nested lookups join through the models on the way without their default managers;
  - selections of the same sideload add up, where the last one won;
  - an unknown name with empty brackets, `nope[]`, is reported as an unknown name.

### Added

- Filter backends: `BaseSideloadFilter.filter_sideload_queryset(request, queryset, view)`, per field, on a
  `SideloadField` subclass, or as the project's `REST_FRAMEWORK_SIDELOADING["DEFAULT_FILTER_BACKENDS"]`.
- Narrowing per request: `get_<field>_queryset()` and `get_<field>_<source key>_queryset()` on the sideloading
  serializer, or `get_sideload_queryset()` and `get_sideload_source_queryset()` for many fields at once.
- Sources by a reverse relation's accessor (`note_set`) as well as its name in a query (`note`).
- `sideloading_actions`, the actions that sideload; `HEAD` requests sideload as `GET` ones do.
- Setup checks: sources that aren't a path of relations to their serializer's model, querysets of another model or
  sliced ones, method names that mean two things, and unknown `REST_FRAMEWORK_SIDELOADING` settings stop the view.
- `REST_FRAMEWORK_SIDELOADING["SCHEMA_INCLUDE_SIDELOADED_RESPONSES"]` documents sideloaded responses in the schema.
- `SideloadableSerializer`, the serializer's name spelled as the rest; `SideLoadableSerializer` still works.
- Python 3.15, with Django 6.1. Python 3.10, at its end of life, is no longer supported.

### Performance

- One query for a sideload's foreign key sources, and one for each of its other sources, which can use an index.
- Nested, reverse and many-to-many lookups are subqueries from the page: the objects on the way aren't loaded.
- Fields that load the same source share it, once per response.
- A sideload that doesn't narrow its objects takes them from what the view already loaded, without a query.
- Filter backends run once per request for each declared queryset, and add no query of their own.

### Fixed

- The schema documented the `sideload` parameter on every GET, in place of the view's own parameters, always as
  `sideload`, and as a list sent as repeated parameters, of which the server reads the last. It is now documented
  on the actions that sideload, next to the view's parameters, under `sideloading_query_param_name`, as one
  comma-separated value.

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
