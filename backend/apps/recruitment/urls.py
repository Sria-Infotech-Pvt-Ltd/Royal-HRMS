from django.urls import path

from .views import (
    CandidateBulkImportView,
    CandidateBulkImportSampleView,
    CandidateDetailView,
    CandidateEmailLogView,
    CandidateHRDecisionView,
    CandidateInterviewRoundDetailView,
    CandidateInterviewRoundsView,
    CandidateListCreateView,
    CandidateReopenView,
    CandidateReviewListView,
    CandidateStatsView,
    CandidateStatusChoicesView,
    CandidateStatusView,
    ReferralAllView,
    ReferralBonusApproveView,
    ReferralBonusDetailView,
    ReferralBonusListView,
    ReferralBonusPayView,
    ReferralListCreateView,
    ReferralRuleDetailView,
    ReferralRuleListCreateView,
    ResendPortalLoginView,
    SendCandidateEmailView,
    SendPortalLoginView,
)
from .views_applications import (
    ApplicationFormDefaultsView,
    ApplicationFormDetailView,
    ApplicationFormDuplicateView,
    ApplicationFormListCreateView,
    ApplicationFormPublishView,
    ApplicationFormStatusView,
    ApplicationLinkDetailView,
    ApplicationLinkListCreateView,
    CandidateApplicationResumeView,
    CandidateApplicationView,
)

urlpatterns = [
    path('candidates/',                                   CandidateListCreateView.as_view(),      name='candidate-list-create'),
    path('candidates/bulk-import/',                       CandidateBulkImportView.as_view(),        name='candidate-bulk-import'),
    path('candidates/bulk-import/sample/',                CandidateBulkImportSampleView.as_view(),  name='candidate-bulk-import-sample'),
    path('candidates/review/',                            CandidateReviewListView.as_view(),      name='candidate-review'),
    path('candidates/stats/',                             CandidateStatsView.as_view(),           name='candidate-stats'),
    path('candidates/status-choices/',                    CandidateStatusChoicesView.as_view(),   name='candidate-status-choices'),
    path('candidates/<int:pk>/',                          CandidateDetailView.as_view(),          name='candidate-detail'),
    path('candidates/<int:pk>/status/',                   CandidateStatusView.as_view(),          name='candidate-status'),
    path('candidates/<int:pk>/interviews/',               CandidateInterviewRoundsView.as_view(),      name='candidate-interviews'),
    path('candidates/<int:pk>/interviews/<int:round_id>/', CandidateInterviewRoundDetailView.as_view(), name='candidate-interview-round'),
    path('candidates/<int:pk>/reopen/',                   CandidateReopenView.as_view(),          name='candidate-reopen'),
    path('candidates/<int:pk>/application/',             CandidateApplicationView.as_view(),       name='candidate-application'),
    path('candidates/<int:pk>/application/resume/',      CandidateApplicationResumeView.as_view(), name='candidate-application-resume'),
    path('candidates/<int:pk>/hr-decision/',              CandidateHRDecisionView.as_view(),      name='candidate-hr-decision'),
    path('candidates/<str:pk>/send-email/',               SendCandidateEmailView.as_view(),       name='candidate-send-email'),
    path('candidates/<int:pk>/send-portal-login/',        SendPortalLoginView.as_view(),          name='candidate-send-portal-login'),
    path('candidates/<int:pk>/resend-portal-login/',      ResendPortalLoginView.as_view(),        name='candidate-resend-portal-login'),
    path('emails/',                                       CandidateEmailLogView.as_view(),        name='candidate-email-logs'),

    # Public application forms and links
    path('application-forms/',                            ApplicationFormListCreateView.as_view(),  name='application-form-list'),
    path('application-forms/defaults/',                   ApplicationFormDefaultsView.as_view(),    name='application-form-defaults'),
    path('application-forms/<int:pk>/',                   ApplicationFormDetailView.as_view(),      name='application-form-detail'),
    path('application-forms/<int:pk>/publish/',           ApplicationFormPublishView.as_view(),     name='application-form-publish'),
    path('application-forms/<int:pk>/duplicate/',         ApplicationFormDuplicateView.as_view(),   name='application-form-duplicate'),
    path('application-forms/<int:pk>/status/',            ApplicationFormStatusView.as_view(),      name='application-form-status'),
    path('application-links/',                            ApplicationLinkListCreateView.as_view(),  name='application-link-list'),
    path('application-links/<int:pk>/',                   ApplicationLinkDetailView.as_view(),      name='application-link-detail'),

    # Referrals
    path('referrals/',                                    ReferralListCreateView.as_view(),       name='referral-list-create'),
    path('referrals/all/',                                ReferralAllView.as_view(),              name='referral-all'),

    # Referral rules
    path('referral-rules/',                               ReferralRuleListCreateView.as_view(),   name='referral-rule-list-create'),
    path('referral-rules/<int:pk>/',                      ReferralRuleDetailView.as_view(),       name='referral-rule-detail'),

    # Referral bonuses
    path('referral-bonuses/',                             ReferralBonusListView.as_view(),        name='referral-bonus-list'),
    path('referral-bonuses/<int:pk>/',                    ReferralBonusDetailView.as_view(),      name='referral-bonus-detail'),
    path('referral-bonuses/<int:pk>/approve/',            ReferralBonusApproveView.as_view(),     name='referral-bonus-approve'),
    path('referral-bonuses/<int:pk>/pay/',                ReferralBonusPayView.as_view(),         name='referral-bonus-pay'),
]
 