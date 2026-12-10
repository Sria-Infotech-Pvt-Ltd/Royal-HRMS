"""
Scores the AI voice planner against today's rule matcher on the golden set (apps/voice_commands/assistant_golden.json,
TEAM_CONTEXT plan Phase 2C). The evidence for moving VOICE_TOOL_PLANNER from 'shadow' to 'on'.

    python manage.py voice_assistant_eval --employee EMP001 [--file other.json]

The employee decides which tools are offered (their seat's permissions), exactly as in production. Every case is one
paid Sarvam call. Read-only: nothing is executed, proposed or stored. Output names no one (case numbers only).
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

GOLDEN = Path(__file__).resolve().parents[2] / 'assistant_golden.json'


def _rule_tool(text: str, lang: str) -> list[str]:
    from apps.voice_commands.assistant_tools import TOOLS
    from apps.voice_commands.matcher import NO_MATCH_INTENT, match_intent
    from apps.voice_commands.normalizer import normalize_transcript

    result = match_intent(normalize_transcript(text), lang=lang)
    if result.intent == NO_MATCH_INTENT:
        return []
    return [tool.name for tool in TOOLS if tool.intent == result.intent][:1]


def _args_ok(call, expected: dict) -> bool | None:
    """None when there is nothing to check; True when the validated arguments contain every expected value."""
    from apps.voice_commands.assistant_tool_args import VALIDATORS, ToolArgumentError

    if not expected or call is None or call.tool.name not in VALIDATORS:
        return None
    try:
        validated = VALIDATORS[call.tool.name](call.arguments)
    except ToolArgumentError:
        return False
    return all(str(validated.get(key, '')).lower() == str(value).lower() for key, value in expected.items())


class Command(BaseCommand):
    help = 'Read-only: planner vs rule matcher on the golden voice set (paid Sarvam calls).'

    def add_arguments(self, parser):
        parser.add_argument('--employee', required=True, help='employee_id whose seat permissions decide the tools.')
        parser.add_argument('--file', default=str(GOLDEN), help='Golden set JSON (default: assistant_golden.json).')

    def handle(self, *args, **options):
        from apps.accounts.models import User
        from apps.voice_commands import sarvam_client
        from apps.voice_commands.assistant_planner import plan

        user = User.objects.filter(employee_id=options['employee'], is_active=True).first()
        if user is None:
            raise CommandError('No active employee with that employee_id.')
        if not sarvam_client.is_configured():
            raise CommandError('SARVAM_API_KEY is not configured.')
        cases = json.loads(Path(options['file']).read_text(encoding='utf-8')).get('cases', [])
        totals = defaultdict(lambda: {'n': 0, 'rule': 0, 'planner': 0, 'args_n': 0, 'args_ok': 0, 'failed': 0})
        for number, case in enumerate(cases, start=1):
            group = totals[case.get('lang', 'en')]
            group['n'] += 1
            expected = list(case.get('expect', []))
            match_lang = 'hi' if case.get('lang') == 'hi' else 'en'
            rule_ok = _rule_tool(case['text'], match_lang) == expected[:1] and len(expected) <= 1
            result = plan(user, case['text'], match_lang)
            if result is None:
                group['failed'] += 1
                self.stdout.write(f'  case {number}: planner unavailable')
                continue
            tools = [call.tool.name for call in result.calls]
            planner_ok = tools == expected
            first_write = next((call for call in result.calls if call.tool.kind == 'write'), None)
            args_ok = _args_ok(first_write, case.get('args') or {})
            group['rule'] += rule_ok
            group['planner'] += planner_ok
            if args_ok is not None:
                group['args_n'] += 1
                group['args_ok'] += args_ok
            if not planner_ok:
                self.stdout.write(f'  case {number}: expected {expected}, planner {tools}')
        self._summary(totals)

    def _summary(self, totals):
        self.stdout.write('\n  language   cases  rule matcher  planner  arguments  planner errors')
        all_rule = all_planner = all_n = 0
        for lang, group in sorted(totals.items()):
            n = group['n']
            all_rule, all_planner, all_n = all_rule + group['rule'], all_planner + group['planner'], all_n + n
            args = f'{group["args_ok"]}/{group["args_n"]}' if group['args_n'] else '-'
            self.stdout.write(f'  {lang:<9} {n:>6}  {group["rule"]:>12}  {group["planner"]:>7}  {args:>9}  {group["failed"]:>14}')
        verdict = 'YES' if all_n and all_planner > all_rule else 'NO'
        self.stdout.write(f'\n  Planner beats the rule matcher: {verdict} ({all_planner}/{all_n} vs {all_rule}/{all_n})')
