"""
Attendance correction review lists — bulk row building and page-only building.

list_corrections / list_my_corrections used to build every matching request
(one AttendanceRecord query, approver checks and a shift lookup per row)
before the view sliced out one page. Rows are now built only for the page,
with those lookups done in bulk. These tests pin down that nothing visible
changed: every row equals the original one-request _build_row(), the pages
concatenate to the full list in the same order with the same count, and
the number of queries no longer grows with the number of requests.
"""
from __future__ import annotations

from datetime import time, timedelta
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tests import _login
from apps.approvals.models import ApprovalDelegation, ApprovalEscalation
from apps.attendance.models import (
    AttendanceCorrection, AttendanceRecord, EmployeeShiftAssignment, WorkingHoursPolicy,
)
from apps.attendance.services_hr_corrections import (
    _build_row, _build_rows, list_corrections, list_my_corrections,
)

IST = ZoneInfo('Asia/Kolkata')


def _data_queries(ctx) -> int:
    """Captured statements other than django-tenants' per-cursor `SET search_path`
    (how often that runs depends on cursor reuse, not on the code under test)."""
    return sum(1 for q in ctx.captured_queries if not q['sql'].lstrip().upper().startswith('SET '))


class CorrectionListEfficiencyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        admin_role = make_role('cle_admin', permission_codenames=['attendance.view', 'settings.edit'])
        hr_role = make_role('cle_hr', permission_codenames=['attendance.view', 'attendance.create',
                                                             'attendance.medical_proof_view'])
        mgr_role = make_role('cle_mgr', can_manage_team=True,
                             permission_codenames=['attendance.view', 'attendance.create', 'attendance.edit'])
        emp_role = make_role('cle_emp', permission_codenames=['attendance.view', 'attendance.create'])
        self.admin = make_user('cle.admin@test.com', role=admin_role, full_name='CLE Admin', employee_id='CLA')
        self.hr = make_user('cle.hr@test.com', role=hr_role, full_name='CLE HR', branch='North', employee_id='CLH')
        self.mgr = make_user('cle.mgr@test.com', role=mgr_role, full_name='CLE Mgr', branch='North',
                             employee_id='CLM')
        self.mgr2 = make_user('cle.mgr2@test.com', role=mgr_role, full_name='CLE Mgr Two', branch='North',
                              employee_id='CLM2')
        self.emps = [
            make_user(f'cle.emp{i}@test.com', role=emp_role, full_name=f'CLE Emp {i}', branch='North',
                      employee_id=f'CLE{i}', reporting_manager=self.mgr)
            for i in range(4)
        ]
        self.today = timezone.localdate()
        # mgr2 acts for mgr on attendance (delegation); one request escalated to hr.
        ApprovalDelegation.objects.create(delegator=self.mgr, delegate=self.mgr2, workflows=['attendance'],
                                          start_date=self.today - timedelta(days=2),
                                          end_date=self.today + timedelta(days=2))
        policy = WorkingHoursPolicy.objects.create(
            policy_code='CLE-SHIFT', name='CLE shift', start_time=time(10, 0), end_time=time(19, 0),
            grace_period=5)
        EmployeeShiftAssignment.objects.create(employee=self.emps[2], policy=policy,
                                               effective_from=self.today - timedelta(days=60))

    def _seed(self, count: int, offset: int = 0):
        statuses = ['pending', 'l2_pending', 'approved', 'rejected', 'resubmit']
        base = timezone.now() - timedelta(days=1)
        made = []
        for k in range(offset, offset + count):
            emp = self.emps[k % len(self.emps)]
            day = self.today - timedelta(days=1 + (k % 25))
            late = k % 2 == 0
            status = statuses[k % len(statuses)]
            if not late and status == 'resubmit':
                status = 'approved'
            if k % 5:
                AttendanceRecord.objects.get_or_create(
                    employee=emp, date=day,
                    defaults=dict(status='late' if late else 'incomplete', is_late=late,
                                  first_punch_in=time(10, 20) if k % 3 else None,
                                  last_punch_out=time(18, 30), late_excused=late and status == 'approved'))
            c = AttendanceCorrection.objects.create(
                employee=emp, date=day, kind='late_justification' if late else 'punch',
                punch_type='' if late else 'IN', requested_in_time=None if late else time(9, 5),
                reason='medical' if late else 'forgot_to_punch', status=status,
                l1_approver=self.mgr, l2_approver=None if k % 3 == 0 else self.hr,
                created_by=None if late and k % 4 == 0 else emp,
                supporting_document=f'late_proofs/cle_{k}.pdf' if late and k % 3 == 0 else '',
                document_name=f'proof_{k}.pdf' if late and k % 3 == 0 else '',
                reviewed_at=base if status in ('approved', 'rejected') else None,
                reviewed_by=self.hr if status == 'approved' else None,
                resubmission_requested_at=base if status == 'resubmit' else None)
            AttendanceCorrection.objects.filter(pk=c.pk).update(created_at=base - timedelta(minutes=k))
            made.append(c)
        return made

    def _escalate(self, correction, target):
        ApprovalEscalation.objects.create(kind='attendance', request_id=correction.pk, level=1,
                                          stage='l1' if correction.status == 'pending' else 'l2',
                                          action=ApprovalEscalation.ACTION_ESCALATED, target=target)

    def _api(self, user):
        client = APIClient()
        _login(client, user.email)
        return client

    # ── row equivalence ───────────────────────────────────────────────────

    def test_bulk_rows_equal_one_request_rows_for_every_role(self):
        made = self._seed(30)
        self._escalate(next(c for c in made if c.status == 'pending'), self.hr)
        self._escalate(next(c for c in made if c.status == 'l2_pending'), self.mgr2)
        for user in (self.admin, self.hr, self.mgr, self.mgr2):
            qs = list(AttendanceCorrection.objects.select_related(
                'employee', 'reviewed_by', 'l1_approver', 'l2_approver').order_by('-created_at'))
            expected = [_build_row(c, user) for c in qs]          # one request at a time (original path)
            self.assertEqual(_build_rows(qs, user=user), expected, user.email)
        for emp in self.emps:
            qs = list(AttendanceCorrection.objects.filter(employee=emp).select_related(
                'employee', 'reviewed_by', 'l1_approver', 'l2_approver').order_by('-created_at'))
            self.assertEqual(_build_rows(qs, viewer=emp), [_build_row(c, viewer=emp) for c in qs])

    def test_late_details_use_the_assigned_shift_in_bulk(self):
        self._seed(24)
        rows = list_corrections(self.admin)
        assigned = [r['late_details'] for r in rows if r.get('late_details') and r['employee_id'] == 'CLE2']
        others = [r['late_details'] for r in rows if r.get('late_details') and r['employee_id'] != 'CLE2']
        self.assertTrue(assigned and others)
        self.assertEqual({d['shift_start'] for d in assigned}, {'10:00'})
        self.assertNotIn('10:00', {d['shift_start'] for d in others})

    # ── pagination ────────────────────────────────────────────────────────

    def test_pages_concatenate_to_the_full_list(self):
        self._seed(45)
        for user in (self.admin, self.hr, self.mgr):
            full = list_corrections(user)
            client = self._api(user)
            seen, page = [], 1
            while True:
                data = client.get(reverse('hr-corrections-list'), {'page': page, 'page_size': 20}).data['data']
                self.assertEqual(data['count'], len(full))
                seen.extend(data['results'])
                if page >= data['total_pages']:
                    break
                page += 1
            self.assertEqual(seen, full, user.email)

    def test_lazy_rows_match_list_for_filters_and_out_of_range_page(self):
        self._seed(25)
        for kwargs in ({}, {'status_filter': 'pending'}, {'status_filter': 'closed'},
                       {'kind': 'late_justification', 'missing_proof': True}, {'branch': 'North'}):
            full = list_corrections(self.admin, **kwargs)
            lazy = list_corrections(self.admin, lazy=True, **kwargs)
            self.assertEqual(len(lazy), len(full))
            self.assertEqual(lazy[0:len(full)], full)
            if full:
                self.assertEqual(lazy[-1], full[-1])
                self.assertEqual(lazy[3:7], full[3:7])
        resp = self._api(self.admin).get(reverse('hr-corrections-list'), {'page': 999})
        self.assertEqual(resp.status_code, 200)
        data = resp.data['data']
        self.assertEqual(data['page'], data['total_pages'])          # Paginator.get_page: last page
        self.assertEqual(data['results'], list_corrections(self.admin)[(data['page'] - 1) * 20:])

    def test_my_corrections_pages_match_full_list(self):
        self._seed(30)
        emp = self.emps[0]
        full = list_my_corrections(emp)
        data = self._api(emp).get(reverse('attendance-corrections-my'), {'page_size': 5, 'page': 2}).data['data']
        self.assertEqual(data['count'], len(full))
        self.assertEqual(data['results'], full[5:10])

    # ── query counts ──────────────────────────────────────────────────────

    def _count(self, client, url, params=None):
        client.get(url, params or {})                    # warm-up: first-call caches
        with CaptureQueriesContext(connection) as ctx:
            resp = client.get(url, params or {})
        self.assertEqual(resp.status_code, 200)
        return _data_queries(ctx)

    def test_query_count_does_not_grow_with_requests(self):
        self._seed(20)
        clients = {u.email: self._api(u) for u in (self.admin, self.hr, self.mgr)}
        url = reverse('hr-corrections-list')
        small = {e: self._count(c, url) for e, c in clients.items()}
        self._seed(60, offset=20)
        large = {e: self._count(c, url) for e, c in clients.items()}
        self.assertEqual(large, small)
        for n in large.values():
            self.assertLessEqual(n, 15)

    def test_my_corrections_query_count_bounded(self):
        self._seed(40)
        client = self._api(self.emps[0])
        self.assertLessEqual(self._count(client, reverse('attendance-corrections-my')), 8)
