from django.urls import path

from . import export, vaccine_views, views

urlpatterns = [
    path('', views.home, name='home'),                                   # sends each person to their own home
    path('worker/', views.role_home, {'which': 'worker'}, name='worker_home'),
    path('supervisor/', views.role_home, {'which': 'supervisor'}, name='supervisor_home'),
    path('owner/', views.role_home, {'which': 'owner'}, name='owner_home'),
    path('worker/entries/', views.recent, name='recent'),
    path('waiting/', views.waiting, name='waiting'),
    path('notes/', views.notes, name='notes'),
    path('notes/new/', views.note_new, name='note_new'),
    path('notes/<int:pk>/resolve/', views.note_resolve, name='note_resolve'),
    path('vaccines/', vaccine_views.vaccines, name='vaccines'),
    path('vaccines/plan/', vaccine_views.vaccine_plan, name='vaccine_plan'),
    path('vaccines/<int:pk>/given/', vaccine_views.vaccine_given, name='vaccine_given'),
    path('vaccines/<int:pk>/remove/', vaccine_views.vaccine_remove, name='vaccine_remove'),
    path('worker/add/', views.add_actions, name='add'),
    path('more/', views.more, name='more'),
    path('owner/export/', export.export_page, name='export'),
    path('houses/', views.houses, name='houses'),
    path('sw.js', views.service_worker, name='sw'),
    path('batch/<int:pk>/', views.batch_detail, name='batch'),
    path('batch/<int:pk>/daily/', views.daily_entry, name='daily'),
    path('batch/<int:pk>/feed/', views.feed_entry, name='feed'),
    path('batch/<int:pk>/lights/', views.lights_entry, name='lights'),
    path('batch/<int:pk>/weekly/', views.weekly_entry, name='weekly'),
]
