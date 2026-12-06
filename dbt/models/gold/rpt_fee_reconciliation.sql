-- Our statements next to finance's control totals, for every month finance sent.
select
    coalesce(s.venue_id, f.venue_id) as venue_id
    , coalesce(s.statement_month, f.month) as statement_month
    , s.currency as our_currency
    , f.currency as finance_currency
    , s.fee_amount as our_fee
    , f.fee_amount as finance_fee
    , f.fee_amount - s.fee_amount as difference
    , case
        when s.venue_id is null then 'missing_from_ours'
        when f.venue_id is null then 'missing_from_finance'
        when s.currency != f.currency then 'currency_differs'
        when s.fee_amount = f.fee_amount then 'match'
        else 'differs'
    end as reconciliation_status
from {{ ref('fct_fee_statements') }} as s
full outer join {{ ref('finance_control_totals') }} as f
    on s.venue_id = f.venue_id
    and s.statement_month = f.month
where f.month is not null
    or s.statement_month in (select distinct month from {{ ref('finance_control_totals') }})
