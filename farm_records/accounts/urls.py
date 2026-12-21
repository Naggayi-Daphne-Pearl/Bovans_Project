from django.urls import path

from . import team, views

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('password/', views.change_password, name='password'),
    path('team/', team.team, name='team'),
    path('team/new/', team.team_new, name='team_new'),
    path('team/<int:pk>/', team.team_edit, name='team_edit'),
]
