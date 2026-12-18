from django.utils.translation import gettext_lazy as _
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiTypes,
)


class SideloadingAutoSchema(AutoSchema):
    override_parameters = []

    def get_override_parameters(self):
        if self.method == "GET":
            serializer_class = self.view.get_sideloading_serializer_class(request=getattr(self.view, "request", None))
            fields = {
                name: field
                for name, field in serializer_class._declared_fields.items()
                if name != serializer_class.Meta.primary
            }
            sideloading_keys = [name for name, field in fields.items() if not field.is_multi_source]
            multi_source_sideloading_items = {
                name: list(field.sources) for name, field in fields.items() if field.is_multi_source
            }
            examples = []
            if sideloading_keys:
                examples.append(
                    OpenApiExample(
                        name=_("Regular sideloading"),
                        value=",".join(sideloading_keys[:2]),
                        request_only=True,
                    )
                )
            for k, v in multi_source_sideloading_items.items():
                examples.append(
                    OpenApiExample(
                        name=_(f"Multi source sideloading for {k}"),
                        value=f"{k}[{','.join(v)}]",
                        request_only=True,
                    )
                )
            return [
                OpenApiParameter(
                    name="sideload",
                    type=OpenApiTypes.STR,
                    location=OpenApiParameter.QUERY,
                    many=True,
                    description=_(
                        "This option allows you to fetch related obejcts for all of the relations with a signle query. "
                        "Multi-source sideloadable fields can be filtered by the sources by declaring the required "
                        "sources in square brackets after the sideloading key. All available Mutli-source fields will "
                        "have an example provided with all available sources. The comma separated sources can be "
                        "ommited with the square brackets if all sources are to be sideloaded."
                    ),
                    enum=list(fields),
                    examples=examples,
                )
            ]
        return []
