from django.urls import path

from . import views

urlpatterns = [
    path('', views.home, name='fbp_home'),
    path('find/', views.find_code, name='fbp_find'),
    path('listings/', views.listings, name='fbp_listings'),
    path('listings/new/', views.listing_edit, name='fbp_listing_new'),
    path('listings/<int:pk>/', views.listing_edit, name='fbp_listing_edit'),
    path('listings/<int:pk>/delete/', views.listing_delete, name='fbp_listing_delete'),
    path('stock/', views.stock, name='fbp_stock'),
    path('stock/export/', views.stock_csv, name='fbp_stock_csv'),
    path('shipments/new/', views.shipment_new, name='fbp_shipment_new'),
    path('shipments/<int:pk>/', views.shipment, name='fbp_shipment'),
    path('shipments/<int:pk>/do/', views.shipment_action, name='fbp_shipment_do'),
    path('c/<str:code>/', views.carton, name='fbp_carton'),
]
