"""For voice tests that run WITHOUT a database (SimpleTestCase).

The AI assistant and live-speech switches live in the database (assistant_switches.py) and are read on every voice
command. Tests without a database start a patch from assistant_switches_off() in setUpModule (and stop it in
tearDownModule) so the switches read as "off" - the default, and the behaviour these flows were written for.
The switches themselves are tested against a real database in test_assistant_switches.py.
"""
from unittest.mock import patch


def assistant_switches_off():
    """A patch (not started) that makes the stored switches read as off without touching the database."""
    return patch(
        'apps.voice_commands.assistant_switches.stored',
        return_value={'assistant_mode': 'off', 'streaming': False},
    )
