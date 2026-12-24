from django.urls import path

from . import views

urlpatterns = [
    path('', views.sticker_home, name='stickers_home'),
    path('save/', views.design_save, name='sticker_save'),
    path('delete/', views.design_delete, name='sticker_delete'),
    path('examples/', views.design_examples, name='sticker_examples'),
    path('profile/save/', views.profile_save, name='sticker_profile_save'),
    path('profile/delete/', views.profile_delete, name='sticker_profile_delete'),
    path('qr/', views.qr_png, name='sticker_qr'),
    path('reset/', views.design_reset, name='sticker_reset'),
]
