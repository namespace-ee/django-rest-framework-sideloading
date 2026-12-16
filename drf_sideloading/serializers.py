from rest_framework import serializers

from drf_sideloading.fields import SideloadField


class SideLoadableSerializer(serializers.Serializer):
    """
    Serializes a list of primary objects together with the requested sideloads.

    relations_to_sideload - the requested field names, with the selected source keys or None for all of them.
    """

    def __init__(self, *args, relations_to_sideload=None, **kwargs):
        self.relations_to_sideload = relations_to_sideload or {}
        super().__init__(*args, **kwargs)

    @classmethod
    def many_init(cls, *args, **kwargs):
        raise NotImplementedError("Sideloadable serializer with many=True has not been implemented")

    @classmethod
    def check_setup(cls):
        if not getattr(getattr(cls, "Meta", None), "primary", None):
            raise ValueError("Sideloadable serializer must have a Meta class defined with the 'primary' field name!")
        if cls.Meta.primary not in cls._declared_fields:
            raise ValueError("Sideloadable serializer Meta.primary must point to a field in the serializer!")
        if hasattr(cls.Meta, "prefetches"):
            raise ValueError("Meta.prefetches is not supported, set the source and queryset of each SideloadField")
        for name, field in cls._declared_fields.items():
            if name == cls.Meta.primary:
                if not isinstance(field, serializers.ListSerializer):
                    raise ValueError(f"Primary field '{name}' must be a serializer with many=True")
            elif not isinstance(field, SideloadField):
                raise ValueError(f"Sideloadable field '{name}' must be a SideloadField")

    @property
    def sideload_fields(self):
        return {name: field for name, field in self.fields.items() if name != self.Meta.primary}

    @property
    def data(self):
        # a plain dict: the browsable API would render an edit form for the serializer of a ReturnDict
        return dict(super().data)

    def to_representation(self, instance):
        primary = self.Meta.primary
        data = {primary: self.fields[primary].to_representation(instance)}
        for name, field in self.sideload_fields.items():
            if name in self.relations_to_sideload:
                related_objects = field.get_related_objects(instance, self.relations_to_sideload[name])
                data[name] = field.to_representation(related_objects)
        return data
