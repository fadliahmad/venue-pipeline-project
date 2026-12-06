-- How far the data reaches. The latest change in the source, not the time we
-- copied it: an extract taken at 18:00 holds nothing after 18:00 however late we
-- load it. Report and statement jobs hold their output until this passes the end
-- of the period they cover.
select
    greatest(
        (select max(updated_at) from {{ ref('std_bookings') }})
        , (select max(created_at) from {{ ref('std_payments') }})
    ) as data_as_of
    , (select max(_extracted_at) from {{ ref('std_bookings') }}) as extracted_at
