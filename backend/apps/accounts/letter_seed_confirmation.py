"""The offer letter sent when somebody is confirmed after probation: a welcome page, the appointment letter and four annexures, the last
one with the salary. Neutral wording that is correct for any company; HR puts its own terms in under Settings > Letters (PDF), and
legal/HR should review it before it is relied on. The person's name, ID, role and salary are filled in each time it is sent."""


def _block(number: int, kind: str, **props) -> dict:
    return {'id': f'b{number}', 'type': kind, 'props': props}


WELCOME = [
    ('meta', {'left': '', 'right': '{letter_date}'}),
    ('heading', {'text': 'WELCOME TO {company_name}', 'size': 'md'}),
    ('paragraph', {'html': '<p>Dear <b>{formal_name}</b>,</p>'
        '<p>Congratulations! We are very pleased to offer you the position of <b>{designation}</b> with <b>{company_name}</b> as a permanent '
        'employee, following the successful completion of your probation period.</p>'
        '<p>We are delighted that you have chosen to build your career with us. Your role and responsibilities, the terms of your employment and '
        'your salary structure are set out in the pages that follow.</p>'
        '<p>We are confident that you will add value through your role. We look forward to a long-term relationship and wish you success.</p>'}),
    ('paragraph', {'html': '<p><b>Welcome to the {company_name} family!</b></p>', 'align': 'left'}),
    ('paragraph', {'html': '<p><i>If you need any clarification about your job, your salary or any policy, please contact Human Resources.</i></p>'}),
    ('page_break', {}),
]

APPOINTMENT = [
    ('heading', {'text': 'APPOINTMENT LETTER', 'size': 'lg'}),
    ('paragraph', {'html': '<p><b>{letter_date}</b></p><p><b>{formal_name}</b><br>{employee_address}</p>', 'align': 'left'}),
    ('paragraph', {'html': '<p>Dear <b>{formal_name}</b>,</p>'
        '<p>It is our pleasure to appoint you as <b>{designation}</b> at <b>{company_name}</b>, {location}.</p>'}),
    ('section', {'title': 'APPOINTMENT', 'html': '<p>Your appointment as a permanent employee is effective from <b>{effective_date}</b>. '
        'Your employee ID is <b>{employee_id}</b>.</p><p>Your place of work is {company_name}, {company_address}.</p>'}),
    ('section', {'title': 'COMPENSATION AND BENEFITS', 'html': '<p>Your annual CTC is <b>{annual_ctc}</b>. Please refer to Annexure IV for the '
        'compensation structure that applies to you. Your salary will be reviewed periodically as per company policy, on the basis of your '
        'performance and other relevant criteria. You are entitled to other benefits in accordance with company policy as amended from time to time.</p>'}),
    ('section', {'title': 'NOTICE PERIOD', 'html': '<p>Either side may end this employment by giving prior written notice of the length that '
        'company policy sets for confirmed employees. An early release is at the discretion of the management. In case of misconduct, the '
        'company\'s disciplinary procedure applies.</p>'}),
    ('section', {'title': 'WORKING HOURS', 'html': '<p>Your working hours, breaks and shifts follow company policy and may change with business '
        'requirements. Employees deployed on client projects follow the client\'s work schedule and holiday calendar.</p>'}),
    ('section', {'title': 'LEAVE AND HOLIDAYS', 'html': '<p>You are entitled to paid leave and holidays as per the company\'s current leave policy '
        'for permanent employees.</p>'}),
    ('section', {'title': 'TRAVEL', 'html': '<p>When you are required to travel on company work, your travel expenses are reimbursed as per the '
        'company\'s current policy.</p>'}),
    ('section', {'title': 'CONFLICT OF INTEREST', 'html': '<p>You shall not, directly or indirectly, engage in any activity, have any interest in, '
        'or perform any services for any person whose activities are in conflict with the interests of the company.</p>'}),
    ('section', {'title': 'CONFIDENTIALITY AND INTEGRITY', 'html': '<p>You are expected to maintain the confidentiality and integrity of the '
        'company\'s information assets, on and outside its premises and working hours, and to follow its information security policies. '
        'Your salary details are confidential.</p>'}),
    ('paragraph', {'html': '<p>We trust we will have a long and mutually rewarding association. Please confirm that the above terms and conditions '
        'are acceptable to you by signing below.</p>'}),
    ('signature', {'lines': ['Sincerely,', 'For {company_name}', 'Director'], 'align': 'left', 'space_mm': 16}),
    ('acceptance', {'html': '<p>I have read, understood and agree to accept the employment on the terms and conditions herein.</p>'}),
    ('page_break', {}),
]

ANNEXURES = [
    ('heading', {'text': 'ANNEXURE I', 'size': 'md', 'underline': False}),
    ('heading', {'text': 'CONFIRMATION ON SHARING PERSONAL INFORMATION', 'size': 'sm'}),
    ('paragraph', {'html': '<p>I confirm that I am voluntarily sharing my personal information with {company_name} for the following purposes:</p>'
        '<ul><li>validating my application form and keeping records of it for future reference and verification;</li>'
        '<li>processing my application form, including background verification checks;</li>'
        '<li>employment-related actions, including record keeping and the processing of benefits.</li></ul>'
        '<p>I understand that "personal information" means any information relating to me that is available with the company and is capable of '
        'identifying me.</p>'}),
    ('acceptance', {'html': ''}),
    ('page_break', {}),
    ('heading', {'text': 'ANNEXURE II', 'size': 'md', 'underline': False}),
    ('heading', {'text': 'DISCLAIMER', 'size': 'sm'}),
    ('paragraph', {'html': '<p>I hereby confirm that {company_name} did not collect any fee from me for this employment opportunity.</p>'}),
    ('acceptance', {'html': ''}),
    ('spacer', {'height_mm': 8}),
    ('heading', {'text': 'DOCUMENTS TO BE SUBMITTED', 'size': 'sm'}),
    ('paragraph', {'html': '<p>Please submit any of these documents that Human Resources does not have yet. Originals are returned after verification.</p>'}),
    ('table', {'columns': 2, 'has_header': True, 'rows': [
        ['Sl. No', 'Description'], ['1', 'KYC documents (PAN and Aadhaar)'], ['2', 'Passport'], ['3', 'Academic degree certificate'],
        ['4', 'Education mark sheets'], ['5', 'Relieving letter of the previous employer (if applicable)'],
        ['6', 'Offer letter of the previous employer (if applicable)'], ['7', 'Form 16 or one-year bank statement (if applicable)'],
        ['8', 'Payslips of the last three months (if applicable)'], ['9', 'Employment ID card']]}),
    ('page_break', {}),
    ('heading', {'text': 'ANNEXURE III', 'size': 'md', 'underline': False}),
    ('heading', {'text': 'DECLARATION', 'size': 'sm'}),
    ('paragraph', {'html': '<p>I hereby declare that all the information I have given to {company_name}, including my educational qualifications and '
        'work experience, is true to the best of my knowledge, and that I have submitted or will submit the documents listed in Annexure II, '
        'with the originals for verification.</p>'
        '<p>I understand that the company may take action as permitted under law if any of it is found to be untrue.</p>'}),
    ('acceptance', {'html': ''}),
    ('page_break', {}),
    ('heading', {'text': 'ANNEXURE IV', 'size': 'md', 'underline': False}),
    ('heading', {'text': 'COMPENSATION STRUCTURE', 'size': 'sm'}),
    ('details', {'rows': [
        {'label': 'Name', 'value': '{formal_name}'}, {'label': 'Employee ID', 'value': '{employee_id}'},
        {'label': 'Designation', 'value': '{designation}'}, {'label': 'Band', 'value': '{band}'},
        {'label': 'Location', 'value': '{location}'}, {'label': 'Manager', 'value': '{manager_name}'},
        {'label': 'Date of joining', 'value': '{joining_date}'}, {'label': 'Permanent from', 'value': '{effective_date}'},
        {'label': 'Annual CTC', 'value': '{annual_ctc}'}]}),
    ('salary_table', {'title': ''}),
]

CONFIRMATION_NAME = 'Offer letter (permanent)'
CONFIRMATION = {'blocks': [_block(number, kind, **props) for number, (kind, props) in enumerate([*WELCOME, *APPOINTMENT, *ANNEXURES], start=1)]}
