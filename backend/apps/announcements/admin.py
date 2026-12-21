from django.contrib import admin

from .models import Announcement, AnnouncementReaction


class AnnouncementReactionInline(admin.TabularInline):
    model       = AnnouncementReaction
    extra       = 0
    readonly_fields = ('user', 'created_at')

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display  = ('title', 'status', 'priority', 'category', 'visibility', 'target_org_unit', 'target_branch', 'is_pinned', 'send_email', 'views_count', 'posted_by', 'published_at', 'created_at')
    list_filter   = ('status', 'priority', 'category', 'visibility', 'is_pinned', 'send_email')
    search_fields = ('title', 'body')
    # Status and the publish/archive stamps change only through services_publish (it also records recipients and notifies them).
    readonly_fields = ('views_count', 'status', 'published_at', 'published_by', 'archived_at', 'archived_by', 'created_at', 'updated_at')
    date_hierarchy = 'created_at'
    inlines       = [AnnouncementReactionInline]


@admin.register(AnnouncementReaction)
class AnnouncementReactionAdmin(admin.ModelAdmin):
    list_display  = ('announcement', 'user', 'created_at')
    search_fields = ('user__email', 'announcement__title')
    readonly_fields = ('created_at',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
