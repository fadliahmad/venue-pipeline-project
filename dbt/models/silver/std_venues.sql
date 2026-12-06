select
    trim(venue_id) as venue_id
    , trim(venue_name) as venue_name
    , city
    , country
    , trim(timezone) as timezone
    -- Kept only for the utc_offset check in dq_issues. A fixed offset is wrong for
    -- part of the year wherever there is daylight saving, so nothing uses it.
    , utc_offset as utc_offset_listed
    , upper(trim(currency)) as currency
    , array(
        select trim(day) from unnest(split(closed_days, ',')) as day where trim(day) != ''
    ) as closed_days
    , manager_email
    , _extracted_at
from {{ source('bronze', 'venues') }}
