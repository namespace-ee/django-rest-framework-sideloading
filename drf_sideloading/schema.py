from django.utils.translation import gettext_lazy as _
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.plumbing import ResolvedComponent, build_array_type, build_object_type
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiTypes,
)

from drf_sideloading.mixins import SideloadableRelationsMixin
from drf_sideloading.settings import _get_setting

__all__ = ["SideloadingAutoSchema"]


class SideloadingAutoSchema(AutoSchema):
    """
    Documents the sideload query parameter of the actions that sideload, next to the view's own parameters. With
    DRF_SIDELOADING["SCHEMA_INCLUDE_SIDELOADED_RESPONSES"], their responses are documented as the plain response or
    the sideloaded one: a oneOf, which code generated from the schema has to tell apart.
    """

    def _is_sideloading_operation(self):
        # as the project's DEFAULT_SCHEMA_CLASS it documents views without sideloading too, as AutoSchema does
        if not isinstance(self.view, SideloadableRelationsMixin):
            return False
        action = getattr(self.view, "action", None)
        return self.method == "GET" and (action is None or action in self.view.sideloading_actions)

    def _get_sideloading_serializer_class(self):
        serializer_class = self.view.get_sideloading_serializer_class(request=getattr(self.view, "request", None))
        self.view._check_sideloading_serializer_class(serializer_class)
        return serializer_class

    def get_override_parameters(self):
        parameters = super().get_override_parameters()
        if not self._is_sideloading_operation():
            return parameters
        serializer_class = self._get_sideloading_serializer_class()
        fields = {
            name: field
            for name, field in serializer_class._declared_fields.items()
            if name != serializer_class.Meta.primary
        }
        sideloading_keys = [name for name, field in fields.items() if not field.is_multi_source]
        examples = []
        if sideloading_keys:
            examples.append(
                OpenApiExample(name=_("Regular sideloading"), value=",".join(sideloading_keys[:2]), request_only=True)
            )
        for name, field in fields.items():
            if field.is_multi_source:
                examples.append(
                    OpenApiExample(
                        name=_("Multi source sideloading for %(name)s") % {"name": name},
                        value=f"{name}[{','.join(field.sources)}]",
                        request_only=True,
                    )
                )
        multi_source = [
            f"`{name}[{','.join(field.sources)}]`" for name, field in fields.items() if field.is_multi_source
        ]
        description = _(
            "Related objects to include in the response, each under its own key next to the primary objects: a "
            "comma-separated list of %(names)s."
        ) % {"names": ", ".join(f"`{name}`" for name in fields)}
        if multi_source:
            description += " " + _(
                "A multi-source sideload can be limited to some of its sources, in square brackets after its name: "
                "%(selections)s. Without the brackets all its sources are included."
            ) % {"selections": ", ".join(multi_source)}
        return [
            *parameters,
            OpenApiParameter(
                name=self.view.sideloading_query_param_name,
                # one string, as the brackets of a multi-source sideload may hold commas: categories,suppliers[a,b]
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description=description,
                examples=examples,
            ),
        ]

    def _get_response_for_code(self, serializer, status_code, *args, **kwargs):
        # not part of drf-spectacular's documented API: its other arguments are passed on as given
        response = super()._get_response_for_code(serializer, status_code, *args, **kwargs)
        if not (
            _get_setting("SCHEMA_INCLUDE_SIDELOADED_RESPONSES")
            and self._is_sideloading_operation()
            and str(status_code).startswith("2")
        ):
            return response
        sideloaded = self._get_sideloaded_response_schema()
        for content in response.get("content", {}).values():
            content["schema"] = {"oneOf": [content["schema"], sideloaded]}
        return response

    def _get_sideloaded_response_schema(self):
        """
        The response to a sideloading request: an object with a list of the primary objects and a list for each
        sideload, a component named after the sideloading serializer; in a paginated list, the page's results.
        """
        serializer_class = self._get_sideloading_serializer_class()
        primary = serializer_class.Meta.primary
        properties = {}
        for name, field in serializer_class._declared_fields.items():
            serializer = field.child if name == primary else field.serializer_class()
            properties[name] = build_array_type(self.resolve_serializer(serializer, "response").ref)
        component = ResolvedComponent(
            # named as drf-spectacular names a serializer: its component_name, or the class name without "Serializer"
            name=self._get_serializer_name(serializer_class(), "response"),
            type=ResolvedComponent.SCHEMA,
            object=serializer_class,
            schema=build_object_type(properties=properties, required=[primary]),
        )
        self.registry.register_on_missing(component)
        paginator = self._get_paginator() if self._is_list_view() else None
        return paginator.get_paginated_response_schema(component.ref) if paginator else component.ref
