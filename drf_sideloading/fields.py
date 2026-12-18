import operator
from functools import reduce

from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured
from django.db.models import ForeignKey, Manager, Prefetch, Q, prefetch_related_objects
from rest_framework import serializers

from drf_sideloading.filters import filter_queryset
from drf_sideloading.settings import get_default_filter_backends


class SideloadField(serializers.Field):
    """
    A sideload: the objects related to the primary objects, rendered with serializer_class.

    source - where the objects are, from the primary model:
        - a lookup, "vehicle" or "driver__driver_groups"; the field name by default;
        - a Prefetch(lookup, queryset=...): the lookup, its objects narrowed by that queryset; its to_attr is ignored;
        - a dict of those, a multi-source sideload. The client selects its sources by key,
          ?sideload=services[services_previous], and gets all of them without brackets.
    queryset - the queryset the objects come from, with the prefetch_related() their serializer needs; the model's
        default manager by default. A Prefetch source's own queryset is used instead of it for that source, and the
        prefetches of this queryset are still applied.
    filter_backends - the filter backends that every query loading the objects passes through. None: the project's
        DRF_SIDELOADING["DEFAULT_FILTER_BACKENDS"]. []: none. A subclass can set it as a class attribute.

    Narrowing that depends on the request or the time goes in a method of the sideloading serializer,
    get_<field>_queryset(queryset), called for each request (see SideLoadableSerializer.get_sideload_queryset()).

    Each selected source is loaded with a query of its own, after the page of primary objects, with the filter
    backends inside that query. The primary objects' relations are left as they are. A source object declared once
    and given to several fields is loaded once per response.
    """

    filter_backends = None

    def __init__(self, serializer_class, *, source=None, queryset=None, filter_backends=None, **kwargs):
        if not (isinstance(serializer_class, type) and issubclass(serializer_class, serializers.BaseSerializer)):
            raise ImproperlyConfigured(
                f"SideloadField takes a serializer class, not {serializer_class!r}: SideloadField(VehicleSerializer)"
            )
        kwargs["read_only"] = True
        # not passed on: DRF's own source reads an attribute of one object, a sideload follows lookups from many
        super().__init__(**kwargs)
        self.serializer_class = serializer_class
        self.lookups = source
        self.queryset = queryset
        if filter_backends is not None:
            self.filter_backends = list(filter_backends)

    @property
    def model(self):
        return self.serializer_class.Meta.model

    @property
    def is_multi_source(self):
        return isinstance(self.lookups, dict)

    @property
    def sources(self):
        """The sources by key; a single source has the key None."""
        return self.lookups if self.is_multi_source else {None: self.lookups or self.field_name}

    def get_queryset(self):
        return self.model._default_manager.all() if self.queryset is None else self.queryset.all()

    def get_filter_backends(self):
        return get_default_filter_backends() if self.filter_backends is None else list(self.filter_backends)

    def get_related_objects(self, instances, source_keys=None):
        """
        The distinct objects related to the instances through the selected sources, all of them when source_keys is
        None. The field queryset's prefetches run once, on the objects of all sources.
        """
        if not instances:
            return []
        selected = [(key, source) for key, source in self.sources.items() if source_keys is None or key in source_keys]
        self.load_foreign_keys(instances, selected)
        objects = {}
        for key, source in selected:
            for obj in self.load_source(instances, source, key):
                objects.setdefault(obj.pk, obj)
        objects = list(objects.values())
        lookups = self.parent.get_sideload_queryset(self, self.get_queryset())._prefetch_related_lookups
        if objects and lookups:
            prefetch_related_objects(objects, *lookups)
        return objects

    def load_source(self, instances, source, source_key=None):
        """
        The objects one source leads to from the instances, from a query limited by the filter backends. A source is
        loaded once per response for each queryset, queryset methods and filter backends: fields that are given the
        same source object share what it loaded.
        """
        key = self.get_source_cache_key(source, source_key)
        loaded = self.parent.loaded_sources
        if key not in loaded:
            queryset = self.get_source_queryset(source, source_key)
            loaded[key] = load_related(instances, lookup_of(source), queryset, to_attr=f"_sideload_{len(loaded)}")
        return loaded[key]

    def load_foreign_keys(self, instances, selected):
        """
        Loads the selected foreign-key sources that share a queryset with one query. Their ids are on the instances, so
        one query of all of them is enough, split by source afterwards; each source is kept as if loaded on its own.
        Any other source is loaded on its own.
        """
        loaded = self.parent.loaded_sources
        groups = {}
        for source_key, source in selected:
            field = foreign_key(type(instances[0]), lookup_of(source))
            key = self.get_source_cache_key(source, source_key)
            if field is not None and key not in loaded:
                # the same queryset, filter backends and queryset methods: everything in the key but the lookup
                groups.setdefault(key[1:], []).append((key, field, source, source_key))
        for members in groups.values():
            if len(members) < 2:
                continue
            ids = {
                key: {getattr(instance, field.attname) for instance in instances} - {None}
                for key, field, _, _ in members
            }
            condition = reduce(
                operator.or_, (Q(**{f"{field.target_field.name}__in": ids[key]}) for key, field, _, _ in members)
            )
            _, _, source, source_key = members[0]
            objects = list(self.get_source_queryset(source, source_key).filter(condition))
            for key, field, _, _ in members:
                loaded[key] = [obj for obj in objects if getattr(obj, field.target_field.attname) in ids[key]]

    def get_source_cache_key(self, source, source_key):
        """What a source loads from: fields with the same key share what it loaded, once per response."""
        own_queryset = source.queryset if isinstance(source, Prefetch) else None
        base = self.queryset if own_queryset is None else own_queryset
        return (
            lookup_of(source),
            self.model if base is None else id(base),
            tuple(self.get_filter_backends()),
            self.get_queryset_methods_key(source_key),
        )

    def get_source_queryset(self, source, source_key):
        """The queryset a source is loaded from: narrowed for the request and limited by the filter backends."""
        own_queryset = source.queryset if isinstance(source, Prefetch) else None
        queryset = self.get_queryset() if own_queryset is None else own_queryset.all()
        queryset = self.parent.get_sideload_queryset(self, queryset, source_key)
        if own_queryset is None:
            # the field queryset's prefetches run later, once on the objects of all sources
            queryset = queryset.prefetch_related(None)
        return filter_queryset(self.context.get("request"), queryset, self.get_filter_backends())

    def get_queryset_methods_key(self, source_key):
        """What tells this field's queryset for a source apart from another field's: the serializer's methods for it."""
        from drf_sideloading.serializers import SideLoadableSerializer

        if type(self.parent).get_sideload_queryset is not SideLoadableSerializer.get_sideload_queryset:
            # an override can narrow every field differently
            return (self.field_name, source_key)
        return tuple(method.__func__ for method in self.parent.get_sideload_queryset_methods(self, source_key))

    def to_representation(self, value):
        return self.serializer_class(value, many=True, context=self.context).data


def load_related(instances, lookup, queryset, to_attr):
    """
    The distinct objects that lookup leads to from the instances, loaded from queryset.

    A foreign key of the instances needs no query to find them: the ids are on the instances. Any other lookup is
    prefetched into to_attr of the objects at the end of its path, so that the relation itself is left alone; the
    relations on the way to it are prefetched as they are.
    """
    field = foreign_key(type(instances[0]), lookup)
    if field is not None:
        ids = {getattr(instance, field.attname) for instance in instances} - {None}
        return list(queryset.filter(**{f"{field.target_field.name}__in": ids})) if ids else []
    prefetch_related_objects(instances, Prefetch(lookup, queryset=queryset, to_attr=to_attr))
    *path, _ = lookup.split("__")
    objects = {}
    for obj in follow(instances, [*path, to_attr]):
        objects.setdefault(obj.pk, obj)
    return list(objects.values())


def lookup_of(source):
    return source.prefetch_through if isinstance(source, Prefetch) else source


def foreign_key(model, lookup):
    """The foreign key of the model that lookup is, if it is one: its ids are on the model's objects."""
    if "__" in lookup:
        return None
    try:
        field = model._meta.get_field(lookup)
    except FieldDoesNotExist:
        return None
    return field if isinstance(field, ForeignKey) else None


def follow(instances, path):
    """The objects at the end of a path of attributes: related objects, prefetched managers or lists."""
    for name in path:
        found = []
        for instance in instances:
            value = getattr(instance, name, None)
            if isinstance(value, Manager):
                found.extend(value.all())
            elif isinstance(value, (list, tuple)):
                found.extend(value)
            elif value is not None:
                found.append(value)
        instances = found
    return instances
