"""
Nomination shares must add up to exactly 100%, and saving the whole Family & nomination section in one go.

One rule for the hire wizard, self-service onboarding, HR-assisted onboarding and the employee record:
  - each scheme that has nominees (EPF + EPS, Gratuity, Both) adds up to exactly 100%; a scheme with no nominee is not checked;
  - no scheme may ever go above 100%.

replace_family_and_nominees() writes both lists inside one transaction and checks the rows it actually saved, so a refused save
leaves the employee's previous nominations untouched.
"""
from __future__ import annotations

from collections.abc import Iterable

from django.db import transaction

from apps.accounts.models import EPFNominee, FamilyMember, User

FULL_SHARE = 100
SCHEME_LABELS = dict(EPFNominee.SCHEME_CHOICES)
MAX_ROWS = 30   # far more than any family; stops a request from creating rows without end


class NominationError(Exception):
    """A Family & nomination section that cannot be saved; the message is for the person filling it in."""


def share_value(raw) -> tuple[int, str | None]:
    """(whole number from 0 to 100, None) or (0, why it is not one)."""
    try:
        number = float(raw if raw not in (None, '') else 0)
    except (TypeError, ValueError):
        return 0, 'Share % must be a number.'
    if not number.is_integer():   # also refuses NaN and infinity
        return 0, 'Share % must be a whole number, for example 40.'
    if not 0 <= number <= FULL_SHARE:
        return 0, 'Share % must be between 0 and 100.'
    return int(number), None


def scheme_totals(rows: Iterable[tuple[str, int]]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for scheme, share in rows:
        totals[scheme] = totals.get(scheme, 0) + share
    return totals


def shares_problem(rows: Iterable[tuple[str, int]], *, is_partial: bool = False) -> str | None:
    """`rows` are (scheme, share). None when every scheme adds up to exactly 100%. With `is_partial` (one row saved at a time)
    only a total above 100% is a problem."""
    for scheme, total in scheme_totals(rows).items():
        label = SCHEME_LABELS.get(scheme, scheme)
        if total > FULL_SHARE:
            return f'{label} nominee shares add up to {total}%. They cannot be more than 100%: reduce them by {total - FULL_SHARE}%.'
        if total < FULL_SHARE and not is_partial:
            return f'{label} nominee shares add up to {total}%. They must add up to exactly 100%: {FULL_SHARE - total}% is still to be given.'
    return None


def saved_totals(employee: User) -> dict[str, int]:
    """{scheme: total share} of what the database holds for `employee`."""
    return scheme_totals(EPFNominee.objects.filter(employee=employee).values_list('scheme', 'share_percentage'))


def saved_shares_problem(employee: User) -> str | None:
    """The same rule on what the database holds for `employee`."""
    return shares_problem(saved_totals(employee).items())


def change_problem(before: dict[str, int], after: dict[str, int], *, is_partial: bool) -> str | None:
    """The rule for one single-row change: only the schemes it touched count, so an older total that was already wrong never blocks
    an unrelated edit, and while onboarding is still being filled in a total may always go down."""
    touched = [(scheme, total) for scheme, total in after.items()
               if total != before.get(scheme, 0) and not (is_partial and total < before.get(scheme, 0))]
    return shares_problem(touched, is_partial=is_partial)


def draft_shares_problem(draft: dict) -> str | None:
    """The same rule on a hire draft: every nominee must be a named family member, so the records created from it are complete."""
    named = {entry.get('id') for entry in draft.get('family_entries') or [] if str(entry.get('name') or '').strip()}
    rows = []
    for entry in draft.get('nominee_entries') or []:
        if entry.get('family_member') not in named:
            return 'Choose a family member for every nominee, or remove the nominee.'
        share, problem = share_value(entry.get('share_percentage'))
        if problem:
            return problem
        rows.append((entry.get('scheme') or 'epf_eps', share))
    return shares_problem(rows)


def _checked_list(raw, what: str) -> list[dict]:
    if not isinstance(raw, list) or not all(isinstance(row, dict) for row in raw):
        raise NominationError(f'{what} must be a list.')
    if len(raw) > MAX_ROWS:
        raise NominationError(f'{what}: no more than {MAX_ROWS} entries can be saved.')
    ids = [str(row['id']) for row in raw if row.get('id')]
    if len(ids) != len(set(ids)):
        raise NominationError(f'{what}: the same entry was sent twice. Reload the page and try again.')
    return raw


def _save_rows(employee: User, rows: list[dict], model, add, update) -> dict[str, object]:
    """Create or update each row and delete the ones no longer listed. Returns {id sent by the screen: record}."""
    existing = {str(pk) for pk in model.objects.filter(employee=employee).values_list('pk', flat=True)}
    kept: dict[str, object] = {}
    for order, row in enumerate(rows):
        sent_id = str(row.get('id') or '')
        record, problem = update(employee, sent_id, row) if sent_id in existing else add(employee, row)
        if problem:
            raise NominationError(problem)
        if record.order != order:
            record.order = order
            record.save(update_fields=['order', 'updated_at'])
        kept[sent_id or f'row-{order}'] = record
    model.objects.filter(employee=employee).exclude(pk__in=[record.pk for record in kept.values()]).delete()
    return kept


@transaction.atomic
def replace_family_and_nominees(employee: User, family_raw, nominees_raw) -> None:
    """Save both lists as sent. Nominees point at the family rows by the id the screen used, new ("temp-…") ids included.
    Raises NominationError, with nothing changed, when a row is invalid or the saved shares are not exactly 100%."""
    from apps.accounts.views_family_nomination import add_family_member, add_nominee, update_family_member, update_nominee

    family_rows, nominee_rows = _checked_list(family_raw, 'Family'), _checked_list(nominees_raw, 'Nominees')
    # Two saves at the same moment would each see the other's rows half-written.
    User.objects.select_for_update().filter(pk=employee.pk).first()
    members = _save_rows(employee, family_rows, FamilyMember, add_family_member, update_family_member)
    linked = []
    for row in nominee_rows:
        member = members.get(str(row.get('family_member') or ''))
        if member is None:
            raise NominationError('Choose a family member for every nominee, or remove the nominee.')
        linked.append({**row, 'family_member': str(member.pk)})
    _save_rows(employee, linked, EPFNominee, add_nominee, update_nominee)
    problem = saved_shares_problem(employee)
    if problem:
        raise NominationError(problem)
