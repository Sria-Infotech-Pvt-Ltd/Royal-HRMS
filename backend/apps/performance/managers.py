"""Who reviews an employee: the one rule shared by the employee's own appraisal, the manager's team list and HR's Start appraisal."""


def resolve_manager(employee):
    """Same fallback chain the Separation module documents for "who approves this employee's stuff": reporting_manager first,
    reporting_approver (set for manager/HR-role users with no manager above them) otherwise. None when neither is set."""
    return employee.reporting_manager or employee.reporting_approver
