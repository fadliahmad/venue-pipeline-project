{# Minutes east of UTC for a timestamp in an IANA time zone, e.g. +480 for Asia/Makassar. #}
{% macro utc_offset_minutes(ts, tz) -%}
    datetime_diff(datetime({{ ts }}, {{ tz }}), datetime({{ ts }}, 'UTC'), minute)
{%- endmacro %}

{# The venues.utc_offset text ('+05:30', '-08:00') as minutes east of UTC. #}
{% macro parse_utc_offset(text) -%}
    (if(substr({{ text }}, 1, 1) = '-', -1, 1)
        * (cast(substr({{ text }}, 2, 2) as int64) * 60 + cast(substr({{ text }}, 5, 2) as int64)))
{%- endmacro %}

{# Minutes east of UTC back to '+05:30' text. #}
{% macro format_utc_offset(minutes) -%}
    format('%s%02d:%02d', if({{ minutes }} < 0, '-', '+'), div(abs({{ minutes }}), 60), mod(abs({{ minutes }}), 60))
{%- endmacro %}
