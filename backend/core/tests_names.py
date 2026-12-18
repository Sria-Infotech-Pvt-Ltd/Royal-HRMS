from django.test import SimpleTestCase

from core.names import clean_full_name, clean_person_name


class CleanPersonNameTests(SimpleTestCase):
    def test_every_casing_of_the_same_name_becomes_one_name(self):
        for messy in ('Durga Prasad', 'DURGA PRASAD', 'dURGA pRASAD', 'DUrga PraSAD', '  durga    prasad  '):
            self.assertEqual(clean_person_name(messy), 'Durga Prasad')

    def test_initials_stay_capital(self):
        self.assertEqual(clean_person_name('k ravi kumar'), 'K Ravi Kumar')
        self.assertEqual(clean_person_name('S.P. balasubrahmanyam'), 'S. P. Balasubrahmanyam')
        self.assertEqual(clean_person_name('k.ravi'), 'K. Ravi')

    def test_apostrophes_hyphens_and_mc(self):
        self.assertEqual(clean_person_name("o'BRIEN"), "O'Brien")
        self.assertEqual(clean_person_name("d\u2019souza"), "D\u2019Souza")
        self.assertEqual(clean_person_name('anne-marie'), 'Anne-Marie')
        self.assertEqual(clean_person_name('MCDONALD'), 'McDonald')

    def test_particles_stay_lower_except_at_the_start(self):
        self.assertEqual(clean_person_name('MOHAMMED BIN SALMAN'), 'Mohammed bin Salman')
        self.assertEqual(clean_person_name('van Beethoven'), 'Van Beethoven')
        self.assertEqual(clean_person_name('john smith iii'), 'John Smith III')

    def test_scripts_without_capitals_and_empty_values_are_safe(self):
        self.assertEqual(clean_person_name('  దుర్గ   ప్రసాద్ '), 'దుర్గ ప్రసాద్')
        self.assertEqual(clean_person_name(''), '')
        self.assertEqual(clean_person_name(None), '')

    def test_first_and_last_joined_without_stray_space(self):
        self.assertEqual(clean_full_name('DURGA', 'prasad'), 'Durga Prasad')
        self.assertEqual(clean_full_name('madonna', ''), 'Madonna')
