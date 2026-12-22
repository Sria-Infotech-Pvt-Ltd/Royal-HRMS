"""The text styles the template editors produce (colour, size, font, alignment, headings) and what is dropped."""
from django.test import SimpleTestCase

from apps.accounts.email_blocks_safe import clean_rich_text
from apps.accounts.letter_rich import rich_to_paragraphs


class CleanRichStyleTests(SimpleTestCase):
    def test_keeps_checked_colour_size_font_and_alignment(self):
        html = clean_rich_text('<p style="text-align:center"><span style="color: rgb(255, 0, 0); font-size: x-large; font-family: Arial, sans">Hi</span></p>')
        self.assertIn('text-align:center', html)
        self.assertIn('color:#ff0000', html)
        self.assertIn('font-size:24px', html)
        self.assertIn('Arial', html)

    def test_drops_unsafe_styles(self):
        html = clean_rich_text('<p style="position:fixed"><span style="background-color:url(javascript:x);color:expression(a);font-family:Evil">x</span></p>')
        self.assertNotIn('position', html)
        self.assertNotIn('url', html)
        self.assertNotIn('expression', html)
        self.assertNotIn('Evil', html)

    def test_headings_and_quote_are_kept_scripts_are_not(self):
        html = clean_rich_text('<h2>T</h2><blockquote>q</blockquote><script>alert(1)</script>')
        self.assertIn('<h2>', html)
        self.assertIn('<blockquote>', html)
        self.assertNotIn('<script', html)


class PdfRichStyleTests(SimpleTestCase):
    def test_colour_size_and_alignment_reach_the_pdf_markup(self):
        items = rich_to_paragraphs('<h2 style="text-align:center">Title</h2><p>a <span style="color:#ff0000;font-size:18px">red</span></p>')
        self.assertEqual(items[0]['align'], 'center')
        self.assertIn('<b>Title</b>', items[0]['markup'])
        self.assertIn('<font color="#ff0000" size="18">red</font>', items[1]['markup'])
