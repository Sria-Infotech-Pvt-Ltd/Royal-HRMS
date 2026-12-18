from django.conf import settings
from django.db import models

from apps.branch.models import Branch
from core.storage import AuthenticatedRawMediaCloudinaryStorage, candidate_resume_upload_path


class Candidate(models.Model):
    MODE_IN_PERSON  = 'in_person'
    MODE_VIDEO_CALL = 'video_call'
    MODE_PHONE      = 'phone'
    MODE_CHOICES = [
        (MODE_IN_PERSON,  'In-Person'),
        (MODE_VIDEO_CALL, 'Video Call'),
        (MODE_PHONE,      'Phone'),
    ]

    STATUS_PENDING             = 'pending'
    STATUS_SCREENING           = 'screening'
    STATUS_INTERVIEW_SCHEDULED = 'interview_scheduled'
    STATUS_INTERVIEW_DONE      = 'interview_done'
    STATUS_SELECTED            = 'selected'
    STATUS_OFFER_SENT          = 'offer_sent'
    STATUS_CONVERTED           = 'converted'
    STATUS_REJECTED            = 'rejected'
    STATUS_CHOICES = [
        (STATUS_PENDING,             'Pending'),
        (STATUS_SCREENING,           'Screening'),
        (STATUS_INTERVIEW_SCHEDULED, 'Interview Scheduled'),
        (STATUS_INTERVIEW_DONE,      'Interview Done'),
        (STATUS_SELECTED,            'Selected'),
        (STATUS_OFFER_SENT,          'Offer Sent'),
        (STATUS_CONVERTED,           'Converted to Employee'),
        (STATUS_REJECTED,            'Rejected'),
    ]

    # How the candidate entered the interview list. '' = not recorded (candidates
    # added before this field existed whose origin could not be identified).
    SOURCE_NOT_RECORDED = ''
    SOURCE_MANUAL       = 'manual'
    SOURCE_BULK_IMPORT  = 'bulk_import'
    SOURCE_REFERRAL     = 'referral'
    SOURCE_PUBLIC_LINK  = 'public_link'
    SOURCE_CHOICES = [
        (SOURCE_NOT_RECORDED, 'Not recorded'),
        (SOURCE_MANUAL,       'Added by HR'),
        (SOURCE_BULK_IMPORT,  'Bulk import'),
        (SOURCE_REFERRAL,     'Employee referral'),
        (SOURCE_PUBLIC_LINK,  'Application link'),
    ]

    name             = models.CharField(max_length=200)
    email            = models.EmailField()
    phone            = models.CharField(max_length=20, blank=True)
    position_applied = models.CharField(max_length=200)
    branch           = models.ForeignKey(
                           Branch,
                           on_delete=models.SET_NULL,
                           null=True, blank=True,
                           related_name='candidates',
                       )
    interview_date   = models.DateField(null=True, blank=True)
    interview_time   = models.TimeField(null=True, blank=True)
    interviewer      = models.ForeignKey(
                           settings.AUTH_USER_MODEL,
                           on_delete=models.SET_NULL,
                           null=True, blank=True,
                           related_name='interviews_as_interviewer',
                       )
    interview_mode   = models.CharField(max_length=20, choices=MODE_CHOICES, default=MODE_IN_PERSON)
    meeting_link     = models.URLField(max_length=500, blank=True, help_text='Video call link — shown to the candidate when interview_mode is Video Call.')
    notes            = models.TextField(blank=True)
    status           = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    referral_by      = models.ForeignKey(
                           settings.AUTH_USER_MODEL,
                           on_delete=models.SET_NULL,
                           null=True, blank=True,
                           related_name='referrals_made',
                       )
    details_filled          = models.BooleanField(default=False)
    hr_approved             = models.BooleanField(default=False)
    portal_credentials_sent = models.BooleanField(default=False)
    portal_user             = models.ForeignKey(
                                  settings.AUTH_USER_MODEL,
                                  on_delete=models.SET_NULL,
                                  null=True, blank=True,
                                  related_name='candidate_portal',
                              )
    added_by         = models.ForeignKey(
                           settings.AUTH_USER_MODEL,
                           on_delete=models.SET_NULL,
                           null=True, blank=True,
                           related_name='candidates_added',
                       )
    source           = models.CharField(max_length=20, choices=SOURCE_CHOICES, blank=True,
                                        default=SOURCE_NOT_RECORDED, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_candidates'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.name} — {self.position_applied}'


class CandidateLog(models.Model):
    TYPE_SUCCESS = 'success'
    TYPE_ERROR   = 'error'
    TYPE_INFO    = 'info'
    TYPE_WARN    = 'warn'
    TYPE_CHOICES = [
        (TYPE_SUCCESS, 'Success'),
        (TYPE_ERROR,   'Error'),
        (TYPE_INFO,    'Info'),
        (TYPE_WARN,    'Warning'),
    ]

    candidate   = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name='logs')
    log_type    = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_INFO)
    title       = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hrms_candidate_logs'
        ordering = ['created_at']

    def __str__(self):
        return f'{self.candidate.name} — {self.title}'


class CandidateInterview(models.Model):
    """
    One interview round. The candidate's own interview_* fields stay the current
    (latest open) round so existing screens, emails and checks keep working; this
    table keeps every round, including those of an earlier application.

    is_closed: the round is finished — a later round was scheduled, or the
    application was reopened. Closed rounds are never overwritten by edits.
    result '' means no result was recorded (e.g. rounds copied by the migration).
    """
    RESULT_NOT_RECORDED = ''
    RESULT_PENDING      = 'pending'
    RESULT_PASSED       = 'passed'
    RESULT_FAILED       = 'failed'
    RESULT_ON_HOLD      = 'on_hold'
    RESULT_NO_SHOW      = 'no_show'
    RESULT_CHOICES = [
        (RESULT_NOT_RECORDED, 'Not recorded'),
        (RESULT_PENDING,      'Awaiting result'),
        (RESULT_PASSED,       'Passed'),
        (RESULT_FAILED,       'Not cleared'),
        (RESULT_ON_HOLD,      'On hold'),
        (RESULT_NO_SHOW,      'No show'),
    ]

    candidate        = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name='interviews')
    round_no         = models.PositiveSmallIntegerField()
    position_applied = models.CharField(max_length=200, blank=True)
    interview_date   = models.DateField(null=True, blank=True)
    interview_time   = models.TimeField(null=True, blank=True)
    interviewer      = models.ForeignKey(
                           settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                           null=True, blank=True, related_name='candidate_interview_rounds',
                       )
    interview_mode   = models.CharField(max_length=20, choices=Candidate.MODE_CHOICES, blank=True)
    meeting_link     = models.URLField(max_length=500, blank=True)
    result           = models.CharField(max_length=20, choices=RESULT_CHOICES, blank=True, default=RESULT_PENDING)
    feedback         = models.TextField(blank=True)
    remarks          = models.TextField(blank=True)
    is_closed        = models.BooleanField(default=False)
    created_by       = models.ForeignKey(
                           settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                           null=True, blank=True, related_name='candidate_interview_rounds_created',
                       )
    created_at       = models.DateTimeField(auto_now_add=True)
    updated_at       = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_candidate_interviews'
        ordering = ['round_no']
        constraints = [
            models.UniqueConstraint(fields=['candidate', 'round_no'], name='uniq_candidate_interview_round'),
        ]

    def __str__(self):
        return f'{self.candidate.name} — round {self.round_no}'


class CandidateEmail(models.Model):
    STATUS_SENT   = 'sent'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [
        (STATUS_SENT,   'Sent'),
        (STATUS_FAILED, 'Failed'),
    ]

    candidate     = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name='emails')
    template_used = models.CharField(max_length=100, blank=True)
    subject       = models.CharField(max_length=500)
    to_email      = models.EmailField()
    status        = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_SENT)
    sent_by       = models.ForeignKey(
                        settings.AUTH_USER_MODEL,
                        on_delete=models.SET_NULL,
                        null=True, blank=True,
                        related_name='recruitment_emails_sent',
                    )
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hrms_candidate_emails'
        ordering = ['-sent_at']

    def __str__(self):
        return f'{self.subject} → {self.to_email}'


class ReferralRule(models.Model):
    icon      = models.CharField(max_length=50)
    title     = models.CharField(max_length=150)
    body      = models.TextField()
    order     = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'referral_rule'
        ordering = ['order']

    def __str__(self):
        return self.title


class ReferralBonus(models.Model):
    STATUS_PENDING  = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_PAID     = 'paid'
    STATUS_CHOICES  = [
        (STATUS_PENDING,  'Pending'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_PAID,     'Paid'),
    ]

    candidate    = models.OneToOneField(
                       Candidate,
                       on_delete=models.CASCADE,
                       related_name='referral_bonus',
                   )
    referrer     = models.ForeignKey(
                       settings.AUTH_USER_MODEL,
                       on_delete=models.PROTECT,
                       related_name='referral_bonuses_earned',
                   )
    bonus_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status       = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    approved_by  = models.ForeignKey(
                       settings.AUTH_USER_MODEL,
                       on_delete=models.SET_NULL,
                       null=True, blank=True,
                       related_name='referral_bonuses_approved',
                   )
    approved_at  = models.DateTimeField(null=True, blank=True)
    paid_by      = models.ForeignKey(
                       settings.AUTH_USER_MODEL,
                       on_delete=models.SET_NULL,
                       null=True, blank=True,
                       related_name='referral_bonuses_paid',
                   )
    paid_at      = models.DateTimeField(null=True, blank=True)
    notes        = models.TextField(blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'referral_bonus'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.referrer.full_name} — {self.bonus_amount} ({self.status})'


# ─── Public application forms and links ───────────────────────────────────────

class ApplicationForm(models.Model):
    """
    A reusable application form HR builds once and shares through any number of
    ApplicationLinks. `fields` is the working draft; candidates only ever see a
    published ApplicationFormVersion, so editing the draft never changes a form
    someone is filling in. Publishing freezes the draft into a new version.
    """
    name            = models.CharField(max_length=150)
    description     = models.TextField(blank=True)
    fields          = models.JSONField(default=list)
    current_version = models.ForeignKey(
                          'ApplicationFormVersion', on_delete=models.SET_NULL,
                          null=True, blank=True, related_name='+',
                      )
    is_active       = models.BooleanField(default=True)
    created_by      = models.ForeignKey(
                          settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                          null=True, blank=True, related_name='application_forms_created',
                      )
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_application_forms'
        ordering = ['name']

    def __str__(self):
        return self.name


class ApplicationFormVersion(models.Model):
    """An immutable published copy of a form's fields. Applications point here,
    so what each candidate saw and answered is kept exactly."""
    form         = models.ForeignKey(ApplicationForm, on_delete=models.CASCADE, related_name='versions')
    version      = models.PositiveIntegerField()
    fields       = models.JSONField(default=list)
    published_by = models.ForeignKey(
                       settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                       null=True, blank=True, related_name='+',
                   )
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hrms_application_form_versions'
        ordering = ['form', '-version']
        constraints = [
            models.UniqueConstraint(fields=['form', 'version'], name='uniq_application_form_version'),
        ]

    def __str__(self):
        return f'{self.form.name} v{self.version}'


class ApplicationLink(models.Model):
    """A shareable public link (and QR code) to a form, for one position and branch."""
    form             = models.ForeignKey(ApplicationForm, on_delete=models.PROTECT, related_name='links')
    position         = models.CharField(max_length=200)
    branch           = models.ForeignKey(
                           Branch, on_delete=models.PROTECT,
                           null=True, blank=True, related_name='application_links',
                       )
    token            = models.CharField(max_length=64, unique=True)
    is_active        = models.BooleanField(default=True)
    expires_at       = models.DateTimeField(null=True, blank=True)
    max_submissions  = models.PositiveIntegerField(null=True, blank=True)
    submission_count = models.PositiveIntegerField(default=0)
    created_by       = models.ForeignKey(
                           settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                           null=True, blank=True, related_name='application_links_created',
                       )
    created_at       = models.DateTimeField(auto_now_add=True)
    updated_at       = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_application_links'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.position} ({self.form.name})'


class CandidateApplication(models.Model):
    """What a candidate submitted through a public link: the answers, the exact
    form version they answered, and the resume (private storage)."""
    candidate    = models.OneToOneField(Candidate, on_delete=models.CASCADE, related_name='application')
    link         = models.ForeignKey(
                       ApplicationLink, on_delete=models.SET_NULL,
                       null=True, blank=True, related_name='applications',
                   )
    form_version = models.ForeignKey(ApplicationFormVersion, on_delete=models.PROTECT, related_name='applications')
    answers      = models.JSONField(default=dict)
    resume       = models.FileField(upload_to=candidate_resume_upload_path,
                                    storage=AuthenticatedRawMediaCloudinaryStorage(),
                                    max_length=255, blank=True)
    resume_name  = models.CharField(max_length=150, blank=True)
    resume_type  = models.CharField(max_length=10, blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hrms_candidate_applications'

    def __str__(self):
        return f'Application — {self.candidate_id}'
