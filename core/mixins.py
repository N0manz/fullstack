class DataMixin:
    """Provide shared pagination settings and page titles to template views."""

    title_page = None
    paginate_by = 12
    extra_context = None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return self.get_mixin_context(context)

    def get_mixin_context(self, context, **kwargs):
        if self.title_page is not None:
            context.setdefault("title", self.title_page)
        context.update(kwargs)
        return context
