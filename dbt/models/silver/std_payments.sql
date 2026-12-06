-- One row per payment. Exact copies of a payment are collapsed. Copies that
-- disagree are kept as one row too, but dq_issues holds the venue's statement.
with ranked as (
    select
        *
        , count(*) over (partition by payment_id) as source_row_count
        , count(distinct to_json_string(struct(booking_id, created_at, type, status, amount, currency)))
            over (partition by payment_id) as source_version_count
        , row_number() over (
            partition by payment_id
            order by created_at desc, to_json_string(struct(type, status, amount, currency)) desc
        ) as version_rank
    from {{ source('bronze', 'payments') }}
)

select
    p.payment_id
    , p.booking_id
    , b.booking_id is not null as has_booking
    , b.venue_id
    , b.venue_timezone
    , b.venue_currency
    , p.created_at
    , date(p.created_at, b.venue_timezone) as payment_date_local
    , format_date('%Y-%m', date(p.created_at, b.venue_timezone)) as payment_month_local
    , lower(trim(p.type)) as type
    , lower(trim(p.status)) as status
    , p.amount
    , case lower(trim(p.type))
        when 'charge' then p.amount
        when 'refund' then -p.amount
    end as signed_amount
    , upper(trim(p.currency)) as currency
    , upper(trim(p.currency)) = b.venue_currency as is_venue_currency
    , p.source_row_count
    , p.source_version_count
    , p._extracted_at
from ranked as p
left join {{ ref('std_bookings') }} as b
    on p.booking_id = b.booking_id
where p.version_rank = 1
