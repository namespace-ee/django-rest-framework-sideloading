from drf_sideloading.filters import BaseSideloadFilter


class ActivePartnersFilter(BaseSideloadFilter):
    """Staff see every partner; everyone else only the active ones."""

    def filter_sideload_queryset(self, request, queryset, view):
        return queryset if request.user.is_staff else queryset.filter(is_active=True)
