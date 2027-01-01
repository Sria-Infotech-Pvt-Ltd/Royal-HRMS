"""
Management command: create_deploy_demo_users

Creates, on whatever database DATABASE_URL points at (for example a freshly deployed server), four logins:

    superuser            full access
    L1 approver          heads the demo employee's team: their reporting manager (first approval level)
    L2 approver          heads the unit above that team: the L1 approver's manager (second approval level)
    demo employee        a member of the team; L1 and L2 are also named for the workflows whose rule names people

Nothing secret is stored in this file. Emails come from options; passwords are typed at a hidden prompt (or read
from the environment variables named below), and are never printed. Existing users are left exactly as they are.
It prints which database it is about to write to and asks for confirmation (skip with --yes).

Run:  python manage.py create_deploy_demo_users --superuser-email A --l1-email B --l2-email C --employee-email D
Passwords (optional, instead of the prompt): DEMO_SUPERUSER_PASSWORD, DEMO_L1_PASSWORD, DEMO_L2_PASSWORD,
DEMO_EMPLOYEE_PASSWORD.
"""
import getpass
import os
from datetime import date

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import (
    ApprovalWorkflowRule, EmployeeApprovalOverride, OrgUnit, Permission, Placement, Position, PositionPermission, User,
)

ORG_UNIT_NAME = 'Demo Approvers'
TEAM_UNIT_NAME = 'Demo Team'
JOINING_DATE = date(2024, 4, 1)

APPROVER_PERMISSIONS = [
    'attendance.create', 'attendance.view', 'employees.view', 'expenses.approve', 'leave.approve', 'wfh.approve',
    'timesheet.approve',
]


def _read_password(label: str, env_name: str) -> str:
    password = os.environ.get(env_name, '')
    while not password:
        first = getpass.getpass(f'Password for {label}: ')
        if first != getpass.getpass('Type it again: '):
            print('The two passwords did not match. Try again.')
            continue
        password = first
    try:
        validate_password(password)
    except ValidationError as error:
        raise CommandError(f'Password for {label} is not strong enough: {" ".join(error.messages)}')
    return password


def _check_emails(emails: dict) -> None:
    """Every address must be a real email address and all four must differ; the same address twice would mix two roles into one person."""
    for label, email in emails.items():
        try:
            validate_email(email)
        except ValidationError:
            raise CommandError(f'The {label} email "{email}" is not a valid email address.')
    lowered = [email.strip().lower() for email in emails.values()]
    if len(set(lowered)) != len(lowered):
        raise CommandError('The four email addresses must all be different (one person cannot hold two of these roles).')


def _ensure_branch(branch_name: str):
    from apps.branch.models import Branch, City, State
    branch = Branch.objects.filter(status=Branch.STATUS_ACTIVE).order_by('created_at').first()
    if branch is not None:
        return branch
    if not State.objects.exists():
        call_command('seed_reference_data')
    state = State.objects.first()
    city = City.objects.filter(state=state).first()
    if state is None or city is None:
        raise CommandError('No state or city exists to attach the demo branch to. Run seed_reference_data first.')
    return Branch.objects.create(
        branch_code='DEMO', branch_name=branch_name, address='Demo address', state=state, city=city, is_headquarter=True,
    )


def _create_user(email, password, full_name, employee_id, branch, superuser=False):
    fields = dict(
        full_name=full_name, employee_id=employee_id, branch=branch.branch_name, branch_fk=branch,
        date_of_joining=JOINING_DATE, must_change_password=False, account_activated_at=timezone.now(),
        onboarding_status=User.ONBOARDING_COMPLETE, assessment_status=User.ASSESSMENT_COMPLETE,
        employment_status=User.EMPLOYMENT_STATUS_CONFIRMED, employee_type='Permanent',
    )
    if superuser:
        return User.objects.create_superuser(email=email, password=password, **fields)
    return User.objects.create_user(email=email, password=password, **fields)


def _demo_units() -> tuple[OrgUnit, OrgUnit]:
    """The unit the L2 approver heads, and the team below it that the L1 approver heads."""
    upper, _ = OrgUnit.objects.get_or_create(name=ORG_UNIT_NAME)
    team, _ = OrgUnit.objects.get_or_create(name=TEAM_UNIT_NAME, defaults={'parent': upper})
    return upper, team


def _place_in_seat(user, unit, title, permissions, is_head):
    """A seat carrying `permissions`, held by `user`; the head of the unit manages its team. Skipped when the user already holds a seat."""
    if Placement.objects.filter(employee=user).exists():
        return
    seat = Position.objects.create(org_unit=unit, title=title, grade='L2', can_manage_team=is_head, is_chief=is_head)
    for codename in permissions:
        module, _, action = codename.partition('.')
        permission, _ = Permission.objects.get_or_create(codename=codename, defaults={'module': module, 'action': action})
        PositionPermission.objects.get_or_create(position=seat, permission=permission)
    Placement.objects.create(position=seat, employee=user, effective_from=JOINING_DATE)


def _name_approvers(employee, l1, l2):
    """L1 and L2 for the workflows whose rule does not follow the organisation chart (services_approval.follows_org_chart)."""
    for workflow_type, _label in ApprovalWorkflowRule.WORKFLOW_CHOICES:
        EmployeeApprovalOverride.objects.update_or_create(
            employee=employee, workflow_type=workflow_type, defaults={'l1_override': l1, 'l2_override': l2},
        )


class Command(BaseCommand):
    help = 'Create a superuser, an L1 approver, an L2 approver and a demo employee on the current database.'

    def add_arguments(self, parser):
        parser.add_argument('--superuser-email', required=True)
        parser.add_argument('--l1-email', required=True)
        parser.add_argument('--l2-email', required=True)
        parser.add_argument('--employee-email', required=True)
        parser.add_argument('--branch-name', default='Demo Office', help='Used only if no active branch exists yet.')
        parser.add_argument('--yes', action='store_true', help='Do not ask for confirmation.')

    def _confirm(self, skip: bool) -> None:
        database = settings.DATABASES['default']
        self.stdout.write(f"About to write to database '{database.get('NAME')}' on host '{database.get('HOST')}'.")
        if not skip and input('Type YES to continue: ').strip() != 'YES':
            raise CommandError('Cancelled. Nothing was written.')

    def handle(self, *args, **options):
        _check_emails({
            'superuser': options['superuser_email'], 'L1 approver': options['l1_email'],
            'L2 approver': options['l2_email'], 'demo employee': options['employee_email'],
        })
        self._confirm(options['yes'])
        people = [
            ('superuser', options['superuser_email'], 'Demo Superuser', 'DEMO-001', 'DEMO_SUPERUSER_PASSWORD'),
            ('L2 approver', options['l2_email'], 'Demo L2 Approver', 'DEMO-002', 'DEMO_L2_PASSWORD'),
            ('L1 approver', options['l1_email'], 'Demo L1 Approver', 'DEMO-003', 'DEMO_L1_PASSWORD'),
            ('demo employee', options['employee_email'], 'Demo Employee', 'DEMO-004', 'DEMO_EMPLOYEE_PASSWORD'),
        ]
        existing = {email for _l, email, *_rest in people if User.objects.filter(email__iexact=email).exists()}
        passwords = {label: _read_password(label, env) for label, email, _n, _i, env in people if email not in existing}
        with transaction.atomic():
            branch = _ensure_branch(options['branch_name'])
            users = {}
            for label, email, full_name, employee_id, _env in people:
                user = User.objects.filter(email__iexact=email).first()
                if user is None:
                    user = _create_user(email, passwords[label], full_name, employee_id, branch, label == 'superuser')
                    self.stdout.write(self.style.SUCCESS(f'Created {label}: {email}'))
                else:
                    self.stdout.write(f'Already exists, left unchanged - {label}: {email}')
                users[label] = user
            upper, team = _demo_units()
            _place_in_seat(users['L2 approver'], upper, 'Demo L2 Approver', APPROVER_PERMISSIONS, True)
            _place_in_seat(users['L1 approver'], team, 'Demo L1 Approver', APPROVER_PERMISSIONS, True)
            _place_in_seat(users['demo employee'], team, 'Demo Employee', [], False)
            _name_approvers(users['demo employee'], users['L1 approver'], users['L2 approver'])
        self.stdout.write(self.style.SUCCESS('Done. Passwords were not printed or stored anywhere but the database.'))
