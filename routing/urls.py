from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("api/route/", views.RoutePlanView.as_view(), name="route-plan"),
    path("route/map/<str:map_key>/", views.route_map, name="route-map"),
]
