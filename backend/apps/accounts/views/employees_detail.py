
from __future__ import annotations

from core.access import employee_in_scope, users_with_permission
from apps.accounts.services_access_guards import assignment_refusal
from apps.accounts.services_employee_id_history import was_given_up_on_confirmation
from core.permissions import has_perm
import csv
import io
import logging
import os
import re
import secrets
import string
from collections import defaultdict
from datetime import date, datetime, timedelta

import requests as http_req

PHONE_RE = re.compile(r'^(?:\+?91)?\d{10}$')
_PHONE_FORMAT_CHARS_RE = re.compile(r'[\s\-()./]')
NAME_RE = re.compile(r"^[A-Za-z0-9]+(?:[ '\-][A-Za-z0-9]+)*$")
EMAIL_RE = re.compile(
    r'^[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?'
    r'(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$'
)


def _is_valid_phone(raw: str) -> bool:
    """True if raw is a 10-digit number, with formatting (spaces/-/()/. /) and
    an optional +91/91 prefix stripped out first."""
    return bool(PHONE_RE.match(_PHONE_FORMAT_CHARS_RE.sub('', raw)))

from django.conf import settings
from django.core import signing
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import HttpResponse, StreamingHttpResponse
from django.db.models.deletion import ProtectedError
from django.db.models import Count, Exists, F, Max, OuterRef, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.employment_types import invalid_employment_type_message, normalize_employment_type
from core.file_validation import validate_file_content as _validate_file_content
from core.pagination import paginate, paginated_data
from core.person_names import format_person_name
from core.permissions import HasSettingsPermission, has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success
from core.template_context import (
    candidate_context as _candidate_template_context,
    expense_context as _expense_template_context,
    leave_request_context as _leave_request_template_context,
    universal_context as _universal_template_context,
)
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.authentication import JWTAuthentication   


from apps.accounts.models import (
    ApprovalWorkflowRule,
    AuditLog,
    Company,
    CompanyDirector,
    CompanyGSTRegistration,
    Document,
    EmailTemplate,
    EmailTemplateAttachment,
    EmailTemplateCategory,
    EmployeeApprovalOverride,
    EmployeeCodeSeries,
    EmployeeCodeSettings,
    HireAction,
    JobTemplate,
    OnboardingFieldConfig,
    OnboardingSection,
    OrgUnit,
    OTPVerification,
    PasswordResetToken,
    Permission,
    Placement,
    Position,
    PromotionRecord,
    SMTPSettings,
    STRICT_EMPLOYEE_ID_SERIES_TYPES,
    User,
)
from apps.accounts.serializers import (
    ApprovalWorkflowRuleUpdateSerializer,
    AuditLogSerializer,
    ChangePasswordSerializer,
    CompanyDirectorSerializer,
    CompanyGSTRegistrationSerializer,
    CompanySerializer,
    DocumentSerializer,
    EmailTemplateAttachmentSerializer,
    EmailTemplateCategorySerializer,
    EmailTemplatePreviewSerializer,
    EmailTemplateSerializer,
    EmployeeBulkImportRowSerializer,
    EmployeeCodeSettingsSerializer,
    ForgotPasswordSerializer,
    JobTemplateSerializer,
    LoginSerializer,
    OrgUnitSerializer,
    PermissionSerializer,
    PlacementSerializer,
    PositionSerializer,
    ResetPasswordSerializer,
    SMTPSettingsSerializer,
    SMTPTestSerializer,
    VerifyOTPSerializer,
)
from apps.accounts.services_contact_change import (
    ContactChangeError,
    check_email_unique,
    check_mobile_unique,
    invalidate_old_email_access,
    is_mobile_changed,
    is_truthy,
    normalise_email,
    normalise_mobile,
    notify_login_email_changed,
    require_login_email_confirmation,
)
from apps.accounts.audit_descriptions import person_change
from apps.accounts.services_document_corrections import changed_readings, missing_reasons, record_corrections
from apps.accounts.services_document_reading import Subject
from apps.accounts.services_employee_edit import (
    apply_dotted_line_manager, apply_employment_terms, apply_weekly_off, changed_fields, locked_field_refusal, own_record_refusal, pending_bank, snapshot,
    statutory_values, waiting_bank_refusal, work_setup,
)
from apps.accounts.services_employee_emails import apply_separate_emails, work_email
from apps.accounts.services_notice_period import notice_summary
from apps.accounts.services_position_guard import direct_change_refusal, latest_placement
from apps.accounts.services_placement import (
    active_position_for_assignment, assign_position, requested_vacant_seat_refusal, sync_from_position,
)
from apps.accounts.services_work_location import follow_branch_change
from apps.accounts.throttles import ForgotPasswordRateThrottle, LoginRateThrottle, OTPVerifyRateThrottle, ResetPasswordRateThrottle
from apps.accounts.tokens import FreshClaimsTokenRefreshSerializer, RoleBasedRefreshToken
from apps.accounts.utils import send_otp_email, send_template_email, send_test_email

logger = logging.getLogger(__name__)

from apps.accounts.views.shared import *  # noqa: F401,F403







# Personal/Education/Bank/Emergency EmployeeProfile fields editable via
# EmployeeDetailView.put() — see _employee_dict()'s profile_data above for
# the matching read-side list (date_of_birth is saved by its own block).
_PROFILE_FIELD_KEYS = frozenset({
    'salutation', 'display_name', 'nationality', 'place_of_birth',
    'gender', 'marital_status', 'father_name', 'mother_name', 'languages_known', 'blood_group',
    # The edit form has always shown and sent the current address too; it used to be missing here, so every change to it was
    # silently dropped while the screen said "saved".
    'current_address', 'current_address_line2',
    'current_village', 'current_district', 'current_state', 'current_pin_code',
    'permanent_address', 'permanent_address_line2',
    'permanent_village', 'permanent_district', 'permanent_state', 'permanent_pin_code',
    'permanent_same_as_current',
    'highest_qualification', 'institution', 'year_of_passing', 'specialization',
    'total_experience_years', 'previous_employer', 'previous_designation', 'leaving_reason',
    'account_holder_name', 'account_type', 'account_number', 'ifsc_code',
    'bank_name', 'bank_branch_name',
    'emergency_name', 'emergency_relationship', 'emergency_phone', 'emergency_email',
    # uan_number/name_as_per_aadhar/esi_number were already declared on
    # EmployeeProfileSerializer and (for the first two) already rendered as
    # editable fields on this page's EPF/Statutory tab — but missing from
    # this whitelist meant they were silently dropped on every save via the
    # normal Edit flow. Only writable here going forward via
    # OnboardingApprovalView (HR approval time) or bulk import before this.
    'uan_number', 'name_as_per_aadhar', 'esi_number',
    # Same bug, same fix, for the "Edit full record" modal's Statutory &
    # accounts section (Phase 6B frontend work) — these are already real
    # EmployeeProfileSerializer fields (used by the Hire Wizard's pre-employee
    # draft) but had no post-hire write path at all until now.
    'pan_number', 'aadhaar_number', 'pf_covered', 'pf_number', 'esi_covered',
    'passport_number', 'passport_expiry', 'passport_issue_date', 'passport_place_of_issue', 'passport_country_of_issue',
    'is_disabled', 'is_international_worker',
    'core_skills', 'certifications',
    'custom_field_values',
})




class EmployeeDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, employee_id: str):
        # Self-view bypass — mirrors EmployeeAuditTrailView/
        # EmployeeActionHistoryView's own is_self pattern. This endpoint is
        # the one the ESS "My Profile" → "Open full employee profile" drawer
        # (mode="self") deliberately reuses (see EmployeeFullRecordBody.tsx —
        # "the same employee record and layout used by Admin, with
        # self-service permissions"), but a plain employee role never holds
        # employees.view (an HR/admin permission for looking up OTHER
        # people's records) — without this bypass, every self-view request
        # 403'd before ever reaching the self-view-aware masking logic below,
        # leaving that whole drawer blank for any non-admin employee.
        is_self = request.user.employee_id == employee_id
        if not is_self and not _has_perm(request.user, 'employees.view'):
            return error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)
        employee = _get_employee(employee_id)
        if employee is None or (not is_self and _employee_out_of_branch_scope(request.user, employee)):
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        auto_changed = _auto_assign_managers(employee)
        if auto_changed:
            employee.save(update_fields=auto_changed + ['updated_at'])
        data = _employee_dict(employee)
        from apps.accounts.models import EmployeeEditDraft
        data['has_edit_draft'] = EmployeeEditDraft.objects.filter(employee=employee, created_by=request.user).exists()
        # Skills & Expertise (here, not in _employee_dict: the directory list must not grow a query per row).
        from apps.accounts.services_employee_skills import skill_lists
        data.update(skill_lists(employee))
        data.update(work_setup(request.user, employee))
        data['profile'].update(statutory_values(employee))
        if is_self or _has_perm(request.user, 'employees.view_sensitive'):
            data['profile']['pending_bank'] = pending_bank(employee)
        data['work_email'] = work_email(employee)
        data['notice'] = notice_summary(employee)
        # Sign-in access record and whether this viewer may disable/enable/reset it, for account administrators only.
        from apps.accounts.services_account_access import access_details, account_action_refusal, can_manage_accounts
        if not is_self and can_manage_accounts(request.user):
            data['account_access_details'] = access_details(employee)
            data['can_manage_account'] = account_action_refusal(request.user, employee) is None
        return success('Employee retrieved.', data=data)

    def put(self, request, employee_id: str):
        if not _has_perm(request.user, 'employees.edit'):
            return error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)
        employee = _get_employee(employee_id)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return self._save_all_or_nothing(request, employee, employee_id)

    def _save_all_or_nothing(self, request, employee, employee_id: str):
        """One edit is one transaction. The checks and the saves alternate below (the profile is saved before the reporting manager is
        checked), so without this a refused edit left half of itself in the database."""
        with transaction.atomic():
            response = self._update_fields(request, employee, employee_id)
            if response.status_code >= 400:
                transaction.set_rollback(True)
        return response

    def _update_fields(self, request, employee, employee_id: str):
        """
        Shared basic-fields update logic for both PUT (full/mostly-full edit
        from the Employee Detail page's Edit form) and PATCH when the request
        body carries anything other than `is_active` (QA #68 — PATCH used to
        support ONLY the is_active toggle and 400'd with "is_active field is
        required" for any other partial update, e.g. correcting an
        employee's email/address/DOB, even though this exact field-by-field
        validation already existed here for PUT). Every field below is only
        touched when the request actually sent it (`if field in data` / `if
        'x' in data`), so a partial PATCH body naturally only updates the
        fields it includes — nothing here assumes a full payload.
        """
        data          = request.data
        update_fields = ['updated_at']
        changes       = {}
        joining_date_audit = None   # set when the joining date changes on someone with separations on record
        # The name, joining date, Employee ID, employment type, Company Code and work location are fixed once onboarding is complete,
        # for everybody including a superuser: they change only through their own action. Enforced here, not only by the screens
        # showing them read-only, so a direct API call cannot change them either.
        locked = employee.onboarding_status == User.ONBOARDING_COMPLETE
        fixed = locked_field_refusal(employee, data)
        if fixed:
            return error(fixed[1], data={fixed[0]: fixed[1]}, http_status=status.HTTP_409_CONFLICT)

        # department/designation are Position-derived only — set exclusively
        # via assign_position() below (position_obj), never by direct edit.
        for field in ('branch',):
            val = (data.get(field) or '').strip()
            if field in data:
                old_val = getattr(employee, field, '')
                if old_val != val:
                    changes[field] = {'from': old_val, 'to': val}
                    # Work location is derived from the Company Code: it follows the move unless someone set it by hand.
                    moved_to = follow_branch_change(employee.work_location, old_val, val)
                    if moved_to != employee.work_location:
                        changes['work_location'] = {'from': employee.work_location, 'to': moved_to}
                        employee.work_location = moved_to
                        update_fields.append('work_location')
                    # branch_fk is what employee counts, headcount, attendance devices and the holiday calendar read. The
                    # post_save signal only fills it when empty, so without this a move would leave the employee linked to
                    # the OLD branch. A name matching no branch clears the link rather than keeping the stale one.
                    from apps.branch.models import Branch
                    employee.branch_fk = Branch.objects.filter(branch_name__iexact=val).first() if val else None
                    update_fields.append('branch_fk')
                setattr(employee, field, val)
                update_fields.append(field)

        position_id = (data.get('position') or '').strip()
        position_obj = active_position_for_assignment(position_id) if position_id else None
        if position_id and position_obj is None:
            return error('Select a valid, active position.', data={'position': 'Position not found.'})
        if position_obj is not None:
            refusal = assignment_refusal(request.user, employee, position_obj)
            if refusal:
                return error(refusal.message, http_status=refusal.status)
            # Org Assignment asks for a vacant seat in another unit, so nobody is pushed out (see the helper).
            vacancy_refusal = requested_vacant_seat_refusal(employee, position_obj, data)
            if vacancy_refusal:
                return error(vacancy_refusal, data={'position': vacancy_refusal})
            # A position somebody already holds changes only through an approved position change request.
            change_refusal = direct_change_refusal(employee, position_obj)
            if change_refusal:
                return error(change_refusal, data={'position': change_refusal}, http_status=status.HTTP_409_CONFLICT)
            held = latest_placement(employee)
            if held is not None and held.effective_to is None:
                position_obj = None  # the form sent back the position the employee holds: nothing to assign

        # Mobile and Login ID are HR-correctable after hire (a typo at hire had no other fix). The caller already
        # holds employees.edit; same validation as the hire wizard plus uniqueness, every change audit-logged below.
        # (UAT-030 was independently solved on the incoming branch too, with a simpler confirm_contact_change flag —
        # this richer services_contact_change.py version was already live on New-AI and is kept: it validates
        # format/uniqueness, requires explicit confirmation specifically for a login-email change, invalidates the
        # old email's sessions/reset links, and sends the login-email-changed notification — the simpler version did
        # none of that.)
        old_login_email = employee.email
        try:
            if 'phone' in data and is_mobile_changed(employee, data.get('phone')):
                phone = normalise_mobile(data.get('phone'))
                check_mobile_unique(employee, phone)
                changes['phone'] = {'from': employee.phone, 'to': phone}
                employee.phone = phone
                update_fields.append('phone')

            # `email` is the Login ID, so this is never applied silently. The personal and the work email are saved further down.
            if 'email' in data and (data.get('email') or '').strip().lower() != old_login_email.lower():
                new_email = normalise_email(data.get('email'))
                check_email_unique(employee, new_email)
                require_login_email_confirmation(old_login_email, new_email, is_truthy(data.get('confirm_login_email_change')))
                changes['email'] = {'from': old_login_email, 'to': new_email, 'is_login_email': True}
                employee.email = new_email
                update_fields.append('email')
        except ContactChangeError as exc:
            return error(exc.message, data={exc.field: exc.message})

        # While onboarding is still open an administrator (settings.edit, not the plain employees.edit this view otherwise
        # requires) may correct a wrongly given ID; once it is complete the ID is permanent (locked_field_refusal above). An ID
        # outside the employment type's range is only warned about, except for a strict series (Permanent's 90-series), where it
        # is refused and a number above the counter moves the counter on (EmployeeCodeSeries.advance_past_manual_id).
        id_range_warning = None
        if 'employee_id' in data:
            new_employee_id = str(data.get('employee_id') or '').strip()
            if new_employee_id != employee.employee_id:
                if not _has_perm(request.user, 'settings.edit'):
                    return error('You do not have permission to edit an employee ID.', http_status=status.HTTP_403_FORBIDDEN)
                series = EmployeeCodeSeries.objects.filter(employment_type=employee.employee_type).first()
                if series and employee.employee_type in STRICT_EMPLOYEE_ID_SERIES_TYPES:
                    if not series.contains(new_employee_id):
                        message = (
                            f'A {employee.employee_type} employee ID must be a number from {series.range_start + 1} to '
                            f'{series.range_end}. If this employee is not {employee.employee_type}, correct their '
                            'employment type first.'
                        )
                        return error(message, data={'employee_id': message})
                elif not re.fullmatch(r'\d{8}', new_employee_id):
                    return error('Employee ID must be exactly 8 digits.', data={'employee_id': 'Must be exactly 8 digits.'})
                if User.objects.exclude(pk=employee.pk).filter(employee_id=new_employee_id).exists() or was_given_up_on_confirmation(new_employee_id, employee):
                    return error('That employee ID is already in use.', data={'employee_id': 'Already in use by another employee.'})
                if HireAction.objects.filter(status=HireAction.STATUS_DRAFT, reserved_employee_id=new_employee_id).exists():
                    return error(
                        'That employee ID is reserved for a hire that is still in progress.',
                        data={'employee_id': 'Reserved for a hire in progress.'},
                    )
                changes['employee_id'] = {'from': employee.employee_id, 'to': new_employee_id}
                employee.employee_id = new_employee_id
                update_fields.append('employee_id')
                if series and not (series.range_start < int(new_employee_id) <= series.range_end):
                    id_range_warning = (
                        f' Note: {new_employee_id} falls outside {employee.employee_type}\'s configured range '
                        f'({series.range_start + 1}-{series.range_end}) — the leading digit will no longer match this worker type.'
                    )

        if 'work_location' in data:
            work_location = (data.get('work_location') or '').strip()
            if employee.work_location != work_location:
                changes['work_location'] = {'from': employee.work_location, 'to': work_location}
            employee.work_location = work_location
            update_fields.append('work_location')

        # work_mode — same "Edit full record" modal fix as
        # work_location above. A real User column (added for the
        # Hire Wizard's Employment step).
        if 'work_mode' in data:
            work_mode = (data.get('work_mode') or '').strip()
            if employee.work_mode != work_mode:
                changes['work_mode'] = {'from': employee.work_mode, 'to': work_mode}
            employee.work_mode = work_mode
            update_fields.append('work_mode')

        refused = apply_employment_terms(employee, data, changes, update_fields)
        if refused:
            return error(refused[1], data={refused[0]: refused[1]})

        refused = apply_dotted_line_manager(employee, data, changes, update_fields)
        if refused:
            return error(refused[1], data={refused[0]: refused[1]})

        if 'employee_type' in data:
            employee_type = (data.get('employee_type') or '').strip()
            if employee_type:
                # Free text ("Full Time", "permanent") is matched to the canonical value; unknown values are
                # rejected so the Employment type dropdown can always show what is stored.
                employee_type = normalize_employment_type(employee_type) or ''
                if not employee_type:
                    message = invalid_employment_type_message()
                    return error(message, data={'employee_type': message})
            else:
                employee_type = employee.employee_type  # blank = not chosen; never wipe the stored type
            # Only while onboarding is open: after it the type changes through an employment action (locked_field_refusal above).
            if employee.employee_type != employee_type:
                changes['employee_type'] = {'from': employee.employee_type, 'to': employee_type}
            employee.employee_type = employee_type
            update_fields.append('employee_type')

        # Formatted here as it will be saved ("Ravi Kumar", core.person_names) so the audit shows the saved name. The lock
        # compares both sides formatted: an older "ANITA RAO" sent back unchanged is not a change of name.
        full_name = format_person_name((data.get('full_name') or '').strip())
        if full_name:
            if locked and full_name != format_person_name(employee.full_name):
                return error(
                    'The name is locked once onboarding is complete. Use Correct name on the employee\'s record and give the reason.',
                    data={'full_name': 'Use Correct name on the employee\'s record.'}, http_status=status.HTTP_409_CONFLICT,
                )
            if employee.full_name != full_name:
                changes['full_name'] = {'from': employee.full_name, 'to': full_name}
            employee.full_name = full_name
            update_fields.append('full_name')

        doj = (data.get('date_of_joining') or '').strip()
        if doj:
            try:
                datetime.strptime(doj, '%Y-%m-%d')
            except ValueError:
                return error('date_of_joining must be in YYYY-MM-DD format.')
            if str(employee.date_of_joining) != doj:
                from apps.accounts.services_lifecycle_status import joining_date_change_audit, validate_joining_date_change

                new_doj = datetime.strptime(doj, '%Y-%m-%d').date()
                overlap = validate_joining_date_change(employee, new_doj)
                if overlap:
                    return error(overlap, data={'date_of_joining': overlap})
                changes['date_of_joining'] = {'from': str(employee.date_of_joining), 'to': doj}
                joining_date_audit = joining_date_change_audit(employee, new_doj)
            employee.date_of_joining = doj
            update_fields.append('date_of_joining')

        dob_raw = (data.get('date_of_birth') or '').strip()
        if dob_raw:
            try:
                datetime.strptime(dob_raw, '%Y-%m-%d')
            except ValueError:
                return error('date_of_birth must be in YYYY-MM-DD format.')
            from apps.accounts.models import EmployeeProfile
            profile, _ = EmployeeProfile.objects.get_or_create(user=employee)
            old_dob = str(profile.date_of_birth) if profile.date_of_birth else ''
            if old_dob != dob_raw:
                changes['date_of_birth'] = {'from': old_dob, 'to': dob_raw}
            profile.date_of_birth = dob_raw
            profile.save(update_fields=['date_of_birth', 'updated_at'])

        # Personal/Education/Bank/Emergency EmployeeProfile fields — previously
        # displayed on this page's edit form but silently dropped on save (no
        # write path existed for any of them). Reuses EmployeeProfileSerializer
        # (already handles validation, encryption, and the bank-details-changed
        # audit alert via _changed_by) rather than 23 more manual field blocks.
        # date_of_birth is excluded: it has its own block above.
        profile_saved = False
        if _PROFILE_FIELD_KEYS & set(data.keys()):
            from apps.accounts.models import EmployeeProfile
            from apps.accounts.serializers import EmployeeProfileSerializer
            EmployeeProfile.objects.get_or_create(user=employee)
            # Locked: every column is written below, so a bank change approved in between would be undone.
            profile = EmployeeProfile.objects.select_for_update().get(user=employee)
            profile_update = {k: v for k, v in data.items() if k in _PROFILE_FIELD_KEYS}
            if 'custom_field_values' in profile_update:
                file_keys = _file_type_custom_field_keys()
                merged = dict(profile.custom_field_values or {})
                merged.update({
                    k: v for k, v in (profile_update['custom_field_values'] or {}).items()
                    if k not in file_keys
                })
                profile_update['custom_field_values'] = merged
            # A detail that was read from a document changes only with a reason.
            corrected = changed_readings(Subject(employee=employee), profile_update)
            refused = missing_reasons(corrected, data.get('correction_reasons'))
            if refused:
                return error(next(iter(refused.values())), data=refused)
            serializer = EmployeeProfileSerializer(profile, data=profile_update, partial=True)
            if not serializer.is_valid():
                return error(first_error(serializer.errors), data=serializer.errors)
            bank_refusal = waiting_bank_refusal(profile, serializer.validated_data)
            if bank_refusal:
                return error(bank_refusal, http_status=status.HTTP_409_CONFLICT)
            profile._changed_by = request.user
            before = snapshot(profile, profile_update)
            serializer.save()
            record_corrections(Subject(employee=employee), corrected, data.get('correction_reasons'), request.user, get_client_ip(request))
            edited = changed_fields(before, profile)
            if edited:
                changes['profile_fields'] = edited   # names only: the values are personal data
            profile_saved = True

        try:
            has_separate_email = apply_separate_emails(employee, data, changes)
        except ContactChangeError as exc:
            return error(exc.message, data={exc.field: exc.message})

        # Shown on the edit form and never saved before: a change made there was silently lost.
        refused = apply_weekly_off(request.user, employee, data, changes)
        if refused:
            return error(refused[1], data={refused[0]: refused[1]})

        # The held position or weekly-off pattern sent back is a valid, empty edit; a new pattern is stored by apply_weekly_off.
        has_separate_edit = profile_saved or has_separate_email or bool(position_id) or 'weekly_off_policy' in data or 'dotted_line_manager_id' in data
        if len(update_fields) == 1 and not has_separate_edit:
            # Check if hr_id, reporting_manager_id, or reporting_approver_id will be set before bailing
            if 'hr_id' not in data and 'reporting_manager_id' not in data and 'reporting_approver_id' not in data:
                return error('No updatable fields provided.')

        # Auto-assign null fields first — manual overrides below will overwrite if needed
        auto_changed = _auto_assign_managers(employee)
        for field in auto_changed:
            if field not in update_fields:
                update_fields.append(field)

        # Manual HR assignment (overrides auto-assign)
        if 'hr_id' in data:
            previous_hr = employee.hr
            hr_val = data.get('hr_id')
            if hr_val:
                try:
                    hr_user = User.objects.get(pk=hr_val, is_active=True)
                except (User.DoesNotExist, Exception):
                    return error('HR user not found or is inactive.')
                if hr_user.login_disabled and hr_user != previous_hr:   # the one already set may stay: the form sends it back unchanged
                    return error('HR user not found or is inactive.')
                if hr_user.pk == employee.pk:
                    return error('An employee cannot be their own HR.')
                employee.hr = hr_user
            else:
                employee.hr = None
            if employee.hr != previous_hr:
                changes['hr'] = person_change(previous_hr, employee.hr)
            if 'hr' not in update_fields:
                update_fields.append('hr')

        # Manual reporting approver assignment — the designated approver for a
        # Manager/HR employee's own requests (e.g. separation) in place of a
        # reporting_manager, which isn't applicable to those roles.
        if 'reporting_approver_id' in data:
            previous_approver = employee.reporting_approver
            ra_val = data.get('reporting_approver_id')
            if ra_val:
                try:
                    ra_user = User.objects.get(pk=ra_val, is_active=True)
                except (User.DoesNotExist, Exception):
                    return error('Reporting approver not found or is inactive.')
                if ra_user.login_disabled and ra_user != previous_approver:
                    return error('Reporting approver not found or is inactive.')
                if ra_user.pk == employee.pk:
                    return error('An employee cannot be their own reporting approver.')
                employee.reporting_approver = ra_user
            else:
                employee.reporting_approver = None
            if employee.reporting_approver != previous_approver:
                changes['reporting_approver'] = person_change(previous_approver, employee.reporting_approver)
            if 'reporting_approver' not in update_fields:
                update_fields.append('reporting_approver')

        own_refusal = own_record_refusal(request.user, employee, changes)
        if own_refusal:
            return error(own_refusal, http_status=status.HTTP_403_FORBIDDEN)

        if len(update_fields) == 1 and not has_separate_edit:
            return error('No updatable fields provided.')

        # Promotion (Employee > Promotion screen) piggybacks on this same
        # generic PUT — it sends only {designation, role} today, same as any
        # other employee edit, so effective_date/remarks are optional and
        # default sensibly when absent rather than being required.
        effective_date_raw = (data.get('effective_date') or '').strip()
        if effective_date_raw:
            try:
                effective_date = datetime.strptime(effective_date_raw, '%Y-%m-%d').date()
            except ValueError:
                return error('effective_date must be in YYYY-MM-DD format.')
        else:
            effective_date = timezone.now().date()
        remarks = (data.get('remarks') or '').strip()
        # "Perform an action" modal's Reason field (Promotion/Org assignment) —
        # validated against PromotionRecord.REASON_CHOICES so an unrecognised
        # value never silently gets stored; blank stays blank for every other
        # caller of this same PUT (plain field edits carry no reason at all).
        reason_raw = (data.get('reason') or '').strip()
        if reason_raw and reason_raw not in dict(PromotionRecord.REASON_CHOICES):
            return error('reason must be one of the recognised action reasons.')
        if reason_raw:
            changes['reason'] = reason_raw

        if position_obj is not None:
            # A FIRST position, for somebody who never held one (any later change goes through services_position_change).
            # assign_position() also syncs designation/department from it; folded into `changes` for the audit entry below.
            old_designation, old_department = employee.designation, employee.department
            assign_position(employee, position_obj, effective_from=effective_date, created_by=request.user)
            # Only refresh the two fields assign_position's sync may have
            # changed — a bare refresh_from_db() would also discard the
            # pending in-memory `role` change (set earlier in this method,
            # not yet saved) by resetting it back to the stale DB value.
            employee.refresh_from_db(fields=[
                'designation', 'department',
                'designation_synced_from_position', 'department_synced_from_position',
            ])
            if employee.designation != old_designation:
                changes['designation'] = {'from': old_designation, 'to': employee.designation}
            if employee.department != old_department:
                changes['department'] = {'from': old_department, 'to': employee.department}
            changes['position'] = {'from': '', 'to': f'{position_obj.title} ({position_obj.org_unit.name})'}
            update_fields = [f for f in update_fields if f not in ('designation', 'department')]

        promotion_changed = 'designation' in changes

        with transaction.atomic():
            employee.save(update_fields=list(dict.fromkeys(update_fields)))
            if 'employee_id' in changes:
                EmployeeCodeSeries.advance_past_manual_id(employee.employee_id)

            if changes:
                AuditLog.objects.create(
                    user       = request.user,
                    action     = 'employee_updated',
                    module     = 'employees',
                    object_id  = str(employee.id),
                    changes    = {
                        'employee_id': employee.employee_id,
                        'full_name':   employee.full_name,
                        **changes,
                    },
                    branch     = employee.branch,
                    ip_address = get_client_ip(request),
                )

            if joining_date_audit is not None:
                AuditLog.objects.create(
                    user       = request.user,
                    action     = 'employee_joining_date_changed',
                    module     = 'employees',
                    object_id  = str(employee.id),
                    changes    = {'employee_id': employee.employee_id, **joining_date_audit},
                    branch     = employee.branch,
                    ip_address = get_client_ip(request),
                )

            if promotion_changed:
                desig_change  = changes.get('designation', {})
                PromotionRecord.objects.create(
                    employee              = employee,
                    previous_designation  = desig_change.get('from', employee.designation) or '',
                    new_designation       = desig_change.get('to', employee.designation) or '',
                    effective_date        = effective_date,
                    remarks               = remarks,
                    promoted_by           = request.user,
                    reason                = reason_raw,
                )

        message = 'Employee details updated successfully.'
        if id_range_warning:
            message += id_range_warning
        if 'email' in changes:
            # The old address must stop working in every way: sessions, and reset/activation links and codes sent to it.
            invalidate_old_email_access(employee)
            is_notified = notify_login_email_changed(employee, old_login_email, employee.email, request.user)
            message += ' Existing sign-ins ended and pending reset links for the old address no longer work.'
            message += (
                ' The login email changed; the employee has been notified at both addresses.' if is_notified
                else ' The login email changed, but the notification email could not be sent. Please tell the employee yourself.'
            )

        # Re-fetch by primary key, not the URL's employee_id string — if this
        # request just changed employee_id, the old value in the URL/closure
        # no longer resolves to this (or any) employee.
        employee = User.objects.select_related('profile', 'reporting_manager', 'hr').get(pk=employee.pk)
        return success(message, data={**_employee_dict(employee), 'work_email': work_email(employee), 'notice': notice_summary(employee)})

    def patch(self, request, employee_id: str):
        if not _has_perm(request.user, 'employees.edit'):
            return error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)
        employee = _get_employee(employee_id)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)

        if 'is_active' not in request.data:
            # Not an active/inactive toggle request — a genuine partial
            # update of the employee's other fields (email/address/DOB/etc).
            # Reuses the exact same field-by-field validation PUT already
            # has (_update_fields) instead of duplicating it, per QA #68.
            return self._save_all_or_nothing(request, employee, employee_id)

        raw = request.data.get('is_active')
        if isinstance(raw, bool):
            new_status = raw
        elif isinstance(raw, str) and raw.lower() in ('true', 'false'):
            new_status = raw.lower() == 'true'
        else:
            return error('is_active must be true or false.')

        if employee.id == request.user.id and not new_status:
            return error('You cannot deactivate your own account.')

        if not new_status:
            if has_perm(employee, 'settings.edit'):
                # An administrator whose sign-in is disabled cannot step in, so they do not count.
                active_admins = User.objects.filter(
                    users_with_permission('settings.edit'),
                    is_active=True, login_disabled=False,
                ).distinct().count()
                if active_admins <= 1:
                    return error('Cannot deactivate the only active administrator with full org-wide access.')

        old_status = employee.is_active
        if old_status == new_status:
            msg = 'Employee is already active.' if new_status else 'Employee is already inactive.'
            return success(msg, data=_employee_dict(employee))

        employee.is_active = new_status
        employee.save(update_fields=['is_active', 'updated_at'])

        if not new_status:
            # Deactivation is the closest thing this codebase has to
            # "employee separated" today (no dedicated separation/offboarding
            # model exists yet) — purge their stored face biometric data here
            # rather than retaining it indefinitely for someone no longer employed.
            from apps.attendance.services_face_lifecycle import purge_face_data_for_employee
            purge_face_data_for_employee(employee)

            # Same reasoning — close their open Placement so the seat they
            # held stops being reported as filled. Position.holder resolves
            # purely by placement date range with no is_active check, so
            # without this the position stayed permanently "occupied" by a
            # deactivated employee.
            from apps.accounts.services_placement import vacate_employee
            vacate_employee(employee)

        action_label = 'employee_activated' if new_status else 'employee_deactivated'
        AuditLog.objects.create(
            user       = request.user,
            action     = action_label,
            module     = 'employees',
            object_id  = str(employee.id),
            changes    = {
                'employee_id': employee.employee_id,
                'full_name':   employee.full_name,
                'is_active':   {'from': old_status, 'to': new_status},
            },
            branch     = employee.branch,
            ip_address = get_client_ip(request),
        )

        verb = 'activated' if new_status else 'deactivated'
        return success(f'Employee {verb} successfully.', data=_employee_dict(employee))

    def delete(self, request, employee_id: str):
        if not _has_perm(request.user, 'employees.delete'):
            return error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)
        employee = _get_employee(employee_id)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)

        if employee.id == request.user.id:
            return error('You cannot delete your own account.')

        if not employee.is_active:
            return error(f'Employee "{employee.full_name}" is already deactivated.')

        if has_perm(employee, 'settings.edit'):
            active_admins = User.objects.filter(
                users_with_permission('settings.edit'),
                is_active=True, login_disabled=False,
            ).distinct().count()
            if active_admins <= 1:
                return error('Cannot delete the only active administrator with full org-wide access.')

        full_name    = employee.full_name
        emp_id_str   = employee.employee_id
        emp_branch   = employee.branch

        employee.is_active = False
        employee.save(update_fields=['is_active', 'updated_at'])

        # Same reasoning as EmployeeDetailView.patch's deactivation path above.
        from apps.attendance.services_face_lifecycle import purge_face_data_for_employee
        purge_face_data_for_employee(employee)

        from apps.accounts.services_placement import vacate_employee
        vacate_employee(employee)

        AuditLog.objects.create(
            user       = request.user,
            action     = 'employee_deleted',
            module     = 'employees',
            object_id  = str(employee.id),
            changes    = {'employee_id': emp_id_str, 'full_name': full_name},
            branch     = emp_branch,
            ip_address = get_client_ip(request),
        )
        logger.info('Employee "%s" deactivated (deleted) by %s', full_name, request.user.email)
        # Not a real "deleted successfully" — this is a soft delete
        # (is_active=False) that keeps the full record, including PII, for
        # statutory retention (see the Consent & Retention section of the
        # employee record: retained N years after exit, non-statutory
        # fields only erasable separately/later). Saying "deleted" here was
        # actively misleading — the record is fully intact and still
        # queryable/exportable, just marked inactive.
        return success(f'Employee "{full_name}" deactivated. Record retained for statutory compliance.')

    def post(self, request, employee_id: str):
        return self.put(request, employee_id)


class EmployeeBankChangeReviewView(APIView):
    """
    POST /employees/<employee_id>/bank-change/approve/
    POST /employees/<employee_id>/bank-change/reject/

    HR review step for a self-service bank detail change — see
    EmployeeProfile.submit_bank_change()/approve_bank_change()/
    reject_bank_change() and the bank-change verification gate in
    _save_profile_step() (views/shared.py). Approving copies the pending_*
    values onto the live columns payroll reads; rejecting discards them and
    leaves the previous bank details untouched.
    """
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def _decide(self, request, employee_id: str, *, approve: bool):
        from apps.accounts.models import EmployeeProfile
        if not _has_perm(request.user, 'employees.edit'):
            return error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)
        employee = _get_employee(employee_id)
        if not employee or not employee_in_scope(request.user, employee):
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        # Locked, so the same change is not approved and rejected at the same moment.
        profile = EmployeeProfile.objects.select_for_update().filter(user=employee).first()
        if not profile or profile.bank_change_status != EmployeeProfile.BANK_CHANGE_PENDING:
            return error('There is no pending bank detail change for this employee.')
        seen = request.data.get('requested_at')   # which change the screen showed; older apps do not send it
        if seen and seen != profile.bank_change_requested_at.isoformat():
            return error('The employee sent another bank change meanwhile. Reload the record and check it again.', http_status=status.HTTP_409_CONFLICT)

        if approve:
            profile.approve_bank_change(actor=request.user)
            action, message = 'bank_change_approved', 'Bank detail change approved.'
        else:
            profile.reject_bank_change(actor=request.user)
            action, message = 'bank_change_rejected', 'Bank detail change rejected.'

        AuditLog.objects.create(
            user=request.user, action=action, module='employees',
            object_id=str(employee.id),
            changes={'employee': employee.employee_id or employee.email},
            branch=employee.branch, ip_address=get_client_ip(request),
        )
        logger.info('%s for %s by %s', action, employee.email, request.user.email)
        return success(message)

    def post(self, request, employee_id: str, decision: str):
        if decision == 'approve':
            return self._decide(request, employee_id, approve=True)
        if decision == 'reject':
            return self._decide(request, employee_id, approve=False)
        return error('Invalid decision.', http_status=status.HTTP_400_BAD_REQUEST)
