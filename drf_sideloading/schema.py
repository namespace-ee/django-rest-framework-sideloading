from django.utils.translation import gettext_lazy as _
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiTypes,
)


class SideloadingAutoSchema(AutoSchema):
    """Documents the sideload query parameter of the actions that sideload, next to the view's own parameters."""

    def get_override_parameters(self):
        parameters = super().get_override_parameters()
        action = getattr(self.view, "action", None)
        if self.method != "GET" or (action is not None and action not in self.view.sideloading_actions):
            return parameters
        serializer_class = self.view.get_sideloading_serializer_class(request=getattr(self.view, "request", None))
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
        return [
            *parameters,
            OpenApiParameter(
                name=self.view.sideloading_query_param_name,
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                many=True,
                description=_(
                    "Related objects to include in the response, each under its own key next to the primary objects. "
                    "A multi-source sideload can be limited to some of its sources, in square brackets after its "
                    "name; the example for each multi-source sideload lists all its sources. Without the brackets "
                    "all its sources are included."
                ),
                enum=list(fields),
                examples=examples,
            ),
        ]
