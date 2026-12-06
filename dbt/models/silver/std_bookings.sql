-- One row per booking. The source holds some bookings more than once: either
-- exact copies, or an older and a newer version of the same booking. The row
-- with the latest updated_at is the booking's current state.
with ranked as (
    select
        *
        , count(*) over (partition by booking_id) as source_row_count
        , count(distinct to_json_string(struct(
            venue_id, guest_email, created_at, updated_at, booking_date, status, amount, currency
        ))) over (partition by booking_id) as source_version_count
        , row_number() over (
            partition by booking_id
            order by updated_at desc, to_json_string(struct(status, amount, currency)) desc
        ) as version_rank
    from {{ source('bronze', 'bookings') }}
)

, latest as (
    select
        booking_id
        , nullif(trim(venue_id), '') as venue_id
        , guest_email
        , created_at
        , updated_at
        , booking_date
        , status as status_raw
        , lower(trim(status)) as status
        , amount
        , upper(trim(currency)) as currency
        , source_row_count
        , source_version_count
        , _extracted_at
    from ranked
    where version_rank = 1
)

select
    b.booking_id
    , b.venue_id
    , v.venue_id is not null as is_known_venue
    , v.timezone as venue_timezone
    , v.currency as venue_currency
    , b.guest_email
    , b.created_at
    , b.updated_at
    , date(b.created_at, v.timezone) as created_date_local
    -- The source has no cancelled_at. updated_at is the best proxy while the
    -- booking is cancelled: nothing should change a booking after cancellation.
    , if(b.status = 'cancelled', date(b.updated_at, v.timezone), null) as cancelled_date_local
    , b.booking_date
    , b.status
    , b.status_raw
    , b.amount
    , b.currency
    , b.currency = v.currency as is_venue_currency
    , b.source_row_count
    , b.source_version_count
    , b._extracted_at
from latest as b
left join {{ ref('std_venues') }} as v
    on b.venue_id = v.venue_id
