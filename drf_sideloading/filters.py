class BaseSideloadFilter:
    """
    A filter backend for sideloads, like a view's filter backend: it limits which objects a sideload may return.

    Override filter_sideload_queryset(). It gets the request and a queryset of the sideloaded model's default manager,
    not the SideloadField: narrowing that doesn't depend on the request belongs in the field's queryset or in a
    Prefetch source. So its result is the same for every sideload of that model, and it is computed once per request.
    """

    def filter_sideload_queryset(self, request, queryset):
        return queryset


def filter_queryset(request, queryset, filter_backends):
    """
    The queryset limited by the filter backends: queryset.filter(pk__in=<the backends' result>).

    The backends run once per request for each model and list of backends, on the model's default manager, and their
    result is kept as a primary key subquery. So every sideload of a model in a request shares it, and what the
    backends cost (permission checks, for example) is paid once.
    """
    filter_backends = tuple(filter_backends)
    if not filter_backends:
        return queryset
    # without a request (a serializer used outside a view) there is nothing to share it with
    cache = request.__dict__.setdefault("_sideload_filter_results", {}) if request is not None else {}
    key = (queryset.model, filter_backends)
    if key not in cache:
        objects = queryset.model._default_manager.all()
        for backend in filter_backends:
            objects = backend().filter_sideload_queryset(request, objects)
        cache[key] = objects.values("pk")
    return queryset.filter(pk__in=cache[key])
