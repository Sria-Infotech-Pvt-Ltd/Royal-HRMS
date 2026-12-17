"""The footer of every email shows the company's registered office from Settings > Company, each place once."""
from django.test import TestCase

from apps.accounts.email_layouts import premium_email_wrapper
from apps.accounts.models import Company
from apps.accounts.utils import _get_company_branding, registered_office_address


class EmailFooterAddressTests(TestCase):
    def make_company(self, **fields):
        base = {'company_name': 'Test Co', 'address': '12 Main Road', 'city': 'Pune', 'state': 'Maharashtra', 'pin_code': '411001'}
        return Company.objects.create(**{**base, **fields})

    def test_address_is_the_registered_office_in_one_line(self):
        self.assertEqual(registered_office_address(self.make_company()), '12 Main Road, Pune, Maharashtra, 411001')

    def test_a_place_typed_into_two_fields_is_printed_once(self):
        company = self.make_company(address='12 Main Road, Pune', city='pune')
        self.assertEqual(registered_office_address(company), '12 Main Road, Pune, Maharashtra, 411001')

    def test_the_communication_address_is_never_used(self):
        company = self.make_company(communication_address_same_as_registered=False, communication_address='PO Box 9', communication_city='Delhi')
        self.assertNotIn('Delhi', registered_office_address(company))

    def test_branding_and_the_email_footer_carry_it(self):
        self.make_company()
        address = _get_company_branding()[3]
        self.assertEqual(address, '12 Main Road, Pune, Maharashtra, 411001')
        html = premium_email_wrapper('<p>Hi</p>', 'Test Co', '', '', address)
        self.assertIn('12 Main Road, Pune, Maharashtra, 411001', html)

    def test_no_company_means_no_address(self):
        self.assertEqual(_get_company_branding()[3], '')


class FooterNoteRepeatingTheAddressTests(TestCase):
    ADDRESS = '12 Main Road, Pune, Maharashtra, 411001'

    def render(self, note: str) -> str:
        from apps.accounts.email_layouts import DesignTheme
        theme = DesignTheme(accent='#4f46e5', hero='#1e1b4b', show_band=True, footer_note=note)
        return premium_email_wrapper('<p>Hi</p>', 'Test Co', '', 'https://example.com', self.ADDRESS, theme=theme)

    def test_an_address_typed_into_the_footer_note_is_printed_once(self):
        html = self.render(f'Reach us at {self.ADDRESS}. Automated message.')
        self.assertEqual(html.count(self.ADDRESS), 1)
        self.assertIn('https://example.com', html)

    def test_without_it_in_the_note_the_address_is_added_automatically(self):
        self.assertEqual(self.render('Automated message.').count(self.ADDRESS), 1)
