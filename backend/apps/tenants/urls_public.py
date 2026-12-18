from django.urls import path

from apps.recruitment.views_applications import PublicApplicationView
from apps.tenants.views_public import PublicPlansView, PublicRegistrationStatusView, PublicRegistrationView

urlpatterns = [
    path('plans/', PublicPlansView.as_view(), name='public-plans'),
    path('registrations/', PublicRegistrationView.as_view(), name='public-registration'),
    path('registrations/<str:reference>/', PublicRegistrationStatusView.as_view(), name='public-registration-status'),
    # Job application through a company's shareable link (any company with Recruitment enabled).
    path('apply/<str:company>/<str:token>/', PublicApplicationView.as_view(), name='public-application'),
]
