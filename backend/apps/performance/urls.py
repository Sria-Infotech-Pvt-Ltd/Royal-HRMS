"""Included at /api/ — two prefixes, one per SaaS module (see apps.tenants.feature_gate)."""
from django.urls import path

from apps.performance import views as v

P, A = 'performance/', 'appraisals/'

urlpatterns = [
    # Performance Management ('performance')
    path(P + 'goals/', v.GoalListCreateView.as_view(), name='performance-goals'),
    path(P + 'goals/<uuid:pk>/', v.GoalDetailView.as_view(), name='performance-goal-detail'),
    path(P + 'goals/<uuid:pk>/progress/', v.GoalProgressView.as_view(), name='performance-goal-progress'),
    path(P + 'goals/<uuid:pk>/feedback/', v.GoalFeedbackView.as_view(), name='performance-goal-feedback'),
    path(P + 'goals/<uuid:pk>/verify/', v.GoalVerifyView.as_view(), name='performance-goal-verify'),
    path(P + 'settings/', v.PerformanceSettingsView.as_view(), name='performance-settings'),
    path(P + 'feedback/', v.FeedbackListCreateView.as_view(), name='performance-feedback'),
    path(P + 'employees/', v.EmployeePickerView.as_view(), name='performance-employees'),
    path(P + 'my/', v.MyPerformanceView.as_view(), name='performance-my'),
    path(P + 'team/', v.TeamPerformanceView.as_view(), name='performance-team'),
    path(P + 'dashboard/', v.PerformanceDashboardView.as_view(), name='performance-dashboard'),
    path(P + 'reports/', v.PerformanceReportView.as_view(), name='performance-reports'),
    # Appraisal Cycles ('appraisal')
    path(A + 'scales/', v.ScaleListCreateView.as_view(), name='appraisal-scales'),
    path(A + 'scales/<uuid:pk>/', v.ScaleDetailView.as_view(), name='appraisal-scale-detail'),
    path(A + 'templates/', v.TemplateListCreateView.as_view(), name='appraisal-templates'),
    path(A + 'templates/<uuid:pk>/', v.TemplateDetailView.as_view(), name='appraisal-template-detail'),
    path(A + 'templates/<uuid:pk>/duplicate/', v.TemplateDuplicateView.as_view(), name='appraisal-template-duplicate'),
    path(A + 'cycles/', v.CycleListCreateView.as_view(), name='appraisal-cycles'),
    path(A + 'cycles/<uuid:pk>/', v.CycleDetailView.as_view(), name='appraisal-cycle-detail'),
    path(A + 'cycles/<uuid:pk>/preview/', v.CyclePreviewView.as_view(), name='appraisal-cycle-preview'),
    path(A + 'cycles/<uuid:pk>/<str:action>/', v.CycleActionView.as_view(), name='appraisal-cycle-action'),
    path(A + 'records/', v.AppraisalListView.as_view(), name='appraisal-records'),
    path(A + 'records/<uuid:pk>/', v.AppraisalDetailView.as_view(), name='appraisal-record-detail'),
    path(A + 'records/<uuid:pk>/<str:action>/', v.AppraisalActionView.as_view(), name='appraisal-record-action'),
    path(A + 'my/', v.MyAppraisalsView.as_view(), name='appraisal-my'),
    path(A + 'dashboard/', v.AppraisalDashboardView.as_view(), name='appraisal-dashboard'),
    path(A + 'reports/', v.AppraisalReportView.as_view(), name='appraisal-reports'),
]
