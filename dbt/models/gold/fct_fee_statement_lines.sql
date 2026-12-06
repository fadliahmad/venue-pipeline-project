-- One line per venue, month and fee rate. A month with a rate change has two lines.
select
    venue_id
    , payment_month_local as statement_month
    , rate_pct
    , rate_effective_from
    , min(payment_date_local) as first_payment_date
    , max(payment_date_local) as last_payment_date
    , countif(type = 'charge') as charge_count
    , countif(type = 'refund') as refund_count
    , sum(if(type = 'charge', amount, 0)) as paid_charges
    , sum(if(type = 'refund', amount, 0)) as paid_refunds
    , sum(signed_amount) as net_paid
    , sum(fee_amount_unrounded) as fee_amount_unrounded
from {{ ref('fct_payment_fees') }}
where rate_pct is not null
group by venue_id, payment_month_local, rate_pct, rate_effective_from
