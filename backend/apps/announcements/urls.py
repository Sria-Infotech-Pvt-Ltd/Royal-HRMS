from django.urls import path

from .views import (
    AnnouncementDetailView,
    AnnouncementListCreateView,
    AnnouncementReactView,
    AnnouncementViewTrackView,
)
from .views_attachments import AnnouncementAttachmentDownloadView
from .views_lifecycle import AnnouncementArchiveView, AnnouncementPublishView, AnnouncementReadView
from .views_manage import AnnouncementManageListView

urlpatterns = [
    path('',             AnnouncementListCreateView.as_view(), name='announcement-list-create'),
    path('manage/',      AnnouncementManageListView.as_view(), name='announcement-manage'),
    path('<int:pk>/',    AnnouncementDetailView.as_view(),     name='announcement-detail'),
    path('<int:pk>/react/', AnnouncementReactView.as_view(),   name='announcement-react'),
    path('<int:pk>/view/',  AnnouncementViewTrackView.as_view(), name='announcement-view'),
    path('<int:pk>/read/',  AnnouncementReadView.as_view(),    name='announcement-read'),
    path('<int:pk>/publish/', AnnouncementPublishView.as_view(), name='announcement-publish'),
    path('<int:pk>/archive/', AnnouncementArchiveView.as_view(), name='announcement-archive'),
    path('<int:pk>/attachments/<uuid:attachment_id>/download/', AnnouncementAttachmentDownloadView.as_view(), name='announcement-attachment-download'),
]
