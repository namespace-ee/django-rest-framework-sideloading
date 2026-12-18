import operator
from functools import reduce

from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured
from django.db.models import (
    BooleanField,
    ExpressionWrapper,
    ForeignKey,
    Manager,
    Prefetch,
    Q,
    prefetch_related_objects,
)
from rest_framework import serializers

from drf_sideloading.filters import _apply_filter_backends
from drf_sideloading.settings import _get_default_filter_backends

__all__ = ["SideloadField"]

# in what the view loaded: all its foreign keys, from select_related() without arguments
_ALL_FOREIGN_KEYS = object()
# the annotation telling which of the sources loaded together an object belongs to
_SOURCE_TAG = "_sideload_source_{}"


class SideloadField(serializers.Field):
    """
    A sideload: the objects related to the primary objects, rendered with serializer_class.

    source - where the objects are, from the primary model:
        - a lookup, "vehicle" or "driver__driver_groups"; the field name by default;
        - a Prefetch(lookup, queryset=...): the lookup, its objects narrowed by that queryset; its to_attr is ignored;
        - a dict of those, a multi-source sideload. The client selects its sources by key,
          ?sideload=services[services_previous], and gets all of them without brackets.
    queryset - the queryset the objects come from, with the prefetch_related() their serializer needs; the model's
        default manager by default. A Prefetch source's queryset narrows it for that source.
    filter_backends - the filter backends that every query loading the objects passes through. None: the project's
        REST_FRAMEWORK_SIDELOADING["DEFAULT_FILTER_BACKENDS"]. []: none. A subclass can set it as a class attribute.

    Narrowing that depends on the request or the time goes in methods of the sideloading serializer, called for each
    request: get_<field>_queryset(queryset), and get_<field>_<source key>_queryset(queryset) for one source of a
    multi-source sideload.

    A sideload is loaded after the page of primary objects, from the field's queryset limited by the filter backends:
    its foreign key sources with one query, by their ids on the page, and each other source with a query of its own, a
    subquery from the page, so the objects on the way to the end of a nested lookup aren't loaded. The primary objects
    are left as they are. Each source is kept on its own, so a source object declared once and given to several fields
    is loaded once per response. The queryset's prefetches run once, on the objects of all sources.
    """

    filter_backends = None

    def __init__(self, serializer_class, *, source=None, queryset=None, filter_backends=None):
        if not (isinstance(serializer_class, type) and issubclass(serializer_class, serializers.BaseSerializer)):
            raise ImproperlyConfigured(
                f"SideloadField takes a serializer class, not {serializer_class!r}: SideloadField(VehicleSerializer)"
            )
        # source isn't DRF's: that reads an attribute of one object, a sideload follows lookups from many
        super().__init__(read_only=True)
        self.serializer_class = serializer_class
        self._source = source
        # a manager, Partner.objects, stands for its queryset
        self.queryset = queryset.all() if isinstance(queryset, Manager) else queryset
        if filter_backends is not None:
            self.filter_backends = list(filter_backends)

    @property
    def model(self):
        return self.serializer_class.Meta.model

    @property
    def is_multi_source(self):
        return isinstance(self._source, dict)

    @property
    def sources(self):
        """The sources by key; a single source has the key None."""
        return self._sources_named(self.field_name)

    def _sources_named(self, name):
        """The sources by key, for a field of that name: a single source is the field's name by default."""
        return self._source if self.is_multi_source else {None: self._source or name}

    def _get_queryset(self):
        """The field's queryset for this request, narrowed by the serializer's get_<field>_queryset()."""
        return self.parent.get_sideload_queryset(self, self._get_declared_queryset())

    def _get_declared_queryset(self):
        """The field's queryset as declared: the model's default manager if it has none."""
        return self.model._default_manager.all() if self.queryset is None else self.queryset.all()

    @property
    def _queryset_key(self):
        """What tells the field's declared queryset apart: fields declared with the same one share what it loads."""
        return self.model if self.queryset is None else id(self.queryset)

    def _check_sources(self, primary_model, where, name):
        """
        Refuses sources that can't work: a lookup that isn't a relation path from the primary model, or that leads to
        a model other than the serializer's (its parents, children and proxies are fine), and querysets of another
        model or sliced ones.
        """
        model = self.model
        # its objects are what the serializer renders: of its model, or of a child of it
        if self.queryset is not None and not issubclass(self.queryset.model, model):
            raise ImproperlyConfigured(
                f"{where}: its queryset is of {self.queryset.model.__name__}, not of {model.__name__}"
            )
        if self.queryset is not None and self.queryset.query.is_sliced:
            raise ImproperlyConfigured(f"{where}: its queryset can't be sliced: it is filtered by the page's relations")
        for source in self._sources_named(name).values():
            lookup = _lookup_of(source)
            resolved = _resolve_lookup(primary_model, lookup)
            related = resolved and resolved[1]
            if related is None:
                raise ImproperlyConfigured(
                    f"{where}: its source '{lookup}' is not a relation of {primary_model.__name__}"
                )
            if not _same_objects(related, model):
                raise ImproperlyConfigured(
                    f"{where}: its source '{lookup}' leads to {related.__name__}, not to {model.__name__}"
                )
            own_queryset = source.queryset if isinstance(source, Prefetch) else None
            if own_queryset is not None and not _same_objects(own_queryset.model, model):
                raise ImproperlyConfigured(
                    f"{where}: its source '{lookup}' has a queryset of {own_queryset.model.__name__}, not of "
                    f"{model.__name__}"
                )
            if own_queryset is not None and own_queryset.query.is_sliced:
                raise ImproperlyConfigured(
                    f"{where}: the queryset of its source '{lookup}' can't be sliced: it narrows the objects of all "
                    "the primary objects at once, not of each"
                )

    def _get_primary_model(self, instances):
        """
        The model of the primary objects: their serializer's, which some of them may be children of (a polymorphic
        queryset), or the first one's class.
        """
        child = self.parent.fields[self.parent.Meta.primary].child
        return getattr(getattr(child, "Meta", None), "model", None) or type(instances[0])

    def get_filter_backends(self):
        return _get_default_filter_backends() if self.filter_backends is None else list(self.filter_backends)

    def _get_related_objects(self, instances, source_keys=None):
        """
        The distinct objects related to the instances through the selected sources, all of them when source_keys is
        None.
        """
        if not instances:
            return []
        loaded = self.parent._loaded_sources
        queryset = self._get_queryset()
        selected = [
            (self._get_source_cache_key(source, key), source, key)
            for key, source in self.sources.items()
            if source_keys is None or key in source_keys
        ]
        self._load_sources(
            instances,
            queryset,
            [(cache_key, source, key) for cache_key, source, key in selected if cache_key not in loaded],
        )
        objects = {}
        for cache_key, _, _ in selected:
            for obj in loaded[cache_key]:
                objects.setdefault(obj.pk, obj)
        objects = list(objects.values())
        lookups = queryset._prefetch_related_lookups
        if objects and lookups:
            prefetch_related_objects(objects, *lookups)
        return objects

    def _load_sources(self, instances, queryset, pending):
        """
        Loads the sources the view hasn't loaded, from the field's queryset limited by the filter backends:
        - the foreign keys together, with one query: their ids are on the page, so it can use the primary key's index;
        - any other source with a query of its own: its condition is a subquery from the page, and the database can't
          use an index for several such conditions OR-ed.
        """
        loaded = self.parent._loaded_sources
        queried = []
        for cache_key, source, key in pending:
            reused = self._get_loaded_objects(instances, source, key)
            if reused is None:
                queried.append((cache_key, source, key))
            else:
                loaded[cache_key] = reused
        pending = queried
        if not pending:
            return
        # the queryset's prefetches run later, once on the objects of all sources
        queryset = queryset.prefetch_related(None)
        queryset = _apply_filter_backends(
            self.context.get("request"),
            self.context.get("view"),
            queryset,
            self.get_filter_backends(),
            # the backends filter the declared queryset, with its manager and annotations, without its prefetches
            self._get_declared_queryset().prefetch_related(None),
            self._queryset_key,
        )
        by_ids, apart = [], []
        for cache_key, source, key in pending:
            condition, from_ids = self._get_source_condition(instances, source, key)
            (by_ids if from_ids else apart).append((cache_key, condition))
        for conditions in ([by_ids] if by_ids else []) + [[source] for source in apart]:
            self._load_together(queryset, conditions)

    def _load_together(self, queryset, conditions):
        """
        Loads sources with one query, their conditions OR-ed. With more than one, each object is tagged with the sources
        it belongs to, so that each source is kept as if loaded on its own and another field given it reuses it.
        """
        loaded = self.parent._loaded_sources
        if len(conditions) == 1:
            cache_key, condition = conditions[0]
            loaded[cache_key] = list(queryset.filter(condition))
            return
        tags = {
            _SOURCE_TAG.format(number): ExpressionWrapper(condition, output_field=BooleanField())
            for number, (_, condition) in enumerate(conditions)
        }
        objects = list(
            queryset.filter(reduce(operator.or_, (condition for _, condition in conditions))).annotate(**tags)
        )
        for number, (cache_key, _) in enumerate(conditions):
            loaded[cache_key] = [obj for obj in objects if getattr(obj, _SOURCE_TAG.format(number))]

    def _get_loaded_objects(self, instances, source, source_key):
        """
        A source's objects taken from the primary objects, when the view has loaded them in full and the sideload would
        load the same objects, the same way. None otherwise, and the source is queried. It needs:
        - no filter backends, Prefetch queryset or queryset methods;
        - a field queryset and managers that add nothing to the objects (see _loads_as_is()), and no Prefetch with a
          queryset or a to_attr among the field's prefetches: Django skips one the objects already have;
        - objects of exactly the field's model, without deferred fields, and without relations the view loaded only
          partly.
        """
        if self.parent._loaded_lookups is None or self.get_filter_backends():
            return None
        full, partial = self.parent._loaded_lookups
        if isinstance(source, Prefetch) and source.queryset is not None:
            return None
        querysets = [self.model._default_manager.all(), self.model._base_manager.all()]
        if self.queryset is not None:
            querysets.append(self.queryset)
            # Django skips a Prefetch whose relation or to_attr the objects already have: the view's, not the field's
            if any(
                isinstance(lookup, Prefetch) and (lookup.queryset is not None or lookup.to_attr)
                for lookup in self.queryset._prefetch_related_lookups
            ):
                return None
        if not all(_loads_as_is(queryset) for queryset in querysets) or self._get_queryset_methods_key(source_key):
            return None
        model = self._get_primary_model(instances)
        lookup = _query_lookup(model, source)
        if lookup not in full and not (_ALL_FOREIGN_KEYS in full and _foreign_key(model, lookup)):
            return None
        if any(path.startswith(lookup + "__") for path in partial):
            return None
        objects = _cached_objects(instances, lookup)
        if objects is None or any(type(obj) is not self.model or obj.get_deferred_fields() for obj in objects):
            return None
        return objects

    def _get_source_condition(self, instances, source, source_key):
        """
        The condition for the objects of one source, and whether it is made of ids on the page: what its lookup leads
        to from the page, narrowed by a Prefetch source's queryset and by the serializer's
        get_sideload_source_queryset(), with its get_<field>_<source key>_queryset().
        """
        model = self._get_primary_model(instances)
        condition, from_ids = _page_condition(model, instances, _query_lookup(model, source))
        own_queryset = source.queryset if isinstance(source, Prefetch) else None
        if (
            own_queryset is not None
            or self._get_source_methods(source_key)
            or self.parent._overrides("get_sideload_source_queryset")
        ):
            # the source's Prefetch queryset, or the field's declared one with its manager and annotations
            narrowed = (self._get_declared_queryset() if own_queryset is None else own_queryset.all()).prefetch_related(
                None
            )
            narrowed = self.parent.get_sideload_source_queryset(self, narrowed, source_key)
            # within the page, so that the database needn't run the narrowing on all the objects; the condition stays
            # outside too, where it can use an index
            condition &= Q(pk__in=narrowed.filter(condition).values("pk"))
        return condition, from_ids

    def _get_source_cache_key(self, source, source_key):
        """What a source's objects depend on: fields with the same key share what it loaded, once per response."""
        return (
            _lookup_of(source),
            self._queryset_key,
            id(source.queryset) if isinstance(source, Prefetch) and source.queryset is not None else None,
            tuple(self.get_filter_backends()),
            self._get_queryset_methods_key(source_key),
        )

    def _get_queryset_methods_key(self, source_key):
        """What tells this field's queryset for a source apart from another field's: the serializer's methods for it."""
        if self.parent._overrides("get_sideload_queryset") or self.parent._overrides("get_sideload_source_queryset"):
            # an override can narrow every field differently
            return (self.field_name, source_key)
        methods = self.parent._get_queryset_methods(self) + self._get_source_methods(source_key)
        # a bound method's function, or a static method itself
        return tuple(getattr(method, "__func__", method) for method in methods)

    def _get_source_methods(self, source_key):
        """The serializer's get_<field>_<source key>_queryset() for a source of a multi-source sideload."""
        return [] if source_key is None else self.parent._get_queryset_methods(self, source_key)

    def to_representation(self, value):
        return self.serializer_class(value, many=True, context=self.context).data


def _relation(model, name):
    """
    The relation of the model that name is, by its name or, for a reverse relation, by its accessor too: the reverse
    relation of a foreign key without related_name is note in a lookup, and note_set on the objects. None if it isn't a
    relation.
    """
    try:
        field = model._meta.get_field(name)
    except FieldDoesNotExist:
        field = next((rel for rel in model._meta.related_objects if rel.get_accessor_name() == name), None)
    if field is None or not field.is_relation or field.related_model is None:
        return None
    return field


def _resolve_lookup(model, lookup):
    """
    The lookup with each relation by its name in a query (note, not note_set), and the model it leads to from model.
    None if it isn't a path of relations.
    """
    names = []
    for name in lookup.split("__"):
        field = _relation(model, name)
        if field is None:
            return None
        names.append(field.name)
        model = field.related_model
    return "__".join(names), model


def _query_lookup(model, source):
    """A source's lookup from model, with each relation by its name in a query."""
    lookup = _lookup_of(source)
    resolved = _resolve_lookup(model, lookup)
    return resolved[0] if resolved else lookup


def _same_objects(model, other):
    """Whether the objects of one model are objects of the other too: the same model, a parent, a child or a proxy."""
    return issubclass(model, other) or issubclass(other, model)


def _page_condition(model, instances, lookup):
    """
    The condition for the objects lookup leads to from the instances, of the model, and whether it is made of ids on
    the instances. A foreign key's ids are on the
    instances, so it needs no query; any other lookup (nested, reverse, many-to-many) is a subquery from the instances'
    primary keys, so the objects on the way to the end of the path are never loaded. So is a foreign key the instances
    were loaded without, only() or defer(): reading it would cost a query for each.
    """
    field = _foreign_key(model, lookup)
    if field is not None and all(field.attname in instance.__dict__ for instance in instances):
        ids = {getattr(instance, field.attname) for instance in instances} - {None}
        # a foreign key holds its target's primary key, or with to_field another field's value
        target = "pk" if field.target_field.primary_key else field.target_field.name
        return Q(**{f"{target}__in": ids}), True
    # the primary keys at the end of the path: a foreign key at its end may hold another field's value (to_field)
    page = model._base_manager.filter(pk__in=[instance.pk for instance in instances])
    return Q(pk__in=page.values(f"{lookup}__pk")), False


def _loaded_lookups(queryset):
    """
    What the queryset loads for each of its objects, as (full, partial), by the names in a query:
    - full: the lookups loaded with all their objects, its plain prefetch_related() lookups and its select_related()
      relations, with the steps on their way;
    - partial: the lookups of a Prefetch with a queryset, which may load only some of the objects; nothing loaded
      through them is full either.
    A Prefetch with a to_attr keeps its objects apart, so only the steps on its way count.
    """
    lookups, partial = set(), set()
    for lookup in queryset._prefetch_related_lookups:
        # by the names in a query, as the sources are: a prefetch by accessor, note_set, is note
        parts = _query_lookup(queryset.model, lookup).split("__")
        if isinstance(lookup, Prefetch) and (lookup.queryset is not None or lookup.to_attr):
            if _filtered_prefetch(lookup):
                partial.add("__".join(parts))
            parts = parts[:-1]
        lookups.update("__".join(parts[: number + 1]) for number in range(len(parts)))
    select_related = queryset.query.select_related
    if select_related is True:
        lookups.add(_ALL_FOREIGN_KEYS)
    elif isinstance(select_related, dict):
        pending = [("", select_related)]
        while pending:
            prefix, relations = pending.pop()
            for name, nested in relations.items():
                lookups.add(prefix + name)
                pending.append((prefix + name + "__", nested))
    full = {
        lookup
        for lookup in lookups
        if lookup is _ALL_FOREIGN_KEYS or not any(lookup == path or lookup.startswith(path + "__") for path in partial)
    }
    return full, partial


def _filtered_prefetch(lookup):
    """Whether a prefetch lookup may load only some of a relation's objects, into the relation itself."""
    return isinstance(lookup, Prefetch) and lookup.queryset is not None and not lookup.to_attr


def _loads_as_is(queryset):
    """
    Whether the queryset loads all objects of its model and nothing more, as following a relation does: no filters,
    slicing, select_related(), annotations, deferred fields or ordering. Its prefetch_related() lookups don't count:
    they run on the sideloaded objects either way.
    """
    query = queryset.query
    return not (
        query.where
        or query.is_sliced
        or query.select_related
        or query.annotations
        or query.extra
        or query.distinct
        or query.order_by
        # (frozenset(), True): no field deferred
        or query.deferred_loading != (frozenset(), True)
    )


def _cached_objects(instances, lookup):
    """
    The distinct objects at the end of lookup, from what the instances have loaded: None if a step on the way isn't
    loaded for every one of them.
    """
    for name in lookup.split("__"):
        found = []
        for instance in instances:
            try:
                field = instance._meta.get_field(name)
            except FieldDoesNotExist:
                return None
            if field.many_to_many or field.one_to_many:
                # Django keeps a reverse foreign key's objects under its accessor, note_set, and a many-to-many's
                # under its name; they are read from there, without a related manager for each instance
                cache = getattr(instance, "_prefetched_objects_cache", {})
                key = field.cache_name if field.one_to_many else field.name
                if key not in cache:
                    return None
                found.extend(cache[key])
            elif field.is_cached(instance):
                # a missing reverse one-to-one is cached as None, and reading it would raise
                value = field.get_cached_value(instance)
                if value is not None:
                    found.append(value)
            elif getattr(field, "attname", None) and instance.__dict__.get(field.attname, ...) is None:
                # a foreign key without a value, read without loading a deferred one
                continue
            else:
                return None
        instances = list({obj.pk: obj for obj in found}.values())
        if not instances:
            return []
    return instances


def _lookup_of(source):
    return source.prefetch_through if isinstance(source, Prefetch) else source


def _foreign_key(model, lookup):
    """The foreign key of the model that lookup is, if it is one: its ids are on the model's objects."""
    if "__" in lookup:
        return None
    try:
        field = model._meta.get_field(lookup)
    except FieldDoesNotExist:
        return None
    return field if isinstance(field, ForeignKey) else None
