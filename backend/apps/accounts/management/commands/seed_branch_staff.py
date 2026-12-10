"""
Management command: seed_branch_staff

DEMO / TEST DATA ONLY. For every active branch, creates a branch HR, a branch manager and a few employees, each on a
seat of their own (org unit "Branch Demo Staff", the seat tagged with its branch) that carries the access the job needs:

    hr.<branch>@example.com              Branch HR       seat is a branch admin (can_manage_branch) + HR permissions
    manager.<branch>@example.com         Branch Manager  seat manages a team (can_manage_team) + approver permissions
    emp1.<branch>@example.com ... empN   Employees       report to that branch's manager; their HR is that branch's HR

<branch> is the first word of the branch name in lower case (kondapur, bengaluru, ...). When a branch has no HR yet,
the new HR becomes the branch's HR, and the branch's other @example.com employees with no HR get that HR too (the same
as choosing a branch HR on the Company Codes screen). No one gets settings.edit (it would lift the branch scope) or a
sensitive permission (ID numbers, bank details, password reset, payroll).

The password comes from the command line, never from this file. Every account this command creates gets it and can sign
in straight away (no forced password change, onboarding complete).

Safe by construction:
  * refuses to run unless DEBUG is on, and writes only with --confirm-demo-server;
  * only @example.com addresses (a reserved domain: nothing can reach a real mailbox); outgoing email is switched off;
  * never changes an existing user's details or password: an address that already exists is left as it is;
  * re-running creates only what is missing; --cleanup removes the people, seats and links this command made.

Run:  python manage.py seed_branch_staff --dry-run
      python manage.py seed_branch_staff --confirm-demo-server --password "<password>"
      python manage.py seed_branch_staff --confirm-demo-server --password "<password>" --employees 5
      python manage.py seed_branch_staff --confirm-demo-server --cleanup
"""
from datetime import date, datetime, time
from unittest import mock

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.accounts.management.commands.seed_demo_employee_details import fill_user
from apps.accounts.models import EmployeeCodeSettings, OrgUnit, Permission, Placement, Position, PositionPermission, User
from apps.accounts.models_permission_template import PermissionTemplate
from apps.accounts.services_placement import assign_position
from apps.attendance.models import EmployeeWeeklyOffAssignment, WeeklyDayPolicy
from apps.attendance.services_hr import bulk_assign_weekly_off
from apps.branch.models import Branch

UNIT_NAME = 'Branch Demo Staff'
DOMAIN = '@example.com'

# kind -> (seat title, grade, template whose permissions the seat starts from, extra permissions, team flag, branch flag)
ACCESS = {
    'hr': ('Branch HR', 'L3', 'L2 Approver (HR)', [
        'attendance.edit', 'attendance.export', 'documents.view', 'employees.confirm', 'employees.create', 'employees.edit',
        'employees.export', 'facial_recognition.approve', 'hr_help.respond', 'leave.record', 'onboarding.approve',
        'onboarding.edit', 'reports.view', 'separation.approve',
    ], False, True),
    'manager': ('Branch Manager', 'L4', 'L1 Approver', ['performance.review_team', 'timesheet.approve'], True, False),
    'employee': ('Associate', 'L2', None, [], False, False),
}
# Used when the named template is missing from the database (the same lists the templates hold today).
TEMPLATE_FALLBACK = {
    'L2 Approver (HR)': ['attendance.create', 'attendance.view', 'employees.view', 'expenses.approve', 'leave.approve',
                         'timesheet.approve', 'wfh.approve'],
    'L1 Approver': ['attendance.create', 'attendance.view', 'employees.view', 'expenses.approve', 'leave.approve', 'wfh.approve'],
}
JOINED = {'hr': date(2024, 7, 1), 'manager': date(2024, 4, 1), 'employee': date(2025, 1, 6)}

# Made-up names (no real person meant); picked by branch position so each branch gets different people.
HR_NAMES = [('Lakshmi', 'Prasad'), ('Nandini', 'Kulkarni'), ('Revathi', 'Sundaram'), ('Sonal', 'Joshi'),
            ('Bhavana', 'Rao'), ('Shalini', 'Menon')]
MANAGER_NAMES = [('Mahesh', 'Varma'), ('Arjun', 'Hegde'), ('Senthil', 'Murugan'), ('Amit', 'Deshmukh'),
                 ('Kiran', 'Patel'), ('Rahul', 'Bhat')]
FIRST_NAMES = ['Harsha', 'Keerthi', 'Pranav', 'Swathi', 'Vamsi', 'Divya', 'Naveen', 'Pavani', 'Rakesh', 'Sindhu',
               'Tarun', 'Usha', 'Vinay', 'Yamini', 'Gopal', 'Lavanya', 'Manoj', 'Priya', 'Sai', 'Tejaswini']
LAST_NAMES = ['Achari', 'Bandi', 'Chari', 'Dasari', 'Gaddam', 'Kanakala', 'Mallela', 'Nalla', 'Pothula', 'Yerra']


def _first_word(branch: Branch) -> str:
    words = (branch.branch_name or '').split()
    word = ''.join(ch for ch in (words[0] if words else '').lower() if ch.isalnum())
    return word or branch.branch_code.lower()


def _slugs(branches) -> dict:
    """branch pk -> the word used in its email addresses (first word of the name; the code is added if two clash)."""
    words = {branch.pk: _first_word(branch) for branch in branches}
    taken = list(words.values())
    return {branch.pk: words[branch.pk] if taken.count(words[branch.pk]) == 1
            else f'{words[branch.pk]}{branch.branch_code.lower()}' for branch in branches}


def _roster(index: int, slug: str, employees: int) -> list:
    """[(kind, email, first, last)] for one branch: its HR, its manager, then its employees."""
    rows = [('hr', f'hr.{slug}{DOMAIN}', *HR_NAMES[index % len(HR_NAMES)]),
            ('manager', f'manager.{slug}{DOMAIN}', *MANAGER_NAMES[index % len(MANAGER_NAMES)])]
    for number in range(1, employees + 1):
        first = FIRST_NAMES[(index * 7 + number) % len(FIRST_NAMES)]
        last = LAST_NAMES[(index * 3 + number) % len(LAST_NAMES)]
        rows.append(('employee', f'emp{number}.{slug}{DOMAIN}', first, last))
    return rows


def _permission_codenames(kind: str) -> list:
    _title, _grade, template_name, extra, _team, _branch = ACCESS[kind]
    base = []
    if template_name:
        template = PermissionTemplate.objects.filter(name=template_name).first()
        base = list(template.permissions.values_list('codename', flat=True)) if template else TEMPLATE_FALLBACK[template_name]
    return sorted(set(base) | set(extra))


def _make_seat(kind: str, branch: Branch, unit: OrgUnit) -> Position:
    title, grade, _template, _extra, team, branch_admin = ACCESS[kind]
    seat = Position.objects.create(org_unit=unit, title=title, grade=grade, branch=branch,
                                   can_manage_team=team, can_manage_branch=branch_admin)
    for permission in Permission.objects.filter(codename__in=_permission_codenames(kind), is_deprecated=False):
        PositionPermission.objects.create(position=seat, permission=permission)
    return seat


def _create_person(kind, email, first, last, branch, unit, password) -> User:
    joined = JOINED[kind]
    user = User.objects.create_user(
        email=email, password=password, full_name=f'{first} {last}',
        employee_id=EmployeeCodeSettings.generate_employee_id(first_name=first, last_name=last, date_of_joining=joined),
        employee_type='Permanent', date_of_joining=joined, branch=branch.branch_name, branch_fk=branch, phone='',
        work_location=branch.address, work_mode=User.WORK_MODE_OFFICE, must_change_password=False,
        onboarding_status=User.ONBOARDING_COMPLETE, assessment_status=User.ASSESSMENT_COMPLETE,
        employment_status=User.EMPLOYMENT_STATUS_CONFIRMED,
    )
    # The same placement call a real hire goes through: it also sets the designation (and department) from the seat.
    assign_position(user, _make_seat(kind, branch, unit), effective_from=joined, note='seed_branch_staff')
    return user


def _complete_record(user: User, policy, today) -> None:
    """Profile, pay, leave and weekly off like the other demo people; then make sure the login works at once
    (the profile filler marks about one in ten people as still onboarding, which would force a password change).
    The account also counts as activated from the joining day, as seed_demo_modules does: payroll, headcount and attendance
    only count activated people (User.onboarded_q), so without it these people were silently left out of every payroll run."""
    fill_user(user, today, skip_photos=True)
    User.objects.filter(pk=user.pk).update(
        must_change_password=False, onboarding_status=User.ONBOARDING_COMPLETE,
        assessment_status=User.ASSESSMENT_COMPLETE, employment_status=User.EMPLOYMENT_STATUS_CONFIRMED,
        activation_pending=False,
    )
    activated_at = timezone.make_aware(datetime.combine(user.date_of_joining or today, time(10, 0)))
    User.objects.filter(pk=user.pk, account_activated_at__isnull=True).update(account_activated_at=activated_at)
    if policy is not None and not EmployeeWeeklyOffAssignment.objects.filter(employee=user).exists():
        bulk_assign_weekly_off([user.employee_id], policy, user.date_of_joining or today)


def _link(people: dict, branch: Branch) -> int:
    """Fill blank links only: who reports to whom, who the HR is, the branch's HR. Returns how many existing
    branch employees were given the branch HR."""
    hr, manager = people['hr'], people['manager']
    if manager.hr_id is None and manager.pk != hr.pk:
        User.objects.filter(pk=manager.pk).update(hr=hr)
    for user in people['employees']:
        User.objects.filter(pk=user.pk, reporting_manager__isnull=True).update(reporting_manager=manager)
        User.objects.filter(pk=user.pk, hr__isnull=True).update(hr=hr)
    Branch.objects.filter(pk=branch.pk, hr__isnull=True).update(hr=hr)
    if Branch.objects.filter(pk=branch.pk).values_list('hr_id', flat=True).first() != hr.pk:
        return 0  # the branch already had another HR: leave its employees with that one
    return (User.objects.filter(branch_fk=branch, is_active=True, hr__isnull=True, email__iendswith=DOMAIN)
            .exclude(pk=hr.pk).update(hr=hr))


class Command(BaseCommand):
    help = 'Create a demo HR, manager and employees in every active branch, with seats and permissions (DEBUG only).'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Show who would be created; write nothing.')
        parser.add_argument('--confirm-demo-server', action='store_true', help='Required for anything that writes.')
        parser.add_argument('--password', default='', help='Password for every account this run creates.')
        parser.add_argument('--employees', type=int, default=5, help='Employees per branch (default 5, at most 20).')
        parser.add_argument('--cleanup', action='store_true', help='Remove the people and seats this command made.')

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Demo staff can only be seeded with DEBUG on.')
        if not 0 <= options['employees'] <= 20:
            raise CommandError('--employees must be between 0 and 20.')
        branches = list(Branch.objects.filter(status=Branch.STATUS_ACTIVE).order_by('-is_headquarter', 'branch_name'))
        if options['dry_run']:
            return self._plan(branches, options['employees'])
        if not options['confirm_demo_server']:
            raise CommandError('Refusing to write without --confirm-demo-server (this creates fake people and logins).')
        if options['cleanup']:
            return self._cleanup()
        if not options['password']:
            raise CommandError('Give --password: every account this run creates gets it.')
        if not branches:
            raise CommandError('There is no active branch. Create one first (Settings > Company Codes).')
        with mock.patch('apps.accounts.utils.send_template_email'):
            self._seed(branches, options)

    def _plan(self, branches, employees):
        slugs = _slugs(branches)
        for index, branch in enumerate(branches):
            self.stdout.write(f'{branch.branch_name} ({branch.branch_code}):')
            for kind, email, first, last in _roster(index, slugs[branch.pk], employees):
                state = 'exists, left as it is' if User.objects.filter(email__iexact=email).exists() else 'would create'
                self.stdout.write(f'  {kind:<8} {first} {last:<10} <{email}>  {state}')
        self.stdout.write(self.style.SUCCESS('[dry-run] nothing was written.'))

    def _seed(self, branches, options):
        unit, _ = OrgUnit.objects.get_or_create(name=UNIT_NAME)
        policy = (WeeklyDayPolicy.objects.filter(is_default=True, is_active=True).first()
                  or WeeklyDayPolicy.objects.filter(is_active=True).first())
        slugs, today = _slugs(branches), timezone.localdate()
        for index, branch in enumerate(branches):
            with transaction.atomic():
                people, created = {'employees': []}, []
                for kind, email, first, last in _roster(index, slugs[branch.pk], options['employees']):
                    user = User.objects.filter(email__iexact=email).first()
                    if user is None:
                        user = _create_person(kind, email, first, last, branch, unit, options['password'])
                        created.append(user)
                    if kind == 'employee':
                        people['employees'].append(user)
                    else:
                        people[kind] = user
                given_hr = _link(people, branch)
                for user in created:
                    _complete_record(user, policy, today)
            self.stdout.write(f'{branch.branch_name}: created {len(created)} account(s); '
                              f'{given_hr} existing employee(s) given the branch HR.')
        self.stdout.write(self.style.SUCCESS('Branch demo staff ready. Sign in with the password you gave.'))

    def _cleanup(self):
        unit = OrgUnit.objects.filter(name=UNIT_NAME).first()
        if unit is None:
            self.stdout.write('Nothing to remove: this command has not made anything here.')
            return
        seats = Position.objects.filter(org_unit=unit)
        users = User.objects.filter(placements__position__in=seats, email__iendswith=DOMAIN).distinct()
        count = users.count()
        try:
            with transaction.atomic():
                Branch.objects.filter(hr__in=users).update(hr=None)  # employees' hr / manager links clear themselves (SET_NULL)
                Placement.objects.filter(position__in=seats).delete()
                User.objects.filter(pk__in=list(users.values_list('pk', flat=True))).delete()
                seats.delete()
                unit.delete()
        except ProtectedError as exc:
            raise CommandError(f'Could not remove some of them (other records point at them): {exc}')
        self.stdout.write(self.style.SUCCESS(f'Removed {count} demo account(s), their seats and the "{UNIT_NAME}" unit.'))
