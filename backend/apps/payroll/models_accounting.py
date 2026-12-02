"""
Accounting and bank file for the new engine (shadow mode: nothing here moves money or posts to a real ledger).

  PayrollJournal       one balanced entry for a Payroll Entry: the ACCRUAL (debit expense for earnings, credit liabilities for deductions, credit
                       Payroll Payable for net pay) or the PAYMENT (debit Payroll Payable, credit Bank), or a REVERSAL of either. Nothing is deleted:
                       a cancelled entry reverses its journals with a reason and the originals stay, marked reversed.
  PayrollJournalLine   one debit or credit line (account, optional cost centre, narration).
  SlipBankTemplate     a bank's file layout as data: column order, headers, date format, file type. A generic NEFT-style CSV ships with the product.
  SlipBankFile         a record that a bank file was generated (who, when, how many, the total, a checksum). The file itself is NOT stored: it holds
                       full account numbers, so it is made on the spot, downloaded once, and every generation and download is audit-logged.
"""
import uuid

from django.db import models


class PayrollJournal(models.Model):
    KIND_ACCRUAL, KIND_PAYMENT = 'accrual', 'payment'
    KIND_ACCRUAL_REVERSAL, KIND_PAYMENT_REVERSAL = 'accrual_reversal', 'payment_reversal'
    KIND_CHOICES = [(KIND_ACCRUAL, 'Accrual'), (KIND_PAYMENT, 'Payment'), (KIND_ACCRUAL_REVERSAL, 'Accrual reversal'), (KIND_PAYMENT_REVERSAL, 'Payment reversal')]
    STATUS_POSTED, STATUS_REVERSED = 'posted', 'reversed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entry = models.ForeignKey('payroll.PayrollEntry', on_delete=models.PROTECT, related_name='journals')
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    status = models.CharField(max_length=10, choices=[(STATUS_POSTED, 'Posted'), (STATUS_REVERSED, 'Reversed')], default=STATUS_POSTED, db_index=True)
    reference = models.CharField(max_length=60)
    posting_date = models.DateField()
    group_by = models.CharField(max_length=12, default='none')
    total_debit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_credit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    reversal_of = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='reversals')
    reason = models.CharField(max_length=300, blank=True)
    is_shadow = models.BooleanField(default=True)
    posted_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    last_exported_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_journals'
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['entry', 'kind'], condition=models.Q(status='posted', kind__in=['accrual', 'payment']),
                                               name='payroll_journal_one_posted_per_kind')]

    def __str__(self):
        return f'{self.reference} ({self.kind}, {self.status})'


class PayrollJournalLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    journal = models.ForeignKey(PayrollJournal, on_delete=models.CASCADE, related_name='lines')
    account_code = models.CharField(max_length=40)
    cost_centre = models.CharField(max_length=100, blank=True)
    debit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    credit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    narration = models.CharField(max_length=300, blank=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_journal_lines'
        ordering = ['journal', 'order']

    def __str__(self):
        return f'{self.account_code} Dr {self.debit} Cr {self.credit}'


class SlipBankTemplate(models.Model):
    FILE_CSV, FILE_TXT = 'csv', 'txt'
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    columns = models.JSONField(default=list, help_text='Ordered [{"header": "Beneficiary Account", "source": "account_number"}]; sources are a fixed list.')
    date_format = models.CharField(max_length=30, default='%d-%m-%Y', help_text='strftime pattern for date columns.')
    file_type = models.CharField(max_length=4, choices=[(FILE_CSV, 'CSV (comma)'), (FILE_TXT, 'Text (pipe)')], default=FILE_CSV)
    include_header = models.BooleanField(default=True)
    file_name_pattern = models.CharField(max_length=120, default='salary_{period}_{version}.csv')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_slip_bank_templates'
        ordering = ['code']

    def __str__(self):
        return self.code


class SlipBankFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entry = models.ForeignKey('payroll.PayrollEntry', on_delete=models.PROTECT, related_name='bank_files')
    template = models.ForeignKey(SlipBankTemplate, on_delete=models.PROTECT, related_name='files')
    version = models.PositiveIntegerField(default=1)
    file_name = models.CharField(max_length=200)
    row_count = models.PositiveIntegerField(default=0)
    total_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    excluded = models.JSONField(default=dict, blank=True, help_text='Counts of people left out and why (never names or numbers).')
    checksum = models.CharField(max_length=64)
    reason = models.CharField(max_length=300, blank=True)
    generated_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payroll_slip_bank_files'
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['entry', 'template', 'version'], name='slip_bank_file_one_version')]

    def __str__(self):
        return f'{self.file_name} v{self.version}'
