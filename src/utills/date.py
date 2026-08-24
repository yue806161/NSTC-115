import datetime


def get_current_date():
    """
    Returns the current date in the format YYYY-MM-DD.
    """
    return datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y-%m-%d")
