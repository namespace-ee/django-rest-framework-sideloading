from django.db.models import ForeignKey, Manager, Prefetch, prefetch_related_objects
from rest_framework import serializers


class SideloadField(serializers.Field):
    """
    Sideloads the objects related to the primary objects, serialized with `serializer_class`.

    source - the lookup from the primary model to the related objects, the field name by default. Several lookups make
    a multi source field, whose sources the client can select by key: `?sideload=users[created_by,sender]`. They are a
    dict of lookups by key, or a list of lookups that are their own keys. A source that needs a queryset of its own is
    a `Prefetch(lookup, queryset=...)`.

    queryset - the queryset the related objects are loaded from, all objects of the serializer's model by default.
    """

    def __init__(self, serializer_class, *, source=None, queryset=None, **kwargs):
        super().__init__(read_only=True, **kwargs)
        if isinstance(source, (list, tuple)):
            source = {lookup: lookup for lookup in source}
        if source == {}:
            raise ValueError("The source of a SideloadField can not be empty")
        # `self.source` is how DRF reads a field from a single object; the lookups are followed from many
        self.lookups = source
        self.serializer_class = serializer_class
        self.queryset = serializer_class.Meta.model._default_manager.all() if queryset is None else queryset

    @property
    def is_multi_source(self):
        return isinstance(self.lookups, dict)

    @property
    def sources(self):
        """The lookups by source key; a single source has no key."""
        return self.lookups if self.is_multi_source else {None: self.lookups or self.field_name}

    def filter_queryset(self, queryset):
        """
        Override to limit which related objects are sideloaded; `self.context["request"]` is the current request.

        It applies to the sideloaded objects, not to the relations that a lookup passes through on the way to them.
        """
        return queryset

    def get_related_objects(self, instances, source_keys=None):
        """The distinct objects related to the instances, through the selected sources or all of them."""
        shared_lookups, querysets = [], []
        for key, source in self.sources.items():
            if source_keys and key not in source_keys:
                continue
            if not isinstance(source, Prefetch):
                shared_lookups.append(source)
            elif source.queryset is None:
                shared_lookups.append(source.prefetch_through)
            else:
                querysets.append((source.queryset, [source.prefetch_through]))
        if shared_lookups:
            querysets.insert(0, (self.queryset, shared_lookups))

        related_objects = {}
        for number, (queryset, lookups) in enumerate(querysets):
            queryset = self.filter_queryset(queryset.all())
            for obj in load_related(instances, lookups, queryset, to_attr=f"sideload_{self.field_name}_{number}"):
                related_objects.setdefault(obj.pk, obj)
        return list(related_objects.values())

    def to_representation(self, value):
        return self.serializer_class(value, many=True, context=self.context).data


def load_related(instances, lookups, queryset, to_attr):
    """
    The objects of the queryset that the lookups lead to: one query for all the foreign keys, as the instances already
    hold their values, and one for each other relation.
    """
    pks, related_objects = {}, []
    for number, lookup in enumerate(lookups):
        *path, name = lookup.split("__")
        if path:
            prefetch_related_objects(instances, "__".join(path))
        parents = follow(instances, path)
        if not parents:
            continue
        foreign_key = get_foreign_key(type(parents[0]), name)
        if foreign_key:
            queryset._add_hints(instance=parents[0])  # lets the database router choose as for any related object
            pks.update(dict.fromkeys(getattr(parent, foreign_key.attname) for parent in parents))
        else:
            # an attribute of its own, so that the relation the primary objects are serialized from is left alone
            prefetch_related_objects(parents, Prefetch(name, queryset=queryset, to_attr=f"{to_attr}_{number}"))
            related_objects.extend(follow(parents, [f"{to_attr}_{number}"]))
    pks.pop(None, None)
    found = queryset.in_bulk(pks) if pks else {}
    return [found[pk] for pk in pks if pk in found] + related_objects


def get_foreign_key(model, name):
    """The foreign key if its value is the primary key of the related object."""
    field = next((field for field in model._meta.concrete_fields if field.name == name), None)
    return field if isinstance(field, ForeignKey) and field.target_field.primary_key else None


def follow(instances, path):
    """The objects at the end of a path of prefetched attributes."""
    for name in path:
        found = []
        for instance in instances:
            value = getattr(instance, name, None)
            if isinstance(value, Manager):
                found.extend(value.all())
            elif isinstance(value, list):
                found.extend(value)
            elif value is not None:
                found.append(value)
        instances = found
    return instances
