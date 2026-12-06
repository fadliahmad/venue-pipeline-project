{#
  Bondi Terrace week by week, by visit week, to see whether the before/after
  difference is a step at 20 October or a trend that started earlier.

  Run: dbt compile --select bondi_minimum_spend_weekly, then run the
  SQL in dbt/target/compiled/... in the BigQuery console.
#}
with payments as (
    select booking_id, sum(if(status = 'paid', signed_amount, 0)) as net_paid
    from {{ ref('std_payments') }}
    group by booking_id
)

select
    date_trunc(b.booking_date, week(monday)) as visit_week
    , date_trunc(b.booking_date, week(monday)) >= date '2026-10-19' as after_change
    , count(*) as bookings
    , round(avg(b.amount), 2) as avg_booking_value
    , min(b.amount) as min_booking_value
    , countif(b.status = 'completed') as visits
    , countif(b.status = 'no_show') as no_shows
    , round(safe_divide(countif(b.status = 'no_show'), countif(b.status in ('completed', 'no_show'))), 3)
        as no_show_rate
    , countif(b.status = 'cancelled') as cancellations
    , round(countif(b.status = 'cancelled') / count(*), 3) as cancel_rate
    , sum(coalesce(p.net_paid, 0)) as net_revenue
from {{ ref('std_bookings') }} as b
left join payments as p
    using (booking_id)
where b.venue_id = 'V04'
    and b.is_venue_currency
    -- Full weeks only: 7 Sep to 15 Nov (the extract ends on 17 Nov). The week of
    -- 19 Oct counts as after: only its Monday is before the change.
    and b.booking_date between date '2026-09-07' and date '2026-11-15'
group by visit_week, after_change
order by visit_week
