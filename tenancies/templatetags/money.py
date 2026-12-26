from django import template

register = template.Library()


@register.filter
def rupees(paise):
    """Format integer paise with Indian digit grouping: 15000050 -> ₹1,50,000.50."""
    whole, fraction = divmod(int(paise), 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    amount = ",".join([*groups, tail])
    return f"₹{amount}.{fraction:02d}" if fraction else f"₹{amount}"
