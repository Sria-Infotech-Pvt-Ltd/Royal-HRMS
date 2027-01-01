"""The grade structure of the company and the list of designations.

A job template stands for one grade and nothing else: choosing one fills the grade of a position. What people are called comes
from the title of their position (services_placement.seat_title), never from the job template.
"""
from __future__ import annotations

from apps.accounts.models import Position, User

# Level A has three grades, B and C two, D one. The screens list the same ones in frontend/lib/jobGrades.ts.
GRADES = ('A1', 'A2', 'A3', 'B1', 'B2', 'C1', 'C2', 'D1')


def is_grade(value: str) -> bool:
    return value in GRADES


def designations() -> list[str]:
    """Every designation in use: the titles of active positions, and what people who work here are called today."""
    titles = Position.objects.filter(is_active=True).values_list('title', flat=True)
    held = User.objects.filter(is_active=True, login_disabled=False).exclude(employee_id='').values_list('designation', flat=True)
    return sorted({name.strip() for name in (*titles, *held) if name.strip()}, key=str.casefold)
