from django.urls import path

from .views import (
    NotificationListView,
    NotificationMarkAllReadView,
    NotificationMarkReadView,
    NotificationSettingsView,
    NotificationUnreadCountView,
)
from .views_birthday_wish import BirthdayWishView
from .views_catalog import NotificationSettingsCatalogView

urlpatterns = [
    path('',                           NotificationListView.as_view(),       name='notification-list'),
    path('unread-count/',              NotificationUnreadCountView.as_view(), name='notification-unread-count'),
    path('read-all/',                  NotificationMarkAllReadView.as_view(), name='notification-read-all'),
    path('birthday-wish/',             BirthdayWishView.as_view(),           name='notification-birthday-wish'),
    path('settings/',                  NotificationSettingsView.as_view(),   name='notification-settings'),
    path('settings/catalog/',          NotificationSettingsCatalogView.as_view(), name='notification-settings-catalog'),
    path('<str:notification_id>/read/', NotificationMarkReadView.as_view(),   name='notification-mark-read'),
]
