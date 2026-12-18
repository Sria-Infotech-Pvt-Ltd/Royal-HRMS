"""
Read-only, company-wise report of the separation backlog: approved separations whose
last working day has passed but which have not been separated (and are not covered by
automatic separation). Nothing is changed — HR processes each case from Separation &
Exit after review.

    python manage.py separation_backlog_report
    python manage.py separation_backlog_report --schema tenant_acme
    python manage.py separation_backlog_report --csv backlog.csv
"""
from __future__ import annotations

import csv

from django.core.management.base import BaseCommand
from django_tenants.utils import schema_context

COLUMNS = [
    ('company', 'Company'), ('employee_id', 'Employee ID'), ('employee_name', 'Employee Name'),
    ('branch', 'Branch'), ('separation_type', 'Separation Type'), ('last_working_day', 'Last Working Day'),
    ('account_status', 'Account Status'), ('clearance_status', 'Exit Clearance'),
    ('pending_approvals', 'Pending Approvals Held'), ('final_payroll_status', 'Final Payroll Status'),
]


class Command(BaseCommand):
    help = 'Read-only report of approved separations past their last working day that are not yet separated.'

    def add_arguments(self, parser):
        parser.add_argument('--schema', help='Only this company schema.')
        parser.add_argument('--csv', help='Also write the rows to this CSV file.')

    def handle(self, *args, **opts):
        from apps.hrms.services_separation import backlog_queryset, backlog_row
        from apps.tenants.models import Client

        clients = Client.objects.filter(provisioning_status=Client.PROVISIONING_ACTIVE).exclude(schema_name='public')
        if opts.get('schema'):
            clients = clients.filter(schema_name=opts['schema'])
        rows = []
        for client in clients.order_by('schema_name'):
            with schema_context(client.schema_name):
                try:
                    company_rows = [{"company": client.company_name, **backlog_row(r)} for r in backlog_queryset()]
                except Exception as exc:   # e.g. a company not yet migrated
                    self.stderr.write(f'[{client.schema_name}] skipped: {exc}')
                    continue
            self.stdout.write(f'[{client.schema_name}] {client.company_name}: {len(company_rows)} case(s)')
            for row in company_rows:
                self.stdout.write('  ' + ' | '.join(str(row[key]) for key, _ in COLUMNS[1:]))
            rows += company_rows
        self.stdout.write(f'Total: {len(rows)} case(s). Nothing was changed.')
        if opts.get('csv'):
            with open(opts['csv'], 'w', newline='', encoding='utf-8') as fh:
                writer = csv.writer(fh)
                writer.writerow([label for _, label in COLUMNS])
                for row in rows:
                    writer.writerow([row[key] for key, _ in COLUMNS])
            self.stdout.write(f'Written to {opts["csv"]}')
