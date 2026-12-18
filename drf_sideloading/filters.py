class BaseSideloadFilter:
    """
    A filter backend for sideloads, like a view's filter backend: it limits which objects a sideload may return.

    Override filter_sideload_queryset(). It gets the request and the field's queryset as declared, the model's default
    manager if it has none, without its prefetches; narrowing that doesn't depend on the request belongs in the field's
    queryset or in a Prefetch source. So its result is the same for every field declared with that queryset, and it is
    computed once per request.
    """

    def filter_sideload_queryset(self, request, queryset):
        return queryset


def filter_queryset(request, queryset, filter_backends, declared, key):
    """
    The queryset limited by the filter backends: queryset.filter(pk__in=<the backends' result>).

    The backends run once per request for each declared queryset (told apart by key) and list of backends, on that
    queryset, and their result is kept as a primary key subquery. So every sideload declared with that queryset shares
    it, and what the backends cost in Python (permission checks, for example) is paid once; the subquery is part of
    each query that loads such a sideload.
    """
    filter_backends = tuple(filter_backends)
    if not filter_backends:
        return queryset
    # without a request (a serializer used outside a view) there is nothing to share it with
    cache = request.__dict__.setdefault("_sideload_filter_results", {}) if request is not None else {}
    key = (key, filter_backends)
    if key not in cache:
        objects = declared
        for backend in filter_backends:
            objects = backend().filter_sideload_queryset(request, objects)
        cache[key] = objects.values("pk")
    return queryset.filter(pk__in=cache[key])
