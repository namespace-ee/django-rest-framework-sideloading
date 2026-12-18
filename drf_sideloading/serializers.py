import copy

from django.core.exceptions import ImproperlyConfigured
from rest_framework import serializers
from rest_framework.fields import empty

from drf_sideloading.fields import SideloadField

__all__ = ["SideloadableSerializer", "SideLoadableSerializer"]

_UPGRADE = 'See "Upgrading from 2.x" in the README of drf-sideloading.'


class SideloadableSerializer(serializers.Serializer):
    """
    The response to a sideloading request: the primary objects under Meta.primary, rendered by a serializer with
    many=True, and each requested sideload, a SideloadField.

        class ProductSideloadableSerializer(SideloadableSerializer):
            products = ProductSerializer(many=True)
            categories = SideloadField(CategorySerializer, source="category")

            class Meta:
                primary = "products"

    Its instance is the primary objects, e.g. a page of them.
    """

    def __init__(
        self,
        instance=None,
        data=empty,
        *,
        relations_to_sideload=None,
        loaded_lookups=None,
        many_objects=True,
        primary_kwargs=None,
        **kwargs,
    ):
        # Whether the instance is many primary objects, a page or queryset, or one object. DRF's browsable API reads
        # many: for many objects it checks no object permissions and fills no edit form with them, like for a
        # serializer with many=True; for one object it does, as for the view's own serializer.
        self.many = many_objects
        # the view's arguments for the primary serializer, from its get_serializer() call
        self._primary_kwargs = primary_kwargs or {}
        # {name of a requested sideload: its selected source keys, or None for all of them}
        self.relations_to_sideload = relations_to_sideload or {}
        # what the primary objects have loaded, (full, partial) lookups (see loaded_lookups()), None if unknown
        self._loaded_lookups = loaded_lookups
        # the objects each source loaded for this response, shared by the fields given the same source
        self._loaded_sources = {}
        super().__init__(instance=instance, data=data, **kwargs)

    @classmethod
    def many_init(cls, *args, **kwargs):
        raise TypeError(
            f"{cls.__name__} can't be used with many=True: it renders many primary objects itself, with its primary "
            "field"
        )

    @classmethod
    def check_setup(cls):
        """Refuses a setup that can't work. A class is checked once: views are created, and check it, per request."""
        if vars(cls).get("_setup_checked"):
            return
        meta = getattr(cls, "Meta", None)
        if meta is None or not getattr(meta, "primary", None):
            raise ImproperlyConfigured(
                f"{cls.__name__} must have a Meta class that names its primary field: Meta.primary"
            )
        if hasattr(meta, "prefetches"):
            raise ImproperlyConfigured(
                f"{cls.__name__}.Meta.prefetches is not supported since drf-sideloading 3.0: declare each sideload "
                f"as a SideloadField with its source and queryset. {_UPGRADE}"
            )
        fields = cls._declared_fields
        primary = fields.get(meta.primary)
        if primary is None:
            raise ImproperlyConfigured(f"{cls.__name__}.Meta.primary: '{meta.primary}' is not one of its fields")
        if not isinstance(primary, serializers.ListSerializer):
            raise ImproperlyConfigured(f"{cls.__name__}.{meta.primary}, the primary field, must be set as many=True")
        primary_model = getattr(getattr(primary.child, "Meta", None), "model", None)
        for name, field in cls._sideload_fields().items():
            if isinstance(field, serializers.ListSerializer):
                serializer = type(field.child).__name__
                raise ImproperlyConfigured(
                    f"{cls.__name__}.{name}: since drf-sideloading 3.0 a sideload is a SideloadField: "
                    f"SideloadField({serializer}, source=...) in place of {serializer}(many=True). {_UPGRADE}"
                )
            if not isinstance(field, SideloadField):
                raise ImproperlyConfigured(f"{cls.__name__}.{name} must be a SideloadField")
            if getattr(getattr(field.serializer_class, "Meta", None), "model", None) is None:
                raise ImproperlyConfigured(
                    f"{cls.__name__}.{name}: {field.serializer_class.__name__} must be a ModelSerializer, the model "
                    "of its Meta is what the sideload loads"
                )
            if primary_model is not None:
                field._check_sources(primary_model, f"{cls.__name__}.{name}", name)
        cls._check_queryset_method_names()
        cls._setup_checked = True

    @classmethod
    def _check_queryset_method_names(cls):
        """Refuses get_<field>_queryset() and get_<field>_<source key>_queryset() names that would mean two things."""
        sideloads = cls._sideload_fields()
        # the method name: what it would narrow, the fields' methods first
        narrowing = {}
        for name in sideloads:
            narrowing.setdefault(f"get_{name}_queryset", []).append(f"{cls.__name__}.{name}")
        for name, field in sideloads.items():
            if field.is_multi_source:
                for key in field.sources:
                    narrowing.setdefault(f"get_{name}_{key}_queryset", []).append(
                        f"the source '{key}' of {cls.__name__}.{name}"
                    )
        for method, targets in narrowing.items():
            if hasattr(SideloadableSerializer, method):
                raise ImproperlyConfigured(
                    f"{targets[0]}: its name is taken: {method}() is a method of SideloadableSerializer. Rename it."
                )
            if len(targets) > 1:
                raise ImproperlyConfigured(
                    f"{method}() would narrow both {targets[0]} and {targets[1]}. Rename one of them."
                )

    @classmethod
    def _sideload_fields(cls):
        """The declared sideloads by name: the declared fields but the primary one."""
        return {name: field for name, field in cls._declared_fields.items() if name != cls.Meta.primary}

    def _overrides(self, name):
        """Whether the serializer overrides one of its hooks for narrowing sideloads."""
        return getattr(type(self), name) is not getattr(SideloadableSerializer, name)

    def get_fields(self):
        """The primary field and the requested sideloads, copied for this response; the others aren't needed."""
        primary = self.Meta.primary
        return copy.deepcopy(
            {
                name: field
                for name, field in self._declared_fields.items()
                if name == primary or name in self.relations_to_sideload
            }
        )

    def get_sideload_queryset(self, field, queryset):
        """
        A sideload's queryset for this request; the filter backends are applied after it. It calls the serializer's
        get_<field>_queryset(queryset), if it has one, with self.context["request"] at hand.

        This is the place for narrowing that depends on the request or on the time: a queryset declared in the class
        is built once, when the class is.

            def get_services_previous_queryset(self, queryset):
                return queryset.filter(completed_at__gte=timezone.now() - timedelta(days=30))
        """
        for method in self._get_queryset_methods(field):
            queryset = method(queryset)
        return queryset

    def get_sideload_source_queryset(self, field, queryset, source_key):
        """
        The narrowing of one source of a sideload for this request: get_<field>_<source key>_queryset(queryset), if the
        serializer has it. Called for every source; source_key is None for a single-source sideload. queryset is the
        source's Prefetch queryset, or the model's default manager.
        """
        if source_key is None:
            # a single source has no method of its own: get_<field>_queryset() narrows the whole sideload
            return queryset
        for method in self._get_queryset_methods(field, source_key):
            queryset = method(queryset)
        return queryset

    def _get_queryset_methods(self, field, source_key=None):
        """The serializer's get_<field>_queryset(), or with a source key its get_<field>_<source key>_queryset()."""
        if source_key is None:
            name = f"get_{field.field_name}_queryset"
        else:
            name = f"get_{field.field_name}_{source_key}_queryset"
        method = getattr(self, name, None)
        return [method] if method is not None else []

    def to_representation(self, instance):
        objects = list(instance) if self.many else [instance]
        ret = {}
        for name, field in self.fields.items():
            if name == self.Meta.primary:
                if self._primary_kwargs:
                    child = field.child
                    kwargs = {**child._kwargs, **self._primary_kwargs}
                    field = type(child)(*child._args, many=True, context=self.context, **kwargs)
                ret[name] = field.to_representation(objects)
            elif name in self.relations_to_sideload:
                ret[name] = field.to_representation(
                    field._get_related_objects(objects, self.relations_to_sideload[name])
                )
        return ret


# the name of 2.x, still accepted
SideLoadableSerializer = SideloadableSerializer
