{#
  Did Bondi Terrace's 20% minimum-spend increase on 20 October 2026 pay off?

  Compares the 28 days before the change with the 28 days after, by visit date
  (booking_date), for Bondi and for every other venue as a comparison group.
  28 days each side means each window has exactly four of every weekday.

  Why visit date: no-shows and revenue only exist once the visit has happened.
  Grouping by the date a booking was made would show falling no-shows simply
  because recent bookings have not been visited yet.

  Run: dbt compile --select bondi_minimum_spend_before_after, then run
  the SQL in dbt/target/compiled/... in the BigQuery console.
#}
{% set change_date = "date '2026-10-20'" %}
{% set pre_start = "date '2026-09-22'" %}
{# Last complete local day in the extract (taken 2026-11-17 18:00 UTC). #}
{% set post_end = "date '2026-11-16'" %}

with payments as (
    select booking_id, sum(if(status = 'paid', signed_amount, 0)) as net_paid
    from {{ ref('std_payments') }}
    group by booking_id
)

, bookings as (
    select
        b.venue_id
        , if(b.booking_date >= {{ change_date }}, 'after', 'before') as period
        , b.status
        , b.amount
        , coalesce(p.net_paid, 0) as net_paid
    from {{ ref('std_bookings') }} as b
    left join payments as p
        using (booking_id)
    where b.is_known_venue
        -- Bookings in a foreign currency have a wrong amount (data problem 6 in the README).
        and b.is_venue_currency
        -- V03's data stops on 14 Nov (data problem 1): its last days would look empty.
        and not (b.venue_id = 'V03' and b.booking_date > date '2026-11-13')
        and b.booking_date between {{ pre_start }} and {{ post_end }}
)

, per_period as (
    select
        venue_id
        , period
        , count(*) as bookings
        , avg(amount) as avg_booking_value
        , stddev_samp(amount) as sd_booking_value
        , countif(status in ('completed', 'no_show')) as resolved_visits
        , countif(status = 'no_show') as no_shows
        , countif(status = 'cancelled') as cancellations
        , countif(status = 'confirmed') as outcome_missing
        , sum(net_paid) as net_revenue
    from bookings
    group by venue_id, period
)

, paired as (
    select
        b.venue_id
        , b.bookings as bookings_before
        , a.bookings as bookings_after
        , round(b.avg_booking_value, 2) as avg_value_before
        , round(a.avg_booking_value, 2) as avg_value_after
        , round(b.no_shows / b.resolved_visits, 4) as no_show_rate_before
        , round(a.no_shows / a.resolved_visits, 4) as no_show_rate_after
        , round(b.cancellations / b.bookings, 4) as cancel_rate_before
        , round(a.cancellations / a.bookings, 4) as cancel_rate_after
        , b.net_revenue as net_revenue_before
        , a.net_revenue as net_revenue_after
        , a.outcome_missing + b.outcome_missing as outcome_missing
        -- Welch t statistic for the change in average booking value.
        , (a.avg_booking_value - b.avg_booking_value)
            / sqrt(pow(a.sd_booking_value, 2) / a.bookings + pow(b.sd_booking_value, 2) / b.bookings)
            as avg_value_t
        -- Two-proportion z statistics (pooled). |z| > 1.96 is significant at 5%.
        , (a.no_shows / a.resolved_visits - b.no_shows / b.resolved_visits)
            / sqrt(
                ((a.no_shows + b.no_shows) / (a.resolved_visits + b.resolved_visits))
                * (1 - (a.no_shows + b.no_shows) / (a.resolved_visits + b.resolved_visits))
                * (1 / a.resolved_visits + 1 / b.resolved_visits)
            ) as no_show_z
        , (a.cancellations / a.bookings - b.cancellations / b.bookings)
            / sqrt(
                ((a.cancellations + b.cancellations) / (a.bookings + b.bookings))
                * (1 - (a.cancellations + b.cancellations) / (a.bookings + b.bookings))
                * (1 / a.bookings + 1 / b.bookings)
            ) as cancel_z
    from per_period as b
    inner join per_period as a
        on b.venue_id = a.venue_id
        and b.period = 'before'
        and a.period = 'after'
)

select
    venue_id
    , venue_id = 'V04' as is_bondi
    , bookings_before
    , bookings_after
    , round(bookings_after / bookings_before - 1, 3) as bookings_change
    , avg_value_before
    , avg_value_after
    , round(avg_value_after / avg_value_before - 1, 3) as avg_value_change
    , round(avg_value_t, 2) as avg_value_t
    , no_show_rate_before
    , no_show_rate_after
    , round(no_show_z, 2) as no_show_z
    , cancel_rate_before
    , cancel_rate_after
    , round(cancel_z, 2) as cancel_z
    , net_revenue_before
    , net_revenue_after
    , round(net_revenue_after / net_revenue_before - 1, 3) as net_revenue_change
    , outcome_missing
from paired
order by is_bondi desc, venue_id
