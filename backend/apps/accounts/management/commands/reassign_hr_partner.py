"""Move the L2 (HR) approver role from one person to another: employees' HR partner, the branch's HR, and requests still waiting.

An employee's leave / WFH / attendance-correction requests go to the HR partner saved on the employee (User.hr), and that person
alone sees them in the approval queue. When the HR partner is someone else (for example the owner's admin account), a new HR
lead gets no requests however many permissions they hold. This points them at the new person.

Report only unless --apply. Prints counts only (no names). Never touches requests already decided.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from apps.accounts.models import User
from apps.attendance.models import AttendanceCorrection
from apps.branch.models import Branch
from apps.hrms.models import LeaveRequest, WorkFromHomeRequest


def _find(label: str) -> User:
    user = User.objects.filter(Q(employee_id=label) | Q(email__iexact=label)).first()
    if user is None:
        raise CommandError(f'No employee with employee id or email "{label}".')
    return user


class Command(BaseCommand):
    help = 'Make --to the HR (L2) approver wherever --from currently is, optionally for one branch only.'

    def add_arguments(self, parser):
        parser.add_argument('--from', dest='source', required=True, help='Employee id or email of the current HR partner.')
        parser.add_argument('--to', dest='target', required=True, help='Employee id or email of the new HR partner.')
        parser.add_argument('--branch', default='', help='Only employees (and the branch) with this branch name.')
        parser.add_argument('--apply', action='store_true', help='Make the change; without it nothing is written.')

    def handle(self, *args, **options):
        source, target = _find(options['source']), _find(options['target'])
        if source.pk == target.pk:
            raise CommandError('--from and --to are the same person.')
        employees = User.objects.filter(hr=source, is_active=True, login_disabled=False)
        branches = Branch.objects.filter(hr=source)
        if options['branch']:   # a named branch with no HR yet gets one too
            employees = employees.filter(branch__iexact=options['branch'])
            branches = Branch.objects.filter(branch_name__iexact=options['branch']).filter(Q(hr=source) | Q(hr__isnull=True))
        requests = [model.objects.filter(status='pending', l2_approver=source, employee__in=employees)
                    for model in (LeaveRequest, WorkFromHomeRequest, AttendanceCorrection)]
        self.stdout.write(f'{employees.count()} employee(s), {branches.count()} branch(es), '
                          f'{sum(q.count() for q in requests)} waiting request(s) would move.')
        if not options['apply']:
            self.stdout.write(self.style.WARNING('Nothing written. Run again with --apply.'))
            return
        with transaction.atomic():
            for query in requests:
                query.update(l2_approver=target)
            branches.update(hr=target)
            employees.update(hr=target)
        self.stdout.write(self.style.SUCCESS('Done.'))
