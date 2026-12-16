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
    detail: (id: string | number) => `/announcements/${id}/`,
    view: (id: string | number) => `/announcements/${id}/view/`,
    react: (id: string | number) => `/announcements/${id}/react/`,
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
  },

  employees: {
    editDraft: (id: string) => `/employees/${id}/edit-draft/`,
    editDraftResume: (id: string) => `/employees/${id}/edit-draft/resume/`,
    list: "/employees/",
    stats: "/employees/stats/",
    headcount: "/employees/headcount/",
    hrList: "/employees/hrs/",
    managerList: "/employees/managers/",
    bulkAssignManager: "/employees/bulk-assign-manager/",
    bulkMoveOrgUnit: "/employees/bulk-move-org-unit/",
    me: "/employees/me/",
    myPhoto: "/employees/me/photo/",
    myTheme: "/employees/me/theme/",
    myAccess: "/employees/me/access/",
    myLanguage: "/employees/me/language/",
    myEmploymentLetterPdf: "/employees/me/employment-letter/",
    detail: (id: string) => `/employees/${id}/`,
    promotions: (id: string) => `/employees/${id}/promotions/`,
    actionHistory: (id: string) => `/employees/${id}/action-history/`,
    auditTrail: (id: string) => `/employees/${id}/audit-trail/`,
    actionRequests: (id: string) => `/employees/${id}/action-requests/`,
    profile: (id: string) => `/employees/${id}/profile/`,
    reportingManager: (id: string) => `/employees/${id}/reporting-manager/`,
    hr: (id: string) => `/employees/${id}/hr/`,
    approvalMatrix: (id: string) => `/employees/${id}/approval-matrix/`,
    approverOptions: "/employees/approver-options/",
    approverAssignments: (id: string) => `/employees/${id}/approver-assignments/`,
    myApprovals: "/employees/me/approvals/",
    mySkills: "/employees/me/skills/",
    mySkill: (id: string) => `/employees/me/skills/${id}/`,
    documents: (id: string) => `/employees/${id}/documents/`,
    photo: (id: string) => `/employees/${id}/photo/`,
    customFileFields: (id: string) => `/employees/${id}/custom-file-fields/`,
    resetPassword: (id: string) => `/employees/${id}/reset-password/`,
    resendInvite: (id: string) => `/employees/${id}/resend-invite/`,
    inviteStatus: (id: string) => `/employees/${id}/invite-status/`,
    onboardingHistory: (id: string) => `/employees/${id}/onboarding-history/`,
    revealSensitive: (id: string) => `/employees/${id}/reveal-sensitive/`,
    confirm: (id: string) => `/employees/${id}/confirm/`,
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
    scanDocument: (id: string) => `/hire-actions/${id}/scan-document/`,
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
    resolveTemplateContext: "/settings/email-templates/resolve-context/",
    emailDesign: "/settings/email-design/",
    emailDesignPreview: "/settings/email-design/preview/",
    emailDesignTestSend: "/settings/email-design/test-send/",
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

  // ESS "Documents" self-service submission list — deliberately separate
  // from the org-wide Document Center (see documents/_data.ts's own
  // DOCUMENTS_BASE, which stays untouched for that shared repository).
  myDocuments: {
    submissions: "/document-submissions/",
    submissionDetail: (id: string) => `/document-submissions/${id}/`,
  },

  expenses: {
    list: "/expenses/",
    stats: "/expenses/stats/",
    categories: "/expenses/categories/",
    updateStatus: "/expenses/status/",
    detail: (id: string) => `/expenses/${id}/`,
    approve: (id: string) => `/expenses/${id}/approve/`,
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
    startAppraisal:    (id: string) => `/performance/cycles/${id}/start/`,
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
    settings: "/notifications/settings/",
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

    // Employee salary config (CTC)
    salarySetup: "/payroll/salary-setup/",
    salarySetupSummary: "/payroll/salary-setup/summary/",
    salarySetupPayrollStatus: (employeeUuid: string) => `/payroll/salary-setup/${employeeUuid}/payroll-status/`,
    employeeSalary: "/payroll/employee-salary/",
    employeeSalaryDetail: (id: string) => `/payroll/employee-salary/${id}/`,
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
