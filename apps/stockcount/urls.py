from django.urls import path

from . import views

urlpatterns = [
    path('', views.count_list, name='count_list'),
    path('new/', views.count_new, name='count_new'),
    path('sheet/', views.print_blank, name='count_print_blank'),
    path('<int:pk>/', views.count_sheet, name='count_sheet'),
    path('<int:pk>/print/', views.print_count, name='count_print'),
    path('<int:pk>/do/', views.count_action, name='count_action'),
    path('<int:pk>/csv/', views.count_csv, name='count_csv'),
    path('line/<int:pk>/', views.line_save, name='count_line'),
]
