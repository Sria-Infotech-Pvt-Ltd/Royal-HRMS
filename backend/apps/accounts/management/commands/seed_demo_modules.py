"""
Management command: seed_demo_modules

DEMO / TEST DATA ONLY — run AFTER seed_demo_workforce, on a development or demo server that no client uses. That seed
builds the people, attendance, leave and payroll; this one fills every other module for the same @example.com people
so no screen shows an empty state:

  announcements · recruitment (candidates, interview logs, referral bonuses) · assessments (quizzes + assignments)
  performance (review cycles, goals, reviews, feedback requests) · expenses · HR help desk · work-from-home requests
  pending / rejected leave requests (for the approval inboxes) · separations · employee documents · company assets
  family / education / experience / EPF nominees
  tax declarations · payslip queries · loans · weekly timesheet submissions · notifications

Only the V1 tables the screens read today are filled; the *V2Entitlement-gated engines (courses, job openings,
expense claims, ticket threads, travel, ...) are left alone.

Safe by construction:
  * needs --confirm-demo-server for anything that writes;
  * only ever attaches rows to @example.com people (candidates are @example.com too), and all outgoing email is
    swallowed for the whole run;
  * a section is skipped when the demo people already have rows of that kind, so re-running never duplicates;
  * --cleanup removes what this seed made (people, attendance, leave and payroll stay — see seed_demo_workforce).

--prepare covers two things seed_demo_workforce needs but does not create on an empty database: leave policies (without
them nobody gets a leave balance, so no leave is seeded) and the account-activation stamp (payroll only pays activated
people, and demo people never log in to get one). Full order on a fresh database:

      python manage.py seed_demo_modules   --confirm-demo-server --prepare        # leave policies + leave types
      python manage.py seed_demo_workforce --confirm-demo-server --skip-payroll   # people, attendance, leave
      python manage.py seed_demo_modules   --confirm-demo-server --prepare        # activates the onboarded demo people
      python manage.py seed_demo_workforce --confirm-demo-server                  # payroll cycles, run until paid
      python manage.py seed_demo_modules   --confirm-demo-server                  # every other module

      python manage.py seed_demo_modules   --confirm-demo-server --cleanup        # remove what this seed made
"""
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max
from django.test.utils import override_settings
from django.utils import timezone

from apps.accounts.models import (
    CompanyAsset, EducationRecord, EPFNominee, FamilyMember, Position, User, WorkExperienceRecord,
)
from apps.announcements.models import Announcement, AnnouncementReaction
from apps.assessments.models import (
    Assessment, AssessmentItem, AssessmentSection, AssessmentSettings, CandidateAssignment,
)
from apps.attendance.models import WeeklyTimesheetSubmission
from apps.branch.models import Branch
from apps.hrms.models import (
    APPROVAL_PENDING, APPROVAL_REJECTED, DURATION_FULL, REQ_PENDING, REQ_REJECTED, EmployeeDocumentSubmission, Expense,
    HRHelpRequest, LeaveBalance, LeavePolicy, LeaveRequest, SeparationRequest, SeparationRequestNumberSequence,
    WorkFromHomeRequest,
)
from apps.notifications.models import Notification
from apps.payroll.models import EmployeeLoan, EmployeePayslip, EmployeeTaxDeclaration, LoanType, PayslipQuery
from apps.performance.models import FeedbackRequest, Goal, PerformanceReview, ReviewCycle
from apps.recruitment.models import Candidate, CandidateLog, ReferralBonus

SUFFIX = '@example.com'
HR, MANAGER, PAYROLL, EMPLOYEE = 'hr@example.com', 'manager@example.com', 'payroll@example.com', 'employee@example.com'
PERSONAS = (HR, MANAGER, PAYROLL, EMPLOYEE)
LOAN_TYPES = [('SAL_ADV', 'Salary Advance', Decimal('100000'), 'none', Decimal('0'), 6),
              ('PERSONAL', 'Personal Loan', Decimal('500000'), 'simple', Decimal('8.5'), 24)]
SKIPPED = 'skipped (demo data already there)'

LEAVE_POLICIES = [  # leave_type, label, annual days, extra settings — common Indian defaults, for demo use only
    ('casual', 'Casual Leave', 12, dict(allow_probation_leave=True, allow_backdated_leave=True, maximum_backdated_days=7,
                                         maximum_consecutive_days=3)),
    ('sick', 'Sick Leave', 12, dict(allow_probation_leave=True, allow_backdated_leave=True, maximum_backdated_days=7,
                                     medical_certificate_required=True, medical_certificate_after_days=2)),
    ('earned', 'Earned Leave', 15, dict(can_carry_forward=True, max_carry_forward_days=30, minimum_notice_period=7)),
    ('bereavement', 'Bereavement Leave', 3, dict(allow_probation_leave=True, allow_backdated_leave=True,
                                                 maximum_backdated_days=7)),
    ('maternity', 'Maternity Leave', 182, dict(grant_mode='on_request', applicable_gender='female')),
    ('paternity', 'Paternity Leave', 5, dict(grant_mode='on_request', applicable_gender='male')),
]

# City → (latitude, longitude) of the office, used to place work-from-home homes nearby.
CITY_POINTS = {'Hyderabad': (17.4600, 78.3636), 'Bengaluru': (12.9716, 77.5946), 'Pune': (18.5204, 73.8567),
               'Chennai': (13.0827, 80.2707)}

MALE = ['Ramesh', 'Suresh', 'Venkat', 'Prakash', 'Mahesh', 'Srinivas', 'Rajesh', 'Anil', 'Vijay', 'Kiran', 'Ravi']
FEMALE = ['Lakshmi', 'Padma', 'Sunita', 'Kavitha', 'Radha', 'Anitha', 'Meena', 'Swathi', 'Divya', 'Priya', 'Asha']
KIDS = ['Aadhya', 'Vihaan', 'Anika', 'Reyansh', 'Myra', 'Advik', 'Saanvi', 'Ishaan']
UNIVERSITIES = ['Osmania University', 'JNTU Hyderabad', 'Anna University', 'Savitribai Phule Pune University',
                'Visvesvaraya Technological University', 'Andhra University', 'University of Mumbai']
DEGREES = [('B.Tech', 'Computer Science'), ('B.Tech', 'Electronics'), ('B.Com', 'Accounting'),
           ('B.Sc', 'Mathematics'), ('BBA', 'Human Resources'), ('B.A', 'Economics')]
MASTERS = [('MBA', 'Human Resources'), ('MBA', 'Finance'), ('M.Tech', 'Software Engineering'), ('MCA', 'Computer Applications')]
EMPLOYERS = ['Nimbus Softech Pvt Ltd', 'Brightpath Solutions', 'Vertex Analytics LLP', 'Crestline Services',
             'Orbit Infosystems', 'Bluewave Technologies']
PAST_ROLES = ['Associate', 'Analyst', 'Executive', 'Software Engineer', 'Coordinator', 'Trainee']

ANNOUNCEMENTS = [  # title, category, pinned, days ago, branch city or None, body
    ('Welcome to AIRA HRMS', 'general', True, 75, None,
     'All employee services — attendance, leave, payslips, expenses and HR help — are now in one place. '
     'Please complete your profile and upload pending documents by the end of the month.'),
    ('Updated leave policy for FY 2026-27', 'policy', True, 60, None,
     'Casual and sick leave stay at 12 days each; earned leave is 15 days with up to 30 days carry-forward. '
     'Earned leave needs 7 days notice. The full policy is under Policies & Documents.'),
    ('Diwali celebrations — decoration contest', 'event', False, 40, None,
     'Teams can register for the office decoration contest until Friday. Sweets distribution at 4 PM in every office.'),
    ('November salary credit timeline', 'payroll', False, 8, None,
     'Payslips for the November cycle will be released on the 28th and salaries credited by the 30th. '
     'Raise any payslip query within the query window.'),
    ('Holiday calendar for 2027 published', 'holiday', False, 5, None,
     'The 2027 holiday list is now available under Holidays. Optional holidays can be picked in the leave module.'),
    ('Quarterly town hall — 12 December', 'event', False, 3, None,
     'Join the leadership team for the Q3 business update and Q&A. Livestream links will be shared on the day.'),
    ('Congratulations to our Q3 star performers', 'celebration', False, 12, None,
     'Thank you to everyone recognised in the Q3 cycle for going above and beyond. Certificates are in your inbox.'),
    ('Scheduled maintenance: HRMS downtime Saturday 10 PM', 'urgent', False, 1, None,
     'The portal will be unavailable from 10 PM to 12 AM on Saturday for an upgrade. Please clock out before 10 PM.'),
    ('Bengaluru office: new parking access cards', 'general', False, 15, 'Bengaluru',
     'Collect your new parking access card from the front desk by next Wednesday. Old cards stop working on the 15th.'),
]

CANDIDATES = [  # name, status, referred
    ('Rohan Mehta', 'pending', False), ('Sneha Kulkarni', 'pending', True), ('Farhan Sheikh', 'pending', False),
    ('Ananya Iyer', 'screening', False), ('Kunal Bhatia', 'screening', True), ('Pooja Nair', 'screening', False),
    ('Vikram Joshi', 'interview_scheduled', False), ('Ritika Sharma', 'interview_scheduled', True),
    ('Aditya Menon', 'interview_scheduled', False), ('Neha Gupta', 'interview_scheduled', False),
    ('Siddharth Rao', 'interview_done', False), ('Tanvi Desai', 'interview_done', False),
    ('Harsh Vardhan', 'interview_done', True), ('Ishita Banerjee', 'selected', True), ('Manish Tiwari', 'selected', False),
    ('Kavya Reddy', 'offer_sent', True), ('Arnav Kapoor', 'offer_sent', False), ('Divya Pillai', 'rejected', False),
    ('Yash Agarwal', 'rejected', False),
]
PIPELINE = ['pending', 'screening', 'interview_scheduled', 'interview_done', 'selected', 'offer_sent']
PIPELINE_LOGS = {
    'pending': ('info', 'Application received', 'Profile added by HR from the careers inbox.'),
    'screening': ('info', 'Moved to screening', 'Resume shortlisted; screening test assigned.'),
    'interview_scheduled': ('success', 'Interview scheduled', 'Interview invite sent to the candidate and panel.'),
    'interview_done': ('success', 'Interview completed', 'Panel feedback recorded.'),
    'selected': ('success', 'Selected', 'Approved by the hiring manager and HR.'),
    'offer_sent': ('success', 'Offer letter sent', 'Offer released; awaiting acceptance.'),
    'rejected': ('error', 'Not progressed', 'Skills did not match the role requirements at this time.'),
}

SCREENING_QUIZ = [  # section, question, a, b, c, d, correct
    ('Programming Fundamentals', 'Which data structure follows first-in, first-out (FIFO) order?',
     'Stack', 'Queue', 'Tree', 'Graph', 'b'),
    ('Programming Fundamentals', 'What is the time complexity of binary search on a sorted array?',
     'O(n)', 'O(log n)', 'O(n log n)', 'O(1)', 'b'),
    ('Programming Fundamentals', 'Which HTTP method is idempotent?', 'POST', 'PATCH', 'PUT', 'CONNECT', 'c'),
    ('Programming Fundamentals', 'In SQL, which clause filters rows after GROUP BY?',
     'WHERE', 'HAVING', 'ORDER BY', 'LIMIT', 'b'),
    ('Logical Reasoning', 'All A are B and some B are C. Which statement must be true?',
     'All A are C', 'Some A are C', 'Nothing definite about A and C', 'No B are A', 'c'),
    ('Logical Reasoning', 'What comes next: 2, 6, 12, 20, 30, ?', '40', '42', '44', '36', 'b'),
    ('Logical Reasoning', 'A train covers 120 km in 2 hours. What is its average speed?',
     '50 km/h', '60 km/h', '70 km/h', '80 km/h', 'b'),
]
ORIENTATION_QUIZ = [
    ('Company Policies', 'How many days of notice does earned leave need?', 'Same day', '2 days', '7 days', '30 days', 'c'),
    ('Company Policies', 'Where should you raise a question about your payslip?',
     'Email the CEO', 'Payslip query / HR Help Desk', 'Team chat group', 'Nowhere', 'b'),
    ('Company Policies', 'Who approves your attendance corrections first?',
     'Your reporting manager', 'Payroll team', 'IT support', 'Nobody', 'a'),
    ('Company Policies', 'What happens to your laptop when you leave the company?',
     'You keep it', 'It is returned to IT/Admin', 'It is sold', 'It goes to a colleague', 'b'),
]

GOALS = [  # title, target metric
    ('Deliver assigned project milestones on schedule', '90% or more of milestones delivered by the agreed date'),
    ('Improve the quality of work output', 'Rework / defect rate below 5%'),
    ('Complete a role-relevant certification', 'Certificate earned before the cycle ends'),
    ('Mentor a junior colleague', 'Monthly 1:1s held and documented'),
    ('Raise internal customer satisfaction', 'Average stakeholder feedback of 4/5 or higher'),
    ('Automate a recurring manual task', 'At least 4 hours a month saved'),
    ('Contribute to cross-team initiatives', 'Active contributor to 2 cross-functional projects'),
]
STRENGTHS = ['Dependable delivery and clear communication.', 'Strong ownership and attention to detail.',
             'Collaborates well and helps teammates unblock work.', 'Quick learner who adapts to new tools.']
DEVELOPMENT = ['Delegate more and plan ahead for peak periods.', 'Share progress earlier with stakeholders.',
               'Build depth in data analysis.', 'Present work more confidently in reviews.']
FEEDBACK_TOPICS = ['How did I handle the client escalation last week?', 'Feedback on my sprint demo presentation',
                   'How can I make our hand-offs smoother?', 'Was my documentation for the release clear?',
                   'Feedback on how I ran the team retrospective']

EXPENSE_ITEMS = {  # category → [(title, low, high)]
    'travel': [('Cab to client office', 450, 1800), ('Train tickets — client visit', 1200, 4500),
               ('Flight — regional team meet', 4500, 9800)],
    'meals': [('Team lunch — sprint wrap-up', 800, 3500), ('Client dinner', 2000, 6000)],
    'equipment': [('Wireless keyboard and mouse', 1500, 3500), ('USB-C docking station', 3000, 7000),
                  ('Noise-cancelling headset', 2500, 6000)],
    'other': [('Home internet reimbursement', 999, 1499), ('Certification exam fee', 5000, 15000)],
}

HELP_TOPICS = [  # topic, message, response
    ('payroll_query', 'My payslip shows a lower HRA than last month — could you check?',
     'HRA was prorated for the LOP days in the cycle; the breakdown is on the payslip.'),
    ('leave_query', 'My earned leave balance looks short after carry-forward.',
     'Carry-forward is capped at 30 days by policy; the excess lapsed on 1 January.'),
    ('attendance_query', 'I was marked absent on a day I worked from the client site.',
     'Corrected. Next time raise a regularisation so it routes to your manager automatically.'),
    ('document_request', 'Please share an employment verification letter for my bank.',
     'The letter has been issued and is in your Documents tab.'),
    ('policy_question', 'Does the internet reimbursement apply during probation?',
     'Yes, from the first full month of employment.'),
    ('asset_request', 'Requesting a second monitor for design work.', 'Approved — IT will deliver it on Monday.'),
    ('feedback_request', 'Suggestion: a shuttle from the metro station to the office.',
     'Thanks — shared with the admin team for the next facilities review.'),
    ('other', 'How do I update my emergency contact?', 'Go to Me → Personal details → Emergency contact and save.'),
]

PAYSLIP_QUERIES = [('Professional tax deducted twice this month?', 'PT was deducted once; the second line is the arrear.'),
                   ('Overtime for the last weekend is missing.', 'Overtime is paid in the next cycle after approval.'),
                   ('Why is my net pay lower than the offer letter?', 'The offer shows CTC; net pay is after PF, PT and TDS.'),
                   ('LOP marked for a day I was on approved leave.', 'Leave was approved after the cut-off; reversed as arrears.')]


def _aware(day: date, hour: int = 10, minute: int = 0) -> datetime:
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def _backdate(model, pk, when: datetime) -> None:
    """Spread created_at over the past so lists look lived-in (created_at is auto_now_add, so set it afterwards)."""
    if any(f.name == 'created_at' for f in model._meta.fields):
        model.objects.filter(pk=pk).update(created_at=when)


def _city_of(user: User) -> str:
    return next((city for city in CITY_POINTS if city.lower() in (user.branch or '').lower()), 'Hyderabad')


class Command(BaseCommand):
    help = 'Fill every other module (announcements, recruitment, performance, expenses, ...) for the demo workforce.'

    def add_arguments(self, parser):
        parser.add_argument('--confirm-demo-server', action='store_true', help='Required for anything that writes.')
        parser.add_argument('--cleanup', action='store_true', help='Remove what this seed made.')
        parser.add_argument('--prepare', action='store_true',
                            help='Only add leave policies/types and activate onboarded demo people (see the docstring).')

    def handle(self, *args, **options):
        if not options['confirm_demo_server']:
            raise CommandError('Refusing to write without --confirm-demo-server (this seeds fake demo data).')
        if options['cleanup']:
            return self._cleanup()
        if options['prepare']:
            return self._prepare()
        self._load_people()
        sections = ['announcements', 'recruitment', 'assessments', 'performance', 'expenses', 'help_desk', 'wfh',
                    'leave_requests', 'separations', 'documents', 'assets', 'family_education', 'tax',
                    'payslip_queries', 'loans', 'timesheets', 'notifications']
        with override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'), \
                mock.patch('apps.accounts.utils.send_template_email'):
            for name in sections:
                with transaction.atomic():
                    result = getattr(self, f'_seed_{name}')()
                self.stdout.write(f'  {name:<18} {result}')
        self.stdout.write(self.style.SUCCESS('Demo modules seed completed.'))

    # ── Prepare (before / between seed_demo_workforce runs) ───────────────────

    @transaction.atomic
    def _prepare(self):
        made = 0
        for code, label, days, extra in LEAVE_POLICIES:
            _, created = LeavePolicy.objects.get_or_create(leave_type=code, defaults=dict(
                leave_type_label=label, annual_days=Decimal(days), policy_note='Demo policy (seeded for testing).', **extra))
            made += created
        self.stdout.write(f'Leave policies created: {made} (of {len(LEAVE_POLICIES)}; existing ones are never changed).')
        call_command('seed_leave_types', stdout=self.stdout)
        waiting = User.objects.filter(email__iendswith=SUFFIX, onboarding_status=User.ONBOARDING_COMPLETE,
                                      account_activated_at__isnull=True)
        stamped = 0
        for user in waiting:  # demo people never log in, so stamp activation on their joining day
            joined = user.date_of_joining or timezone.localdate()
            user.account_activated_at = _aware(joined)
            user.save(update_fields=['account_activated_at', 'updated_at'])
            stamped += 1
        self.stdout.write(f'Demo people activated: {stamped} (people the workforce seed left in onboarding stay so).')
        self.stdout.write(self.style.SUCCESS('Prepare done.'))

    # ── People ────────────────────────────────────────────────────────────────

    def _load_people(self):
        self.rng = random.Random(2026)
        self.today = timezone.localdate()
        demo = User.objects.filter(email__iendswith=SUFFIX, is_active=True).exclude(employee_id='')
        self.everyone = list(demo.select_related('reporting_manager').order_by('employee_id'))
        self.people = [u for u in self.everyone if u.account_activated_at]
        if len(self.people) < 10:
            raise CommandError('No demo workforce found — run seed_demo_workforce --confirm-demo-server first.')
        by_email = {u.email: u for u in self.everyone}
        self.hr = by_email.get(HR) or self.people[0]
        self.payroll_admin = by_email.get(PAYROLL) or self.hr
        manager_ids = {u.reporting_manager_id for u in self.everyone if u.reporting_manager_id}
        self.managers = [u for u in self.people if u.pk in manager_ids] or [self.hr]
        self.staff = [u for u in self.people if u.email not in PERSONAS and u.pk not in manager_ids]
        self.branches = {b.branch_name: b for b in Branch.objects.all()}

    def _manager_of(self, user: User) -> User:
        return user.reporting_manager if user.reporting_manager_id else self.managers[0]

    def _rating(self) -> str:
        return self.rng.choices(['2', '3', '4', '5'], weights=[8, 45, 35, 12])[0]

    # ── Sections ──────────────────────────────────────────────────────────────

    def _seed_announcements(self):
        if Announcement.objects.filter(posted_by__email__iendswith=SUFFIX).exists():
            return SKIPPED
        reactions = 0
        for title, category, pinned, ago, city, body in ANNOUNCEMENTS:
            branch = next((b for name, b in self.branches.items() if city and city.lower() in name.lower()), None)
            # Published (a new announcement is a draft until published), without bell notices: the seed sends none.
            item = Announcement.objects.create(
                title=title, body=body, category=category, is_pinned=pinned, posted_by=self.hr,
                visibility='branch' if branch else 'all', target_branch=branch,
                status=Announcement.STATUS_PUBLISHED, published_by=self.hr,
                views_count=self.rng.randint(15, len(self.people)))
            posted_at = _aware(self.today - timedelta(days=ago), 9, 30)
            _backdate(Announcement, item.pk, posted_at)
            Announcement.objects.filter(pk=item.pk).update(published_at=posted_at)
            fans = self.rng.sample(self.people, self.rng.randint(5, min(25, len(self.people))))
            AnnouncementReaction.objects.bulk_create(
                [AnnouncementReaction(announcement=item, user=u) for u in fans], ignore_conflicts=True)
            reactions += len(fans)
        return f'{len(ANNOUNCEMENTS)} announcements, {reactions} reactions'

    def _seed_recruitment(self):
        if Candidate.objects.filter(email__iendswith=SUFFIX).exists():
            return SKIPPED
        titles = sorted({t for t in Position.objects.filter(is_active=True).values_list('title', flat=True)
                         if not any(w in t for w in ('Head', 'Director', 'Chief'))}) or ['Software Engineer']
        branches = list(self.branches.values())
        logs = bonuses = 0
        for number, (name, status, referred) in enumerate(CANDIDATES, start=1):
            first, last = name.split()[0], name.split()[-1]
            applied = self.today - timedelta(days=self.rng.randint(4, 45))
            interviewer = self.rng.choice(self.managers)
            mode = self.rng.choice(['in_person', 'video_call', 'phone'])
            reached = PIPELINE.index(status) if status in PIPELINE else self.rng.randint(1, 3)
            interview_day = None
            if status == 'interview_scheduled':
                interview_day = self.today + timedelta(days=self.rng.randint(1, 10))
            elif reached >= PIPELINE.index('interview_done') or status == 'rejected':
                interview_day = applied + timedelta(days=self.rng.randint(3, 10))
            candidate = Candidate.objects.create(
                name=name, email=f'{first}.{last}.candidate{SUFFIX}'.lower(), phone=f'90000{number:05d}',
                position_applied=self.rng.choice(titles), branch=self.rng.choice(branches) if branches else None,
                interview_date=interview_day, interview_time=time(self.rng.choice([10, 11, 14, 15, 16]), 0) if interview_day else None,
                interviewer=interviewer if interview_day else None, interview_mode=mode,
                meeting_link='https://meet.example.com/interview-' + str(number) if mode == 'video_call' else '',
                notes='Referred by an employee.' if referred else 'Applied via the careers page.', status=status,
                referral_by=self.rng.choice(self.staff or self.people) if referred else None,
                details_filled=status == 'offer_sent', hr_approved=status in ('selected', 'offer_sent'), added_by=self.hr)
            _backdate(Candidate, candidate.pk, _aware(applied, 11))
            steps = PIPELINE[:reached + 1] + (['rejected'] if status == 'rejected' else [])
            for step_no, step in enumerate(steps):
                kind, title, text = PIPELINE_LOGS[step]
                log = CandidateLog.objects.create(candidate=candidate, log_type=kind, title=title, description=text)
                _backdate(CandidateLog, log.pk, _aware(min(applied + timedelta(days=step_no * 3), self.today), 12))
                logs += 1
            if referred and status in ('selected', 'offer_sent'):
                approved = status == 'offer_sent'
                ReferralBonus.objects.create(
                    candidate=candidate, referrer=candidate.referral_by, bonus_amount=Decimal('25000'),
                    status='approved' if approved else 'pending', approved_by=self.hr if approved else None,
                    approved_at=timezone.now() - timedelta(days=2) if approved else None)
                bonuses += 1
        return f'{len(CANDIDATES)} candidates, {logs} pipeline log entries, {bonuses} referral bonuses'

    def _seed_assessments(self):
        if Assessment.objects.filter(created_by__email__iendswith=SUFFIX).exists():
            return SKIPPED
        if not AssessmentSettings.objects.exists():
            AssessmentSettings.objects.create()
        screening = self._make_quiz('Software Engineer Screening Test',
                                    'Fundamentals and reasoning test for engineering candidates.', SCREENING_QUIZ, 60, 30)
        orientation = self._make_quiz('New Joiner Orientation Quiz',
                                      'Short check on company policies for new employees.', ORIENTATION_QUIZ, 70, 15)
        assigned = 0
        for candidate in Candidate.objects.filter(email__iendswith=SUFFIX).exclude(status='pending'):
            done = candidate.status not in ('screening',) or self.rng.random() < 0.4
            self._assign(screening, len(SCREENING_QUIZ), done, candidate=candidate)
            assigned += 1
        joiners = [u for u in self.everyone if u.date_of_joining and (self.today - u.date_of_joining).days <= 150]
        for user in joiners:
            self._assign(orientation, len(ORIENTATION_QUIZ), self.rng.random() < 0.7, employee=user)
            assigned += 1
        return f'2 assessments ({len(SCREENING_QUIZ) + len(ORIENTATION_QUIZ)} questions), {assigned} assignments'

    def _make_quiz(self, title, description, questions, pass_pct, minutes):
        quiz = Assessment.objects.create(title=title, description=description, pass_percentage=pass_pct,
                                         max_attempts=2, time_limit_mins=minutes, created_by=self.hr)
        sections = {}
        for order, (section, question, a, b, c, d, correct) in enumerate(questions):
            if section not in sections:
                sections[section] = AssessmentSection.objects.create(assessment=quiz, title=section, order=len(sections))
            AssessmentItem.objects.create(
                assessment=quiz, section=sections[section], item_type='quiz', title=question[:80], order=order,
                question=question, option_a=a, option_b=b, option_c=c, option_d=d, correct_option=correct)
        return quiz

    def _assign(self, quiz, total, done, **who):
        started = timezone.now() - timedelta(days=self.rng.randint(2, 20))
        score = self.rng.randint(max(1, total // 2), total) if done else 0
        CandidateAssignment.objects.create(
            assessment=quiz, assigned_by=self.hr, status='complete' if done else 'pending', score=score,
            max_score=total if done else 0, started_at=started if done else None,
            completed_at=started + timedelta(minutes=self.rng.randint(8, 25)) if done else None,
            deadline=None if done else timezone.now() + timedelta(days=self.rng.randint(2, 7)), **who)

    def _seed_performance(self):
        if ReviewCycle.objects.filter(created_by__email__iendswith=SUFFIX).exists():
            return SKIPPED
        closed = ReviewCycle.objects.create(
            name='H1 FY2026-27 (Apr–Sep 2026)', period_start=date(2026, 4, 1), period_end=date(2026, 9, 30),
            self_review_due=date(2026, 10, 10), manager_review_due=date(2026, 10, 20), status='closed', created_by=self.hr)
        active = ReviewCycle.objects.create(
            name='H2 FY2026-27 (Oct 2026–Mar 2027)', period_start=date(2026, 10, 1), period_end=date(2027, 3, 31),
            self_review_due=date(2027, 4, 10), manager_review_due=date(2027, 4, 20), status='active', created_by=self.hr)
        goals = reviews = 0
        for user in self.people:
            manager = self._manager_of(user)
            if user.date_of_joining and user.date_of_joining <= closed.period_start:
                goals += self._goals(user, closed, [60, 40], finished=True)
                rating, manager_rating = self._rating(), self._rating()
                acknowledged = self.rng.random() < 0.85
                PerformanceReview.objects.create(
                    employee=user, cycle=closed, manager=manager, metric_reference='Goals and milestones for H1.',
                    what_changed='Took ownership of key deliverables and improved turnaround times.',
                    key_strengths=self.rng.choice(STRENGTHS), development_areas=self.rng.choice(DEVELOPMENT),
                    support_needed='Time for a certification course.', next_cycle_goal='Lead a small initiative.',
                    self_rating=rating, self_submitted_at=_aware(date(2026, 10, 6)),
                    manager_rating=manager_rating, manager_notes='Solid half-year; keep the momentum.',
                    manager_submitted_at=_aware(date(2026, 10, 16)), manager_development_plan=self.rng.choice(DEVELOPMENT),
                    hr_calibrated_at=_aware(date(2026, 10, 24)), final_rating=manager_rating,
                    published_at=_aware(date(2026, 10, 28)),
                    acknowledged_at=_aware(date(2026, 11, 2)) if acknowledged else None,
                    status='completed' if acknowledged else 'published')
                reviews += 1
            goals += self._goals(user, active, [40, 30, 30], finished=False)
            stage = self.rng.choices(['not_started', 'self_review', 'hr_calibration'], weights=[60, 25, 15])[0]
            in_progress = stage != 'not_started'
            PerformanceReview.objects.create(
                employee=user, cycle=active, manager=manager, status=stage,
                what_changed='Working on this cycle\'s goals.' if in_progress else '',
                self_rating=self._rating() if in_progress else '',
                self_submitted_at=timezone.now() - timedelta(days=3) if in_progress else None,
                manager_rating=self._rating() if stage == 'hr_calibration' else '',
                manager_submitted_at=timezone.now() - timedelta(days=1) if stage == 'hr_calibration' else None)
            reviews += 1
        feedback = 0
        for _ in range(40):
            requester, recipient = self.rng.sample(self.people, 2)
            state = self.rng.choices(['provided', 'pending', 'declined'], weights=[50, 40, 10])[0]
            FeedbackRequest.objects.create(
                requester=requester, recipient=recipient, topic=self.rng.choice(FEEDBACK_TOPICS), status=state,
                response='Clear and well structured — next time share the agenda a day earlier.' if state == 'provided' else '',
                responded_at=timezone.now() - timedelta(days=self.rng.randint(1, 20)) if state != 'pending' else None)
            feedback += 1
        return f'2 review cycles, {goals} goals, {reviews} reviews, {feedback} feedback requests'

    def _goals(self, user, cycle, weights, finished) -> int:
        for (title, metric), weight in zip(self.rng.sample(GOALS, len(weights)), weights):
            status = 'completed' if finished else self.rng.choices(['on_track', 'at_risk', 'completed'], [70, 15, 15])[0]
            Goal.objects.create(
                employee=user, cycle=cycle, title=title, description=f'{title} during {cycle.name}.',
                target_metric=metric, due_date=cycle.period_end, status=status, weight_percent=weight,
                self_rating=self._rating() if finished else '', created_by=user)
        return len(weights)

    def _seed_expenses(self):
        if Expense.objects.filter(employee__email__iendswith=SUFFIX).exists():
            return SKIPPED
        number = (Expense.objects.aggregate(m=Max('expense_number'))['m'] or 0) + 1
        made = 0
        for user in self.rng.sample(self.people, min(45, len(self.people))):
            branch = self.branches.get(user.branch)
            for _ in range(self.rng.randint(1, 3)):
                category = self.rng.choice(list(EXPENSE_ITEMS))
                title, low, high = self.rng.choice(EXPENSE_ITEMS[category])
                ago = self.rng.randint(2, 120)
                status = ('pending' if ago < 10 else
                          self.rng.choices(['approved', 'pending', 'rejected'], weights=[70, 15, 15])[0])
                expense = Expense.objects.create(
                    expense_number=number, employee=user, branch=branch, title=title, category=category,
                    amount=Decimal(self.rng.randrange(low, high, 50)), expense_date=self.today - timedelta(days=ago),
                    description=f'{title}. Receipt attached in the original claim.', status=status)
                _backdate(Expense, expense.pk, _aware(self.today - timedelta(days=max(ago - 1, 0)), 18))
                number += 1
                made += 1
        return f'{made} expenses'

    def _seed_help_desk(self):
        if HRHelpRequest.objects.filter(submitted_by__email__iendswith=SUFFIX).exists():
            return SKIPPED
        number = (HRHelpRequest.objects.aggregate(m=Max('request_number'))['m'] or 0) + 1
        for offset in range(30):
            topic, message, answer = self.rng.choice(HELP_TOPICS)
            status = self.rng.choices(['open', 'in_progress', 'resolved'], weights=[30, 25, 45])[0]
            ago = self.rng.randint(0, 60)
            request = HRHelpRequest.objects.create(
                request_number=number + offset, submitted_by=self.rng.choice(self.people), topic=topic,
                priority=self.rng.choices(['low', 'normal', 'high'], weights=[25, 55, 20])[0], message=message,
                status=status, assigned_to=self.hr if status != 'open' else None,
                response=answer if status == 'resolved' else '',
                resolved_at=_aware(self.today - timedelta(days=max(ago - 2, 0)), 16) if status == 'resolved' else None)
            _backdate(HRHelpRequest, request.pk, _aware(self.today - timedelta(days=ago), 10))
        return '30 help-desk requests'

    def _seed_wfh(self):
        if WorkFromHomeRequest.objects.filter(employee__email__iendswith=SUFFIX).exists():
            return SKIPPED
        plan = ['approved'] * 10 + ['pending'] * 6 + ['rejected'] * 2 + ['cancelled'] * 2
        for state, user in zip(plan, self.rng.sample(self.staff or self.people, len(plan))):
            lat, lng = CITY_POINTS[_city_of(user)]
            start = (self.today + timedelta(days=self.rng.randint(2, 14)) if state == 'pending'
                     else self.today - timedelta(days=self.rng.randint(5, 60)))
            manager = self._manager_of(user)
            decided = state in ('approved', 'rejected')
            WorkFromHomeRequest.objects.create(
                employee=user, start_date=start, end_date=start + timedelta(days=self.rng.randint(0, 2)),
                reason=self.rng.choice(['Plumber visit at home', 'Recovering from a minor illness', 'Family function',
                                        'Internet installation at home', 'Focus time for a release']),
                location_label=f'Home — {_city_of(user)}',
                latitude=Decimal(str(round(lat + self.rng.uniform(-0.05, 0.05), 6))),
                longitude=Decimal(str(round(lng + self.rng.uniform(-0.05, 0.05), 6))),
                status=state, l1_approver=manager, l1_status=state if decided else 'pending',
                l1_remarks='Approved.' if state == 'approved' else ('Team deadline that week.' if state == 'rejected' else ''),
                l1_actioned_at=_aware(start - timedelta(days=1), 17) if decided else None)
        return f'{len(plan)} work-from-home requests'

    def _seed_leave_requests(self):
        """seed_demo_workforce only writes approved, past leave; add upcoming pending ones (and a couple of rejected ones)
        so the approval inboxes have work in them. Pending requests only go to people whose balance covers them."""
        if LeaveRequest.objects.filter(employee__email__iendswith=SUFFIX, status__in=[REQ_PENDING, REQ_REJECTED]).exists():
            return SKIPPED
        upcoming = [self.today + timedelta(days=n) for n in range(3, 30)]
        working = [d for d in upcoming if d.weekday() < 5]
        team = [u for u in self.staff if u.reporting_manager and u.reporting_manager.email == MANAGER]
        others = [u for u in self.staff if u not in team]
        picks = self.rng.sample(team, min(4, len(team))) + self.rng.sample(others, min(6, len(others)))
        made = {'pending': 0, 'rejected': 0}
        for index, user in enumerate(picks):
            rejected = index in (1, len(picks) - 1)
            leave_type = self.rng.choice(['casual', 'sick', 'earned'])
            days = 1 if leave_type != 'earned' else self.rng.randint(2, 3)
            if rejected:
                start = self.today - timedelta(days=self.rng.randint(10, 40))
                while start.weekday() >= 5:
                    start -= timedelta(days=1)
            else:
                balance = LeaveBalance.objects.filter(employee=user, leave_type=leave_type, year=self.today.year).first()
                if balance is None or balance.total_days + balance.carried_forward - balance.used_days < days:
                    continue
                start = self.rng.choice(working[:-3])
            end = start + timedelta(days=days - 1)
            while end.weekday() >= 5:
                end += timedelta(days=1)
            LeaveRequest.objects.create(
                employee=user, leave_type=leave_type, duration=DURATION_FULL, start_date=start, end_date=end,
                total_days=Decimal(days), reason={'casual': 'Family function', 'sick': 'Doctor appointment',
                                                  'earned': 'Planned vacation'}[leave_type],
                status=REQ_REJECTED if rejected else REQ_PENDING, l1_approver=self._manager_of(user),
                l1_status=APPROVAL_REJECTED if rejected else APPROVAL_PENDING,
                l1_remarks='Release week — please pick other dates.' if rejected else '')
            made['rejected' if rejected else 'pending'] += 1
        return f'{made["pending"]} pending (upcoming) and {made["rejected"]} rejected leave requests'

    def _seed_separations(self):
        if SeparationRequest.objects.filter(employee__email__iendswith=SUFFIX).exists():
            return SKIPPED
        plan = [('resignation', 'better_career_opportunity', 'pending'), ('resignation', 'higher_education', 'pending'),
                ('resignation', 'relocation', 'pending'), ('resignation', 'personal_reason', 'cancelled')]
        for (kind, reason, state), user in zip(plan, self.rng.sample(self.staff or self.people, len(plan))):
            asked = self.today - timedelta(days=self.rng.randint(3, 20))
            SeparationRequest.objects.create(
                request_number=SeparationRequestNumberSequence.next_number(), employee=user, separation_type=kind,
                reason=reason, request_date=asked, proposed_last_working_day=asked + timedelta(days=30),
                notice_period_days=30, comments='Thank you for the opportunity; happy to support the handover.',
                status=state, created_by=user)
        return f'{len(plan)} separation requests (pending / cancelled)'

    def _seed_documents(self):
        if EmployeeDocumentSubmission.objects.filter(employee__email__iendswith=SUFFIX).exists():
            return SKIPPED
        made = 0
        for user in self.everyone:
            onboarded = user.account_activated_at is not None
            rows = [('identity', 'Aadhaar_card.pdf'), ('identity', 'PAN_card.pdf'), ('education', 'Degree_certificate.pdf')]
            if self.rng.random() < 0.6:
                rows.append(('employment', 'Relieving_letter_previous_employer.pdf'))
            if self.rng.random() < 0.4:
                rows.append(('tax_proof', 'Rent_receipts_FY2026-27.pdf'))
            for category, file_name in rows:
                status = ('pending' if not onboarded or category == 'tax_proof' else
                          self.rng.choices(['verified', 'pending', 'rejected'], weights=[80, 15, 5])[0])
                reviewed = status != 'pending'
                EmployeeDocumentSubmission.objects.create(
                    employee=user, category=category, file_name=file_name, status=status,
                    reviewed_at=timezone.now() - timedelta(days=self.rng.randint(5, 60)) if reviewed else None,
                    reviewed_by=self.hr if reviewed else None)
                made += 1
        return f'{made} document submissions'

    def _seed_assets(self):
        if CompanyAsset.objects.filter(employee__email__iendswith=SUFFIX).exists():
            return SKIPPED
        counters, made = {}, 0
        for user in self.everyone:
            kinds = ['laptop', 'access_card']
            if self.rng.random() < 0.5:
                kinds.append('headset')
            if self.rng.random() < 0.3:
                kinds.append('monitor')
            if user in self.managers:
                kinds += ['mobile_phone', 'sim_card']
            for order, kind in enumerate(kinds):
                counters[kind] = counters.get(kind, 0) + 1
                CompanyAsset.objects.create(
                    employee=user, asset_type=kind, tag_number=f'{kind[:3].upper()}-{counters[kind]:04d}',
                    condition=self.rng.choices(['new', 'good', 'refurbished'], weights=[40, 50, 10])[0],
                    issued_at=user.date_of_joining or self.today, order=order)
                made += 1
        return f'{made} company assets'

    def _seed_family_education(self):
        if FamilyMember.objects.filter(employee__email__iendswith=SUFFIX).exists():
            return SKIPPED
        family = education = experience = nominees = 0
        for user in self.everyone:
            last = user.full_name.split()[-1]
            gender = (getattr(getattr(user, 'profile', None), 'gender', '') or '').lower()
            members = [('father', self.rng.choice(MALE), 'male', 1955), ('mother', self.rng.choice(FEMALE), 'female', 1960)]
            married = self.rng.random() < 0.5
            if married:
                members.append(('spouse', self.rng.choice(MALE if gender == 'female' else FEMALE),
                                'male' if gender == 'female' else 'female', 1990))
                if self.rng.random() < 0.5:
                    members.append(('child', self.rng.choice(KIDS), self.rng.choice(['male', 'female']), 2018))
            saved = {}
            for order, (relation, first, sex, year) in enumerate(members):
                saved[relation] = FamilyMember.objects.create(
                    employee=user, name=f'{first} {last}', first_name=first, last_name=last, relationship=relation,
                    gender=sex, date_of_birth=date(year + self.rng.randint(0, 8), self.rng.randint(1, 12), self.rng.randint(1, 28)),
                    is_dependent=relation in ('spouse', 'child'), order=order)
                family += 1
            EPFNominee.objects.create(employee=user, family_member=saved.get('spouse') or saved['mother'],
                                      scheme='both', share_percentage=100)
            nominees += 1
            graduated = self.rng.randint(2010, 2023)
            degree, subject = self.rng.choice(DEGREES)
            has_masters = self.rng.random() < 0.3
            records = [('intermediate', 'Board of Intermediate Education', 'MPC', graduated - 4),
                       ('bachelors', self.rng.choice(UNIVERSITIES), f'{degree} — {subject}', graduated)]
            if has_masters:
                masters, field = self.rng.choice(MASTERS)
                records.append(('masters', self.rng.choice(UNIVERSITIES), f'{masters} — {field}', graduated + 2))
            for order, (level, school, specialization, year) in enumerate(records):
                EducationRecord.objects.create(
                    employee=user, level=level, institution=school, specialization=specialization,
                    start_date=date(year - (2 if level != 'bachelors' else 4), 6, 1), end_date=date(year, 5, 31),
                    score_type='percentage', score_value=Decimal(self.rng.randint(62, 92)), score_scale=Decimal(100),
                    percentage=str(self.rng.randint(62, 92)), is_highest=order == len(records) - 1, order=order)
                education += 1
            joined = user.date_of_joining or self.today
            career_start = date(graduated + (2 if has_masters else 0), 7, 1)
            if self.rng.random() < 0.6 and (joined - career_start).days > 400:
                end = joined - timedelta(days=self.rng.randint(15, 60))
                WorkExperienceRecord.objects.create(
                    employee=user, employer_name=self.rng.choice(EMPLOYERS), designation=self.rng.choice(PAST_ROLES),
                    employment_type='full_time', start_date=career_start, end_date=end,
                    responsibilities='Delivered assigned work and supported the team lead.',
                    reason_for_leaving='Career growth.', order=0)
                experience += 1
        return f'{family} family members, {nominees} EPF nominees, {education} education, {experience} experience'

    def _seed_tax(self):
        if EmployeeTaxDeclaration.objects.filter(employee__email__iendswith=SUFFIX).exists():
            return SKIPPED
        fy_start = self.today.year if self.today.month >= 4 else self.today.year - 1
        for user in self.people:
            old = self.rng.random() < 0.4
            declared = ({'80C': self.rng.randrange(50000, 150001, 5000), '80D': self.rng.randrange(15000, 25001, 1000),
                         'HRA': self.rng.randrange(96000, 240001, 12000)} if old else {})
            if old and self.rng.random() < 0.3:
                declared['80CCD1B'] = 50000
            status = self.rng.choices(['approved', 'submitted', 'draft'], weights=[40, 35, 25])[0]
            EmployeeTaxDeclaration.objects.create(
                employee=user, financial_year_start=fy_start, tax_regime='old' if old else 'new',
                declared_investments=declared, status=status,
                submitted_at=timezone.now() - timedelta(days=self.rng.randint(20, 90)) if status != 'draft' else None,
                approved_at=timezone.now() - timedelta(days=self.rng.randint(1, 19)) if status == 'approved' else None,
                approved_by=self.payroll_admin if status == 'approved' else None)
        return f'{len(self.people)} tax declarations (FY{fy_start}-{str(fy_start + 1)[2:]})'

    def _seed_payslip_queries(self):
        if PayslipQuery.objects.filter(raised_by__email__iendswith=SUFFIX).exists():
            return SKIPPED
        payslips = list(EmployeePayslip.objects.filter(employee__email__iendswith=SUFFIX).select_related('employee'))
        if not payslips:
            return 'skipped (no demo payslips yet — run seed_demo_workforce with payroll first)'
        picked = self.rng.sample(payslips, min(10, len(payslips)))
        for payslip in picked:
            question, answer = self.rng.choice(PAYSLIP_QUERIES)
            resolved = self.rng.random() < 0.6
            PayslipQuery.objects.create(
                payslip=payslip, raised_by=payslip.employee, description=question,
                status='resolved' if resolved else 'open', resolved_by=self.payroll_admin if resolved else None,
                resolution_note=answer if resolved else '')
        return f'{len(picked)} payslip queries'

    def _seed_loans(self):
        if EmployeeLoan.objects.filter(employee__email__iendswith=SUFFIX).exists():
            return SKIPPED
        types = {}
        for code, name, ceiling, interest, rate, tenure in LOAN_TYPES:
            types[code], _ = LoanType.objects.get_or_create(code=code, defaults=dict(
                name=name, max_amount=ceiling, interest_type=interest, interest_rate=rate, max_tenure_months=tenure))
        plan = [('SAL_ADV', 30000, 6), ('SAL_ADV', 50000, 6), ('PERSONAL', 150000, 12), ('PERSONAL', 200000, 24),
                ('PERSONAL', 100000, 12), ('SAL_ADV', 25000, 6)]
        for index, ((code, principal, tenure), user) in enumerate(zip(plan, self.rng.sample(self.people, len(plan)))):
            months = self.rng.randint(1, tenure - 1) if index else tenure  # the first one is fully repaid
            outstanding = Decimal(principal) * Decimal(tenure - months) / Decimal(tenure)
            EmployeeLoan.objects.create(
                employee=user, loan_type=types[code], principal_amount=Decimal(principal), tenure_months=tenure,
                disbursement_date=self.today - timedelta(days=30 * months), outstanding_balance=outstanding.quantize(Decimal('1')),
                status='closed' if outstanding == 0 else 'active', approved_by=self.payroll_admin)
        return f'{len(LOAN_TYPES)} loan types, {len(plan)} employee loans'

    def _seed_timesheets(self):
        if WeeklyTimesheetSubmission.objects.filter(employee__email__iendswith=SUFFIX).exists():
            return SKIPPED
        this_monday = self.today - timedelta(days=self.today.weekday())
        weeks = [this_monday - timedelta(weeks=n) for n in range(1, 7)]
        rows = [WeeklyTimesheetSubmission(employee=user, week_start=week)
                for user in self.rng.sample(self.people, min(50, len(self.people)))
                for week in weeks if self.rng.random() < 0.85 and (user.date_of_joining or week) <= week]
        WeeklyTimesheetSubmission.objects.bulk_create(rows, ignore_conflicts=True)
        return f'{len(rows)} weekly timesheet submissions'

    def _seed_notifications(self):
        by_email = {u.email: u for u in self.everyone}
        plan = {  # persona → [(type, module, title, message, for_approver, days ago)]
            EMPLOYEE: [('leave_manager_approved', 'leave', 'Leave approved', 'Your casual leave request was approved.', False, 2),
                       ('announcement', 'announcement', 'New announcement', 'November salary credit timeline.', False, 8),
                       ('holiday', 'holiday', 'Upcoming holiday', 'Christmas on 25 December is a company holiday.', False, 1),
                       ('expense_status', 'expense', 'Expense approved', 'Your team lunch expense was approved.', False, 5),
                       ('timesheet_reminder', 'timesheet', 'Timesheet reminder', 'Submit last week\'s timesheet.', False, 0)],
            MANAGER: [('leave_applied', 'leave', 'Leave request to review', 'A team member applied for 2 days of sick leave.', True, 1),
                      ('regularization', 'regularization', 'Regularisation to review', 'A missed clock-out needs your approval.', True, 2),
                      ('timesheet_submitted', 'timesheet', 'Timesheet submitted', 'A weekly timesheet is waiting for review.', True, 3),
                      ('expense_submitted', 'expense', 'Expense to review', 'A cab expense was submitted by your team.', True, 4)],
            HR: [('separation_submitted', 'separation', 'New resignation', 'A resignation request was submitted.', True, 3),
                 ('hr_help_request', 'system', 'New HR help request', 'A payroll query was raised in the help desk.', True, 1),
                 ('document_uploaded', 'documents', 'Document uploaded', 'A degree certificate is waiting for verification.', True, 2),
                 ('employee_confirmed', 'confirmation', 'Probation confirmed', 'An employee completed probation.', False, 6)],
            PAYROLL: [('salary_updated', 'payroll', 'Payroll cycle ready', 'Attendance is approved; the cycle can be processed.', True, 4),
                      ('announcement', 'announcement', 'New announcement', 'Scheduled maintenance on Saturday 10 PM.', False, 1)],
        }
        first_title = plan[EMPLOYEE][0][2]
        if Notification.objects.filter(user__email=EMPLOYEE, title=first_title, created_by=self.hr).exists():
            return SKIPPED
        made = 0
        for email, rows in plan.items():
            user = by_email.get(email)
            if user is None:
                continue
            for kind, module, title, message, approver, ago in rows:
                note = Notification.objects.create(
                    user=user, title=title, message=message, notification_type=kind, module=module,
                    is_for_approver=approver, is_read=ago > 3, created_by=self.hr)
                _backdate(Notification, note.pk, timezone.now() - timedelta(days=ago, hours=self.rng.randint(1, 8)))
                made += 1
        return f'{made} notifications for the persona logins'

    # ── Cleanup ───────────────────────────────────────────────────────────────

    def _cleanup(self):
        demo = {'employee__email__iendswith': SUFFIX}
        with transaction.atomic():
            counts = {
                'notifications': Notification.objects.filter(user__email__iendswith=SUFFIX,
                                                             created_by__email=HR).delete()[0],
                'payslip queries': PayslipQuery.objects.filter(raised_by__email__iendswith=SUFFIX).delete()[0],
                'loans': EmployeeLoan.objects.filter(**demo).delete()[0],
                'timesheets': WeeklyTimesheetSubmission.objects.filter(**demo).delete()[0],
                'tax declarations': EmployeeTaxDeclaration.objects.filter(**demo).delete()[0],
                'EPF nominees': EPFNominee.objects.filter(**demo).delete()[0],
                'family': FamilyMember.objects.filter(**demo).delete()[0],
                'education': EducationRecord.objects.filter(**demo).delete()[0],
                'experience': WorkExperienceRecord.objects.filter(**demo).delete()[0],
                'assets': CompanyAsset.objects.filter(**demo).delete()[0],
                'documents': EmployeeDocumentSubmission.objects.filter(**demo).delete()[0],
                'separations': SeparationRequest.objects.filter(**demo).delete()[0],
                'wfh': WorkFromHomeRequest.objects.filter(**demo).delete()[0],
                # seed_demo_workforce only writes approved leave, so pending / rejected demo leave is this seed's.
                'leave requests': LeaveRequest.objects.filter(**demo, status__in=[REQ_PENDING, REQ_REJECTED]).delete()[0],
                'help desk': HRHelpRequest.objects.filter(submitted_by__email__iendswith=SUFFIX).delete()[0],
                'expenses': Expense.objects.filter(**demo).delete()[0],
                'feedback': FeedbackRequest.objects.filter(requester__email__iendswith=SUFFIX).delete()[0],
                'review cycles': ReviewCycle.objects.filter(created_by__email__iendswith=SUFFIX).delete()[0],
                'assessments': Assessment.objects.filter(created_by__email__iendswith=SUFFIX).delete()[0],
                'candidates': Candidate.objects.filter(email__iendswith=SUFFIX).delete()[0],
                'announcements': Announcement.objects.filter(posted_by__email__iendswith=SUFFIX).delete()[0],
            }
            LoanType.objects.filter(code__in=[c[0] for c in LOAN_TYPES], employeeloan__isnull=True).delete()
        for name, count in counts.items():
            self.stdout.write(f'  {name:<18} {count} row(s) deleted')
        self.stdout.write(self.style.SUCCESS('Demo modules cleanup done.'))
