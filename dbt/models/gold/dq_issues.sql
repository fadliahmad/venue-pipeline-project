{#
  One row per data problem found. The report and statement jobs read this table:

    severity  hold   the output it applies to is not published; an alert says why
              alert  the output is published, with the problem handled as described
    applies_to       daily_report, fee_statement or all
    venue_id         null means the problem cannot be tied to one venue
    affected_date    local date for daily reports; null means every date
    affected_month   local month (YYYY-MM) for statements; null means every month
#}


with bookings as (select * from {{ ref('std_bookings') }})
, payments as (select * from {{ ref('std_payments') }})
, venues as (select * from {{ ref('std_venues') }})
, freshness as (select * from {{ ref('meta_data_freshness') }})

-- Same booking_id more than once in the source. We keep the latest updated_at.
, duplicate_bookings as (
    select
        'duplicate_booking_rows' as check_name
        , 'alert' as severity
        , 'daily_report' as applies_to
        , venue_id
        , created_date_local as affected_date
        , cast(null as string) as affected_month
        , booking_id as entity_id
        , if(source_version_count = 1
            , format('%d identical rows; counted once', source_row_count)
            , format('%d rows with %d different versions; used the latest (updated %t, status %s)',
                source_row_count, source_version_count, updated_at, status)
        ) as detail
    from bookings
    where source_row_count > 1
)

-- Same payment_id more than once. Identical copies are counted once; copies
-- that disagree mean we do not know the real payment, so the statement is held.
, duplicate_payments as (
    select
        if(source_version_count = 1, 'duplicate_payment_rows', 'conflicting_payment_rows')
        , if(source_version_count = 1, 'alert', 'hold')
        , 'fee_statement'
        , venue_id
        , cast(null as date)
        , payment_month_local
        , payment_id
        , if(source_version_count = 1
            , format('%d identical rows of a %s %s of %s %s; counted once',
                source_row_count, status, type, cast(amount as string), currency)
            , format('%d rows with %d different versions', source_row_count, source_version_count))
    from payments
    where source_row_count > 1
)

, nonstandard_status as (
    select
        'nonstandard_booking_status', 'alert', 'daily_report', venue_id
        , coalesce(cancelled_date_local, created_date_local), cast(null as string), booking_id
        , format("status '%s' read as '%s'", status_raw, status)
    from bookings
    where status_raw != status
        and status in ('confirmed', 'cancelled', 'completed', 'no_show')
)

-- A status we do not know cannot be counted as anything, on any date.
, unknown_status as (
    select
        'unknown_booking_status', 'hold', 'daily_report', venue_id
        , cast(null as date), cast(null as string), booking_id
        , format("status '%s' is not confirmed, cancelled, completed or no_show", status_raw)
    from bookings
    where status not in ('confirmed', 'cancelled', 'completed', 'no_show')
)

-- Bookings for a venue that is not in venues. They are in no report.
, unknown_venue as (
    select
        'booking_unknown_venue', 'alert', 'all', cast(null as string)
        , date(created_at), cast(null as string), booking_id
        , format("venue_id %s is not in venues; left out of every report (%s %s, made %t UTC)",
            coalesce(venue_id, 'is empty and'), cast(amount as string), currency, created_at)
    from bookings
    where not is_known_venue
)

, booking_currency as (
    select
        'booking_currency_mismatch', 'alert', 'daily_report', venue_id
        , created_date_local, cast(null as string), booking_id
        , format('amount %s %s, but the venue reports in %s; counted as a new booking, left out of booked value',
            cast(amount as string), currency, venue_currency)
    from bookings
    where is_known_venue and not is_venue_currency
)

-- A fee must be in the venue's currency, and we have no exchange rates.
, payment_currency as (
    select
        'payment_currency_mismatch', 'hold', 'fee_statement', venue_id
        , cast(null as date), payment_month_local, payment_id
        , format('%s %s %s in %s; the venue is billed in %s', status, type, cast(amount as string), currency, venue_currency)
    from payments
    where has_booking and not is_venue_currency and status = 'paid'
)

, payment_orphan as (
    select
        'payment_without_booking', 'alert', 'fee_statement', cast(null as string)
        , cast(null as date), cast(null as string), payment_id
        , format('booking %s does not exist (or has no venue), so the payment cannot be billed', booking_id)
    from payments
    where venue_id is null
)

, payment_rate as (
    select
        if(rate_match_count = 0, 'fee_rate_missing', 'fee_rate_ambiguous'), 'hold', 'fee_statement', venue_id
        , cast(null as date), payment_month_local, payment_id
        , format('%d fee rates apply on %t', rate_match_count, payment_date_local)
    from {{ ref('fct_payment_fees') }}
    where rate_match_count != 1
)

-- Pending charges earn no fee yet. If they are paid later they count in the
-- month they were made, so a statement sent now may be too low.
, pending as (
    select
        'pending_payments', 'alert', 'fee_statement', venue_id
        , cast(null as date), payment_month_local, cast(null as string)
        , format('%d pending %s(s) totalling %s %s are not in the fee; if they are paid later, this statement is too low',
            count(*), type, cast(sum(amount) as string), any_value(currency))
    from payments
    where status = 'pending' and venue_id is not null
    group by venue_id, payment_month_local, type
)

, over_refunded as (
    select
        'refund_exceeds_charges', 'alert', 'fee_statement', venue_id
        , cast(null as date), cast(null as string), booking_id
        , format('paid refunds %s exceed paid charges %s', cast(refunds as string), cast(charges as string))
    from (
        select
            booking_id, any_value(venue_id) as venue_id
            , sum(if(type = 'charge' and status = 'paid', amount, 0)) as charges
            , sum(if(type = 'refund' and status = 'paid', amount, 0)) as refunds
        from payments
        group by booking_id
    )
    where refunds > charges
)

-- Completed visits on a day the venue says it is closed.
, closed_day as (
    select
        'visit_on_closed_day', 'alert', 'daily_report', b.venue_id
        , b.booking_date, cast(null as string), b.booking_id
        , format('%s visit on %t, a %s; the venue is closed on %s',
            b.status, b.booking_date, format_date('%A', b.booking_date), array_to_string(v.closed_days, ', '))
    from bookings as b
    inner join venues as v
        using (venue_id)
    where format_date('%a', b.booking_date) in unnest(v.closed_days)
        and b.status in ('completed', 'no_show')
)

-- Visit dates that are over in the venue's time zone, but the booking still says
-- confirmed: the outcome was never recorded, so visits may be undercounted.
, unresolved_visits as (
    select
        'visit_outcome_missing', 'alert', 'daily_report', b.venue_id
        , b.booking_date, cast(null as string), cast(null as string)
        , format('%d booking(s) for this date are still confirmed after the day ended; not counted as visits',
            count(*))
    from bookings as b
    cross join freshness as f
    where b.is_known_venue
        and b.status = 'confirmed'
        and b.booking_date < date(f.data_as_of, b.venue_timezone)
    group by b.venue_id, b.booking_date
)

, visit_before_booking as (
    select
        'visit_before_booking', 'alert', 'daily_report', venue_id
        , created_date_local, cast(null as string), booking_id
        , format('visit date %t is before the booking was made (%t local)', booking_date, created_date_local)
    from bookings
    where booking_date < created_date_local
)

-- venues.utc_offset is one fixed number. Where the real offset moves with
-- daylight saving, it is wrong for part of the year. We use the IANA time zone;
-- this only flags months where the listed offset would have shifted dates.
-- venues.utc_offset is one fixed number. Where the real offset moves with
-- daylight saving, it is wrong for part of the year. We use the IANA time zone;
-- this flags each month in which the listed offset would have been wrong.
, payment_offsets as (
    select
        p.venue_id
        , p.payment_month_local
        , v.timezone
        , v.utc_offset_listed
        , {{ utc_offset_minutes('p.created_at', 'v.timezone') }} as real_offset
        , {{ parse_utc_offset('v.utc_offset_listed') }} as listed_offset
    from payments as p
    inner join venues as v
        using (venue_id)
)

, offset_listed as (
    select
        'utc_offset_differs', 'alert', 'all', venue_id
        , cast(null as date), payment_month_local, cast(null as string)
        , format('venues.utc_offset says %s, but the real offset in %s was %s (%s); dates use the time zone %s',
            any_value(utc_offset_listed), payment_month_local,
            string_agg(distinct {{ format_utc_offset('real_offset') }}, ' and '),
            if(countif(real_offset = listed_offset) = 0, 'all month', 'for part of the month'),
            any_value(timezone))
    from payment_offsets
    group by venue_id, payment_month_local
    having countif(real_offset != listed_offset) > 0
)

, rate_overlap as (
    select
        'fee_rate_overlap', 'hold', 'fee_statement', a.venue_id
        , cast(null as date), cast(null as string), cast(null as string)
        , format('rates %s%% (from %t) and %s%% (from %t) overlap',
            cast(a.rate_pct as string), a.effective_from, cast(b.rate_pct as string), b.effective_from)
    from {{ ref('std_fee_rates') }} as a
    inner join {{ ref('std_fee_rates') }} as b
        on a.venue_id = b.venue_id
        and a.effective_from < b.effective_from
        and (a.effective_to is null or a.effective_to > b.effective_from)
)

select * from duplicate_bookings
union all select * from duplicate_payments
union all select * from nonstandard_status
union all select * from unknown_status
union all select * from unknown_venue
union all select * from booking_currency
union all select * from payment_currency
union all select * from payment_orphan
union all select * from payment_rate
union all select * from pending
union all select * from over_refunded
union all select * from closed_day
union all select * from unresolved_visits
union all select * from visit_before_booking
union all select * from offset_listed
union all select * from rate_overlap
