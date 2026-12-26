from datetime import date, datetime, timedelta


def day_label(day: date) -> str:
    """Today, Yesterday, or a date such as 6 Dec 2026."""
    today = datetime.now().date()
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return f"{day.day} {day:%b %Y}"
