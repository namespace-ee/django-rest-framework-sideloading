import importlib.util
import re
from typing import Dict, Optional

from django.core.exceptions import ImproperlyConfigured
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError

from drf_sideloading.fields import loaded_lookups
from drf_sideloading.serializers import UPGRADE, SideLoadableSerializer

# the view methods of drf-sideloading 2.x that a view may override, and what replaces them; only names no other mixin
# would use, so that a view isn't refused for an unrelated method of the same name
REMOVED_METHODS = {
    "add_sideloading_prefetch_filter": "limit sideloads with filter backends on their SideloadFields",
    "get_sideloading_serializer_context": "the sideloading serializer gets the view's get_serializer_context()",
    **dict.fromkeys(
        [
            "add_sideloading_prefetches",
            "get_sideloadable_object_as_queryset",
            "get_sideloadable_page",
            "get_sideloadable_page_from_queryset",
            "get_sideloadable_queryset",
            "get_sideloading_field_sources",
        ],
        "sideloading works through get_serializer(), and each sideload loads as its SideloadField says",
    ),
}


class SideloadableRelationsMixin:
    """
    Sideloading for a view: ?sideload=categories,suppliers adds the objects related to the primary objects to the
    response, rendered with sideloading_serializer_class.

    It works through get_serializer(): DRF's own list() and retrieve(), pagination included, sideload without changes.
    Only the actions in sideloading_actions sideload; a view without actions (a generic APIView) sideloads on every GET.
    A get_serializer() call with data, to validate input, never sideloads. Put the mixin before the view's DRF classes.
    """

    sideloading_query_param_name = "sideload"
    sideloading_serializer_class = None
    sideloading_actions = ("list", "retrieve")

    if importlib.util.find_spec("drf_spectacular") is not None:
        from drf_sideloading.schema import SideloadingAutoSchema

        # note: if required, the user can overwrite the schema
        schema = SideloadingAutoSchema()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for method, instead in REMOVED_METHODS.items():
            if hasattr(type(self), method):
                raise ImproperlyConfigured(
                    f"{type(self).__name__}.{method}() is not supported since drf-sideloading 3.0: {instead}. {UPGRADE}"
                )
        if self.sideloading_serializer_class is not None:
            self.check_sideloading_serializer_class(self.sideloading_serializer_class)

    def check_sideloading_serializer_class(self, sideloading_serializer_class):
        if not sideloading_serializer_class:
            raise ImproperlyConfigured(f"{type(self).__name__}: sideloading_serializer_class not found")
        if not issubclass(sideloading_serializer_class, SideLoadableSerializer):
            raise ImproperlyConfigured(
                f"{type(self).__name__}: sideloading_serializer_class must be a SideLoadableSerializer subclass"
            )
        sideloading_serializer_class.check_setup()

    def get_sideloading_serializer_class(self, request=None):
        """
        The class of the sideloading serializer: sideloading_serializer_class by default. Override it to pick one per
        request (e.g. admins get more sideloads).
        """
        if self.sideloading_serializer_class is None:
            raise ImproperlyConfigured(
                f"{type(self).__name__} should either set sideloading_serializer_class or override "
                "get_sideloading_serializer_class()"
            )
        return self.sideloading_serializer_class

    def get_sideloading_serializer(self, *args, **kwargs):
        serializer_class = self.get_sideloading_serializer_class(request=self.request)
        self.check_sideloading_serializer_class(serializer_class)
        kwargs.setdefault("context", self.get_serializer_context())
        return serializer_class(*args, **kwargs)

    def get_serializer(self, *args, **kwargs):
        """
        The sideloading serializer when the request asks for sideloads, else the view's own serializer. The primary
        objects are the instance the view passes: a page or queryset with many=True, a single object otherwise. The
        other arguments are for the primary serializer.
        """
        action = getattr(self, "action", None)
        if "data" in kwargs or len(args) > 1 or (action is not None and action not in self.sideloading_actions):
            return super().get_serializer(*args, **kwargs)
        relations_to_sideload = self.get_relations_to_sideload(self.request)
        instance = args[0] if args else kwargs.get("instance")
        # without an object to render there is nothing to sideload for
        if not relations_to_sideload or (instance is None and not kwargs.get("many")):
            return super().get_serializer(*args, **kwargs)
        kwargs.pop("instance", None)
        many = kwargs.pop("many", False)
        context = {"context": kwargs.pop("context")} if "context" in kwargs else {}
        return self.get_sideloading_serializer(
            instance,
            many_objects=many,
            relations_to_sideload=relations_to_sideload,
            loaded_lookups=getattr(self, "sideloading_loaded_lookups", None),
            primary_kwargs=kwargs,
            **context,
        )

    def filter_queryset(self, queryset):
        """
        Records what the primary objects will have loaded in full, so that a sideload without filtering takes its
        objects from them instead of querying again. DRF's list() and get_object() both come through here.
        """
        queryset = super().filter_queryset(queryset)
        # a filter backend may return a list: nothing is known about what it loaded
        self.sideloading_loaded_lookups = loaded_lookups(queryset) if isinstance(queryset, QuerySet) else None
        return queryset

    def get_relations_to_sideload(self, request) -> Optional[Dict]:
        """
        The requested sideloads, from the sideload query parameter of a GET or HEAD request, None if there are none:
        "categories,suppliers[main,backup]" becomes {"categories": None, "suppliers": ["main", "backup"]}. None selects
        every source of a multi-source sideload; selections of the same sideload add up.
        """
        if request is None or request.method not in ("GET", "HEAD"):
            return None
        sideload_parameter = request.query_params.get(self.sideloading_query_param_name)
        if not sideload_parameter:
            return None

        serializer_class = self.get_sideloading_serializer_class(request=request)
        # one chosen per request is checked here, before its fields are read
        self.check_sideloading_serializer_class(serializer_class)
        fields = {name: field for name, field in serializer_class._declared_fields.items()}
        fields.pop(serializer_class.Meta.primary, None)

        relations_to_sideload = {}
        for param in re.split(r",\s*(?![^\[\]]*\])", sideload_parameter):
            name, bracket, keys = param.partition("[")
            if name not in fields:
                self.fail_sideload(_("'%(name)s' is not one of the available choices.") % {"name": name})
            selected = self.get_source_keys(name, fields[name], keys.rstrip("]")) if bracket else None
            previous = relations_to_sideload.get(name, [])
            if selected is None or previous is None:
                relations_to_sideload[name] = None
            else:
                relations_to_sideload[name] = previous + [key for key in selected if key not in previous]
        return relations_to_sideload

    def get_source_keys(self, name, field, keys):
        if not keys:
            self.fail_sideload(_("'%(name)s' source can not be empty.") % {"name": name})
        if not field.is_multi_source:
            self.fail_sideload(_("'%(name)s' is not a multi source field.") % {"name": name})
        keys = re.split(r",\s*", keys)
        invalid = [key for key in keys if key not in field.sources]
        if invalid:
            self.fail_sideload(
                _("'%(name)s' sources %(keys)s are not defined.") % {"name": name, "keys": ", ".join(invalid)}
            )
        return keys

    def fail_sideload(self, message):
        raise ValidationError({self.sideloading_query_param_name: [message]})
