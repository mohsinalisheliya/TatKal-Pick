from django.urls import path

from . import views

urlpatterns = [
    path('', views.bill_list, name='bill_list'),
    path('add/', views.bill_add, name='bill_add'),
    path('extract/', views.bill_extract, name='bill_extract'),
    path('export/', views.bill_csv, name='bill_csv'),
    path('batches/', views.batches_for, name='bill_batches'),
    path('<int:pk>/', views.bill_view, name='bill_view'),
    path('<int:pk>/edit/', views.bill_edit, name='bill_edit'),
    path('<int:pk>/delete/', views.bill_delete, name='bill_delete'),
    path('<int:pk>/paid/', views.bill_paid, name='bill_paid'),
    path('<int:pk>/files/add/', views.file_add, name='bill_file_add'),
    path('file/<int:pk>/', views.file_open, name='bill_file'),
    path('file/<int:pk>/delete/', views.file_delete, name='bill_file_delete'),
]
