"""
The library's settings, in a REST_FRAMEWORK_SIDELOADING dict of the project's settings:

    REST_FRAMEWORK_SIDELOADING = {
        "DEFAULT_FILTER_BACKENDS": ["myproject.sideloading.ReadableFilter"],
    }

They are read when used, so that override_settings() works in tests.
"""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string

__all__ = []

DEFAULTS = {
    # filter backends for the SideloadFields that don't set filter_backends themselves: dotted paths or classes
    "DEFAULT_FILTER_BACKENDS": [],
    # document the responses of the actions that sideload as the plain response or the sideloaded one (drf-spectacular)
    "SCHEMA_INCLUDE_SIDELOADED_RESPONSES": False,
}


def _get_setting(name):
    project = getattr(settings, "REST_FRAMEWORK_SIDELOADING", {})
    # a misspelled key would leave its setting, a default filter backend for example, silently unset
    unknown = sorted(set(project) - set(DEFAULTS))
    if unknown:
        raise ImproperlyConfigured(
            f"REST_FRAMEWORK_SIDELOADING has unknown settings: {', '.join(unknown)}. "
            f"The settings are: {', '.join(DEFAULTS)}."
        )
    return project.get(name, DEFAULTS[name])


def _get_default_filter_backends():
    return [
        import_string(backend) if isinstance(backend, str) else backend
        for backend in _get_setting("DEFAULT_FILTER_BACKENDS")
    ]
