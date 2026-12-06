-- Daily report metrics per venue and local date. Every date is the venue's own
-- calendar date, so a booking at 23:30 in Sydney counts on the Sydney day.
with bookings as (
    select * from {{ ref('std_bookings') }}
    where is_known_venue
)

, events as (
    -- New bookings: made on the date.
    select
        venue_id
        , created_date_local as report_date
        , 1 as new_bookings
        , if(is_venue_currency, amount, 0) as booked_value
        -- Counted as a new booking but left out of booked value: the amount is in
        -- another currency and the venue's report is in its own.
        , if(is_venue_currency, 0, 1) as booked_value_excluded_bookings
        , 0 as cancellations
        , 0 as visits
        , 0 as visits_unresolved
    from bookings

    union all

    -- Cancellations: bookings whose cancellation happened on the date.
    select venue_id, cancelled_date_local, 0, 0, 0, 1, 0, 0
    from bookings
    where status = 'cancelled'

    union all

    -- Visits: bookings for the date that were completed. Bookings for the date
    -- still marked confirmed have no outcome yet, and are counted separately.
    select
        venue_id, booking_date, 0, 0, 0, 0
        , if(status = 'completed', 1, 0)
        , if(status = 'confirmed', 1, 0)
    from bookings
    where status in ('completed', 'confirmed')
)

select
    venue_id
    , report_date
    , sum(new_bookings) as new_bookings
    , sum(booked_value) as booked_value
    , sum(booked_value_excluded_bookings) as booked_value_excluded_bookings
    , sum(cancellations) as cancellations
    , sum(visits) as visits
    , sum(visits_unresolved) as visits_unresolved
from events
group by venue_id, report_date
