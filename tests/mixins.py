class OtherMixin:
    """A mixin that needs the view's action set when its serializer class is asked for."""

    def get_serializer_class(self):
        if not hasattr(self, "action"):
            raise AttributeError("Action is not available")
        return super().get_serializer_class()
