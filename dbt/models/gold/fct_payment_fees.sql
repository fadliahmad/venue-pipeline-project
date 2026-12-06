-- Paid payments with the fee rate in effect on the local date they were made.
-- Pending and void payments earn no fee.
with paid as (
    select * from {{ ref('std_payments') }}
    where status = 'paid'
)

, rate_matches as (
    select
        p.payment_id
        , count(*) as rate_match_count
        , any_value(r.rate_pct) as rate_pct
        , any_value(r.effective_from) as rate_effective_from
    from paid as p
    inner join {{ ref('std_fee_rates') }} as r
        on p.venue_id = r.venue_id
        and p.payment_date_local >= r.effective_from
        and (r.effective_to is null or p.payment_date_local < r.effective_to)
    group by p.payment_id
)

select
    p.payment_id
    , p.booking_id
    , p.venue_id
    , p.created_at
    , p.payment_date_local
    , p.payment_month_local
    , p.type
    , p.amount
    , p.signed_amount
    , p.currency
    , p.venue_currency
    , p.is_venue_currency
    , coalesce(m.rate_match_count, 0) as rate_match_count
    -- Only a single matching rate is usable. Zero or several hold the statement.
    , if(m.rate_match_count = 1, m.rate_pct, null) as rate_pct
    , if(m.rate_match_count = 1, m.rate_effective_from, null) as rate_effective_from
    , if(m.rate_match_count = 1, p.signed_amount * m.rate_pct / 100, null) as fee_amount_unrounded
from paid as p
left join rate_matches as m
    using (payment_id)
where p.venue_id is not null
