"""
What the leave balance and leave history imports understand: the accepted column headings (lower case) and how many rows go in at once.
"""
LEAVE_IMPORT_BATCH_SIZE = 500

LEAVE_IMPORT_COLUMNS = {
    'employee id': 'employee_id',         'employee_id': 'employee_id',
    'employee code': 'employee_id',       'employee_code': 'employee_id',
    'emp id': 'employee_id',              'emp_id': 'employee_id',
    'emp code': 'employee_id',            'emp_code': 'employee_id',
    'leave type': 'leave_type',           'leave_type': 'leave_type',
    'financial year': 'financial_year',   'financial_year': 'financial_year',
    'fy': 'financial_year',               'year': 'financial_year',
    'fy year': 'financial_year',
    'opening balance': 'opening_balance', 'opening_balance': 'opening_balance',
    'opening': 'opening_balance',
    'leave allocated': 'allocated',       'leave_allocated': 'allocated',
    'allocated': 'allocated',             'allocation': 'allocated',
    'leave availed': 'availed',           'leave_availed': 'availed',
    'availed': 'availed',                 'used': 'availed',
    'used days': 'availed',               'leaves used': 'availed',
    'carry forward': 'carry_forward',         'carry_forward': 'carry_forward',
    'carry forward days': 'carry_forward',    'carry_forward_days': 'carry_forward',
    'cf days': 'carry_forward',               'cf_days': 'carry_forward',
    'carried forward': 'carry_forward',       'carried_forward': 'carry_forward',
    'leave balance': 'balance',           'leave_balance': 'balance',
    'balance': 'balance',                 'closing balance': 'balance',
    'lop days': 'lop_days',               'lop_days': 'lop_days',
    'lop': 'lop_days',
    # History row date columns
    'from date': 'from_date',             'from_date': 'from_date',
    'start date': 'from_date',            'start_date': 'from_date',
    'leave from': 'from_date',            'leave from date': 'from_date',
    'to date': 'to_date',                 'to_date': 'to_date',
    'end date': 'to_date',                'end_date': 'to_date',
    'leave to': 'to_date',                'leave to date': 'to_date',
    'total days': 'days',                 'total_days': 'days',
    'days': 'days',                       'no of days': 'days',
    'leave days': 'days',                 'no. of days': 'days',
    'duration': 'days',
    'remarks': 'remarks',                 'notes': 'remarks',
    'comments': 'remarks',
}
