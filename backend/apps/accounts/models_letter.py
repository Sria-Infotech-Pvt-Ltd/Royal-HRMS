import uuid

from django.conf import settings
from django.db import models

from core.storage import letter_page_image_upload_path


class LetterPageDesign(models.Model):
    """The look of a letter's pages, set once and shared by many letters: a banner across the top, a footer band along the bottom,
    margins, font and the page number. `footer_columns` is a list of up to 4 {"title": str, "lines": [str]} printed on the band."""
    FONTS = [('sans', 'Modern'), ('serif', 'Classic')]

    id             = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name           = models.CharField(max_length=100, unique=True)
    banner_image   = models.ImageField(upload_to=letter_page_image_upload_path, null=True, blank=True)
    banner_height_mm = models.PositiveSmallIntegerField(default=28)
    banner_first_page_only = models.BooleanField(default=False)
    footer_image   = models.ImageField(upload_to=letter_page_image_upload_path, null=True, blank=True)
    # A certificate design's own artwork: when set it fills the whole landscape page and replaces the drawn frame, seal and values row.
    background_image = models.ImageField(upload_to=letter_page_image_upload_path, null=True, blank=True)
    footer_columns = models.JSONField(default=list, blank=True)
    footer_bg      = models.CharField(max_length=7, default='#0b2a5b')
    footer_text    = models.CharField(max_length=7, default='#ffffff')
    footer_height_mm = models.PositiveSmallIntegerField(default=22)
    font           = models.CharField(max_length=10, choices=FONTS, default='serif')
    font_size      = models.PositiveSmallIntegerField(default=11)
    margin_side_mm = models.PositiveSmallIntegerField(default=22)
    show_page_number = models.BooleanField(default=True)
    # 'letter' is the usual portrait page; 'certificate' is a landscape page with a drawn gold frame, seal and centred wording.
    layout         = models.CharField(max_length=12, default='letter')
    accent_color   = models.CharField(max_length=7, default='#d81b60')
    style          = models.JSONField(default=dict, blank=True)   # certificate fonts, frame colour, seal and values row (see letter_certificate.clean_style)
    is_default     = models.BooleanField(default=False)
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_letter_page_designs'
        ordering = ['name']

    def __str__(self) -> str:
        return self.name


class LetterTemplate(models.Model):
    """One kind of letter (offer, appointment, relieving...). `data` is {"blocks": [...]}; apps.accounts.letter_pdf draws it."""
    TYPES = [
        ('offer', 'Offer letter'), ('appointment', 'Appointment letter'), ('relieving', 'Relieving letter'),
        ('experience', 'Experience letter'), ('internship', 'Internship letter'), ('certificate', 'Certificate'), ('custom', 'Other'),
    ]

    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code        = models.SlugField(max_length=60, unique=True)
    name        = models.CharField(max_length=150)
    letter_type = models.CharField(max_length=20, choices=TYPES, default='custom')
    page_design = models.ForeignKey(LetterPageDesign, on_delete=models.SET_NULL, null=True, blank=True, related_name='templates')
    data        = models.JSONField(default=dict)
    is_active   = models.BooleanField(default=True)
    version     = models.PositiveIntegerField(default=1)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)
    updated_by  = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        db_table = 'hrms_letter_templates'
        ordering = ['name']

    def __str__(self) -> str:
        return f'{self.name} (v{self.version})'


class LetterTemplateVersion(models.Model):
    """A saved state of a letter, kept so an earlier wording can be compared and restored."""
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    template   = models.ForeignKey(LetterTemplate, on_delete=models.CASCADE, related_name='versions')
    number     = models.PositiveIntegerField()
    data       = models.JSONField(default=dict)
    note       = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        db_table = 'hrms_letter_template_versions'
        ordering = ['-number']
        constraints = [models.UniqueConstraint(fields=['template', 'number'], name='uniq_letter_template_version_number')]

    def __str__(self) -> str:
        return f'{self.template_id} v{self.number}'


class IssuedLetter(models.Model):
    """A letter given to one employee. The PDF is kept exactly as it was issued, so editing the letter's wording or design later never
    changes it. Only the documents of a confirmation are not kept: their row has no PDF and just says what was sent, to whom and when.
    It holds personal data (and, for offer/appointment letters, salary), so it is only ever served to people allowed to issue letters."""
    id             = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee       = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='issued_letters')
    template       = models.ForeignKey(LetterTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name='issued')
    letter_name    = models.CharField(max_length=150)
    template_version = models.PositiveIntegerField(default=1)
    file_name      = models.CharField(max_length=200)
    pdf            = models.BinaryField()
    # True when the PDF shows pay (a compensation table, a CTC): only people holding payroll.view, and the employee, may open it.
    has_salary     = models.BooleanField(default=False)
    confirmation   = models.ForeignKey('accounts.EmployeeConfirmation', on_delete=models.SET_NULL, null=True, blank=True, related_name='letters')
    emailed_to     = models.EmailField(blank=True)
    issued_by      = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_issued_letters'
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(   # a retried confirmation keeps its letters instead of making them again
            fields=['confirmation', 'template'], condition=models.Q(confirmation__isnull=False), name='uniq_letter_per_confirmation')]

    def __str__(self) -> str:
        return f'{self.letter_name} to {self.employee_id}'
