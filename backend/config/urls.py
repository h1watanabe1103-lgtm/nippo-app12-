"""URL configuration for the Django introduction project."""
from django.contrib import admin
from django.http import HttpResponse
from django.urls import path


def home(request):
    return HttpResponse("Django is running!")


urlpatterns = [
    path("", home, name="home"),
    path("admin/", admin.site.urls),
]
