from django.urls import path

from . import views

urlpatterns = [
    path('cycles/',                        views.ReviewCycleListCreateView.as_view(), name='review-cycle-list'),
    path('cycles/<uuid:pk>/',              views.ReviewCycleDetailView.as_view(),     name='review-cycle-detail'),
    path('cycles/<uuid:pk>/preview/',      views.CyclePreviewView.as_view(),          name='review-cycle-preview'),
    path('cycles/<uuid:pk>/launch/',       views.CycleLaunchView.as_view(),           name='review-cycle-launch'),

    path('rating-scales/',                 views.RatingScaleListView.as_view(),       name='rating-scale-list'),
    path('rating-scales/<uuid:pk>/',       views.RatingScaleDetailView.as_view(),     name='rating-scale-detail'),
    path('templates/',                     views.ReviewTemplateListView.as_view(),    name='review-template-list'),
    path('templates/<uuid:pk>/',           views.ReviewTemplateDetailView.as_view(),  name='review-template-detail'),

    path('goals/me/',                      views.MyGoalsView.as_view(),               name='my-goals'),
    path('goals/me/<uuid:pk>/',            views.MyGoalDetailView.as_view(),          name='my-goal-detail'),

    path('reviews/me/',                    views.MyReviewView.as_view(),              name='my-review'),
    path('reviews/me/submit/',             views.SubmitMyReviewView.as_view(),        name='submit-my-review'),

    path('reviews/team/',                  views.TeamReviewListView.as_view(),        name='team-review-list'),
    path('reviews/hr-queue/',              views.HRReviewQueueView.as_view(),         name='hr-review-queue'),
    path('reviews/approvals/',             views.ApprovalQueueView.as_view(),         name='appraisal-approval-queue'),

    path('reviews/<uuid:pk>/',                    views.ManagerReviewDetailView.as_view(), name='manager-review-detail'),
    path('reviews/<uuid:pk>/submit/',             views.SubmitManagerReviewView.as_view(), name='submit-manager-review'),
    path('reviews/<uuid:pk>/return/',             views.ReturnReviewView.as_view(),        name='return-review'),
    path('reviews/<uuid:pk>/goals/',              views.ReviewGoalsView.as_view(),         name='review-goals'),
    path('reviews/<uuid:pk>/goals/<uuid:goal_id>/', views.ReviewGoalDetailView.as_view(),  name='review-goal-detail'),
    path('reviews/<uuid:pk>/attachments/',        views.ReviewAttachmentListView.as_view(), name='review-attachments'),
    path('reviews/<uuid:pk>/attachments/<uuid:attachment_id>/', views.ReviewAttachmentDetailView.as_view(),
         name='review-attachment-detail'),

    path('reviews/<uuid:pk>/calibrate/',          views.CalibrateReviewView.as_view(),     name='calibrate-review'),
    path('reviews/<uuid:pk>/return-to-manager/',  views.ReturnToManagerView.as_view(),     name='return-review-to-manager'),
    path('reviews/<uuid:pk>/assign-reviewer/',    views.AssignReviewerView.as_view(),      name='assign-review-reviewer'),
    path('reviews/<uuid:pk>/approve/',            views.ApproveReviewView.as_view(),       name='approve-review'),
    path('reviews/<uuid:pk>/return-to-hr/',       views.ReturnToHRView.as_view(),          name='return-review-to-hr'),
    path('reviews/<uuid:pk>/increment-decision/', views.IncrementDecisionView.as_view(),   name='review-increment-decision'),
    path('reviews/<uuid:pk>/promotion-decision/', views.PromotionDecisionView.as_view(),   name='review-promotion-decision'),
    path('reviews/<uuid:pk>/apply-increment/',    views.ApplyIncrementView.as_view(),      name='review-apply-increment'),
    path('reviews/<uuid:pk>/publish/',            views.PublishReviewView.as_view(),       name='publish-review'),
    path('reviews/<uuid:pk>/acknowledge/',        views.AcknowledgeReviewView.as_view(),   name='acknowledge-review'),
    path('reviews/<uuid:pk>/cancel/',             views.CancelReviewView.as_view(),        name='cancel-review'),

    path('feedback-requests/',                   views.FeedbackRequestListCreateView.as_view(), name='feedback-request-list'),
    path('feedback-requests/colleagues/',        views.FeedbackColleaguesView.as_view(),        name='feedback-colleagues'),
    path('feedback-requests/<uuid:pk>/respond/', views.FeedbackRequestRespondView.as_view(),    name='feedback-request-respond'),
    path('banner-summary/',                      views.AppraisalBannerSummaryView.as_view(),    name='appraisal-banner-summary'),
]
