"""KST trading dates. Extend exceptional closures from exchange notices."""
from datetime import date, timedelta

# KRX 2026 year-end notice: Dec 30 night session runs through Dec 31 06:00.
# https://news.einfomax.co.kr/news/articleView.html?idxno=4451929
CLOSED = {date(2026, 12, 25), date(2026, 12, 31)}
LATE_OPEN = {date(2027, 1, 4): 10}


def trading(day):
    return day.weekday() < 5 and (day.month, day.day) != (1, 1) and day not in CLOSED


def session(day):
    while not trading(day):
        day -= timedelta(days=1)
    return day


def age(today, stamp):
    """Count elapsed sessions for recent observations and reject future dates."""
    if stamp > today:
        return -1
    if (today-stamp).days > 30:
        return (today-stamp).days
    return sum(trading(stamp+timedelta(days=n)) for n in range(1,(today-stamp).days+1))
