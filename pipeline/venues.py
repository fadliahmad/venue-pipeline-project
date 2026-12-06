"""Venues the scheduler knows about, and the time zone each daily report runs in.

Airflow needs this at parse time to build one DAG per venue, so it cannot come
from the warehouse. pipeline.checks compares it with std_venues on every run and
raises an alert when the two disagree (a new venue, or a changed time zone).
"""
VENUE_TIMEZONES = {
    "V01": "Asia/Makassar",
    "V02": "Asia/Colombo",
    "V03": "Asia/Bangkok",
    "V04": "Australia/Sydney",
    "V05": "Asia/Nicosia",
    "V06": "America/Los_Angeles",
}
