from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .progress_views import GameProgressViewSet

router = DefaultRouter()
# ``/x.json`` would hand every action an unexpected ``format`` argument (500)
router.include_format_suffixes = False
router.register(r"", GameProgressViewSet, basename="game-progress")

urlpatterns = [
    path("", include(router.urls)),
]
