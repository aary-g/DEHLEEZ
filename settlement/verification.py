from .models import Deduction
from .services import logged_fields


def deduction_problems(tenancy, logged):
    """Compare each stored deduction with the last event that described it."""
    problems = []
    stored = {deduction.pk: deduction for deduction in Deduction.objects.for_tenancy(tenancy)}
    for pk, deduction in stored.items():
        fields = logged_fields(deduction)
        if pk not in logged or any(logged[pk][key] != fields[key] for key in fields):
            problems.append(f"The deduction for {deduction.item} differs from the history.")
    missing = logged.keys() - stored.keys()
    problems += [f"The deduction for {logged[pk]['subject']} is missing." for pk in missing]
    return problems
