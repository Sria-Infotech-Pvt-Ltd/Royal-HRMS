export const API = {
  auth: {
    login: "/login/",
    logout: "/logout/",
    forgotPassword: "/forgot-password/",
    verifyOtp: "/verify-otp/",
    resetPassword: "/reset-password/",
    changePassword: "/change-password/",
    signOutEveryone: "/security/sign-out-everyone/",
    inviteCheck: (token: string) => `/invite/${token}/`,
    adminResetCheck: (token: string) => `/password-reset-link/${token}/`,
    onboardingLink: "/onboarding/link/",
    onboardingHrContact: "/onboarding/hr-contact/",
  },

  // No-auth-required — used by the pre-login screen to show the real
  // company name/logo instead of a hardcoded product brand string.
  companyPublicBranding: "/company/public-branding/",

  announcements: {
    list: "/announcements/",
    manage: "/announcements/manage/",
    detail: (id: string | number) => `/announcements/${id}/`,
    view: (id: string | number) => `/announcements/${id}/view/`,
    react: (id: string | number) => `/announcements/${id}/react/`,
    read: (id: string | number) => `/announcements/${id}/read/`,
    publish: (id: string | number) => `/announcements/${id}/publish/`,
    archive: (id: string | number) => `/announcements/${id}/archive/`,
  },

  branches: {
    list: "/branch/branches/",
    stats: "/branch/branches/stats/",
    distribution: "/branch/branches/distribution/",
    previewCode: "/branch/branches/preview-code/",
    checkLocation: "/branch/branches/check-location/",
    detail: (id: string | number) => `/branch/branches/${id}/`,
    states: "/branch/states/",
    cities: (stateId: string | number) => `/branch/states/${stateId}/cities/`,
  },

  orgStructure: {
    overview: "/org-structure/overview/",
    units: {
      list: "/org-structure/units/",
      detail: (id: string) => `/org-structure/units/${id}/`,
      deactivate: (id: string) => `/org-structure/units/${id}/deactivate/`,
      activate: (id: string) => `/org-structure/units/${id}/activate/`,
    },
    positions: {
      list: "/org-structure/positions/",
      detail: (id: string) => `/org-structure/positions/${id}/`,
      deactivate: (id: string) => `/org-structure/positions/${id}/deactivate/`,
      permissions: (id: string) => `/org-structure/positions/${id}/permissions/`,
      /** The skills the position needs (GET; PUT replaces the list). */
      skills: (id: string) => `/org-structure/positions/${id}/skills/`,
      activate: (id: string) => `/org-structure/positions/${id}/activate/`,
      placements: (id: string) => `/org-structure/positions/${id}/placements/`,
      placementsEnd: (id: string) => `/org-structure/positions/${id}/placements/end/`,
    },
    placements: {
      detail: (id: string) => `/org-structure/placements/${id}/`,
    },
    jobTemplates: {
      list: "/org-structure/job-templates/",
      detail: (id: string) => `/org-structure/job-templates/${id}/`,
    },
    /** The designations in use (position titles). */
    designations: "/org-structure/designations/",
  },

  employees: {
    letters: (id: string) => `/employees/${id}/letters/`,
    letterPreview: (id: string, code: string) => `/employees/${id}/letters/${code}/preview/`,
    letterIssue: (id: string, code: string) => `/employees/${id}/letters/${code}/issue/`,
    issuedLetter: (id: string, issuedId: string) => `/employees/${id}/letters/issued/${issuedId}/`,
    editDraft: (id: string) => `/employees/${id}/edit-draft/`,
    editDraftResume: (id: string) => `/employees/${id}/edit-draft/resume/`,
    list: "/employees/",
    stats: "/employees/stats/",
    headcount: "/employees/headcount/",
    /** The directory with chosen columns, filters on any permitted field, sorting, and each person's saved views. The list is a
        POST because its filters can hold names, emails and dates of birth, which must not end up in URLs. */
    directory: {
      list: "/employees/directory/",
      fields: "/employees/directory/fields/",
      views: "/employees/directory/views/",
      view: (id: string) => `/employees/directory/views/${id}/`,
    },
    /** Excel export of the directory: POST { fields, toolbar, filters, sort } returns the .xlsx. */
    export: "/employees/export/",
    exportFields: "/employees/export/fields/",
    hrList: "/employees/hrs/",
    managerList: "/employees/managers/",
    bulkAssignManager: "/employees/bulk-assign-manager/",
    bulkMoveOrgUnit: "/employees/bulk-move-org-unit/",
    me: "/employees/me/",
    myPhoto: "/employees/me/photo/",
    myTheme: "/employees/me/theme/",
    myAccess: "/employees/me/access/",
    /** The signed-in person's own government IDs and bank details (PATCH). */
    myIdsBank: "/employees/me/ids-bank/",
    myLanguage: "/employees/me/language/",
    myEmploymentLetterPdf: "/employees/me/employment-letter/",
    detail: (id: string) => `/employees/${id}/`,
    promotions: (id: string) => `/employees/${id}/promotions/`,
    actionHistory: (id: string) => `/employees/${id}/action-history/`,
    /** Protected details after onboarding, each with a reason: the name, and the employment type or Company Code from an effective date. */
    nameCorrection: (id: string) => `/employees/${id}/name-correction/`,
    employmentChanges: (id: string) => `/employees/${id}/employment-changes/`,
    employmentChangeCancel: (id: string, changeId: string) => `/employees/${id}/employment-changes/${changeId}/cancel/`,
    /** Whether the employee is left out of attendance, Face ID, leave balances and their reminders. */
    timeExclusion: (id: string) => `/employees/${id}/time-exclusion/`,
    /** The company's notice period, during probation and after confirmation. */
    noticeRule: "/employees/notice-rule/",
    auditTrail: (id: string) => `/employees/${id}/audit-trail/`,
    actionRequests: (id: string) => `/employees/${id}/action-requests/`,
    /** Position Change workflow for one employee. `id` is the employee code. */
    positionChange: (id: string) => `/employees/${id}/position-change/`,
    positionChangeForm: (id: string) => `/employees/${id}/position-change/form/`,
    positionChangeOptions: (id: string) => `/employees/${id}/position-change/options/`,
    positionHistory: (id: string) => `/employees/${id}/position-history/`,
    profile: (id: string) => `/employees/${id}/profile/`,
    reportingManager: (id: string) => `/employees/${id}/reporting-manager/`,
    hr: (id: string) => `/employees/${id}/hr/`,
    approvalMatrix: (id: string) => `/employees/${id}/approval-matrix/`,
    approverOptions: "/employees/approver-options/",
    approverAssignments: (id: string) => `/employees/${id}/approver-assignments/`,
    approverPreview: "/employees/approver-preview/",
    myApprovals: "/employees/me/approvals/",
    mySkills: "/employees/me/skills/",
    mySkill: (id: string) => `/employees/me/skills/${id}/`,
    /** Primary and secondary skills on an employee record (GET; PUT replaces both lists). `id` is the employee's UUID. */
    skills: (id: string) => `/employees/${id}/skills/`,
    skillSuggestions: "/skills/suggestions/",
    documents: (id: string) => `/employees/${id}/documents/`,
    photo: (id: string) => `/employees/${id}/photo/`,
    customFileFields: (id: string) => `/employees/${id}/custom-file-fields/`,
    changePassword: (id: string) => `/employees/${id}/change-password/`,
    /** Organization > Changed Passwords: each employee's latest administrator password change, and one employee's history. */
    passwords: "/password-management/",
    passwordHistory: (id: string) => `/password-management/employees/${id}/history/`,
    /** Sign-in access (employment unchanged). `id` is the employee's UUID. */
    accountDisable: (id: string) => `/employees/${id}/account/disable/`,
    accountEnable: (id: string) => `/employees/${id}/account/enable/`,
    resendInvite: (id: string) => `/employees/${id}/resend-invite/`,
    inviteStatus: (id: string) => `/employees/${id}/invite-status/`,
    onboardingHistory: (id: string) => `/employees/${id}/onboarding-history/`,
    revealSensitive: (id: string) => `/employees/${id}/reveal-sensitive/`,
    /** Fill in the record from a document: state and reading, writing what was accepted, and the consent record. */
    documentReading: (id: string) => ({
      state: `/employees/${id}/document-reading/`, apply: `/employees/${id}/document-reading/apply/`, consent: `/employees/${id}/document-reading/consent/`,
    }),
    confirm: (id: string) => `/employees/${id}/confirm/`,
    /** Confirmation after probation: what the dialog needs, its live plan, the documents, and afterwards resend / cancel. */
    confirmation: (id: string) => `/employees/${id}/confirmation/`,
    confirmationPreview: (id: string) => `/employees/${id}/confirmation/preview/`,
    confirmationDocument: (id: string, kind: "letter" | "certificate") => `/employees/${id}/confirmation/documents/${kind}/preview/`,
    confirmationResend: (id: string) => `/employees/${id}/confirmation/resend/`,
    confirmationApplyNow: (id: string) => `/employees/${id}/confirmation/apply-now/`,
    confirmationCancel: (id: string) => `/employees/${id}/confirmation/cancel/`,
    internshipAttention: "/employees/internships/attention/",
    internshipPeriod:  (id: string) => `/employees/${id}/internship/period/`,
    internshipConvert: (id: string) => `/employees/${id}/internship/convert/`,
    internshipEnd:     (id: string) => `/employees/${id}/internship/end/`,
    bankChangeReview: (id: string, decision: "approve" | "reject") => `/employees/${id}/bank-change/${decision}/`,
    branches:    "/branch/branches/",
    bulkImport:  "/employees/bulk-import/",
    bulkImportSample: "/employees/bulk-import/sample/",
    importTemplate: "/employees/bulk-import/template/",
    importPreview: "/employees/bulk-import/preview/",
    importErrors: "/employees/bulk-import/errors/",
    importCommit: "/employees/bulk-import/commit/",
    importInvites: (batchId: string) => `/employees/bulk-import/invites/${batchId}/`,
    importInvitesRetry: (batchId: string) => `/employees/bulk-import/invites/${batchId}/retry/`,
    // Background import job: confirm creates it and returns at once; progress, error report and cancel are keyed by the job id.
    importJobs: "/employees/bulk-import/jobs/",
    importJob: (jobId: string) => `/employees/bulk-import/jobs/${jobId}/`,
    importJobErrors: (jobId: string) => `/employees/bulk-import/jobs/${jobId}/errors/`,
    importJobCancel: (jobId: string) => `/employees/bulk-import/jobs/${jobId}/cancel/`,
    bulkImportStatus: (batchId: string) => `/employees/bulk-import/status/${batchId}/`,
  },

  hireActions: {
    list:         "/hire-actions/",
    detail:       (id: string) => `/hire-actions/${id}/`,
    complete:     (id: string) => `/hire-actions/${id}/complete/`,
    revealSensitive: (id: string) => `/hire-actions/${id}/reveal-sensitive/`,
    documentReading: (id: string) => ({
      state: `/hire-actions/${id}/document-reading/`, apply: `/hire-actions/${id}/document-reading/apply/`, consent: `/hire-actions/${id}/document-reading/consent/`,
    }),
    photo:        (id: string) => `/hire-actions/${id}/photo/`,
    documents:       (id: string) => `/hire-actions/${id}/documents/`,
    documentDetail:  (id: string, docId: string) => `/hire-actions/${id}/documents/${docId}/`,
  },

  permissions: {
    list: "/permissions/",
  },

  access: {
    baselinePermissions: "/settings/baseline-permissions/",
    employeeList: "/settings/employee-access/",
    employeePermissions: (employeeUuid: string) => `/employees/${employeeUuid}/permissions/`,
  },

  settings: {
    audit: "/settings/audit/",
    emailLogs: "/settings/email-logs/",
    emailLogDetail: (id: string) => `/settings/email-logs/${id}/`,
    emailLogResend: (id: string) => `/settings/email-logs/${id}/resend/`,
    company: "/settings/company/",
    financialYear: "/settings/company/financial-year/",
    employeeCode: "/settings/employee-code/",
    employeeCodeSeries: "/settings/employee-code/series/",
    employeeCodeSeriesDetail: (employmentType: string) => `/settings/employee-code/series/${encodeURIComponent(employmentType)}/`,
    permissionTemplates: "/settings/permission-templates/",
    permissionTemplateDetail: (id: string) => `/settings/permission-templates/${id}/`,
    permissionTemplateApply: (id: string) => `/settings/permission-templates/${id}/apply/`,
    emailTemplates: "/settings/email-templates/",
    emailTemplateShellPreview: "/settings/email-templates/shell-preview/",
    emailTemplateLayout: (id: number) => `/settings/email-templates/${id}/layout/`,
    emailLayoutPreview: "/settings/email-templates/layout-preview/",
    letterTemplates: "/settings/letters/templates/",
    letterTemplate: (id: string) => `/settings/letters/templates/${id}/`,
    letterDuplicate: (id: string) => `/settings/letters/templates/${id}/duplicate/`,
    letterVersions: (id: string) => `/settings/letters/templates/${id}/versions/`,
    letterRestore: (id: string, number: number) => `/settings/letters/templates/${id}/versions/${number}/restore/`,
    letterPreview: "/settings/letters/preview/",
    letterPdfPreview: "/settings/letters/pdf-import/preview/",
    letterPageDesignFromPdf: "/settings/letters/page-designs/from-pdf/",
    letterCertificateFromFile: "/settings/letters/page-designs/certificate-from-file/",
    letterPageDesigns: "/settings/letters/page-designs/",
    letterPageDesign: (id: string) => `/settings/letters/page-designs/${id}/`,
    letterPageDesignUseForAll: (id: string) => `/settings/letters/page-designs/${id}/use-for-all/`,
    letterPageDesignImage: (id: string) => `/settings/letters/page-designs/${id}/image/`,

    emailLayoutVersions: (id: number) => `/settings/email-templates/${id}/layout/versions/`,
    emailLayoutRestore: (id: number, number: number) => `/settings/email-templates/${id}/layout/versions/${number}/restore/`,
    resolveTemplateContext: "/settings/email-templates/resolve-context/",
    emailDesign: "/settings/email-design/",
    emailDesignPreview: "/settings/email-design/preview/",
    emailDesignTestSend: "/settings/email-design/test-send/",
    emailDesignImage: (slot: "banner" | "footer") => `/settings/email-design/image/?slot=${slot}`,
    emailDesignPresets: "/settings/email-designs/",
    emailDesignPreset: (id: string) => `/settings/email-designs/${id}/`,
    emailDesignPresetDefault: (id: string) => `/settings/email-designs/${id}/make-default/`,
    emailDesignImportPreview: "/settings/email-designs/import/preview/",
    emailDesignImport: "/settings/email-designs/import/",
    approvalRules: "/settings/approval-rules/",
    assessmentConfig: "/assessments/settings/",
    onboardingFields: {
      list: "/settings/onboarding-fields/",
      detail: (fieldKey: string) => `/settings/onboarding-fields/${fieldKey}/`,
    },
    onboardingSections: {
      list: "/settings/onboarding-sections/",
      detail: (id: string) => `/settings/onboarding-sections/${id}/`,
    },
    documentTypes: {
      list: "/settings/document-types/",
      detail: (typeKey: string) => `/settings/document-types/${typeKey}/`,
    },
    gstRegistrations: {
      list: "/settings/company/gst-registrations/",
      detail: (id: string) => `/settings/company/gst-registrations/${id}/`,
    },
    directors: {
      list: "/settings/company/directors/",
      detail: (id: string) => `/settings/company/directors/${id}/`,
    },
  },

  hrms: {
    birthdays: "/birthdays/",
    birthdaySettings: "/birthdays/settings/",
  },

  referrals: {
    list: "/recruitment/referrals/",
    all: "/recruitment/referrals/all/",
    create: "/recruitment/referrals/",
  },

  referralRules: {
    list: "/recruitment/referral-rules/",
    create: "/recruitment/referral-rules/",
    detail: (id: number) => `/recruitment/referral-rules/${id}/`,
  },

  recruitment: {
    candidates: "/recruitment/candidates/",
    bulkImport: "/recruitment/candidates/bulk-import/",
    bulkImportSample: "/recruitment/candidates/bulk-import/sample/",
    stats: "/recruitment/candidates/stats/",
    review: "/recruitment/candidates/review/",
    detail: (id: number) => `/recruitment/candidates/${id}/`,
    status: "/recruitment/candidates/status-choices/",
    candidateStatus: (id: number) => `/recruitment/candidates/${id}/status/`,
    hrDecision: (id: number) => `/recruitment/candidates/${id}/hr-decision/`,
    candidateFeedback: (id: number) => `/recruitment/candidates/${id}/feedback/`,
    myInterviews: "/recruitment/my-interviews/",
    myInterviewFeedback: (id: number) => `/recruitment/my-interviews/${id}/feedback/`,
    sendPortalLogin: (id: number) => `/recruitment/candidates/${id}/send-portal-login/`,
    sendEmail: (id: number | string) => `/recruitment/candidates/${id}/send-email/`,
    // Superseded by API.settings.emailLogs (system-wide) — no longer used by
    // the Email Logs page, kept here in case anything else still reads it.
    emailLogs: "/recruitment/emails/",
  },

  onboarding: {
    profile: "/onboarding/",
    profileStep: (step: number) => `/onboarding/step/${step}/`,
    fieldConfig: "/onboarding/field-config/",
    educationExperienceFieldConfig: "/onboarding/education-experience-field-config/",
    educationExperienceFieldConfigDetail: (id: string) => `/onboarding/education-experience-field-config/${id}/`,
    sections: "/onboarding/sections/",
    documentTypeConfig: "/onboarding/document-type-config/",
    pincodeLookup: (pincode: string) => `/onboarding/pincode-lookup/${pincode}/`,
    pincodesInDistrict: (state: string, district: string) => `/onboarding/pincodes/?state=${encodeURIComponent(state)}&district=${encodeURIComponent(district)}`,
    locationStates: "/onboarding/location/states/",
    locationDistricts: (state: string) => `/onboarding/location/districts/?state=${encodeURIComponent(state)}`,
    locationCountries: "/onboarding/location/countries/",
    ifscLookup: (ifsc: string) => `/onboarding/ifsc-lookup/${ifsc}/`,
    documents: "/onboarding/documents/",
    documentDetail: (docId: string) => `/onboarding/documents/${docId}/`,
    documentVerify: (docId: string | number) => `/onboarding/documents/${docId}/verify/`,
    customFileFields: "/onboarding/custom-file-fields/",
    customFileFieldDetail: (valueId: number | string) => `/onboarding/custom-file-fields/${valueId}/`,
    education: "/onboarding/education/",
    educationDetail: (id: string) => `/onboarding/education/${id}/`,
    experience: "/onboarding/experience/",
    experienceSummary: "/onboarding/experience/summary/",
    experienceDetail: (id: string) => `/onboarding/experience/${id}/`,
    family: "/onboarding/family/",
    familyDetail: (id: string) => `/onboarding/family/${id}/`,
    nominees: "/onboarding/nominees/",
    nomineeDetail: (id: string) => `/onboarding/nominees/${id}/`,
    familyNomination: "/onboarding/family-nomination/",
    assets: "/onboarding/assets/",
    assetDetail: (id: string) => `/onboarding/assets/${id}/`,
    submit: "/onboarding/",
    approvals: "/onboarding/approvals/",
    pipeline: "/onboarding/approvals/?view=pipeline",
    approve: (userId: string) => `/onboarding/approvals/${userId}/`,

    // HR/Admin completing an employee's onboarding on their behalf
    // (onboarding.edit permission) — user_id-keyed, mirrors `approve` above.
    employees: {
      summary: (userId: string) => `/onboarding/employees/${userId}/`,
      step: (userId: string, step: number) => `/onboarding/employees/${userId}/step/${step}/`,
      submit: (userId: string) => `/onboarding/employees/${userId}/submit/`,
      documents: (userId: string) => `/onboarding/employees/${userId}/documents/`,
      customFileFields: (userId: string) => `/onboarding/employees/${userId}/custom-file-fields/`,
      education: (userId: string) => `/onboarding/employees/${userId}/education/`,
      educationDetail: (userId: string, id: string) => `/onboarding/employees/${userId}/education/${id}/`,
      experience: (userId: string) => `/onboarding/employees/${userId}/experience/`,
      experienceSummary: (userId: string) => `/onboarding/employees/${userId}/experience/summary/`,
      experienceDetail: (userId: string, id: string) => `/onboarding/employees/${userId}/experience/${id}/`,
      family: (userId: string) => `/onboarding/employees/${userId}/family/`,
      familyDetail: (userId: string, id: string) => `/onboarding/employees/${userId}/family/${id}/`,
      nominees: (userId: string) => `/onboarding/employees/${userId}/nominees/`,
      nomineeDetail: (userId: string, id: string) => `/onboarding/employees/${userId}/nominees/${id}/`,
      familyNomination: (userId: string) => `/onboarding/employees/${userId}/family-nomination/`,
      assets: (userId: string) => `/onboarding/employees/${userId}/assets/`,
      assetDetail: (userId: string, id: string) => `/onboarding/employees/${userId}/assets/${id}/`,
    },
  },

  approvals: {
    leaveRequests: "/leave/requests/",
    approveLeave: (id: string) => `/leave/requests/${id}/approve/`,
    wfhRequests: "/wfh/requests/",
    approveWfh: (id: string) => `/wfh/requests/${id}/approve/`,
    expenseList: "/expenses/",
    approveExpense: (id: string) => `/expenses/${id}/approve/`,
  },

  hrHelp: {
    list: "/hr-help/requests/",
    detail: (id: string) => `/hr-help/requests/${id}/`,
    decideChange: (id: string) => `/hr-help/requests/${id}/decide-change/`,
    changeFields: "/hr-help/change-fields/",
  },

  /** Letters HR gave to the signed-in person (My documents). */
  myLetters: {
    list: "/me/letters/",
    file: (id: string) => `/me/letters/${id}/`,
  },
  // ESS "Documents" self-service submission list — deliberately separate
  // from the org-wide Document Center (see documents/_data.ts's own
  // DOCUMENTS_BASE, which stays untouched for that shared repository).
  myDocuments: {
    submissions: "/document-submissions/",
    submissionDetail: (id: string) => `/document-submissions/${id}/`,
    /** Replaces the file of a document that came with onboarding. */
    onboardingDocument: (id: string) => `/document-submissions/onboarding/${id}/`,
  },

  expenses: {
    list: "/expenses/",
    stats: "/expenses/stats/",
    categories: "/expenses/categories/",
    updateStatus: "/expenses/status/",
    detail: (id: string) => `/expenses/${id}/`,
    approve: (id: string) => `/expenses/${id}/approve/`,
  },

  /** Position Change requests: the only way to change a position somebody already holds. */
  positionChanges: {
    list:      "/position-changes/",
    team:      "/position-changes/team/",
    detail:    (id: string) => `/position-changes/${id}/`,
    submit:    (id: string) => `/position-changes/${id}/submit/`,
    approve:   (id: string) => `/position-changes/${id}/approve/`,
    reject:    (id: string) => `/position-changes/${id}/reject/`,
    cancel:    (id: string) => `/position-changes/${id}/cancel/`,
    documents: (id: string) => `/position-changes/${id}/documents/`,
    document:  (id: string, documentId: string) => `/position-changes/${id}/documents/${documentId}/`,
    settings:  "/position-changes/settings/",
    approvers: "/position-changes/settings/approvers/",
    approver:  (id: string) => `/position-changes/settings/approvers/${id}/`,
    editors:   "/position-changes/settings/editors/",
    editor:    (id: string) => `/position-changes/settings/editors/${id}/`,
  },

  actionRequests: {
    list:    "/action-requests/",
    approve: (id: string) => `/action-requests/${id}/approve/`,
    reject:  (id: string) => `/action-requests/${id}/reject/`,
    cancel:  (id: string) => `/action-requests/${id}/cancel/`,
  },
  performance: {
    cycles:            "/performance/cycles/",
    cycleDetail:       (id: string) => `/performance/cycles/${id}/`,
    myGoals:           "/performance/goals/me/",
    myGoalDetail:      (id: string) => `/performance/goals/me/${id}/`,
    myReview:          "/performance/reviews/me/",
    submitMyReview:    "/performance/reviews/me/submit/",
    teamReviews:       "/performance/reviews/team/",
    reviewDetail:      (id: string) => `/performance/reviews/${id}/`,
    submitManagerReview: (id: string) => `/performance/reviews/${id}/submit/`,
    returnReview:      (id: string) => `/performance/reviews/${id}/return/`,
    reviewGoals:       (id: string) => `/performance/reviews/${id}/goals/`,
    feedbackRequests:  "/performance/feedback-requests/",
    feedbackColleagues: "/performance/feedback-requests/colleagues/",
    feedbackRespond:   (id: string) => `/performance/feedback-requests/${id}/respond/`,
    calibrateReview:   (id: string) => `/performance/reviews/${id}/calibrate/`,
    publishReview:     (id: string) => `/performance/reviews/${id}/publish/`,
    acknowledgeReview: (id: string) => `/performance/reviews/${id}/acknowledge/`,
    hrQueue:           "/performance/reviews/hr-queue/",
    bannerSummary:     "/performance/banner-summary/",
    cyclePreview:      (id: string) => `/performance/cycles/${id}/preview/`,
    cycleLaunch:       (id: string) => `/performance/cycles/${id}/launch/`,
    ratingScales:      "/performance/rating-scales/",
    ratingScaleDetail: (id: string) => `/performance/rating-scales/${id}/`,
    templates:         "/performance/templates/",
    templateDetail:    (id: string) => `/performance/templates/${id}/`,
    approvalQueue:     "/performance/reviews/approvals/",
    reviewGoalDetail:  (id: string, goalId: string) => `/performance/reviews/${id}/goals/${goalId}/`,
    reviewAttachments: (id: string) => `/performance/reviews/${id}/attachments/`,
    reviewAttachmentDetail: (id: string, attachmentId: string) => `/performance/reviews/${id}/attachments/${attachmentId}/`,
    returnToManager:   (id: string) => `/performance/reviews/${id}/return-to-manager/`,
    assignReviewer:    (id: string) => `/performance/reviews/${id}/assign-reviewer/`,
    approveReview:     (id: string) => `/performance/reviews/${id}/approve/`,
    returnToHR:        (id: string) => `/performance/reviews/${id}/return-to-hr/`,
    incrementDecision: (id: string) => `/performance/reviews/${id}/increment-decision/`,
    promotionDecision: (id: string) => `/performance/reviews/${id}/promotion-decision/`,
    applyIncrement:    (id: string) => `/performance/reviews/${id}/apply-increment/`,
    cancelReview:      (id: string) => `/performance/reviews/${id}/cancel/`,
  },

  separation: {
    list:            "/separation/requests/",
    detail:          (id: string) => `/separation/requests/${id}/`,
    stageAction:     (id: string, stageId: string) => `/separation/requests/${id}/stages/${stageId}/action/`,
    tasks:           (id: string) => `/separation/requests/${id}/tasks/`,
    taskDetail:      (id: string, taskId: string) => `/separation/requests/${id}/tasks/${taskId}/`,
    clearances:      (id: string) => `/separation/requests/${id}/clearances/`,
    clearanceAction: (id: string, clearanceId: string) => `/separation/requests/${id}/clearances/${clearanceId}/action/`,
    documents:       (id: string) => `/separation/requests/${id}/documents/`,
    documentDetail:  (id: string, documentId: string) => `/separation/requests/${id}/documents/${documentId}/`,
    activities:      (id: string) => `/separation/requests/${id}/activities/`,
    settlement:      (id: string) => `/separation/requests/${id}/settlement/`,
    settlementFinalize: (id: string) => `/separation/requests/${id}/settlement/finalize/`,
    types:           "/separation/types/",
    /** The notice somebody has to give today: one's own, or with ?employee_id= an employee's. */
    noticePeriod:    "/separation/notice-period/",
    reasons:         "/separation/reasons/",
  },

  assessments: {
    // Candidate portal
    my: "/assessments/my/",
    respond: (assignmentId: string, itemId: string) => `/assessments/${assignmentId}/respond/${itemId}/`,
    complete: (assignmentId: string) => `/assessments/${assignmentId}/complete/`,
    retake: (assignmentId: string) => `/assessments/${assignmentId}/retry/`,
    // HR management
    list: "/assessments/",
    detail: (id: string) => `/assessments/${id}/`,
    items: (assessmentId: string) => `/assessments/${assessmentId}/items/`,
    itemDetail: (itemId: string) => `/assessments/items/${itemId}/`,
    sections: (assessmentId: string) => `/assessments/${assessmentId}/sections/`,
    sectionDetail: (assessmentId: string, sectionId: string) => `/assessments/${assessmentId}/sections/${sectionId}/`,
    assign: "/assessments/assign/",
    emailTemplateOptions: "/assessments/email-template-options/",
    results: (assessmentId: string) => `/assessments/${assessmentId}/results/`,
    candidateResults: (candidateId: string) => `/assessments/candidates/${candidateId}/results/`,
  },

  leave: {
    policy: "/leave/policy/",
    policyDetail: (leaveType: string) => `/leave/policy/${leaveType}/`,
    balance: "/leave/balance/",
    balanceCredit: "/leave/balance/credit/",
    balanceAdjust: (id: string) => `/leave/balance/${id}/`,
    balanceImportSample:   "/leave/balance/import/sample/", // + ?format=csv|xlsx
    balanceImport:         "/leave/balance/import/",
    balanceImportValidate: "/leave/balance/import/validate/",
    requests: "/leave/requests/",
    /** HR records leave on an employee's behalf (needs leave.record). */
    recordForEmployee: "/leave/requests/record/",
    requestDetail: (id: string) => `/leave/requests/${id}/`,
    approve: (id: string) => `/leave/requests/${id}/approve/`,
    stats: "/leave/stats/",
    calendar: "/leave/calendar/",
    calendarBirthdays: "/leave/calendar/birthdays/",
    holidays: "/leave/holidays/",
    holidayDetail: (id: string) => `/leave/holidays/${id}/`,
    holidayBulkImport: "/leave/holidays/bulk-import/",
    holidayBulkImportSample: "/leave/holidays/bulk-import/sample/",
    carryForward: {
      years:   "/leave/carry-forward/years/",
      preview: "/leave/carry-forward/preview/",
      run:     "/leave/carry-forward/run/",
      history: "/leave/carry-forward/history/",
    },
  },

  workFromHome: {
    requests:            "/wfh/requests/",
    requestDetail:       (id: string) => `/wfh/requests/${id}/`,
    approve:             (id: string) => `/wfh/requests/${id}/approve/`,
    locationPolicy:      (id: string) => `/wfh/requests/${id}/location-policy/`,
    savedLocations:      "/wfh/saved-locations/",
    savedLocationDetail: (id: string) => `/wfh/saved-locations/${id}/`,
  },

  // Smart Geo Attendance: the HR screen (Settings -> Smart Geo). Managers only; the server checks scope on every call.
  smartGeo: {
    settings:        "/attendance/auto/admin/settings/",
    branches:        "/attendance/auto/admin/branches/",
    branchEmployees: (branchId: number, page: number, search: string, status = "") =>
      `/attendance/auto/admin/branches/${branchId}/employees/?page=${page}&page_size=100&search=${encodeURIComponent(search)}&status=${status}`,
    summary:         "/attendance/auto/admin/branches/summary/",
    branchSummary:   (branchId: number) => `/attendance/auto/admin/branches/${branchId}/summary/`,
    allEmployees:    (page: number, search: string, status = "") =>
      `/attendance/auto/admin/branches/all/employees/?page=${page}&page_size=100&search=${encodeURIComponent(search)}&status=${status}`,
    branchBulk:      (branchId: number) => `/attendance/auto/admin/branches/${branchId}/eligibility/bulk/`,
    openEnrollment:  (employeeId: string) => `/attendance/auto/admin/employees/${employeeId}/device/open-enrollment/`,
    revokeDevice:    (employeeId: string) => `/attendance/auto/admin/employees/${employeeId}/device/revoke/`,
    /** One employee's day for a manager: times in and out, every period inside and outside. Date is YYYY-MM-DD. */
    employeeDay:     (employeeId: string, date: string) => `/attendance/auto/admin/employees/${employeeId}/day/?date=${date}`,
    /** The signed-in employee's own Smart Geo state, and their own day. */
    myConfig:        "/attendance/auto/config/",
    myDay:           (date: string) => `/attendance/auto/day/?date=${date}`,
    /** The signed-in employee's own Smart Geo history: one row per day of a month, and one day with every arrival, departure and break. */
    myHistoryMonth:  (year: number, month: number) => `/attendance/auto/history/month/?year=${year}&month=${month}`,
    myHistoryDay:    (date: string) => `/attendance/auto/history/day/?date=${date}`,
    /** Settings -> Smart Geo Rules: every rule with its value and default (GET), and changes (PUT {rules: {name: value | null}}; null = back to default). */
    rules:           "/attendance/auto/admin/rules/",
    /** Settings -> Smart Geo -> Live mode. Settings: GET state, PUT {liveEnabled}. Pilot/held/drift: paged lists. Stop: POST {reason}. Employee mode: PUT {mode, reason}. */
    liveSettings:    "/attendance/auto/admin/live/settings/",
    livePilot:       (page: number) => `/attendance/auto/admin/live/pilot/?page=${page}&page_size=20`,
    liveHeld:        (page: number) => `/attendance/auto/admin/live/held/?page=${page}&page_size=20`,
    liveDrift:       (page: number) => `/attendance/auto/admin/live/drift/?page=${page}&page_size=20`,
    liveStop:        "/attendance/auto/admin/live/stop/",
    liveEmployeeMode: (employeeId: string) => `/attendance/auto/admin/employees/${employeeId}/live-mode/`,
    /** Is push configured and on, and how many people can be reached (read only). */
    pushStatus:      "/attendance/auto/admin/push/",
  },

  attendance: {
    settings: "/attendance/settings/",
    punch: "/attendance/punch/",
    geofenceCheck: "/attendance/geofence-check/",
    today: "/attendance/today/",
    myShift: "/attendance/my-shift/",
    myWeeklyTimesheet: "/attendance/my-weekly-timesheet/",
    timesheets: {
      myHistory:  "/attendance/timesheets/my/",
      myWeekView: (week: string) => `/attendance/timesheets/my/?week=${week}`,
      myWeek:     (week: string) => `/attendance/timesheets/my/${week}/`,
      mySubmit:   (week: string) => `/attendance/timesheets/my/${week}/submit/`,
      team:       "/attendance/timesheets/team/",
      teamMissing: (week: string, page: number) => `/attendance/timesheets/team/missing/?week=${week}&page=${page}`,
      detail:     (id: string) => `/attendance/timesheets/${id}/`,
      approve:    (id: string) => `/attendance/timesheets/${id}/approve/`,
      returnBack: (id: string) => `/attendance/timesheets/${id}/return/`,
      unlock:     (id: string) => `/attendance/timesheets/${id}/unlock/`,
    },
    stats: "/attendance/stats/",
    summary: "/attendance/summary/",
    calendar: "/attendance/calendar/",
    recentPunches: "/attendance/recent-punches/",
    correction: "/attendance/correction/",
    // "Requirements before marking attendance": what an employee must finish first (profile photo, ...), HR's rules, waivers and blocked punches.
    requirements: {
      my:       "/attendance/requirements/my/",
      settings: "/attendance/requirements/settings/",
      custom:   "/attendance/requirements/custom/",
      customOptions: "/attendance/requirements/custom/options/",
      customEmployees: (search: string) => `/attendance/requirements/custom/employees/?search=${encodeURIComponent(search)}`,
      customDetail:  (id: string) => `/attendance/requirements/custom/${id}/`,
      confirm:  (key: string) => `/attendance/requirements/${key}/confirm/`,
      report:   (page: number, search: string, key: string) =>
        `/attendance/requirements/report/?page=${page}&search=${encodeURIComponent(search)}&key=${encodeURIComponent(key)}`,
      waivers:  "/attendance/requirements/waivers/",
      waiver:   (waiverId: string) => `/attendance/requirements/waivers/${waiverId}/`,
      revokeWaiver: (waiverId: string) => `/attendance/requirements/waivers/${waiverId}/revoke/`,
      waiverList: (page: number, status: "active" | "all") => `/attendance/requirements/waivers/?page=${page}&status=${status}`,
      blockedAttempts: (page: number) => `/attendance/requirements/blocked-attempts/?page=${page}`,
    },
    geofencing: (branchPk: number) => `/branch/branches/${branchPk}/geofencing/`,

    // HR Management
    dashboard: "/attendance/dashboard/",
    records: "/attendance/records/",
    recordCreate: "/attendance/records/create/",
    record: (id: string) => `/attendance/records/${id}/`,
    overtime: "/attendance/overtime/",
    overtimeCreate: "/attendance/overtime/create/",
    invalidPunches: "/attendance/invalid-punches/",
    invalidPunchAssign: (id: string) => `/attendance/invalid-punches/${id}/assign/`,
    invalidPunchDiscard: (id: string) => `/attendance/invalid-punches/${id}/discard/`,
    invalidPunchConvert: (id: string) => `/attendance/invalid-punches/${id}/convert/`,
    recordAudit: (id: string) => `/attendance/records/${id}/audit/`,
    unPunches: "/attendance/un-punches/",
    import: "/attendance/import/",
    importSample: "/attendance/import/sample/",
    export: "/attendance/export/",
    corrections: "/attendance/corrections/",
    correctionReview: (id: string) => `/attendance/corrections/${id}/review/`,
    myCorrections: "/attendance/corrections/my/",
    employeeCalendar: (employeeId: string, month: string) => `/attendance/employee-calendar/?employee_id=${employeeId}&month=${month}`,

    faceRegistration: {
      submit:  "/attendance/face-registration/",
      me:      "/attendance/face-registration/me/",
      // One tap at a punch: the signed-in person agrees to the updated (v3) notice for their own Face ID.
      acknowledgeNotice: "/attendance/face-registration/me/acknowledge-notice/",
      pending: "/attendance/face-registration/pending/",
      review:  (id: string) => `/attendance/face-registration/${id}/review/`,

      // HR-initiated registration (register/update on someone's behalf, in person)
      register: "/attendance/face-registration/register/",
      employees: (search?: string, page = 1, faceStatus = "") => {
        const query = new URLSearchParams();
        if (search) query.set("search", search);
        if (faceStatus) query.set("face_status", faceStatus);
        if (page > 1) query.set("page", String(page));
        const text = query.toString();
        return `/attendance/face-registration/employees/${text ? `?${text}` : ""}`;
      },
      employeeStatus: (employeeUuid: string) => `/attendance/face-registration/employees/${employeeUuid}/status/`,
    },

    // Org-wide toggle (Attendance Settings -> Face ID Verification) — whether
    // face ID registration is mandatory and enforced at web clock-in/out.
    faceVerification: {
      status: "/attendance/face-verification/status/",
    },

    // One summary per client-side face-capture camera session (numbers only, fire-and-forget).
    faceCaptureTelemetry: "/attendance/face-capture-telemetry/",

    // Face ID upgrade (Dec 2026): turn challenge, capture signals, punch patterns, HR view of extra references.
    faceChallenge: "/attendance/face-challenge/",
    faceCaptureSignals: "/attendance/face-capture-signals/",
    faceCaptureSwitches: "/attendance/face-capture-switches/",
    faceCaptureSwitchesAdmin: "/attendance/face-capture-switches/admin/",
    faceAnomalies: (days = 7, page = 1) => `/attendance/face-anomalies/?days=${days}${page > 1 ? `&page=${page}` : ""}`,
    faceTemplates: {
      list:       (employeeUuid: string, page = 1) => `/attendance/face-templates/?employee=${encodeURIComponent(employeeUuid)}${page > 1 ? `&page=${page}` : ""}`,
      deactivate: (templateId: string) => `/attendance/face-templates/${templateId}/deactivate/`,
    },

    // Weekly Off Patterns (Settings) — existing backend CRUD, newly exposed to the frontend
    weeklyDayPolicies: "/attendance/weekly-days/",
    weeklyDayPolicy: (id: string) => `/attendance/weekly-days/${id}/`,

    // Working Hours Policies — doubles as "Shift" in the Hire wizard's Employment step
    workingHoursPolicies: "/attendance/working-hours/",
    workingHoursPolicy: (id: string) => `/attendance/working-hours/${id}/`,

    // Weekly Off Assignment (Attendance & Time tab)
    weeklyOffAssignments: "/attendance/weekly-off-assignments/",
    weeklyOffAssignmentsBulk: "/attendance/weekly-off-assignments/bulk/",
    weeklyOffAssignmentHistory: (employeeId: string) => `/attendance/weekly-off-assignments/${employeeId}/history/`,
  },

  voice: {
    parse: "/voice/parse/",
    transcribeFallback: "/voice/transcribe-fallback/",
    speak: "/voice/speak/",
    switches: "/voice/switches/",
    switchesAdmin: "/voice/switches/admin/",
  },

  notifications: {
    list: "/notifications/",
    unreadCount: "/notifications/unread-count/",
    markRead: (id: string) => `/notifications/${id}/read/`,
    markAllRead: "/notifications/read-all/",
    birthdayWish: "/notifications/birthday-wish/",
    settings: "/notifications/settings/",
    settingsCatalog: "/notifications/settings/catalog/",
  },

  employeeDashboard: {
    kpis:              "/dashboard/employee/kpis/",
    leaveBalances:     "/dashboard/employee/leave-balances/",
    actionItems:       "/dashboard/employee/action-items/",
    recentRequests:    "/dashboard/employee/recent-requests/",
    attendanceSummary: "/dashboard/employee/attendance-summary/",
    attendanceStatus:  "/dashboard/employee/attendance-status/",
    announcement:      "/dashboard/announcement/",
    birthdaysToday:    "/dashboard/employee/birthdays/today/",
    myBirthdayWidgets: "/dashboard/birthdays/mine/",
  },

  workStatus: {
    me:       "/work-status/me/",
    employee: (employeeId: string) => `/work-status/${employeeId}/`,
    myTasks:       "/work-status/me/tasks/",
    employeeTasks: (employeeId: string) => `/work-status/${employeeId}/tasks/`,
  },
  projectSync: {
    status: "/project-sync/status/",
  },

  payroll: {
    // Payroll setup (new engine): salary components, structures, assignments, payroll periods, tax slabs
    setup: {
      components: "/payroll/setup/components/",
      component: (id: string) => `/payroll/setup/components/${id}/`,
      structures: "/payroll/setup/structures/",
      structure: (id: string) => `/payroll/setup/structures/${id}/`,
      structureRows: (id: string) => `/payroll/setup/structures/${id}/rows/`,
      structureCheck: (id: string) => `/payroll/setup/structures/${id}/check/`,
      structureSubmit: (id: string) => `/payroll/setup/structures/${id}/submit/`,
      structureCancel: (id: string) => `/payroll/setup/structures/${id}/cancel/`,
      structureCopy: (id: string) => `/payroll/setup/structures/${id}/copy/`,
      assignments: "/payroll/setup/assignments/",
      assignment: (id: string) => `/payroll/setup/assignments/${id}/`,
      assignmentSubmit: (id: string) => `/payroll/setup/assignments/${id}/submit/`,
      assignmentCancel: (id: string) => `/payroll/setup/assignments/${id}/cancel/`,
      assignmentActive: "/payroll/setup/assignments/active/",
      periods: "/payroll/setup/periods/",
      period: (id: string) => `/payroll/setup/periods/${id}/`,
      taxSlabs: "/payroll/setup/tax-slabs/",
      taxSlab: (id: string) => `/payroll/setup/tax-slabs/${id}/`,
      formulaCheck: "/payroll/setup/formula-check/",
      slips: "/payroll/setup/slips/",
      slip: (id: string) => `/payroll/setup/slips/${id}/`,
      slipRecalculate: (id: string) => `/payroll/setup/slips/${id}/recalculate/`,
      slipSubmit: (id: string) => `/payroll/setup/slips/${id}/submit/`,
      slipCancel: (id: string) => `/payroll/setup/slips/${id}/cancel/`,
      slipPdf: (id: string) => `/payroll/setup/slips/${id}/pdf/`,
      additionalSalary: "/payroll/setup/additional-salary/",
      additionalSubmit: (id: string) => `/payroll/setup/additional-salary/${id}/submit/`,
      additionalCancel: (id: string) => `/payroll/setup/additional-salary/${id}/cancel/`,
      shadowRun: "/payroll/setup/shadow/run/",
      shadowCompare: "/payroll/setup/shadow/compare/",
      ctcConversion: "/payroll/setup/ctc-conversion/",
      employeeOptions: "/payroll/setup/employee-options/",
      previousIncome: "/payroll/setup/previous-employer-income/",
      taxProofs: "/payroll/setup/tax-proofs/",
      taxProofApprove: (id: string) => `/payroll/setup/tax-proofs/${id}/approve/`,
      taxProofReject: (id: string) => `/payroll/setup/tax-proofs/${id}/reject/`,
      taxWindows: "/payroll/setup/tax-windows/",
      regimeOverride: "/payroll/setup/tax-regime-override/",
      glMappings: "/payroll/setup/gl-mappings/",
      journals: "/payroll/setup/journals/",
      journalReverse: (id: string) => `/payroll/setup/journals/${id}/reverse/`,
      journalExport: (id: string) => `/payroll/setup/journals/${id}/export/`,
      entryAccounting: (id: string) => `/payroll/setup/entries/${id}/accounting/`,
      entryAccrual: (id: string) => `/payroll/setup/entries/${id}/accrual/`,
      entryPayment: (id: string) => `/payroll/setup/entries/${id}/payment/`,
      bankTemplates: "/payroll/setup/bank-templates/",
      bankTemplate: (id: string) => `/payroll/setup/bank-templates/${id}/`,
      bankPreview: (entryId: string) => `/payroll/setup/entries/${entryId}/bank-preview/`,
      bankFiles: (entryId: string) => `/payroll/setup/entries/${entryId}/bank-files/`,
      bankFileDownload: (id: string) => `/payroll/setup/bank-files/${id}/download/`,
      report: (key: string) => `/payroll/setup/reports/${key}/`,
      openingBalances: "/payroll/setup/opening-balances/",
      openingRows: (id: string) => `/payroll/setup/opening-balances/${id}/rows/`,
      openingApprove: (id: string) => `/payroll/setup/opening-balances/${id}/approve/`,
      openingCancel: (id: string) => `/payroll/setup/opening-balances/${id}/cancel/`,
      taxSheet: (slipId: string) => `/payroll/tax-sheets/${slipId}/`,
      entries: "/payroll/setup/entries/",
      entryValidate: "/payroll/setup/entries/validate/",
      entry: (id: string) => `/payroll/setup/entries/${id}/`,
      entryErrors: (id: string) => `/payroll/setup/entries/${id}/errors/`,
      entryRun: (id: string) => `/payroll/setup/entries/${id}/run/`,
      entrySubmit: (id: string) => `/payroll/setup/entries/${id}/submit/`,
      entryCancel: (id: string) => `/payroll/setup/entries/${id}/cancel/`,
    },
    // Settings
    settings: "/payroll/settings/",
    salaryPreview: "/payroll/salary-preview/",
    allowances: "/payroll/allowances/",
    allowance: (id: string) => `/payroll/allowances/${id}/`,

    // Salary structures
    structures: "/payroll/structures/",
    structure: (id: string, asOf?: string) => `/payroll/structures/${id}/${asOf ? `?as_of=${asOf}` : ""}`,
    components: (structureId: string) => `/payroll/structures/${structureId}/components/`,
    component: (structureId: string, id: string) => `/payroll/structures/${structureId}/components/${id}/`,
    reorderComponents: (structureId: string) => `/payroll/structures/${structureId}/components/reorder/`,

    // Statutory config (per state)
    statutory: "/payroll/statutory/",
    statutoryDetail: (id: string) => `/payroll/statutory/${id}/`,
    statutoryByState: (stateId: string) => `/payroll/statutory/by-state/${stateId}/`,

    // Branch payroll config
    branchConfig: "/payroll/branch-config/",
    branchConfigDetail: (id: string) => `/payroll/branch-config/${id}/`,
    branchConfigByBranch: (branchId: string) => `/payroll/branch-config/by-branch/${branchId}/`,
    companyCodePf: (branchId: string) => `/payroll/company-code-pf/${branchId}/`,
    companyCodePfReset: (branchId: string) => `/payroll/company-code-pf/${branchId}/reset/`,

    // Employee salary config (CTC)
    salarySetup: "/payroll/salary-setup/",
    salarySetupSummary: "/payroll/salary-setup/summary/",
    salarySetupPayrollStatus: (employeeUuid: string) => `/payroll/salary-setup/${employeeUuid}/payroll-status/`,
    employeeSalary: "/payroll/employee-salary/",
    employeeSalaryDetail: (id: string) => `/payroll/employee-salary/${id}/`,
    employeeSalaryImpact: "/payroll/employee-salary/impact/",
    employeeSalaryBreakdown: (id: string) => `/payroll/employee-salary/${id}/breakdown/`,
    employeeSalaryHistory: (employeeId: string) => `/payroll/employee-salary/history/${employeeId}/`,
    employeePayslipHistory: (employeeId: string) => `/payroll/employees/${employeeId}/payslips/`,

    // Payroll cycles
    cycles: "/payroll/cycles/",
    cycle: (id: string) => `/payroll/cycles/${id}/`,
    approveAttendance:   (id: string) => `/payroll/cycles/${id}/approve-attendance/`,
    managerApprovals:    (id: string) => `/payroll/cycles/${id}/manager-approvals/`,
    pendingApprovalCycles: "/payroll/cycles/pending-approval/",
    attendanceSummary:   (id: string) => `/payroll/cycles/${id}/attendance-summary/`,
    employeeDailyAttendance: (cycleId: string, employeeId: string) => `/payroll/cycles/${cycleId}/attendance-daily/${employeeId}/`,
    processCycle: (id: string) => `/payroll/cycles/${id}/process/`,
    eligibleEmployees: (id: string) => `/payroll/cycles/${id}/eligible-employees/`,
    markPaid: (id: string) => `/payroll/cycles/${id}/mark-paid/`,
    salaryTransferStatus: (id: string) => `/payroll/cycles/${id}/salary-transfer/status/`,
    salaryTransferConfirm: (id: string) => `/payroll/cycles/${id}/salary-transfer/confirm/`,
    salaryTransferDownload: (id: string) => `/payroll/cycles/${id}/salary-transfer/download/`,
    // Payroll committee (L1) approval of a calculated payroll
    committeePending: "/payroll/committee/pending/",
    committeeStatus: (id: string) => `/payroll/cycles/${id}/committee/`,
    committeeDecide: (id: string) => `/payroll/cycles/${id}/committee/decide/`,
    cancelCycle: (id: string) => `/payroll/cycles/${id}/cancel/`,
    cycleEcr:     (id: string) => `/payroll/cycles/${id}/ecr/`,
    cycleEcrPdf:  (id: string) => `/payroll/cycles/${id}/ecr/pdf/`,
    cycleEcrText: (id: string) => `/payroll/cycles/${id}/ecr-text/`,
    cycleEsic:    (id: string) => `/payroll/cycles/${id}/esic/`,

    // Payslips (HR)
    cyclePayslips: (cycleId: string) => `/payroll/cycles/${cycleId}/payslips/`,
    cycleCalculationIssues: (cycleId: string) => `/payroll/cycles/${cycleId}/calculation-issues/`,
    dispatchPayslips: (cycleId: string) => `/payroll/cycles/${cycleId}/payslips/dispatch/`,
    resendPayslipEmails: (cycleId: string) => `/payroll/cycles/${cycleId}/payslips/resend-emails/`,
    expenseSummary: (cycleId: string) => `/payroll/cycles/${cycleId}/expense-summary/`,
    referralBonusSummary: (cycleId: string) => `/payroll/cycles/${cycleId}/referral-bonus-summary/`,
    payslip: (id: string) => `/payroll/payslips/${id}/`,
    payslipReimbBonus: (id: string) => `/payroll/payslips/${id}/reimb-bonus/`,

    // Employee self-service
    myPayslips: "/payroll/my-payslips/",
    acknowledgePayslip: (id: string) => `/payroll/my-payslips/${id}/acknowledge/`,
    logPayslipDownload: (id: string) => `/payroll/my-payslips/${id}/log-download/`,
    payslipPdf: (id: string) => `/payroll/my-payslips/${id}/pdf/`,
    form16Pdf: (fyStartYear: number) => `/payroll/my-payslips/form16/${fyStartYear}/pdf/`,

    // Tax declarations
    taxDeclarations: "/payroll/tax-declarations/",
    taxDeclarationSchema: "/payroll/tax-declarations/schema/",
    myTaxDeclaration: "/payroll/tax-declarations/me/",
    submitTaxDeclaration: "/payroll/tax-declarations/me/submit/",
    approveTaxDeclaration: (id: string) => `/payroll/tax-declarations/${id}/approve/`,

    // Queries
    queries: "/payroll/queries/",
    resolveQuery: (id: string) => `/payroll/queries/${id}/resolve/`,

    // Adjustments
    adjustments: "/payroll/adjustments/",
    adjustmentDetail: (id: string) => `/payroll/adjustments/${id}/`,
    adjustmentsBulkImport: "/payroll/adjustments/bulk-import/",

    // Branch payroll status overview (admin only)
    branchStatus: "/payroll/branch-status/",
  },

  dashboard: {
    // System Admin
    kpis:                "/dashboard/system-admin/kpis/",
    announcement:        "/dashboard/system-admin/announcement/",
    pendingApprovals:    "/dashboard/system-admin/pending-approvals/",
    departmentHeadcount: "/dashboard/system-admin/department-headcount/",
    employeeLifecycle:   "/dashboard/system-admin/employee-lifecycle/",
    birthdaysToday:      "/dashboard/system-admin/birthdays/today/",
    birthdaysUpcoming:   "/dashboard/system-admin/birthdays/upcoming/",
    auditLogs:           "/dashboard/system-admin/audit-logs/",
    // HR
    hrKpis:                "/dashboard/hr/kpis/",
    hrActionQueue:         "/dashboard/hr/action-queue/",
    hrRecruitmentFunnel:   "/dashboard/hr/recruitment-funnel/",
    hrAttendanceSummary:   "/dashboard/hr/attendance-summary/",
    overview:              "/dashboard/hr/overview/",
    lifecycleRegister:     "/dashboard/hr/lifecycle-register/",
    headcountTrend:        "/dashboard/trends/headcount/",
    leaveTrend:            "/dashboard/trends/leave/",
    payrollCostTrend:      "/dashboard/trends/payroll-cost/",
    attendanceOverview:    "/dashboard/module/attendance-overview/",
    leaveOverview:         "/dashboard/module/leave-overview/",
    payrollOverview:       "/dashboard/module/payroll-overview/",
    performanceOverview:   "/dashboard/module/performance-overview/",
    reportsOverview:       "/dashboard/module/reports-overview/",
    reports:               "/dashboard/reports/",
    reportRecipients:      "/dashboard/reports/recipients/",
    reportPreview:         (key: string) => `/dashboard/reports/${key}/preview/`,
    reportDownload:        (key: string) => `/dashboard/reports/${key}/download/`,
    reportSend:            (key: string) => `/dashboard/reports/${key}/send/`,
    settingsOverview:      "/dashboard/module/settings-overview/",
    hrDepartmentHeadcount: "/dashboard/department-headcount/",
    hrEmployeeLifecycle:   "/dashboard/hr/employee-lifecycle/",
    hrBirthdaysToday:      "/dashboard/hr/birthdays/today/",
    hrBirthdaysUpcoming:   "/dashboard/hr/birthdays/upcoming/",
    // Manager / Team Lead dashboard
    manager:               "/dashboard/manager/",
  },
} as const;
