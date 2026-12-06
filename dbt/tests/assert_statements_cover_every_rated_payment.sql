-- Statement totals must equal the paid, rated payments they are built from.
-- A difference means a join dropped or duplicated payments.
select s.venue_id, s.statement_month, s.net_paid, p.net_paid as payments_net_paid
from {{ ref('fct_fee_statements') }} as s
inner join (
    select venue_id, payment_month_local as statement_month, sum(signed_amount) as net_paid
    from {{ ref('fct_payment_fees') }}
    where rate_pct is not null
    group by 1, 2
) as p
    using (venue_id, statement_month)
where s.net_paid != p.net_paid
