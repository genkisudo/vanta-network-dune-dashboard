-- Shared silver helpers. They mirror sync_dune.py so silver gives the same values as today's Dune uploads.

-- rao -> TAO/alpha (÷1e9). Accepts strings or numbers; DOUBLE result, like sync_dune.rao().
{% macro rao(x) -%} (cast(nullif(cast({{ x }} as varchar), '') as decimal(38, 9)) / 1000000000) {%- endmacro %}

-- plain number (price, usd, root_prop), like sync_dune.num(): '' and NULL -> NULL
{% macro num(x) -%} try_cast(nullif(cast({{ x }} as varchar), '') as double) {%- endmacro %}

-- API timestamp ('2026-11-24T12:22:24.000Z') -> UTC TIMESTAMP truncated to seconds, like sync_dune.ts()
{% macro to_ts(x) -%} date_trunc('second', cast(nullif(cast({{ x }} as varchar), '') as timestamptz) at time zone 'UTC') {%- endmacro %}

-- run folder from the file path: raw/YYYY/MM/DD/<run>/NNN_... -> '<YYYYMMDDTHHMMSSZ>[_gh<run_id>-<attempt>]'
{% macro run_id(filename) -%} regexp_extract({{ filename }}, '/raw/[0-9]{4}/[0-9]{2}/[0-9]{2}/([^/]+)/', 1) {%- endmacro %}

-- run start time, from the first 16 characters of the run folder
{% macro run_started_at(filename) -%} strptime(left({{ run_id(filename) }}, 16), '%Y%m%dT%H%M%SZ') {%- endmacro %}

-- call order within the run (NNN prefix): pairs each account call with the price call made right after it
{% macro call_seq(filename) -%} cast(regexp_extract({{ filename }}, '/([0-9]{3})_[^/]*$', 1) as integer) {%- endmacro %}

-- local runs never count (they are never uploaded, but guard anyway)
{% macro not_local(filename) -%} {{ run_id(filename) }} not like '%\_local' escape '\' {%- endmacro %}

-- Gold: the newest complete run (int_complete_runs), the same for every mart. Never union runs.
{% macro latest_run() -%} (select max(run_id) from {{ ref('int_complete_runs') }}) {%- endmacro %}
