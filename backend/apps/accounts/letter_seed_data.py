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

STARTERS = [
    ('offer-letter', 'Offer letter', 'offer', OFFER),
    ('appointment-letter', 'Appointment letter', 'appointment', APPOINTMENT),
    ('relieving-letter', 'Relieving letter', 'relieving', RELIEVING),
]

DEFAULT_FOOTER = [
    {'title': '{company_name}', 'lines': ['{company_address}']},
    {'title': 'Website', 'lines': ['{company_website}']},
]
