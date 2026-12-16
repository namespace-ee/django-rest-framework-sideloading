from django.db.models import Manager, Prefetch, prefetch_related_objects
from rest_framework import serializers


class SideloadField(serializers.Field):
    """
    Sideloads the objects related to the primary objects, serialized with `serializer_class`.

    source - the lookup from the primary model to the related objects, the field name by default. A dict of lookups
    makes a multi source field, whose sources the client can select by key: `?sideload=suppliers[backup]`. A source
    that needs a queryset of its own is a `Prefetch(lookup, queryset=...)`.

    queryset - the queryset the related objects are loaded from, all objects of the serializer's model by default.
    """

    def __init__(self, serializer_class, *, source=None, queryset=None, **kwargs):
        super().__init__(read_only=True, **kwargs)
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
        related_objects = {}
        for number, (key, source) in enumerate(self.sources.items()):
            if source_keys and key not in source_keys:
                continue
            lookup, queryset = source, None
            if isinstance(source, Prefetch):
                lookup, queryset = source.prefetch_through, source.queryset
            queryset = self.filter_queryset((self.queryset if queryset is None else queryset).all())
            # an attribute of its own, so that the relation the primary objects are serialized from is left alone
            to_attr = f"sideload_{self.field_name}_{number}"
            prefetch_related_objects(instances, Prefetch(lookup, queryset=queryset, to_attr=to_attr))
            *path, _ = lookup.split("__")
            for obj in follow(instances, [*path, to_attr]):
                related_objects.setdefault(obj.pk, obj)
        return list(related_objects.values())

    def to_representation(self, value):
        return self.serializer_class(value, many=True, context=self.context).data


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
