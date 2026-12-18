from django.apps import AppConfig


class TestsConfig(AppConfig):
    name = "tests"
    verbose_name = "Tests"
    # what its migrations use, on every supported Django
    default_auto_field = "django.db.models.AutoField"
