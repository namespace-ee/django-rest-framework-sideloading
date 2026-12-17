import re

from django.utils.translation import gettext_lazy as _
from drf_spectacular.extensions import OpenApiSerializerFieldExtension
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.plumbing import build_array_type
from drf_spectacular.utils import OpenApiExample, OpenApiParameter


class SideloadFieldExtension(OpenApiSerializerFieldExtension):
    """Describes a SideloadField as a list of the objects that its serializer renders."""

    target_class = "drf_sideloading.fields.SideloadField"
    match_subclasses = True

    def map_serializer_field(self, auto_schema, direction):
        return build_array_type(auto_schema.resolve_serializer(self.target.serializer_class, direction).ref)


class SideloadingAutoSchema(AutoSchema):
    def get_override_parameters(self):
        if not self.view.is_sideloadable:
            return []

        serializer_class = self.view.get_sideloading_serializer_class(request=self.view.request)
        fields = serializer_class().sideload_fields
        single_source = [name for name, field in fields.items() if not field.is_multi_source]
        multi_source = {name: list(field.sources) for name, field in fields.items() if field.is_multi_source}

        items = {"type": "string", "enum": list(fields)}
        examples = []
        if single_source:
            examples.append(OpenApiExample(name=_("Regular sideloading"), value=single_source[:2], request_only=True))
        if multi_source:
            items = {"anyOf": [items, {"type": "string", "pattern": selection_pattern(multi_source)}]}
        for name, keys in multi_source.items():
            examples.append(
                OpenApiExample(
                    name=_("Multi source sideloading for %(name)s") % {"name": name},
                    value=[f"{name}[{','.join(keys)}]"],
                    request_only=True,
                )
            )
        return [
            OpenApiParameter(
                name=self.view.sideloading_query_param_name,
                type={"type": "array", "items": items},
                location=OpenApiParameter.QUERY,
                explode=False,
                description=_(
                    "Includes the related objects of the selected relations in the response. The sources of a multi "
                    "source relation can be selected in square brackets after its name, all of them are included "
                    "by default."
                ),
                examples=examples,
            )
        ]


def selection_pattern(multi_source):
    """Matches `users[created_by,sender]`, with any of the source keys of each relation."""
    selections = []
    for name, keys in multi_source.items():
        key = f"({'|'.join(re.escape(key) for key in keys)})"
        selections.append(rf"{re.escape(name)}\[{key}(,\s*{key})*\]")
    return f"^({'|'.join(selections)})$"
