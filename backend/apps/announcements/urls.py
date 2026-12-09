from django.urls import path

from .views import (
    AnnouncementDetailView,
    AnnouncementDismissView,
    AnnouncementListCreateView,
    AnnouncementReactView,
    AnnouncementViewTrackView,
)

urlpatterns = [
    path('',             AnnouncementListCreateView.as_view(), name='announcement-list-create'),
    path('<int:pk>/',    AnnouncementDetailView.as_view(),     name='announcement-detail'),
    path('<int:pk>/react/', AnnouncementReactView.as_view(),   name='announcement-react'),
    path('<int:pk>/view/',  AnnouncementViewTrackView.as_view(), name='announcement-view'),
    path('<int:pk>/dismiss/', AnnouncementDismissView.as_view(), name='announcement-dismiss'),
]
