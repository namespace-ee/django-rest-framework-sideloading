"""The example project's API: the products and categories sideload their relations."""

from django.contrib import admin
from django.urls import include, path
from products.views import (
    CategoryViewSet,
    PartnerViewSet,
    ProductViewSet,
    SupplierViewSet,
)
from rest_framework import routers

router = routers.DefaultRouter()
router.register(r"products", ProductViewSet)
router.register(r"categories", CategoryViewSet)
router.register(r"suppliers", SupplierViewSet)
router.register(r"partners", PartnerViewSet)


urlpatterns = [path("admin/", admin.site.urls), path("", include(router.urls))]
