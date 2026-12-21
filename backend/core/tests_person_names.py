"""core/person_names.py: every word of a person's name starts with a capital letter, then small letters."""
from django.test import SimpleTestCase

from core.person_names import format_person_name


class FormatPersonNameTests(SimpleTestCase):

    def assert_formats(self, cases):
        for typed, expected in cases:
            with self.subTest(typed=typed):
                self.assertEqual(format_person_name(typed), expected)

    def test_capitals_and_small_letters_become_capital_then_small(self):
        self.assert_formats([
            ('RAVI KUMAR', 'Ravi Kumar'),
            ('ravi kumar', 'Ravi Kumar'),
            ('RAVI kumar', 'Ravi Kumar'),
            ('anita', 'Anita'),
            ('josé', 'José'),
        ])

    def test_extra_spaces_are_removed(self):
        self.assert_formats([('  ravi   kumar ', 'Ravi Kumar'), ('   ', ''), ('', '')])

    def test_names_already_written_properly_are_unchanged(self):
        self.assert_formats([('Ravi Kumar', 'Ravi Kumar'), ('Sai Venkata Lakshmi', 'Sai Venkata Lakshmi')])

    def test_mixed_case_words_are_kept_as_typed(self):
        self.assert_formats([('McDonald', 'McDonald'), ('ravi DSouza', 'Ravi DSouza')])

    def test_each_part_after_an_apostrophe_hyphen_or_full_stop_gets_a_capital(self):
        self.assert_formats([
            ("d'souza", "D'Souza"),
            ("O'BRIEN", "O'Brien"),
            ('mary-jane', 'Mary-Jane'),
            ('k.ravi', 'K.Ravi'),
            ('RAVI.', 'Ravi.'),
        ])

    def test_initials_stay_in_capitals(self):
        self.assert_formats([
            ('ravi kv', 'Ravi KV'),
            ('SRK', 'SRK'),
            ('k.v. ravi', 'K.V. Ravi'),
            ('R. K. SHARMA', 'R. K. Sharma'),
            ('a k sharma', 'A K Sharma'),
        ])

    def test_short_capitals_typed_on_purpose_are_kept(self):
        # Not typed with Caps Lock on, so "AK" was meant as written; in an all-capitals name it cannot be told apart.
        self.assert_formats([('Ravi AK', 'Ravi AK'), ('RAVI AK', 'Ravi Ak')])

    def test_salutations_short_forms_and_roman_numerals_have_one_form(self):
        self.assert_formats([
            ('MD ABDUL', 'Md Abdul'),
            ('dr. ravi', 'Dr. Ravi'),
            ('MRS ANITA', 'Mrs Anita'),
            ('ravi kumar ii', 'Ravi Kumar II'),
        ])

    def test_scripts_without_capital_letters_are_unchanged(self):
        self.assert_formats([('रवि कुमार', 'रवि कुमार'), ('రవి కుమార్', 'రవి కుమార్'), ('Ravi 2', 'Ravi 2')])

    def test_values_that_are_not_text_come_back_unchanged(self):
        self.assertIsNone(format_person_name(None))
        self.assertEqual(format_person_name(42), 42)
