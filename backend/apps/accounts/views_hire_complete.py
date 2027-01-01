"""
Stage 2 of the two-stage Hire flow — "Hire employee" on the Review step.
Creates the real User (using the employee number already reserved on the
HireAction) and runs the same follow-on steps EmployeeListCreateView.post
already runs today for a normal hire: position assignment, manager
auto-assignment, leave-balance allocation, weekly-off assignment, welcome
email — plus, new to this flow, an EmployeeSalaryConfig and the first
EmployeeTaxDeclaration row if the wizard collected CTC/tax-regime data.
"""
import logging
from core.names import clean_full_name, clean_person_name
import re
import secrets
import string

from django.db import transaction
from django.utils.html import escape
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework import status

from core.permissions import has_perm as _has_perm
from core.responses import error, success, get_client_ip
from apps.accounts.models import (
    AuditLog, EmployeeCodeSeries, EmployeeDocument, EmployeeIdSeriesExhausted, HireAction, HireActionDocument, User,
)
from apps.accounts.services_placement import assign_position
from apps.accounts.services_access_guards import assignment_refusal
from apps.accounts.services_approver_assignment import AssignmentError, validate_assignments
from apps.accounts.services_document_reading import move_to_employee
from apps.accounts.services_draft_secrets import open_draft
from apps.accounts.services_contact_change import ContactChangeError
from apps.accounts.services_employee_emails import WORK, clean_address, save_work_email
from apps.accounts.services_employment_defaults import employment_terms, period_problems
from apps.accounts.services_family_nomination import draft_shares_problem
from apps.accounts.services_hire_duplicates import blocking_message, check_hire_duplicates
from apps.accounts.services_statutory_rules import statutory_problems
from apps.accounts.services_work_location import work_location_for_branch
from apps.accounts.views_pincode import fill_state_and_district
from apps.attendance.services_face_policy import hire_summary
from apps.accounts.views_hire import _hire_action_dict, _DENIED

logger = logging.getLogger(__name__)

_PAN_RE = re.compile(r'^[A-Z]{5}[0-9]{4}[A-Z]$')
_IFSC_RE = re.compile(r'^[A-Z]{4}0[A-Z0-9]{6}$')


_STATUTORY_FORMATS = {
    'aadhaar_number': 'a valid 12-digit Aadhaar number',
    'account_number': 'a valid bank account number (9 to 18 digits)',
    'uan_number': 'a valid 12-digit UAN (or leave it blank)',
    'esi_number': 'a valid 10-digit ESI number (or leave it blank)',
    'passport_number': 'a valid passport number (or leave it blank)',
    'passport_expiry': 'a passport expiry date after the issue date',
}


def _missing_hire_requirements(action, draft):
    """Everything the wizard's own sidebar badges advertise as required,
    re-checked here so "Hire employee" can't succeed just because HR jumped
    straight to Review without ever visiting the steps that enforce these
    client-side — free-jump navigation between steps means those per-step
    checks are opt-in, not a real gate, so this is the one that actually is.
    Returns a list of human-readable missing-item descriptions, empty if
    nothing is missing."""
    missing = []

    # Personal identity — the 7 fields STEPS[0].required already advertises.
    if not (draft.get('first_name') or '').strip():
        missing.append('First name')
    if not (draft.get('last_name') or '').strip():
        missing.append('Last name')
    if not draft.get('date_of_birth'):
        missing.append('Date of birth')
    if not draft.get('gender'):
        missing.append('Gender')
    if not (draft.get('nationality') or '').strip():
        missing.append('Nationality')
    if not (draft.get('email') or '').strip():
        missing.append('Personal email')
    if not (draft.get('phone') or '').strip():
        missing.append('Mobile number')

    # Statutory & accounts — the 5 fields STEPS[3].required already advertises.
    pan = (draft.get('pan_number') or '').strip().upper()
    if not pan:
        missing.append('PAN')
    elif not _PAN_RE.match(pan):
        missing.append('a valid PAN')
    aadhaar = (draft.get('aadhaar_number') or '').strip()
    if not aadhaar:
        missing.append('Aadhaar')
    if not (draft.get('account_holder_name') or '').strip():
        missing.append('Account holder name')
    if not (draft.get('account_number') or '').strip():
        missing.append('Account number')
    ifsc = (draft.get('ifsc_code') or '').strip().upper()
    if not ifsc:
        missing.append('IFSC code')
    elif not _IFSC_RE.match(ifsc):
        missing.append('a valid IFSC code')
    # Format of every statutory number that was entered; the optional ones (UAN, ESI number, passport) may be left blank.
    problems = statutory_problems(draft)
    missing += [label for field, label in _STATUTORY_FORMATS.items() if field in problems]

    # Documents — whichever DocumentTypeConfig rows are actually marked
    # required, checked against what's really been uploaded to this action
    # (not the client's own copy of which types are required, which can
    # drift from this table — see DocumentTypeConfig itself).
    from apps.accounts.models import DocumentTypeConfig
    uploaded_types = set(action.documents.values_list('document_type', flat=True))
    for type_key, label in DocumentTypeConfig.objects.filter(required=True).values_list('type_key', 'label'):
        if type_key not in uploaded_types:
            missing.append(label)

    # Annual CTC is optional at hire time (HR can set it later from the
    # employee's own Salary tab), but if one was entered it must be a real
    # positive amount — the normal Salary Setup screen already rejects
    # zero/negative via EmployeeSalaryConfigSerializer.validate_annual_ctc;
    # this wizard writes the model directly, bypassing that serializer, so
    # the same rule is re-checked here.
    annual_ctc = draft.get('annual_ctc')
    if annual_ctc not in (None, ''):
        try:
            if float(annual_ctc) <= 0:
                missing.append('a positive Annual fixed CTC (or leave it blank)')
        except (TypeError, ValueError):
            missing.append('a valid Annual fixed CTC (or leave it blank)')

    return missing


def _assign_salary_and_tax(user, draft, actor):
    """Best-effort — a hire wizard that never reached Basic pay (e.g. a
    minimal draft completed early) still produces a valid employee; CTC/tax
    regime are exactly the kind of thing HR can assign afterwards from the
    employee's own Salary tab, same as today."""
    annual_ctc = draft.get('annual_ctc')
    if annual_ctc and float(annual_ctc) > 0:
        from decimal import Decimal
        from apps.payroll.models import EmployeeSalaryConfig, SalaryStructure
        structure = None
        if draft.get('salary_structure'):
            structure = SalaryStructure.objects.filter(pk=draft['salary_structure']).first()
        EmployeeSalaryConfig.objects.create(
            # draft_data is raw JSON — annual_ctc arrives as a plain str, not
            # a Decimal. Passed through unconverted, the in-memory instance's
            # annual_ctc is still that str the moment post_save fires (before
            # any DB round trip normalizes it), which crashes
            # notifications.signals._on_salary_config_created's ':,.0f'
            # format spec ("Unknown format code 'f' for object of type
            # 'str'") — a 500 on every hire wizard completion that has an
            # Annual CTC set. Cast here, matching the float() check just above.
            employee=user, annual_ctc=Decimal(str(annual_ctc)), salary_structure=structure,
            effective_from=user.date_of_joining, reason=EmployeeSalaryConfig.REASON_OTHER,
            reason_note='Set at hire',
        )

    tax_regime = draft.get('tax_regime')
    if tax_regime:
        from apps.payroll.models import EmployeeTaxDeclaration
        fy_start = user.date_of_joining.year if user.date_of_joining.month >= 4 else user.date_of_joining.year - 1
        EmployeeTaxDeclaration.objects.get_or_create(
            employee=user, financial_year_start=fy_start,
            defaults={'tax_regime': tax_regime, 'status': EmployeeTaxDeclaration.STATUS_DRAFT},
        )


_PROFILE_FIELDS = (
    'salutation', 'middle_name', 'display_name', 'nationality', 'place_of_birth',
    'date_of_birth', 'gender', 'marital_status', 'father_name', 'mother_name',
    'languages_known', 'blood_group',
    'current_address', 'current_address_line2', 'current_village', 'current_district',
    'current_state', 'current_pin_code', 'permanent_address', 'permanent_address_line2',
    'permanent_village', 'permanent_district', 'permanent_state', 'permanent_pin_code',
    'emergency_name', 'emergency_relationship', 'emergency_phone', 'emergency_email',
    'account_number', 'ifsc_code', 'bank_name', 'account_holder_name', 'account_type',
    'pan_number', 'aadhaar_number', 'name_as_per_aadhar', 'uan_number', 'esi_number', 'passport_number', 'passport_expiry',
    'passport_issue_date', 'passport_place_of_issue', 'passport_country_of_issue',
    'core_skills', 'certifications',
)

# Yes/no answers the wizard keeps under its own names, and the EmployeeProfile column each belongs to.
_YES_NO_FIELDS = {'specially_abled': 'is_disabled', 'international_worker': 'is_international_worker'}


def _display_name(draft: dict) -> str:
    """The display name typed in the wizard, or the one it builds from the name: salutation, first, middle and last name."""
    typed = str(draft.get('display_name') or '').strip()
    built = clean_full_name(draft.get('first_name'), draft.get('last_name'), draft.get('middle_name'))
    return typed or f"{draft.get('salutation') or ''} {built}".strip()


def _hire_problem(draft: dict) -> str | None:
    """The first entry that would be saved wrongly, in one sentence: nominee shares that are not exactly 100%, or a probation or
    notice period that is not a number."""
    return draft_shares_problem(draft) or next(iter(period_problems(draft).values()), None)


def _copy_hire_action_documents(user, action, reviewer=None):
    """Every file uploaded during the wizard (PAN/Aadhaar on the Statutory
    step, any item on the Documents step) becomes a real EmployeeDocument now
    that a real employee exists — same storage backend/path pattern as
    action.photo -> user.profile_photo above, just for a whole set of files
    instead of one. The HireActionDocument rows are deleted afterward since
    the real EmployeeDocument row is what matters from this point on; the
    file itself is not re-uploaded, just re-pointed.

    HR attached these files themselves while completing the hire, so they are
    recorded as verified by that HR user. Left at the model default (pending),
    the employee's own Documents tab showed every one of them as "Pending"
    even though HR had already supplied and checked them."""
    for doc in action.documents.all():
        new_doc = EmployeeDocument(
            user=user, document_type=doc.document_type,
            file_name=doc.file_name, file_size=doc.file_size,
            verification_status=EmployeeDocument.VERIFICATION_VERIFIED,
            verified_by=reviewer, verified_at=timezone.now() if reviewer else None,
        )
        new_doc.file.name = doc.file.name
        new_doc.save()
    action.documents.all().delete()


def _apply_wizard_records(user, draft):
    """Everything the wizard's Personal identity/Statutory & accounts/Family &
    nomination/Education & experience/Assets steps collected into draft_data,
    applied to real rows now that a real employee exists to attach them to."""
    from apps.accounts.models import CompanyAsset, EducationRecord, EmployeeProfile, EPFNominee, FamilyMember, WorkExperienceRecord
    from apps.accounts.services_education_experience import sync_legacy_education_experience_fields

    profile_fields = {k: draft[k] for k in _PROFILE_FIELDS if draft.get(k)}
    if profile_fields.get('middle_name'):
        profile_fields['middle_name'] = clean_person_name(profile_fields['middle_name'])   # same standard as the first and last name
    # The Statutory & Accounts step's "Branch / address" field is sent under
    # the key bank_branch_address (not in EmployeeProfile's own field name,
    # bank_branch_name) — without this alias it was silently dropped, never
    # reaching _PROFILE_FIELDS at all.
    if draft.get('bank_branch_address'):
        profile_fields['bank_branch_name'] = draft['bank_branch_address']
    profile_fields['display_name'] = _display_name(draft)
    # The wizard's "Personal email" is also the first Login ID. It is kept in both places, because the two may differ later.
    profile_fields['personal_email'] = str(draft.get('email') or '').strip().lower()
    for answer, column in _YES_NO_FIELDS.items():
        if draft.get(answer):
            profile_fields[column] = str(draft[answer]).lower() in ('yes', 'true')
    fill_state_and_district(profile_fields)  # State/District pre-filled from the PIN code when HR left them blank
    if 'pf_covered' in draft:
        profile_fields['pf_covered'] = str(draft['pf_covered']).lower() == 'true'
    if 'esi_covered' in draft:
        profile_fields['esi_covered'] = str(draft['esi_covered']).lower() == 'true'
    if profile_fields:
        EmployeeProfile.objects.update_or_create(user=user, defaults=profile_fields)

    family_id_map = {}
    for i, entry in enumerate(draft.get('family_entries') or []):
        if not (entry.get('name') or '').strip():
            continue
        member = FamilyMember.objects.create(
            employee=user, name=entry['name'].strip(), relationship=entry.get('relationship') or 'child',
            date_of_birth=entry.get('date_of_birth') or None, gender=entry.get('gender') or '',
            blood_group=entry.get('blood_group') or '', is_dependent=str(entry.get('is_dependent')).lower() == 'true',
            order=i,
        )
        family_id_map[entry.get('id')] = member

    for i, entry in enumerate(draft.get('nominee_entries') or []):
        member = family_id_map.get(entry.get('family_member'))
        if member is None:
            continue
        EPFNominee.objects.create(
            employee=user, family_member=member, scheme=entry.get('scheme') or 'epf_eps',
            share_percentage=entry.get('share_percentage') or 0, order=i,
        )

    for i, entry in enumerate(draft.get('education_entries') or []):
        if not (entry.get('institution') or '').strip():
            continue
        EducationRecord.objects.create(
            employee=user, level=entry.get('level') or 'other', custom_level_label=entry.get('custom_level_label') or '',
            institution=entry['institution'].strip(), specialization=entry.get('specialization') or '',
            percentage=entry.get('percentage') or '', start_date=entry.get('start_date') or None,
            end_date=entry.get('end_date') or None, order=i,
        )

    for i, entry in enumerate(draft.get('experience_entries') or []):
        if not (entry.get('previous_employer') or entry.get('employer_name') or '').strip():
            continue
        WorkExperienceRecord.objects.create(
            employee=user, employer_name=(entry.get('previous_employer') or entry.get('employer_name') or '').strip(),
            designation=entry.get('previous_designation') or entry.get('designation') or '',
            employment_type=entry.get('employment_type') or '', start_date=entry.get('start_date') or None,
            end_date=entry.get('end_date') or None, reason_for_leaving=entry.get('leaving_reason') or entry.get('reason_for_leaving') or '',
            order=i,
        )

    # Every other write path to EducationRecord/WorkExperienceRecord
    # (add_education/add_experience in services_education_experience.py)
    # re-syncs the legacy flat EmployeeProfile summary fields after writing —
    # the Profile tab reads those flat fields, not these tables directly
    # (see _employee_dict() in views/shared.py). Without this call, a Hire
    # Wizard employee's Education & Experience tab stayed blank forever even
    # though EditRecordModal (which reads the tables directly) showed it fine.
    sync_legacy_education_experience_fields(user)

    for i, entry in enumerate(draft.get('asset_entries') or []):
        if not entry.get('asset_type'):
            continue
        # issue_when defaults to 'later' (see AssetsList.tsx) — only an
        # explicit 'now' means IT handed the asset over at hire time, so
        # only that case stamps issued_at. Previously neither case ever
        # set it, so an "Issue now" asset still showed a blank tag/date
        # under an ASSIGNED badge in the employee's own ESS view.
        issued_at = timezone.localdate() if entry.get('issue_when') == 'now' else None
        CompanyAsset.objects.create(
            employee=user, asset_type=entry['asset_type'], tag_number=entry.get('tag_number') or '',
            condition=entry.get('condition') or 'new', order=i, issued_at=issued_at,
        )


class HireActionCompleteView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _has_perm(request.user, 'employees.create'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        action = HireAction.objects.select_related('position', 'position__org_unit').filter(
            pk=pk, status=HireAction.STATUS_DRAFT,
        ).first()
        if not action:
            return error('Hire action not found or already completed.', http_status=status.HTTP_404_NOT_FOUND)
        if not action.employment_type or not action.reserved_employee_id:
            return error('Set Employment type (step 2) before hiring — the employee number has not been reserved yet.')
        if User.objects.filter(employee_id=action.reserved_employee_id).exists():
            # The reserved number was since given to someone else: reserve a fresh one rather than create a duplicate ID,
            # and stop here so HR sees the new number before the employee is created.
            try:
                action.reserved_employee_id = EmployeeCodeSeries.generate_employee_id_for_type(action.employment_type)
            except EmployeeIdSeriesExhausted as exc:
                return error(str(exc))
            action.save(update_fields=['reserved_employee_id', 'updated_at'])
            return error(
                f'The employee number reserved for this hire is already in use, so {action.reserved_employee_id} has been '
                'reserved instead. Press Hire again to continue.',
            )

        draft = open_draft(action.draft_data)
        first_name = (draft.get('first_name') or '').strip()
        last_name  = (draft.get('last_name')  or '').strip()
        email      = (draft.get('email')      or '').strip().lower()
        branch     = (draft.get('branch')     or '').strip()
        # Name each missing field: one generic sentence hid which of the four the server had not kept (a draft whose company
        # code never reached the server looked identical to one missing a name).
        missing = [label for label, value in (
            ('First name', first_name), ('Last name', last_name), ('Personal email', email), ('Company code', branch),
        ) if not value]
        if missing:
            return error(
                f"The server does not have these yet: {', '.join(missing)}. Fill them in on their step, wait for \"Saved\", and press Hire again.",
                data={'missing_fields': missing},
            )

        message, field_errors = blocking_message(check_hire_duplicates(email, str(draft.get('phone') or ''), exclude_action=action))
        if message:
            return error(message, data=field_errors)

        missing = _missing_hire_requirements(action, draft)
        if missing:
            return error(f'Complete these before hiring: {", ".join(missing)}.')
        problem = _hire_problem(draft)
        if problem:
            return error(problem)
        if User.objects.filter(email=email).exists():
            return error('A user with this email already exists.')
        # Access comes from the position they are hired into; full org-wide access is never handed out by hiring.
        if action.position.position_permissions.filter(permission__codename='settings.edit').exists():
            return error('Positions with full access cannot be filled through the Hire flow.')
        refusal = assignment_refusal(request.user, None, action.position)  # sensitive seats need the hirer to hold those permissions
        if refusal:
            return error(refusal.message, http_status=refusal.status)

        # The chosen dotted-line manager and HR approver must be people who can actually do that job (active, an employee, able to
        # approve leave); checked before anything is created so a bad choice leaves no half-made hire. A reporting manager named in a
        # draft from before the organisation chart decided is kept as the dotted-line manager.
        try:
            chosen_approvers = validate_assignments(None, {
                'dotted_line_manager_id': draft.get('dotted_line_manager_id') or draft.get('reporting_manager_id'),
                'hr_id': draft.get('hr_id'),
            })
        except AssignmentError as exc:
            return error(exc.message, data={exc.field: exc.message})

        # Skills & Expertise (Employment step): checked before anything is created, written with the other records below.
        from apps.accounts.services_employee_skills import SkillValidationError, clean_skill_lists, replace_skills
        try:
            primary_skills, secondary_skills = clean_skill_lists(draft.get('primary_skills'), draft.get('secondary_skills'))
        except SkillValidationError as exc:
            return error(exc.message, data={exc.field: exc.message})

        try:
            work_address = clean_address(None, WORK, draft.get('work_email'))
        except ContactChangeError as exc:
            return error(exc.message, data={exc.field: exc.message})

        # Never emailed: the new hire sets their own password through the onboarding invite link (see
        # services_onboarding.start_onboarding). This random value only keeps the account unusable until then.
        temp_password = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
        full_name = clean_full_name(first_name, last_name, draft.get('middle_name'))

        with transaction.atomic():
            user = User.objects.create_user(
                email=email, password=temp_password, full_name=full_name,
                employee_id=action.reserved_employee_id, department='', designation='',
                branch=branch, phone=(draft.get('phone') or '').strip(),
                employee_type=action.employment_type, date_of_joining=action.effective_from,
                # Hire wizard already collects everything onboarding would
                # ask for (personal, statutory, documents, family) directly
                # from HR -- unlike a recruitment-pipeline conversion
                # (candidate_portal.py), there's nothing left for this
                # employee to self-report, so they should never be routed
                # into the self-service onboarding wizard on first login.
                must_change_password=True, onboarding_status=User.ONBOARDING_COMPLETE,
                work_location=(draft.get('work_location') or '').strip() or work_location_for_branch(branch),
                work_mode=(draft.get('work_mode') or '').strip(),
                **employment_terms(draft),
                pay_group=(draft.get('pay_group') or User.PAY_GROUP_MONTHLY),
                attendance_scheme=(draft.get('attendance_scheme') or User.ATTENDANCE_SCHEME_STANDARD),
                payment_method=(draft.get('payment_method') or User.PAYMENT_METHOD_BANK_TRANSFER),
            )
            assign_position(user, action.position, effective_from=action.effective_from, created_by=request.user)
            user.refresh_from_db()

            update_fields = []
            # Copies the file uploaded on the Personal Identity step onto the
            # now-real employee — same storage backend/upload path as
            # User.profile_photo itself (see HireAction.photo's own field
            # definition), so this just points the new field at the same
            # already-stored file rather than re-uploading it.
            if action.photo:
                user.profile_photo.name = action.photo.name
                update_fields.append('profile_photo')
            if chosen_approvers['dotted_line_manager_id'] is not None:
                user.dotted_line_manager = chosen_approvers['dotted_line_manager_id']
                update_fields.append('dotted_line_manager')
            if chosen_approvers['hr_id'] is not None:
                user.hr = chosen_approvers['hr_id']
                update_fields.append('hr')

            from apps.accounts.views import _auto_assign_managers
            auto_fields = _auto_assign_managers(user)
            auto_fields = list(dict.fromkeys(update_fields + auto_fields))
            if auto_fields:
                user.save(update_fields=[*auto_fields, 'updated_at'])

            from apps.hrms.views.leave_shared import _allocate_leaves_for_employee
            _allocate_leaves_for_employee(user, user.date_of_joining)

            from apps.attendance.models import WeeklyDayPolicy
            from apps.attendance.services_hr import assign_weekly_off
            policy = None
            if draft.get('weekly_off_policy'):
                policy = WeeklyDayPolicy.objects.filter(pk=draft['weekly_off_policy'], is_active=True).first()
            policy = policy or WeeklyDayPolicy.objects.filter(is_default=True, is_active=True).first()
            if policy is not None:
                assign_weekly_off(action.reserved_employee_id, policy, action.effective_from, actor=request.user)

            _assign_salary_and_tax(user, draft, request.user)
            _apply_wizard_records(user, draft)
            if work_address:
                save_work_email(user, work_address)
            if primary_skills or secondary_skills:
                replace_skills(user, primary_skills, secondary_skills, actor=request.user, ip_address=get_client_ip(request))
            _copy_hire_action_documents(user, action, reviewer=request.user)
            move_to_employee(action, user)

            # Assessments are opt-in per hire (assigned manually, e.g. from
            # the Assessments admin page), not auto-assigned here — this used
            # to assign every is_default=True Assessment to every hire
            # regardless of role/need. Still reflects a real PENDING status
            # if one was already assigned some other way, below.
            from apps.assessments.models import CandidateAssignment
            if CandidateAssignment.objects.filter(
                employee=user,
                status__in=[CandidateAssignment.STATUS_PENDING, CandidateAssignment.STATUS_IN_PROGRESS],
            ).exists():
                user.assessment_status = User.ASSESSMENT_PENDING
                user.save(update_fields=['assessment_status', 'updated_at'])

            action.status = HireAction.STATUS_COMPLETED
            action.created_employee = user
            action.save(update_fields=['status', 'created_employee', 'updated_at'])

            AuditLog.objects.create(
                user=request.user, action='employee_created', module='accounts',
                object_id=str(user.id),
                changes={
                    'name': full_name, 'email': email, 'position': action.position.title,
                    'employee_id': action.reserved_employee_id, 'via': 'hire_action',
                },
                branch=user.branch, ip_address=get_client_ip(request),
            )

        face_id = hire_summary(user)
        # The new hire shows as Onboarding until they set a password through this link and log in once. A failed send is
        # recorded in their onboarding history (with the reason) and can be resent from the Onboarding panel.
        from apps.accounts.services_onboarding import start_onboarding
        start_onboarding(
            user, actor=request.user,
            # One consistent Face ID instruction for the new hire; empty when Face ID is not required.
            extra_html=(
                f'<p><strong>Face ID:</strong> {escape(face_id["employee_message"])}</p>'
                if face_id['is_mandatory'] else ''
            ),
        )

        logger.info('Employee %s (%s) hired via HireAction %s by %s', action.reserved_employee_id, email, action.id, request.user.email)
        # Tell HR plainly whether the new hire has a manager, instead of leaving it to be discovered later.
        from apps.accounts.services_reporting_line import resolve_manager_with_source
        manager = resolve_manager_with_source(user)
        reporting_manager = {'name': manager.user.full_name if manager.user else None, 'source': manager.source}
        return success(
            'Employee hired.',
            {**_hire_action_dict(action), 'face_id': face_id, 'reporting_manager': reporting_manager},
            http_status=201,
        )
