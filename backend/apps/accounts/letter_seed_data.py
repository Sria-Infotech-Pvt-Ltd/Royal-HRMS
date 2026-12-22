"""Starter letters loaded once. The wording is a generic starting point following the company's current letters; HR edits it in
Settings > Letters (PDF), and legal/HR should review it before it is relied on."""


def _meta():
    return {'id': 'b1', 'type': 'meta', 'props': {'left': '', 'right': '{letter_date}'}}


OFFER = {'blocks': [
    _meta(),
    {'id': 'b2', 'type': 'heading', 'props': {'text': 'WELCOME TO {company_name}', 'size': 'md'}},
    {'id': 'b3', 'type': 'paragraph', 'props': {'html': '<p>Dear <b>{employee_name}</b>,</p>'
        '<p>Congratulations! We are very pleased to offer you the position of <b>{designation}</b> with <b>{company_name}</b>.</p>'
        '<p>At the time of your interview you will be oriented with the nature of your job, work culture, your role and responsibilities, '
        'and performance expectations, along with the salary structure, benefits and facilities provided by the organisation.</p>'
        '<p>We are confident that you will add value through your role. We look forward to a long-term relationship and wish you success.</p>'}},
    {'id': 'b4', 'type': 'paragraph', 'props': {'html': '<p><b>Welcome to the {company_name} family!</b></p>', 'align': 'left'}},
    {'id': 'b5', 'type': 'paragraph', 'props': {'html': '<p><i>This offer of appointment is subject to the completion of your reference check. '
        'Please join on the date of joining mentioned in your appointment letter.</i></p>'}},
]}

APPOINTMENT = {'blocks': [
    _meta(),
    {'id': 'b2', 'type': 'heading', 'props': {'text': 'APPOINTMENT LETTER', 'size': 'lg'}},
    {'id': 'b3', 'type': 'paragraph', 'props': {'html': '<p>Dear <b>{employee_name}</b>,</p>'
        '<p>It is our pleasure to appoint you as <b>{designation}</b> at <b>{company_name}</b>, {location}.</p>'}},
    {'id': 'b4', 'type': 'section', 'props': {'title': 'APPOINTMENT', 'html': '<p>Your appointment is effective from the date of joining. '
        'You are expected to join on <b>{joining_date}</b> at {company_address}.</p>'}},
    {'id': 'b5', 'type': 'section', 'props': {'title': 'COMPENSATION AND BENEFITS', 'html': '<p>Please refer to the Compensation Structure annexure '
        'for the details that apply to you. Your salary will be reviewed periodically as per company policy.</p>'}},
    {'id': 'b6', 'type': 'section', 'props': {'title': 'PROBATION AND NOTICE PERIOD', 'html': '<p>You will be on probation for '
        '<b>{probation_months} months</b> from the date of joining. The notice period during probation and after confirmation is as per company policy.</p>'}},
    {'id': 'b7', 'type': 'section', 'props': {'title': 'CONFIDENTIALITY AND INTEGRITY', 'html': '<p>All employees are expected to maintain the '
        'confidentiality and integrity of the company\'s information assets and to follow its information security policies.</p>'}},
    {'id': 'b8', 'type': 'paragraph', 'props': {'html': '<p>We welcome you to the family. Please confirm that the above terms are acceptable by signing below.</p>'}},
    {'id': 'b9', 'type': 'signature', 'props': {'lines': ['Sincerely,', 'For {company_name}', 'Director'], 'align': 'left', 'space_mm': 16}},
    {'id': 'b10', 'type': 'acceptance', 'props': {'html': '<p>I have read, understood and agree to accept the employment on the terms and conditions herein.</p>'}},
    {'id': 'b11', 'type': 'page_break', 'props': {}},
    {'id': 'b12', 'type': 'heading', 'props': {'text': 'ANNEXURE: COMPENSATION STRUCTURE', 'size': 'md'}},
    {'id': 'b13', 'type': 'details', 'props': {'rows': [
        {'label': 'Name', 'value': '{employee_name}'}, {'label': 'Designation', 'value': '{designation}'},
        {'label': 'Location', 'value': '{location}'}, {'label': 'Date of joining', 'value': '{joining_date}'},
        {'label': 'Manager', 'value': '{manager_name}'}]}},
    {'id': 'b14', 'type': 'salary_table', 'props': {'title': ''}},
]}

RELIEVING = {'blocks': [
    _meta(),
    {'id': 'b2', 'type': 'heading', 'props': {'text': 'TO WHOMSOEVER IT MAY CONCERN', 'size': 'md'}},
    {'id': 'b3', 'type': 'paragraph', 'props': {'html': '<p>This is to certify that <b>{employee_name}</b> served as <b>{designation}</b> at '
        '<b>{company_name}</b> from <b>{joining_date}</b> to <b>{last_working_date}</b>.</p>'
        '<p>We extend our appreciation for the commitment and hard work during the time with us, and convey our best wishes for continued success.</p>'}},
    {'id': 'b4', 'type': 'signature', 'props': {'lines': ['Yours sincerely,', 'Human Resources', '{company_name}'], 'align': 'left', 'space_mm': 14}},
]}


def _internship(title, body_html, closing=('Sincerely,', 'For {company_name}', 'Human Resources')):
    return {'blocks': [
        _meta(),
        {'id': 'b2', 'type': 'heading', 'props': {'text': title, 'size': 'lg'}},
        {'id': 'b3', 'type': 'paragraph', 'props': {'html': '<p>Dear <b>{employee_name}</b>,</p>' + body_html}},
        {'id': 'b4', 'type': 'signature', 'props': {'lines': list(closing), 'align': 'left', 'space_mm': 16}},
    ]}


INTERNSHIP_OFFER = _internship('INTERNSHIP OFFER LETTER',
    '<p>We are pleased to offer you an internship as <b>{designation}</b> at <b>{company_name}</b> for a period of '
    '<b>{period_months} months</b>, from <b>{internship_start}</b> to <b>{internship_end}</b>.</p>'
    '<p>During the internship you will work with your reporting manager <b>{manager_name}</b> at {location}. '
    'Your performance will be reviewed towards the end of the period, and the company will then decide on the next step.</p>'
    '<p>This internship does not guarantee employment. We wish you a rewarding learning experience.</p>')

INTERNSHIP_COMPLETION = _internship('INTERNSHIP COMPLETION LETTER',
    '<p>This is to certify that <b>{employee_name}</b> was an intern at <b>{company_name}</b> as <b>{designation}</b> from '
    '<b>{internship_start}</b> to <b>{last_working_date}</b>.</p>'
    '<p>We thank you for your contribution during this period and wish you every success.</p>')

INTERNSHIP_EMPLOYMENT_OFFER = _internship('OFFER OF EMPLOYMENT',
    '<p>Congratulations! Following the completion of your internship, we are pleased to offer you employment as '
    '<b>{designation}</b> with <b>{company_name}</b>, effective <b>{last_working_date}</b>.</p>'
    '<p>Your appointment letter, with the terms of your employment, will follow. Welcome to the {company_name} family!</p>')

INTERNSHIP_TERMINATION = _internship('INTERNSHIP TERMINATION LETTER',
    '<p>This letter confirms that your internship as <b>{designation}</b> with <b>{company_name}</b> ends on '
    '<b>{last_working_date}</b>, and that the company will not be offering you employment after the internship.</p>'
    '<p>We thank you for your time with us and wish you well in your career.</p>')

def _certificate(subtitle, body_html):
    """A certificate's wording: the big title, a subtitle, the name line and the citation, then the signature on the right.
    The signatory's name and title are left for HR to type into the signature block (Settings > Certificates); none is fixed here."""
    return {'blocks': [
        {'id': 'c1', 'type': 'heading', 'props': {'text': 'Certificate', 'size': 'xl', 'align': 'center', 'underline': False, 'style': 'display'}},
        {'id': 'c2', 'type': 'heading', 'props': {'text': subtitle, 'size': 'lg', 'align': 'center', 'underline': False, 'style': 'display'}},
        {'id': 'c3', 'type': 'spacer', 'props': {'height_mm': 4}},
        {'id': 'c4', 'type': 'heading', 'props': {'text': 'The following certificate is given to', 'size': 'sm', 'align': 'center', 'underline': False, 'style': 'display'}},
        {'id': 'c5', 'type': 'heading', 'props': {'text': '{employee_name}', 'size': 'lg', 'align': 'center', 'underline': False, 'style': 'script'}},
        {'id': 'c6', 'type': 'divider', 'props': {'color': '#111111', 'thickness': 1}},
        {'id': 'c7', 'type': 'paragraph', 'props': {'html': body_html, 'align': 'center'}},
        {'id': 'c8', 'type': 'signature', 'props': {'lines': ['Authorised Signatory', '{company_name}'], 'align': 'right', 'space_mm': 12}},
    ]}


CERTIFICATE_INTERNSHIP = _certificate('of Internship',
    '<p>In recognition of their outstanding performance and successful completion of the internship at {company_name} as '
    'an {designation}, from {internship_start} to {last_working_date}.</p>')

CERTIFICATE_STARTER = _certificate('of Achievement', '<p>Write the reason for the certificate here.</p>')

STARTERS = [
    ('offer-letter', 'Offer letter', 'offer', OFFER),
    ('appointment-letter', 'Appointment letter', 'appointment', APPOINTMENT),
    ('relieving-letter', 'Relieving letter', 'relieving', RELIEVING),
    ('internship-offer-letter', 'Internship offer letter', 'internship', INTERNSHIP_OFFER),
    ('internship-completion-letter', 'Internship completion letter', 'internship', INTERNSHIP_COMPLETION),
    ('internship-employment-offer', 'Offer of employment (after internship)', 'internship', INTERNSHIP_EMPLOYMENT_OFFER),
    ('internship-termination-letter', 'Internship termination letter', 'internship', INTERNSHIP_TERMINATION),
    ('internship-certificate', 'Internship certificate', 'certificate', CERTIFICATE_INTERNSHIP),
]

DEFAULT_FOOTER = [
    {'title': '{company_name}', 'lines': ['{company_address}']},
    {'title': 'Website', 'lines': ['{company_website}']},
]
