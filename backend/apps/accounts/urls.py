from django.urls import path
from apps.accounts.views_email_log import (
    EmailLogDetailView,
    EmailLogListView,
    EmailLogResendView,
)
from apps.accounts.views_designations import DesignationListView
from apps.accounts.views_reset_password import EmployeeInviteStatusView
from apps.accounts.views_admin_change_password import EmployeeChangePasswordView
from apps.accounts.views_password_management import (
    EmployeePasswordHistoryView, EmployeePasswordListView,
)
from apps.accounts.views_account_access import EmployeeAccountDisableView, EmployeeAccountEnableView
from apps.accounts.views_onboarding_status import (
    EmployeeOnboardingHistoryView, ResendInviteView,
)
from apps.accounts.views_external_api import ExternalEmployeeBasicListView, ExternalEmployeeDetailView
from apps.accounts.views.security import SignOutEveryoneView
from apps.accounts.views.email_design import EmailDesignImageView, EmailDesignPreviewView, EmailDesignTestSendView, EmailDesignView
from apps.accounts.views.email_design_presets import (
    ImportCreateView, ImportPreviewView, PresetDetailView, PresetListView, PresetMakeDefaultView,
)
from apps.accounts.views.email_shell_preview import EmailShellPreviewView
from apps.accounts.views.email_layout import (
    EmailLayoutPreviewView, EmailLayoutVersionDetailView, EmailLayoutVersionsView, EmailLayoutView,
)
from apps.accounts.views.letter_pdf_import import CertificateDesignFromFileView, PageDesignFromPdfView, PdfPagePreviewView
from apps.accounts.views.letter_page_designs import (
    PageDesignDetailView, PageDesignImageView, PageDesignListView, PageDesignUseForAllView,
)
from apps.accounts.views.letter_issue import (
    EmployeeIssuedLetterView, EmployeeLetterIssueView, EmployeeLetterPreviewView, EmployeeLettersView,
)
from apps.accounts.views.letters import (
    LetterDuplicateView, LetterPreviewView, LetterTemplateDetailView, LetterTemplateListView, LetterVersionDetailView, LetterVersionsView,
)
from apps.accounts.views.confirmation import (
    EmployeeConfirmationApplyNowView, EmployeeConfirmationCancelView, EmployeeConfirmationDocumentPreviewView, EmployeeConfirmationPreviewView, EmployeeConfirmationResendView,
    EmployeeConfirmationView,
)
from apps.accounts.views.my_letters import MyLetterFileView, MyLettersView
from apps.accounts.views.internship import (
    InternshipAttentionListView, InternshipConvertView, InternshipEndView, InternshipPeriodView,
)
from apps.accounts.views_personnel_actions import (
    ActionRequestApproveView,
    ActionRequestCancelView,
    ActionRequestListView,
    ActionRequestRejectView,
    EmployeeActionRequestsView,
)
from apps.accounts.views_hire import (
    HireActionDetailView,
    HireActionDocumentDetailView,
    HireActionDocumentListCreateView,
    HireActionListCreateView,
    HireActionPhotoView,
)
from apps.accounts.views_hire_complete import HireActionCompleteView
from apps.accounts.views_document_reading import (
    EmployeeDocumentConsentView, EmployeeDocumentReadingApplyView, EmployeeDocumentReadingView,
)
from apps.accounts.views_hire_scan import (
    HireDocumentConsentView, HireDocumentReadingApplyView, HireDocumentReadingView, HireRevealSensitiveView,
)
from apps.accounts.views_onboarding_hr import (
    HREmployeeCustomFieldFileValueView,
    HREmployeeOnboardingDocumentView,
    HREmployeeOnboardingSubmitView,
    HREmployeeOnboardingView,
)
from apps.accounts.views_education_experience import (
    EducationDetailView,
    EducationListView,
    ExperienceDetailView,
    ExperienceListView,
    HREmployeeEducationDetailView,
    HREmployeeEducationListView,
    HREmployeeExperienceDetailView,
    HREmployeeExperienceListView,
    HREmployeeTotalExperienceView,
    TotalExperienceView,
)
from apps.accounts.views_family_nomination import (
    FamilyMemberDetailView,
    FamilyMemberListView,
    HREmployeeFamilyMemberDetailView,
    HREmployeeFamilyMemberListView,
    HREmployeeNomineeDetailView,
    HREmployeeNomineeListView,
    NomineeDetailView,
    NomineeListView,
)
from apps.accounts.views_assets import (
    AssetDetailView,
    AssetListView,
    HREmployeeAssetDetailView,
    HREmployeeAssetListView,
)
from apps.accounts.views_family_nomination_save import FamilyNominationView, HREmployeeFamilyNominationView
from apps.accounts.views import (
    ApprovalWorkflowRuleView,
    AuditLogListView,
    CustomFieldFileValueView,
    DocumentTypeConfigPublicView,
    DocumentTypeConfigView,
    EmployeeApprovalMatrixView,
    ApproverOptionsView,
    ApproverPreviewView,
    OnboardingHrContactView,
    OnboardingLinkExchangeView,
    EmployeeApproverAssignmentsView,
    MyApprovalsView,
    EmployeeBulkImportView,
    EmployeeCodeSettingsView,
    EmployeeCodeSeriesListView,
    EmployeeCodeSeriesDetailView,
    EmployeeBankChangeReviewView,
    EmployeeEditDraftView,
    EmployeeEditDraftResumeView,
    PermissionTemplateListCreateView,
    PermissionTemplateDetailView,
    PermissionTemplateApplyView,
    EmployeeCustomFieldFileValueView,
    EmployeeDetailView,
    EmployeeDocumentView,
    EmployeeProfileDocumentView,
    EmployeeConfirmView,
    EmployeeActionHistoryView,
    EmployeeAuditTrailView,
    EmployeePromotionHistoryView,
    EmployeeRevealSensitiveView,
    EmployeeReportingManagerView,
    HRListView,
    ManagerListView,
    MyEmploymentLetterPdfView,
    MyProfileView,
    EducationExperienceFieldConfigView,
    OnboardingFieldConfigPublicView,
    OnboardingFieldConfigView,
    OnboardingSectionDetailView,
    OnboardingSectionListCreateView,
    OnboardingSectionPublicView,
    OnboardingView,
    OnboardingApprovalView,
    OnboardingDocumentVerifyView,
    CompanyDirectorDetailView,
    CompanyDirectorListCreateView,
    CompanyFinancialYearView,
    CompanyGSTRegistrationDetailView,
    CompanyGSTRegistrationListCreateView,
    CompanyPublicBrandingView,
    CompanyRetrieveUpdateView,
    EmployeeBulkImportSampleView,
    EmployeeBulkImportStatusView,
    DocumentDetailView,
    DocumentListCreateView,
    DocumentStatsView,
    EmployeeListCreateView,
    EmployeeStatsView,
    EmployeeHeadcountView,
    EmployeeBulkAssignManagerView,
    EmployeeBulkMoveOrgUnitView,
    JobTemplateListCreateView,
    JobTemplateDetailView,
    LoginView,
    LogoutView,
    OrgOverviewView,
    OrgUnitActivateView,
    OrgUnitDeactivateView,
    OrgUnitDetailView,
    OrgUnitListCreateView,
    PlacementDetailView,
    PositionActivateView,
    PositionDeactivateView,
    PositionPermissionsView,
    BaselinePermissionsView,
    EmployeePermissionsView,
    EmployeeAccessListView,
    PositionDetailView,
    PositionListCreateView,
    PositionPlacementEndView,
    PositionPlacementListCreateView,
    TokenRefreshAPIView,
    ForgotPasswordView,
    VerifyOTPView,
    ResetPasswordView,
    InviteCheckView,
    AdminResetCheckView,
    ChangePasswordView,
    PermissionListView,
    PermissionDetailView,
    SMTPSettingsListCreateView,
    SMTPSettingsDetailView,
    SMTPActivateView,
    SMTPDeactivateView,
    SMTPTestEmailView,
    EmailTemplateCategoryListCreateView,
    EmailTemplateCategoryDetailView,
    EmailTemplateListCreateView,
    EmailTemplateDetailView,
    EmailTemplatePreviewView,
    ResolveTemplateVariablesView,
)
from apps.accounts.views.employee_import import (
    EmployeeImportCommitView, EmployeeImportErrorsView, EmployeeImportInvitesRetryView, EmployeeImportInvitesView, EmployeeImportPreviewView,
    EmployeeImportTemplateView,
)
from apps.accounts.views.employee_import_job import (
    EmployeeImportJobCancelView, EmployeeImportJobDetailView, EmployeeImportJobErrorsView, EmployeeImportJobListCreateView,
)
from apps.accounts.views_position_change import (
    EmployeePositionChangeView, EmployeePositionHistoryView, PositionChangeApproveView, PositionChangeCancelView, PositionChangeDetailView,
    PositionChangeFormView, PositionChangeListCreateView, PositionChangeOptionsView, PositionChangeRejectView, PositionChangeSubmitView,
    PositionChangeTeamView,
)
from apps.accounts.views_position_change_documents import PositionChangeDocumentDetailView, PositionChangeDocumentListView
from apps.accounts.views_position_change_settings import (
    PositionChangeApproverDetailView, PositionChangeApproverListView, PositionChangeSettingsView,
)
from apps.accounts.views_position_editors import PositionDirectEditorDetailView, PositionDirectEditorListView
from apps.accounts.views_position_skills import PositionSkillsView
from apps.accounts.views_lifecycle import EmployeeAsOfView, EmployeeLifecycleTimelineView
from apps.accounts.views_profile_photo import ProfilePhotoView
from apps.accounts.views_theme import MyThemeView
from apps.accounts.views_my_access import MyAccessView
from apps.accounts.views_language import MyLanguageView
from apps.accounts.views_skills import MySkillCertificateView, MySkillDetailView, MySkillListCreateView
from apps.accounts.views_employee_directory import (
    EmployeeDirectoryFieldsView, EmployeeDirectoryListView, EmployeeDirectoryViewDetailView, EmployeeDirectoryViewsView,
)
from apps.accounts.views_employee_export import EmployeeExportFieldsView, EmployeeExportView
from apps.accounts.views_employee_skills import EmployeeSkillsView, SkillSuggestionsView
from apps.accounts.views_employment_change import (
    EmployeeNameCorrectionView, EmploymentChangeCancelView, EmploymentChangeView, NoticeRuleView,
)
from apps.accounts.views_employee_photo import EmployeePhotoView
from apps.accounts.views_time_exclusion import TimeExclusionView
from apps.accounts.views_pincode import PincodeLookupView, PincodesInDistrictView
from apps.accounts.views_location import CountryListView, DistrictListView, StateListView
from apps.accounts.views_ifsc import IfscLookupView

urlpatterns = [
    # Auth
    path('login/',           LoginView.as_view(),          name='login'),
    path('logout/',          LogoutView.as_view(),          name='logout'),
    path('token/refresh/',   TokenRefreshAPIView.as_view(), name='token-refresh'),
    path('forgot-password/', ForgotPasswordView.as_view(), name='forgot-password'),
    path('verify-otp/',      VerifyOTPView.as_view(),       name='verify-otp'),
    path('reset-password/',  ResetPasswordView.as_view(),   name='reset-password'),
    path('change-password/', ChangePasswordView.as_view(),  name='change-password'),
    path('security/sign-out-everyone/', SignOutEveryoneView.as_view(), name='security-sign-out-everyone'),
    path('invite/<uuid:token>/', InviteCheckView.as_view(), name='invite-check'),
    path('password-reset-link/<uuid:token>/', AdminResetCheckView.as_view(), name='admin-reset-check'),

    # External systems (API-key authenticated, not a real HRMS login)
    path('external/employees/', ExternalEmployeeBasicListView.as_view(), name='external-employee-list'),
    path('external/employees/<str:employee_id>/', ExternalEmployeeDetailView.as_view(), name='external-employee-detail'),

    # Employees
    path('employees/',                                           EmployeeListCreateView.as_view(),       name='employee-list-create'),
    path('employees/stats/',                                     EmployeeStatsView.as_view(),             name='employee-stats'),
    path('employees/headcount/',                                 EmployeeHeadcountView.as_view(),         name='employee-headcount'),
    path('employees/directory/',                                 EmployeeDirectoryListView.as_view(),     name='employee-directory'),
    path('employees/directory/fields/',                          EmployeeDirectoryFieldsView.as_view(),   name='employee-directory-fields'),
    path('employees/directory/views/',                           EmployeeDirectoryViewsView.as_view(),    name='employee-directory-views'),
    path('employees/directory/views/<uuid:pk>/',                 EmployeeDirectoryViewDetailView.as_view(), name='employee-directory-view'),
    path('employees/export/',                                    EmployeeExportView.as_view(),            name='employee-export'),
    path('employees/export/fields/',                             EmployeeExportFieldsView.as_view(),      name='employee-export-fields'),
    path('employees/bulk-assign-manager/',                       EmployeeBulkAssignManagerView.as_view(), name='employee-bulk-assign-manager'),
    path('employees/bulk-move-org-unit/',                        EmployeeBulkMoveOrgUnitView.as_view(),   name='employee-bulk-move-org-unit'),
    path('employees/bulk-import/',                               EmployeeBulkImportView.as_view(),       name='employee-bulk-import'),
    path('employees/bulk-import/sample/',                        EmployeeBulkImportSampleView.as_view(), name='employee-bulk-import-sample'),
    path('employees/bulk-import/status/<uuid:batch_id>/',        EmployeeBulkImportStatusView.as_view(), name='employee-bulk-import-status'),
    path('employees/bulk-import/template/',                      EmployeeImportTemplateView.as_view(),   name='employee-import-template'),
    path('employees/bulk-import/preview/',                       EmployeeImportPreviewView.as_view(),    name='employee-import-preview'),
    path('employees/bulk-import/errors/',                        EmployeeImportErrorsView.as_view(),     name='employee-import-errors'),
    path('employees/bulk-import/invites/<uuid:batch_id>/',        EmployeeImportInvitesView.as_view(),    name='employee-import-invites'),
    path('employees/bulk-import/invites/<uuid:batch_id>/retry/',  EmployeeImportInvitesRetryView.as_view(), name='employee-import-invites-retry'),
    path('employees/bulk-import/jobs/',                           EmployeeImportJobListCreateView.as_view(), name='employee-import-jobs'),
    path('employees/bulk-import/jobs/<uuid:job_id>/',             EmployeeImportJobDetailView.as_view(),  name='employee-import-job'),
    path('employees/bulk-import/jobs/<uuid:job_id>/errors/',      EmployeeImportJobErrorsView.as_view(),  name='employee-import-job-errors'),
    path('employees/bulk-import/jobs/<uuid:job_id>/cancel/',      EmployeeImportJobCancelView.as_view(),  name='employee-import-job-cancel'),
    path('employees/bulk-import/commit/',                        EmployeeImportCommitView.as_view(),     name='employee-import-commit'),
    path('employees/me/',                                        MyProfileView.as_view(),                name='my-profile'),
    path('employees/me/approvals/',                              MyApprovalsView.as_view(),              name='my-approvals'),
    path('employees/approver-options/',                          ApproverOptionsView.as_view(),          name='approver-options'),
    path('employees/approver-preview/',                          ApproverPreviewView.as_view(),          name='approver-preview'),
    path('employees/me/photo/',                                  ProfilePhotoView.as_view(),             name='my-profile-photo'),
    path('employees/me/theme/',                                  MyThemeView.as_view(),                  name='my-theme'),
    path('employees/me/access/',                                 MyAccessView.as_view(),                 name='my-access'),
    path('employees/me/language/',                               MyLanguageView.as_view(),               name='my-language'),
    path('employees/notice-rule/',                               NoticeRuleView.as_view(),               name='notice-rule'),
    path('employees/me/skills/',                                 MySkillListCreateView.as_view(),        name='my-skills'),
    path('employees/me/skills/<uuid:skill_id>/',                 MySkillDetailView.as_view(),            name='my-skill-detail'),
    path('employees/me/skills/<uuid:skill_id>/certificate/',     MySkillCertificateView.as_view(),       name='my-skill-certificate'),
    path('employees/<uuid:pk>/skills/',                          EmployeeSkillsView.as_view(),           name='employee-skills'),
    path('skills/suggestions/',                                  SkillSuggestionsView.as_view(),         name='skill-suggestions'),
    path('employees/me/employment-letter/',                      MyEmploymentLetterPdfView.as_view(),    name='my-employment-letter-pdf'),
    path('employees/hrs/',                                       HRListView.as_view(),                   name='employee-hr-list'),
    path('employees/managers/',                                  ManagerListView.as_view(),              name='employee-manager-list'),
    path('employees/<str:employee_id>/letters/',                  EmployeeLettersView.as_view(),          name='employee-letters'),
    path('employees/<str:employee_id>/letters/issued/<uuid:issued_id>/', EmployeeIssuedLetterView.as_view(),   name='employee-issued-letter'),
    path('employees/<str:employee_id>/letters/<slug:code>/preview/', EmployeeLetterPreviewView.as_view(),     name='employee-letter-preview'),
    path('employees/<str:employee_id>/letters/<slug:code>/issue/', EmployeeLetterIssueView.as_view(),         name='employee-letter-issue'),
    path('employees/<str:employee_id>/promotions/',               EmployeePromotionHistoryView.as_view(), name='employee-promotion-history'),
    path('employees/<str:employee_id>/position-change/',          EmployeePositionChangeView.as_view(),   name='employee-position-change'),
    path('employees/<str:employee_id>/position-change/form/',     PositionChangeFormView.as_view(),       name='position-change-form'),
    path('employees/<str:employee_id>/position-change/options/',  PositionChangeOptionsView.as_view(),    name='position-change-options'),
    path('employees/<str:employee_id>/position-history/',         EmployeePositionHistoryView.as_view(),  name='employee-position-history'),
    path('position-changes/',                                     PositionChangeListCreateView.as_view(), name='position-change-list'),
    path('position-changes/team/',                                PositionChangeTeamView.as_view(),       name='position-change-team'),
    path('position-changes/settings/',                            PositionChangeSettingsView.as_view(),   name='position-change-settings'),
    path('position-changes/settings/approvers/',                  PositionChangeApproverListView.as_view(), name='position-change-approvers'),
    path('position-changes/settings/editors/',                    PositionDirectEditorListView.as_view(), name='position-direct-editors'),
    path('position-changes/settings/editors/<uuid:pk>/',          PositionDirectEditorDetailView.as_view(), name='position-direct-editor'),
    path('position-changes/settings/approvers/<uuid:pk>/',        PositionChangeApproverDetailView.as_view(), name='position-change-approver'),
    path('position-changes/<uuid:pk>/',                           PositionChangeDetailView.as_view(),     name='position-change-detail'),
    path('position-changes/<uuid:pk>/submit/',                    PositionChangeSubmitView.as_view(),     name='position-change-submit'),
    path('position-changes/<uuid:pk>/approve/',                   PositionChangeApproveView.as_view(),    name='position-change-approve'),
    path('position-changes/<uuid:pk>/reject/',                    PositionChangeRejectView.as_view(),     name='position-change-reject'),
    path('position-changes/<uuid:pk>/cancel/',                    PositionChangeCancelView.as_view(),     name='position-change-cancel'),
    path('position-changes/<uuid:pk>/documents/',                 PositionChangeDocumentListView.as_view(), name='position-change-documents'),
    path('position-changes/<uuid:pk>/documents/<uuid:document_id>/', PositionChangeDocumentDetailView.as_view(), name='position-change-document'),
    path('employees/<str:employee_id>/action-requests/',          EmployeeActionRequestsView.as_view(), name='employee-action-requests'),
    path('action-requests/',                                      ActionRequestListView.as_view(),      name='action-request-list'),
    path('action-requests/<uuid:pk>/approve/',                    ActionRequestApproveView.as_view(),   name='action-request-approve'),
    path('action-requests/<uuid:pk>/reject/',                     ActionRequestRejectView.as_view(),    name='action-request-reject'),
    path('action-requests/<uuid:pk>/cancel/',                     ActionRequestCancelView.as_view(),    name='action-request-cancel'),
    path('employees/<str:employee_id>/action-history/',           EmployeeActionHistoryView.as_view(), name='employee-action-history'),
    path('employees/<str:employee_id>/as-of/',                    EmployeeAsOfView.as_view(),             name='employee-as-of'),
    path('employees/<str:employee_id>/lifecycle-timeline/',       EmployeeLifecycleTimelineView.as_view(), name='employee-lifecycle-timeline'),
    path('employees/<str:employee_id>/audit-trail/',              EmployeeAuditTrailView.as_view(), name='employee-audit-trail'),
    path('employees/<str:employee_id>/reporting-manager/',       EmployeeReportingManagerView.as_view(), name='employee-reporting-manager'),
    path('employees/<str:employee_id>/approval-matrix/',         EmployeeApprovalMatrixView.as_view(),   name='employee-approval-matrix'),
    path('employees/<str:employee_id>/approver-assignments/',    EmployeeApproverAssignmentsView.as_view(), name='employee-approver-assignments'),
    path('employees/<str:employee_id>/documents/',               EmployeeProfileDocumentView.as_view(),  name='employee-documents'),
    path('employees/<str:employee_id>/photo/',                   EmployeePhotoView.as_view(),             name='employee-photo'),
    path('employees/<str:employee_id>/custom-file-fields/',      EmployeeCustomFieldFileValueView.as_view(), name='employee-custom-file-fields'),
    path('employees/<str:employee_id>/reveal-sensitive/',        EmployeeRevealSensitiveView.as_view(),  name='employee-reveal-sensitive'),
    path('employees/<str:key>/document-reading/',         EmployeeDocumentReadingView.as_view(),      name='employee-document-reading'),
    path('employees/<str:key>/document-reading/apply/',   EmployeeDocumentReadingApplyView.as_view(), name='employee-document-reading-apply'),
    path('employees/<str:key>/document-reading/consent/', EmployeeDocumentConsentView.as_view(),      name='employee-document-consent'),
    path('employees/internships/attention/',                      InternshipAttentionListView.as_view(),  name='internship-attention'),
    path('employees/<str:employee_id>/internship/period/',        InternshipPeriodView.as_view(),         name='internship-period'),
    path('employees/<str:employee_id>/internship/convert/',       InternshipConvertView.as_view(),        name='internship-convert'),
    path('employees/<str:employee_id>/internship/end/',           InternshipEndView.as_view(),            name='internship-end'),
    path('employees/<str:employee_id>/confirm/',                  EmployeeConfirmView.as_view(),          name='employee-confirm'),
    path('employees/<str:employee_id>/name-correction/',          EmployeeNameCorrectionView.as_view(),   name='employee-name-correction'),
    path('employees/<str:employee_id>/employment-changes/',       EmploymentChangeView.as_view(),         name='employee-employment-change'),
    path('employees/<str:employee_id>/employment-changes/<uuid:change_id>/cancel/', EmploymentChangeCancelView.as_view(),
         name='employee-employment-change-cancel'),
    path('employees/<str:employee_id>/time-exclusion/',           TimeExclusionView.as_view(),            name='employee-time-exclusion'),
    path('employees/<str:employee_id>/confirmation/',             EmployeeConfirmationView.as_view(),     name='employee-confirmation'),
    path('employees/<str:employee_id>/confirmation/preview/',     EmployeeConfirmationPreviewView.as_view(), name='employee-confirmation-preview'),
    path('employees/<str:employee_id>/confirmation/documents/<slug:kind>/preview/', EmployeeConfirmationDocumentPreviewView.as_view(),
         name='employee-confirmation-document-preview'),
    path('employees/<str:employee_id>/confirmation/resend/',      EmployeeConfirmationResendView.as_view(), name='employee-confirmation-resend'),
    path('employees/<str:employee_id>/confirmation/apply-now/',   EmployeeConfirmationApplyNowView.as_view(), name='employee-confirmation-apply-now'),
    path('employees/<str:employee_id>/confirmation/cancel/',      EmployeeConfirmationCancelView.as_view(), name='employee-confirmation-cancel'),
    path('me/letters/',                                           MyLettersView.as_view(),                name='my-letters'),
    path('me/letters/<uuid:letter_id>/',                          MyLetterFileView.as_view(),             name='my-letter-file'),
    path('employees/<str:employee_id>/bank-change/<str:decision>/', EmployeeBankChangeReviewView.as_view(), name='employee-bank-change-review'),
    path('employees/<str:employee_id>/edit-draft/',               EmployeeEditDraftView.as_view(),        name='employee-edit-draft'),
    path('employees/<str:employee_id>/edit-draft/resume/',        EmployeeEditDraftResumeView.as_view(),  name='employee-edit-draft-resume'),
    path('employees/<str:employee_id>/hr/',                      EmployeeDetailView.as_view(),           name='employee-hr-assign'),
    path('employees/<uuid:pk>/change-password/',                  EmployeeChangePasswordView.as_view(),   name='employee-change-password'),
    # Organization > Admin Changed Employee Passwords (the latest change above per employee, and each one's history).
    path('password-management/',                                  EmployeePasswordListView.as_view(),     name='employee-password-list'),
    path('password-management/employees/<uuid:pk>/history/',      EmployeePasswordHistoryView.as_view(),  name='employee-password-history'),
    path('employees/<uuid:pk>/account/disable/',                  EmployeeAccountDisableView.as_view(),   name='employee-account-disable'),
    path('employees/<uuid:pk>/account/enable/',                   EmployeeAccountEnableView.as_view(),    name='employee-account-enable'),
    path('employees/<uuid:pk>/resend-invite/',                    ResendInviteView.as_view(),             name='employee-resend-invite'),
    path('employees/<uuid:pk>/permissions/',                      EmployeePermissionsView.as_view(),      name='employee-permissions'),
    path('employees/<uuid:pk>/onboarding-history/',               EmployeeOnboardingHistoryView.as_view(), name='employee-onboarding-history'),
    path('employees/<uuid:pk>/invite-status/',                    EmployeeInviteStatusView.as_view(),     name='employee-invite-status'),
    path('employees/<str:employee_id>/',                         EmployeeDetailView.as_view(),           name='employee-detail'),

    # Onboarding (self-service wizard — unified view)
    path('onboarding/',                              OnboardingView.as_view(),         name='onboarding'),
    path('onboarding/step/<int:step>/',              OnboardingView.as_view(),         name='onboarding-step'),
    path('onboarding/documents/',                    EmployeeDocumentView.as_view(),   name='onboarding-documents'),
    path('onboarding/documents/<str:doc_id>/',       EmployeeDocumentView.as_view(),   name='onboarding-document-detail'),
    path('onboarding/custom-file-fields/',              CustomFieldFileValueView.as_view(), name='onboarding-custom-file-fields'),
    path('onboarding/custom-file-fields/<str:value_id>/', CustomFieldFileValueView.as_view(), name='onboarding-custom-file-field-detail'),
    path('onboarding/approvals/',                    OnboardingApprovalView.as_view(), name='onboarding-approvals'),
    path('onboarding/link/',                         OnboardingLinkExchangeView.as_view(), name='onboarding-link-exchange'),
    path('onboarding/hr-contact/',                   OnboardingHrContactView.as_view(),    name='onboarding-hr-contact'),
    path('onboarding/approvals/<str:user_id>/',      OnboardingApprovalView.as_view(), name='onboarding-approve'),
    path('onboarding/documents/<int:doc_id>/verify/', OnboardingDocumentVerifyView.as_view(), name='onboarding-document-verify'),
    path('onboarding/field-config/',                 OnboardingFieldConfigPublicView.as_view(), name='onboarding-field-config'),
    path(
        'onboarding/education-experience-field-config/',
        EducationExperienceFieldConfigView.as_view(), name='education-experience-field-config',
    ),
    path(
        'onboarding/education-experience-field-config/<str:config_id>/',
        EducationExperienceFieldConfigView.as_view(), name='education-experience-field-config-detail',
    ),
    path('onboarding/sections/',                     OnboardingSectionPublicView.as_view(),     name='onboarding-sections-public'),
    path('onboarding/document-type-config/',         DocumentTypeConfigPublicView.as_view(), name='onboarding-document-type-config'),


    path('onboarding/education/',                    EducationListView.as_view(),      name='onboarding-education'),
    path('onboarding/education/<str:pk>/',           EducationDetailView.as_view(),    name='onboarding-education-detail'),
    path('onboarding/experience/',                   ExperienceListView.as_view(),     name='onboarding-experience'),
    path('onboarding/experience/summary/',           TotalExperienceView.as_view(),    name='onboarding-experience-summary'),
    path('onboarding/experience/<str:pk>/',          ExperienceDetailView.as_view(),   name='onboarding-experience-detail'),


    path('onboarding/family-nomination/',            FamilyNominationView.as_view(),   name='onboarding-family-nomination'),
    path('onboarding/family/',                       FamilyMemberListView.as_view(),   name='onboarding-family'),
    path('onboarding/family/<str:pk>/',              FamilyMemberDetailView.as_view(), name='onboarding-family-detail'),
    path('onboarding/nominees/',                     NomineeListView.as_view(),        name='onboarding-nominees'),
    path('onboarding/nominees/<str:pk>/',            NomineeDetailView.as_view(),      name='onboarding-nominees-detail'),
    path('onboarding/assets/',                       AssetListView.as_view(),          name='onboarding-assets'),
    path('onboarding/assets/<str:pk>/',              AssetDetailView.as_view(),        name='onboarding-assets-detail'),

    # PIN code -> District/State lookup, used by the address fields in step
    # 0 of both wizards (see views_pincode.py).
    path('onboarding/pincode-lookup/<str:pincode>/', PincodeLookupView.as_view(),      name='onboarding-pincode-lookup'),
    path('onboarding/pincodes/',                    PincodesInDistrictView.as_view(),  name='onboarding-pincodes-in-district'),
    path('onboarding/location/states/',             StateListView.as_view(),           name='onboarding-location-states'),
    path('onboarding/location/districts/',          DistrictListView.as_view(),        name='onboarding-location-districts'),
    path('onboarding/location/countries/',          CountryListView.as_view(),         name='onboarding-location-countries'),
    path('onboarding/ifsc-lookup/<str:ifsc>/',       IfscLookupView.as_view(),         name='onboarding-ifsc-lookup'),

    # Onboarding — HR/Admin completes the wizard on an employee's behalf
    # (onboarding.edit permission). user_id-keyed, not employee_id-keyed —
    # see views_onboarding_hr.py's module docstring for why.
    path('onboarding/employees/<str:user_id>/',                     HREmployeeOnboardingView.as_view(),           name='onboarding-employee-summary'),
    path('onboarding/employees/<str:user_id>/step/<int:step>/',     HREmployeeOnboardingView.as_view(),           name='onboarding-employee-step'),
    path('onboarding/employees/<str:user_id>/submit/',              HREmployeeOnboardingSubmitView.as_view(),     name='onboarding-employee-submit'),
    path('onboarding/employees/<str:user_id>/documents/',           HREmployeeOnboardingDocumentView.as_view(),   name='onboarding-employee-documents'),
    path('onboarding/employees/<str:user_id>/custom-file-fields/',  HREmployeeCustomFieldFileValueView.as_view(), name='onboarding-employee-custom-file-fields'),
    path('onboarding/employees/<str:user_id>/education/',            HREmployeeEducationListView.as_view(),        name='onboarding-employee-education'),
    path('onboarding/employees/<str:user_id>/education/<str:pk>/',   HREmployeeEducationDetailView.as_view(),      name='onboarding-employee-education-detail'),
    path('onboarding/employees/<str:user_id>/experience/',           HREmployeeExperienceListView.as_view(),       name='onboarding-employee-experience'),
    path('onboarding/employees/<str:user_id>/experience/summary/',   HREmployeeTotalExperienceView.as_view(),      name='onboarding-employee-experience-summary'),
    path('onboarding/employees/<str:user_id>/experience/<str:pk>/',  HREmployeeExperienceDetailView.as_view(),     name='onboarding-employee-experience-detail'),
    path('onboarding/employees/<str:user_id>/family-nomination/',    HREmployeeFamilyNominationView.as_view(),     name='onboarding-employee-family-nomination'),
    path('onboarding/employees/<str:user_id>/family/',               HREmployeeFamilyMemberListView.as_view(),     name='onboarding-employee-family'),
    path('onboarding/employees/<str:user_id>/family/<str:pk>/',      HREmployeeFamilyMemberDetailView.as_view(),   name='onboarding-employee-family-detail'),
    path('onboarding/employees/<str:user_id>/nominees/',             HREmployeeNomineeListView.as_view(),          name='onboarding-employee-nominees'),
    path('onboarding/employees/<str:user_id>/nominees/<str:pk>/',    HREmployeeNomineeDetailView.as_view(),        name='onboarding-employee-nominees-detail'),
    path('onboarding/employees/<str:user_id>/assets/',               HREmployeeAssetListView.as_view(),            name='onboarding-employee-assets'),
    path('onboarding/employees/<str:user_id>/assets/<str:pk>/',      HREmployeeAssetDetailView.as_view(),          name='onboarding-employee-assets-detail'),

    # Onboarding field configuration (HR settings screen)
    path('settings/onboarding-fields/',              OnboardingFieldConfigView.as_view(), name='onboarding-field-settings'),
    path('settings/onboarding-fields/<str:field_key>/', OnboardingFieldConfigView.as_view(), name='onboarding-field-settings-detail'),
    path('settings/onboarding-sections/',             OnboardingSectionListCreateView.as_view(), name='onboarding-section-settings'),
    path('settings/onboarding-sections/<uuid:pk>/',   OnboardingSectionDetailView.as_view(),     name='onboarding-section-settings-detail'),
    path('settings/document-types/',                 DocumentTypeConfigView.as_view(), name='document-type-settings'),
    path('settings/document-types/<str:type_key>/',  DocumentTypeConfigView.as_view(), name='document-type-settings-detail'),

    # Org Structure — the frontend /dashboard/org-chart page now calls these
    # instead of the old computed-from-User.department endpoint (removed)
    path('org-structure/overview/',                       OrgOverviewView.as_view(),              name='org-overview'),

    # Two-stage Hire flow
    path('hire-actions/',              HireActionListCreateView.as_view(), name='hire-action-list'),
    path('hire-actions/<uuid:pk>/',    HireActionDetailView.as_view(),     name='hire-action-detail'),
    path('hire-actions/<uuid:pk>/complete/', HireActionCompleteView.as_view(), name='hire-action-complete'),
    path('hire-actions/<uuid:key>/document-reading/',         HireDocumentReadingView.as_view(),      name='hire-document-reading'),
    path('hire-actions/<uuid:key>/document-reading/apply/',   HireDocumentReadingApplyView.as_view(), name='hire-document-reading-apply'),
    path('hire-actions/<uuid:key>/document-reading/consent/', HireDocumentConsentView.as_view(),      name='hire-document-consent'),
    path('hire-actions/<uuid:key>/reveal-sensitive/',         HireRevealSensitiveView.as_view(),      name='hire-reveal-sensitive'),
    path('hire-actions/<uuid:pk>/photo/',      HireActionPhotoView.as_view(),      name='hire-action-photo'),
    path('hire-actions/<uuid:pk>/documents/',  HireActionDocumentListCreateView.as_view(), name='hire-action-document-list'),
    path('hire-actions/<uuid:pk>/documents/<uuid:doc_id>/', HireActionDocumentDetailView.as_view(), name='hire-action-document-detail'),

    path('org-structure/units/',                          OrgUnitListCreateView.as_view(),        name='org-unit-list'),
    path('org-structure/units/<uuid:pk>/',                OrgUnitDetailView.as_view(),            name='org-unit-detail'),
    path('org-structure/units/<uuid:pk>/deactivate/',     OrgUnitDeactivateView.as_view(),        name='org-unit-deactivate'),
    path('org-structure/units/<uuid:pk>/activate/',       OrgUnitActivateView.as_view(),          name='org-unit-activate'),
    path('org-structure/positions/',                      PositionListCreateView.as_view(),       name='position-list'),
    path('org-structure/positions/<uuid:pk>/',            PositionDetailView.as_view(),           name='position-detail'),
    path('org-structure/positions/<uuid:pk>/deactivate/', PositionDeactivateView.as_view(),       name='position-deactivate'),
    path('org-structure/positions/<uuid:pk>/skills/',     PositionSkillsView.as_view(),           name='position-skills'),
    path('org-structure/positions/<uuid:pk>/permissions/', PositionPermissionsView.as_view(),     name='position-permissions'),
    path('settings/employee-access/',                     EmployeeAccessListView.as_view(),      name='employee-access-list'),
    path('settings/baseline-permissions/',                BaselinePermissionsView.as_view(),     name='baseline-permissions'),
    path('org-structure/positions/<uuid:pk>/activate/',   PositionActivateView.as_view(),         name='position-activate'),
    path('org-structure/positions/<uuid:pk>/placements/',     PositionPlacementListCreateView.as_view(), name='position-placement-list'),
    path('org-structure/positions/<uuid:pk>/placements/end/', PositionPlacementEndView.as_view(),      name='position-placement-end'),
    path('org-structure/placements/<uuid:pk>/',           PlacementDetailView.as_view(),          name='placement-detail'),
    path('org-structure/job-templates/',           JobTemplateListCreateView.as_view(), name='job-template-list'),
    path('org-structure/job-templates/<uuid:pk>/', JobTemplateDetailView.as_view(),     name='job-template-detail'),
    path('org-structure/designations/',            DesignationListView.as_view(),       name='designation-list'),

    # Roles

    # Permissions
    path('permissions/',         PermissionListView.as_view(),   name='permission-list'),
    path('permissions/<int:pk>/', PermissionDetailView.as_view(), name='permission-detail'),

    # Company (singleton)
    path('company/public-branding/',               CompanyPublicBrandingView.as_view(),     name='company-public-branding'),
    path('settings/company/',                     CompanyRetrieveUpdateView.as_view(),     name='company'),
    path('settings/company/financial-year/',      CompanyFinancialYearView.as_view(),      name='company-financial-year'),
    path('settings/company/gst-registrations/',           CompanyGSTRegistrationListCreateView.as_view(), name='company-gst-registration-list'),
    path('settings/company/gst-registrations/<uuid:pk>/', CompanyGSTRegistrationDetailView.as_view(),     name='company-gst-registration-detail'),
    path('settings/company/directors/',                   CompanyDirectorListCreateView.as_view(),        name='company-director-list'),
    path('settings/company/directors/<uuid:pk>/',          CompanyDirectorDetailView.as_view(),            name='company-director-detail'),
    path('settings/employee-code/',    EmployeeCodeSettingsView.as_view(),   name='employee-code-settings'),
    path('settings/employee-code/series/', EmployeeCodeSeriesListView.as_view(), name='employee-code-series-list'),
    path('settings/employee-code/series/<str:employment_type>/', EmployeeCodeSeriesDetailView.as_view(), name='employee-code-series-detail'),
    path('settings/permission-templates/',           PermissionTemplateListCreateView.as_view(), name='permission-template-list'),
    path('settings/permission-templates/<uuid:pk>/', PermissionTemplateDetailView.as_view(),     name='permission-template-detail'),
    path('settings/permission-templates/<uuid:pk>/apply/', PermissionTemplateApplyView.as_view(), name='permission-template-apply'),
    path('settings/approval-rules/',   ApprovalWorkflowRuleView.as_view(),   name='approval-workflow-rules'),

    # Audit Log (read-only)
    path('settings/audit/', AuditLogListView.as_view(), name='audit-log-list'),

    # Email Log (system-wide) — every send_template_email() attempt, with resend for failures
    path('settings/email-logs/',                  EmailLogListView.as_view(),   name='email-log-list'),
    path('settings/email-logs/<uuid:pk>/',         EmailLogDetailView.as_view(), name='email-log-detail'),
    path('settings/email-logs/<uuid:pk>/resend/',  EmailLogResendView.as_view(), name='email-log-resend'),

    # SMTP Settings — unlimited named configs, one active at a time
    path('settings/smtp/',                    SMTPSettingsListCreateView.as_view(), name='smtp-list'),
    path('settings/smtp/<int:pk>/',           SMTPSettingsDetailView.as_view(),     name='smtp-detail'),
    path('settings/smtp/<int:pk>/activate/',  SMTPActivateView.as_view(),           name='smtp-activate'),
    path('settings/smtp/<int:pk>/deactivate/', SMTPDeactivateView.as_view(),        name='smtp-deactivate'),
    path('settings/smtp/test/',               SMTPTestEmailView.as_view(),          name='smtp-test'),

    # Email Template Categories (dynamic headings)
    path('settings/email-template-categories/',          EmailTemplateCategoryListCreateView.as_view(), name='email-template-category-list'),
    path('settings/email-template-categories/<int:pk>/', EmailTemplateCategoryDetailView.as_view(),     name='email-template-category-detail'),

    # Email Templates
    path('settings/email-templates/',              EmailTemplateListCreateView.as_view(), name='email-template-list'),
    path('settings/email-templates/<int:pk>/',     EmailTemplateDetailView.as_view(),     name='email-template-detail'),
    path('settings/email-templates/<int:pk>/preview/', EmailTemplatePreviewView.as_view(), name='email-template-preview'),
    path('settings/email-templates/layout-preview/',    EmailLayoutPreviewView.as_view(),      name='email-layout-preview'),
    path('settings/email-templates/<int:pk>/layout/',   EmailLayoutView.as_view(),             name='email-layout'),
    path('settings/email-templates/<int:pk>/layout/versions/', EmailLayoutVersionsView.as_view(), name='email-layout-versions'),
    path('settings/email-templates/<int:pk>/layout/versions/<int:number>/', EmailLayoutVersionDetailView.as_view(), name='email-layout-version'),
    path('settings/email-templates/<int:pk>/layout/versions/<int:number>/restore/', EmailLayoutVersionDetailView.as_view(), name='email-layout-version-restore'),
    path('settings/letters/templates/',                 LetterTemplateListView.as_view(),      name='letter-templates'),
    path('settings/letters/templates/<uuid:pk>/',       LetterTemplateDetailView.as_view(),    name='letter-template'),
    path('settings/letters/templates/<uuid:pk>/duplicate/', LetterDuplicateView.as_view(),     name='letter-template-duplicate'),
    path('settings/letters/templates/<uuid:pk>/versions/', LetterVersionsView.as_view(),       name='letter-template-versions'),
    path('settings/letters/templates/<uuid:pk>/versions/<int:number>/', LetterVersionDetailView.as_view(), name='letter-template-version'),
    path('settings/letters/templates/<uuid:pk>/versions/<int:number>/restore/', LetterVersionDetailView.as_view(), name='letter-template-version-restore'),
    path('settings/letters/preview/',                   LetterPreviewView.as_view(),           name='letter-preview'),
    path('settings/letters/pdf-import/preview/',        PdfPagePreviewView.as_view(),          name='letter-pdf-import-preview'),
    path('settings/letters/page-designs/from-pdf/',     PageDesignFromPdfView.as_view(),       name='letter-page-design-from-pdf'),
    path('settings/letters/page-designs/certificate-from-file/', CertificateDesignFromFileView.as_view(), name='letter-certificate-design-from-file'),
    path('settings/letters/page-designs/',              PageDesignListView.as_view(),          name='letter-page-designs'),
    path('settings/letters/page-designs/<uuid:pk>/',    PageDesignDetailView.as_view(),        name='letter-page-design'),
    path('settings/letters/page-designs/<uuid:pk>/use-for-all/', PageDesignUseForAllView.as_view(), name='letter-page-design-use-for-all'),
    path('settings/letters/page-designs/<uuid:pk>/image/', PageDesignImageView.as_view(),      name='letter-page-design-image'),
    path('settings/email-templates/shell-preview/',     EmailShellPreviewView.as_view(),       name='email-template-shell-preview'),
    path('settings/email-templates/resolve-context/',   ResolveTemplateVariablesView.as_view(), name='email-template-resolve-context'),
    path('settings/email-design/',                      EmailDesignView.as_view(),             name='email-design'),
    path('settings/email-design/preview/',              EmailDesignPreviewView.as_view(),      name='email-design-preview'),
    path('settings/email-design/image/',                EmailDesignImageView.as_view(),        name='email-design-image'),
    path('settings/email-designs/',                     PresetListView.as_view(),              name='email-design-presets'),
    path('settings/email-designs/import/preview/',      ImportPreviewView.as_view(),           name='email-design-import-preview'),
    path('settings/email-designs/import/',              ImportCreateView.as_view(),            name='email-design-import'),
    path('settings/email-designs/<uuid:pk>/',           PresetDetailView.as_view(),            name='email-design-preset'),
    path('settings/email-designs/<uuid:pk>/make-default/', PresetMakeDefaultView.as_view(),    name='email-design-preset-default'),
    path('settings/email-design/test-send/',            EmailDesignTestSendView.as_view(),     name='email-design-test-send'),

    # Document Center (admin)
    path('documents/',           DocumentListCreateView.as_view(), name='document-list-create'),
    path('documents/stats/',     DocumentStatsView.as_view(),      name='document-stats'),
    path('documents/<str:pk>/',  DocumentDetailView.as_view(),     name='document-detail'),
]
