-- Daily SN8 conviction lock history (/v1/subnets/conviction/history), one row per run, page and snapshot.
-- amount_locked / amount_tao / conviction are rao strings, same conversion as sync_dune.rao().
-- read_json errors when the glob matches nothing, and older bronze snapshots have no history file,
-- so that case is zero rows instead of a failed build.
{% set pattern = env_var('BRONZE_PATH', 'data/bronze') ~ '/raw/*/*/*/*/*_taostats_v1_subnets_conviction_history.json.gz' %}
{% if execute %}
  {% set n = run_query("select count(*) from glob('" ~ pattern ~ "')").columns[0].values()[0] %}
{% else %}
  {% set n = 0 %}
{% endif %}
{% if n | int == 0 %}
select
    cast(null as varchar) as run_id,
    cast(null as timestamp) as run_started_at,
    cast(null as integer) as call_seq,
    cast(null as varchar) as coldkey,
    cast(null as varchar) as hotkey,
    cast(null as integer) as netuid,
    cast(null as timestamp) as ts,
    cast(null as bigint) as block_number,
    cast(null as decimal(38, 9)) as alpha_locked,
    cast(null as decimal(38, 9)) as tao_locked,
    cast(null as decimal(38, 9)) as conviction,
    cast(null as integer) as perpetual,
    cast(null as integer) as is_owner_hotkey,
    cast(null as integer) as is_owner_coldkey,
    cast(null as timestamp) as fetched_at
where false
{% else %}
select
    {{ run_id('filename') }}                              as run_id,
    {{ run_started_at('filename') }}                      as run_started_at,
    {{ call_seq('filename') }}                            as call_seq,
    d ->> 'coldkey'                                       as coldkey,
    d ->> 'hotkey'                                        as hotkey,
    cast(d ->> 'netuid' as integer)                       as netuid,
    {{ to_ts("d ->> 'timestamp'") }}                      as ts,
    cast(d ->> 'block_number' as bigint)                  as block_number,
    {{ rao("d ->> 'amount_locked'") }}                    as alpha_locked,
    {{ rao("d ->> 'amount_tao'") }}                       as tao_locked,
    {{ rao("d ->> 'conviction'") }}                       as conviction,
    case when cast(d ->> 'perpetual' as boolean) then 1 else 0 end as perpetual,
    case when cast(d ->> 'is_owner_hotkey' as boolean) then 1 else 0 end as is_owner_hotkey,
    case when cast(d ->> 'is_owner_coldkey' as boolean) then 1 else 0 end as is_owner_coldkey,
    cast(json ->> '$.fetched_at' as timestamp)            as fetched_at
from (
    select filename, json, unnest(cast(json -> '$.body.data' as json[])) as d
    from read_json_objects('{{ pattern }}', filename=true)
    where {{ not_local('filename') }}
)
{% endif %}
