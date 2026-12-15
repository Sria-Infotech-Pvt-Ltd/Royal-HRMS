from django.test import SimpleTestCase

from apps.accounts.email_layouts import email_button, email_callout, email_info_card, premium_email_wrapper


class PremiumEmailWrapperTests(SimpleTestCase):
    def test_wraps_body_with_company_header_heading_and_footer(self):
        html = premium_email_wrapper('<p>Hello</p>', 'Acme Ltd', '', 'acme.example', 'Pune', heading='Welcome', preheader='Preview line')
        self.assertIn('Acme Ltd', html)
        self.assertIn('Welcome', html)
        self.assertIn('Preview line', html)
        self.assertIn('Hello', html)
        self.assertIn('acme.example', html)

    def test_no_heading_means_no_title_band(self):
        self.assertNotIn('linear-gradient(135deg', premium_email_wrapper('<p>x</p>', 'Acme', '', '', ''))

    def test_company_name_and_heading_are_escaped(self):
        html = premium_email_wrapper('<p>x</p>', '<script>1</script>', '', '', '', heading='<b>h</b>')
        self.assertNotIn('<script>1</script>', html)
        self.assertNotIn('<b>h</b>', html)

    def test_bare_paragraphs_and_links_get_house_style_but_styled_ones_are_kept(self):
        html = premium_email_wrapper('<p>a</p><p style="color:red">b</p><a href="u">l</a>', 'Acme', '', '', '')
        self.assertIn('font-size:15px;line-height:1.7', html)
        self.assertEqual(html.count('style="color:red"'), 1)
        self.assertIn('<a style="color:#4f46e5', html)

    def test_logo_is_used_when_present(self):
        self.assertIn('<img src="https://x.example/logo.png"', premium_email_wrapper('<p>x</p>', 'Acme', 'https://x.example/logo.png', '', ''))

    def test_building_blocks_escape_their_input(self):
        self.assertNotIn('<i>', email_button('<i>Go</i>', 'https://x.example/?a=1&b="2"'))
        self.assertNotIn('<i>', email_info_card([('<i>k</i>', '<i>v</i>')]))
        self.assertNotIn('<i>', email_callout('<i>n</i>'))
