def recent_weekend(today, observed):
    """Friday through Sunday observations are expected on Saturday and Sunday."""
    return today.weekday() >= 5 and 0 <= (today-observed).days <= today.weekday()-4
