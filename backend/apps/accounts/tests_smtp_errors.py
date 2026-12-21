"""
SMTP failure messages for Settings -> SMTP test and Email Logs resend, and the Gmail username rule. Database-free.

The case that started this (15 Dec 2026): Gmail cut the connection at sign-in for a real account ("Connection unexpectedly
closed"), and the screen only said "Failed to send test email"; a bare username was answered with 535.
"""
from __future__ import annotations

import smtplib
import socket

from django.test import SimpleTestCase

from apps.accounts.serializers import SMTPTestSerializer
from apps.accounts.services_smtp_errors import (
    GMAIL_USERNAME_REQUIRED, describe_smtp_error, gmail_username_problem,
)

_TEST_FORM = {
    'host': 'smtp.gmail.com', 'port': 587, 'username': 'sender@example.com', 'password': 'abcdabcdabcdabcd',
    'use_tls': True, 'from_email': 'sender@example.com', 'test_recipient': 'someone@example.com',
}


class DescribeSmtpErrorTests(SimpleTestCase):
    def test_connection_closed_without_reply_is_not_called_unreachable(self):
        message = describe_smtp_error(smtplib.SMTPServerDisconnected('Connection unexpectedly closed'), 'smtp.gmail.com')
        self.assertIn('closed the connection without replying', message)
        self.assertIn('refusing sign-ins for this account from this network', message)
        self.assertNotIn('could not be reached', message)

    def test_rejected_login_on_gmail_explains_full_address_and_app_password(self):
        message = describe_smtp_error(smtplib.SMTPAuthenticationError(535, b'5.7.8 BadCredentials'), 'smtp.gmail.com')
        self.assertIn('rejected the username or password', message)
        self.assertIn('full e-mail address', message)
        self.assertIn('app password', message)

    def test_rejected_login_elsewhere_has_no_gmail_advice(self):
        message = describe_smtp_error(smtplib.SMTPAuthenticationError(535, b'bad'), 'smtp.example.com')
        self.assertNotIn('Gmail', message)

    def test_network_and_configuration_failures(self):
        self.assertIn('did not answer in time', describe_smtp_error(socket.timeout('timed out')))
        self.assertIn('could not be reached', describe_smtp_error(ConnectionRefusedError(10061, 'refused')))
        self.assertIn('No active SMTP configuration', describe_smtp_error(
            RuntimeError('No active SMTP configuration found. Add and activate one in Settings → SMTP.')))
        self.assertIn('refused the recipient', describe_smtp_error(
            smtplib.SMTPRecipientsRefused({'someone@example.com': (550, b'no such user')})))

    def test_server_text_is_never_repeated(self):
        """The server's own words can carry an address or server details; the message never includes them."""
        message = describe_smtp_error(smtplib.SMTPAuthenticationError(535, b'secret-looking server text'), 'smtp.gmail.com')
        self.assertNotIn('secret-looking', message)
        self.assertNotIn('secret-looking', describe_smtp_error(ValueError('secret-looking detail')))


class GmailUsernameRuleTests(SimpleTestCase):
    def test_gmail_needs_a_full_address(self):
        self.assertEqual(gmail_username_problem('smtp.gmail.com', 'admin'), GMAIL_USERNAME_REQUIRED)
        self.assertEqual(gmail_username_problem(' SMTP.GMAIL.COM ', 'admin'), GMAIL_USERNAME_REQUIRED)
        self.assertIsNone(gmail_username_problem('smtp.gmail.com', 'admin@example.com'))

    def test_other_providers_may_use_plain_usernames(self):
        """SendGrid logs in as "apikey", Amazon SES with an access key id: no @ rule outside Gmail."""
        self.assertIsNone(gmail_username_problem('smtp.sendgrid.net', 'apikey'))
        self.assertIsNone(gmail_username_problem('email-smtp.ap-south-1.amazonaws.com', 'AKIAEXAMPLEKEY'))

    def test_smtp_test_form_refuses_a_bare_gmail_username_before_connecting(self):
        serializer = SMTPTestSerializer(data={**_TEST_FORM, 'username': 'admin'})
        self.assertFalse(serializer.is_valid())
        self.assertEqual(serializer.errors['username'][0], GMAIL_USERNAME_REQUIRED)

    def test_smtp_test_form_accepts_a_full_gmail_address(self):
        serializer = SMTPTestSerializer(data=_TEST_FORM)
        self.assertTrue(serializer.is_valid(), serializer.errors)
