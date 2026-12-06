-- Every booking at a known venue is a new booking on exactly one date.
select aggregated, source
from (
    select
        (select sum(new_bookings) from {{ ref('agg_venue_daily') }}) as aggregated
        , (select count(*) from {{ ref('std_bookings') }} where is_known_venue) as source
)
where aggregated != source
