-- Every paid payment in a statement is in the venue's currency. Payments in
-- another currency are held by dq_issues; if one reaches a statement, the fee is
-- the sum of two currencies.
select payment_id, currency, venue_currency
from {{ ref('fct_payment_fees') }}
where rate_pct is not null
    and not is_venue_currency
    and payment_month_local in (
        select statement_month from {{ ref('fct_fee_statements') }}
    )
    and venue_id not in (
        select venue_id from {{ ref('dq_issues') }}
        where check_name = 'payment_currency_mismatch'
    )
