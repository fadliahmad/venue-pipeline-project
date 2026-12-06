-- One fee statement per venue and local month. The fee is rounded once, on the
-- total, so per-payment rounding cannot add up to a few cents of drift.
-- BigQuery rounds NUMERIC halves away from zero (12.345 -> 12.35).
select
    l.venue_id
    , v.venue_name
    , l.statement_month
    , v.currency
    , sum(l.charge_count) as charge_count
    , sum(l.refund_count) as refund_count
    , sum(l.paid_charges) as paid_charges
    , sum(l.paid_refunds) as paid_refunds
    , sum(l.net_paid) as net_paid
    , sum(l.fee_amount_unrounded) as fee_amount_unrounded
    , round(sum(l.fee_amount_unrounded), 2) as fee_amount
    , count(*) as rate_count
from {{ ref('fct_fee_statement_lines') }} as l
inner join {{ ref('std_venues') }} as v
    using (venue_id)
group by l.venue_id, v.venue_name, l.statement_month, v.currency
