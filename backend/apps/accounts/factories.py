"""Shared test-fixture helpers for creating access profiles/permissions/users.

Not a Django app module used at runtime — imported only by test modules
across apps (accounts, payroll, recruitment, attendance, ...).

Access follows the ORG CHART, not a Role: `make_role()` returns an `AccessProfile` (a plain description of the
access a seat should carry) and `make_user(..., role=profile)` places the new user in a seat that carries it. A
profile with no permissions and no scope flags (a plain employee) needs no seat — every employee already gets the
company baseline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from apps.accounts.models import OrgUnit, Permission, Placement, Position, PositionPermission, User

ACCESS_UNIT_NAME = 'Access Test Unit'
SEAT_FLAGS = ('can_manage_team', 'can_manage_branch', 'exclude_from_payroll', 'exclude_from_headcount')


@dataclass(eq=False)
class AccessProfile:
    """What access a test user's seat should carry. Mutate before calling make_user()."""
    name: str
    display_name: str
    permission_codenames: list[str] = field(default_factory=list)
    can_manage_team: bool = False
    can_manage_branch: bool = False
    exclude_from_payroll: bool = False
    exclude_from_headcount: bool = False

    def save(self) -> None:  # tests written for Role call .save() after tweaking flags — nothing to persist here
        return None

    @property
    def has_access(self) -> bool:
        return bool(self.permission_codenames) or any(getattr(self, flag) for flag in SEAT_FLAGS)


def make_role(
    name: str, display_name: str | None = None, permission_codenames=None,
    can_manage_team: bool = False, **flags,
) -> AccessProfile:
    return AccessProfile(
        name=name, display_name=display_name or name.replace('_', ' ').title(),
        permission_codenames=list(permission_codenames or []), can_manage_team=can_manage_team,
        **{flag: value for flag, value in flags.items() if flag in SEAT_FLAGS},
    )


def make_permission(codename: str) -> Permission:
    module, _, action = codename.partition('.')
    return Permission.objects.get_or_create(codename=codename, defaults={'module': module, 'action': action})[0]


def place_in_seat(user: User, profile: AccessProfile) -> Position:
    """Create a seat carrying `profile`'s access and place `user` in it from the start of time."""
    unit, _ = OrgUnit.objects.get_or_create(name=ACCESS_UNIT_NAME)
    seat = Position.objects.create(
        org_unit=unit, title=profile.display_name, grade='L1',
        **{flag: getattr(profile, flag) for flag in SEAT_FLAGS},
    )
    for codename in profile.permission_codenames:
        PositionPermission.objects.get_or_create(position=seat, permission=make_permission(codename))
    Placement.objects.create(position=seat, employee=user, effective_from=date(2000, 1, 1))
    return seat


# Users in tests belong to one shared branch unless a test names another: branch scoping is default-deny, so a user without
# a branch can no longer reach other people's records (ACC-001).
TEST_BRANCH_NAME = 'Test Branch'


def make_user(email: str, role: AccessProfile | None = None, password: str = 'TestPass123!', **extra) -> User:
    full_name = extra.pop('full_name', 'Test User')
    # Test fixtures predate account_activated_at (added for the Onboarding-
    # vs-Active distinction) and overwhelmingly mean "an ordinary, already-
    # usable test user" — default to already-activated so existing tests
    # that don't care about onboarding/activation keep their old behavior.
    # A test that specifically wants an unactivated user passes its own
    # account_activated_at (including None) to opt out.
    from django.utils import timezone
    extra.setdefault('account_activated_at', timezone.now())
    # Likewise an ordinary employee has a joining date in the past. A blank one means "Unknown (Date Missing)" and a future one
    # "Pre-Joining": neither may punch, request leave/WFH/expenses or be eligible for attendance or payroll (see
    # services_lifecycle_status), so a test that wants one of those states passes its own date_of_joining (None included).
    extra.setdefault('date_of_joining', date(2020, 1, 1))
    user = User.objects.create_user(email=email, password=password, full_name=full_name, **extra)
    if role is not None and role.has_access:
        place_in_seat(user, role)
    return user


def verify_required_documents(user) -> None:
    """Give `user` a Verified document of every required, visible type, so the onboarding-approval document check
    (HRM-08) passes. Rows point at a placeholder path: nothing is uploaded to the file store."""
    from apps.accounts.models import EmployeeDocument
    from core.cache_service import DocumentTypeConfigCacheService
    for config in DocumentTypeConfigCacheService.get_all():
        if config.visible and config.required:
            EmployeeDocument.objects.update_or_create(
                user=user, document_type=config.type_key,
                defaults={'file': f'tests/{config.type_key}.pdf', 'file_name': f'{config.type_key}.pdf', 'file_size': 1,
                          'verification_status': EmployeeDocument.VERIFICATION_VERIFIED},
            )


def move_to_position(employee: User, position: Position, *, effective_from: date) -> Placement:
    """Move somebody who already holds a position the only way the product allows: with an approved position change request.
    For tests about what happens AFTER a move; the workflow itself is tested in tests_position_change*.py."""
    from uuid import uuid4

    from django.utils import timezone

    from apps.accounts.models import PositionChangeRequest
    from apps.accounts.services_placement import assign_position

    reference = uuid4().hex[:8]
    approver = make_user(f'approver-{reference}@test.com')
    change = PositionChangeRequest.objects.create(
        request_number=f'PCR-TEST-{reference}', employee=employee, new_position=position, new_position_title=position.title,
        change_type=PositionChangeRequest.TYPE_INTERNAL_TRANSFER, effective_date=effective_from, reason='Test move',
        status=PositionChangeRequest.STATUS_APPROVED, requested_by=approver, submitted_at=timezone.now(),
        decided_by=approver, decided_at=timezone.now(),
    )
    placement = assign_position(employee, position, effective_from=effective_from, position_change=change)
    change.applied_at = timezone.now()
    change.save(update_fields=['applied_at', 'updated_at'])
    return placement
