import importlib.util
import re

from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from drf_sideloading.serializers import SideLoadableSerializer


class SideloadableRelationsMixin:
    """
    Serializes list and retrieve responses with `sideloading_serializer_class` when the request asks for sideloads.

    The view's own list() and retrieve() stay in charge: only the serializer they get is another one.
    """

    sideloading_query_param_name = "sideload"
    sideloading_serializer_class = None
    if importlib.util.find_spec("drf_spectacular") is not None:
        from drf_sideloading.schema import SideloadingAutoSchema

        # note: if required, the user can overwrite the schema
        schema = SideloadingAutoSchema()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if hasattr(self, "add_sideloading_prefetch_filter"):
            # ignoring it would sideload objects that it used to leave out
            raise ValueError(
                f"'{type(self).__name__}' add_sideloading_prefetch_filter() is not supported, "
                "override SideloadField.filter_queryset() instead"
            )
        self.check_sideloading_serializer_class(self.sideloading_serializer_class)

    def check_sideloading_serializer_class(self, serializer_class):
        if not serializer_class:
            raise ValueError(f"'{type(self).__name__}' sideloading_serializer_class not found")
        if not issubclass(serializer_class, SideLoadableSerializer):
            raise ValueError(
                f"'{type(self).__name__}' sideloading_serializer_class must be a SideLoadableSerializer subclass"
            )
        serializer_class.check_setup()

    def get_sideloading_serializer_class(self, request=None):
        """Override to sideload differently depending on the request, for example on its version."""
        return self.sideloading_serializer_class

    @property
    def is_sideloadable(self):
        # generic views without a viewset have no action
        return self.request.method == "GET" and getattr(self, "action", None) in (None, "list", "retrieve")

    def get_serializer(self, *args, **kwargs):
        sideload = self.request.query_params.get(self.sideloading_query_param_name)
        if not (sideload and args and self.is_sideloadable):
            return super().get_serializer(*args, **kwargs)

        serializer_class = self.get_sideloading_serializer_class(request=self.request)
        self.check_sideloading_serializer_class(serializer_class)
        return serializer_class(
            list(args[0]) if kwargs.get("many") else [args[0]],
            relations_to_sideload=self.get_relations_to_sideload(sideload, serializer_class().sideload_fields),
            context=self.get_serializer_context(),
        )

    def get_relations_to_sideload(self, sideload, fields):
        """Parse `categories,suppliers[main,backup]` into {"categories": None, "suppliers": ["main", "backup"]}."""
        relations = {}
        for param in re.split(r",\s*(?![^\[\]]*\])", sideload):
            name, bracket, keys = param.partition("[")
            if name not in fields:
                self.fail_sideload(_("'%(name)s' is not one of the available choices.") % {"name": name})
            relations[name] = self.get_source_keys(name, fields[name], keys.rstrip("]")) if bracket else None
        return relations

    def get_source_keys(self, name, field, keys):
        if not keys:
            self.fail_sideload(_("'%(name)s' source can not be empty.") % {"name": name})
        if not field.is_multi_source:
            self.fail_sideload(_("'%(name)s' is not a multi source field.") % {"name": name})
        keys = keys.split(",")
        invalid = ", ".join(key for key in keys if key not in field.sources)
        if invalid:
            self.fail_sideload(_("'%(name)s' sources %(keys)s are not defined.") % {"name": name, "keys": invalid})
        return keys

    def fail_sideload(self, message):
        raise ValidationError({self.sideloading_query_param_name: [message]})
