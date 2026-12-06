"""Source tables copied from Neon (clubtech_data) into BigQuery bronze, column by column."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple


TABLES = {t.name: t for t in (
    Table("venues", (
        ("venue_id", "STRING"), ("venue_name", "STRING"), ("city", "STRING"), ("country", "STRING"),
        ("timezone", "STRING"), ("utc_offset", "STRING"), ("currency", "STRING"), ("closed_days", "STRING"),
        ("manager_email", "STRING"))),
    Table("bookings", (
        ("booking_id", "STRING"), ("venue_id", "STRING"), ("guest_email", "STRING"), ("created_at", "TIMESTAMP"),
        ("updated_at", "TIMESTAMP"), ("booking_date", "DATE"), ("status", "STRING"), ("amount", "NUMERIC"),
        ("currency", "STRING"))),
    Table("payments", (
        ("payment_id", "STRING"), ("booking_id", "STRING"), ("created_at", "TIMESTAMP"), ("type", "STRING"),
        ("status", "STRING"), ("amount", "NUMERIC"), ("currency", "STRING"))),
    Table("fee_rates", (
        ("venue_id", "STRING"), ("rate_pct", "NUMERIC"), ("effective_from", "DATE"), ("effective_to", "DATE"))),
)}
