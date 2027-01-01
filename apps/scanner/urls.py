from django.urls import path

from . import views

urlpatterns = [
    path('', views.home, name='scanner_home'),
    path('lookup/', views.lookup, name='scanner_lookup'),
]
