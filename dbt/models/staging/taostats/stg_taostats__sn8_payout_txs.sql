-- Cached SN8 payout extrinsics (/v1/extrinsics?hash=), from the newest sn8_payout_txs seed file.
-- read_json_objects errors when the glob matches nothing, and older bronze snapshots have no seed file yet,
-- so that case is zero rows instead of a failed build.
{% set pattern = env_var('BRONZE_PATH', 'data/bronze') ~ '/seed/*/*/*/sn8_payout_txs_*.json.gz' %}
{% if execute %}
  {% set n = run_query("select count(*) from glob('" ~ pattern ~ "')").columns[0].values()[0] %}
{% else %}
  {% set n = 0 %}
{% endif %}
{% if n | int == 0 %}
select
    cast(null as varchar) as tx_hash,
    cast(null as timestamp) as tx_ts,
    cast(null as bigint) as block_number,
    cast(null as varchar) as extrinsic_id,
    cast(null as varchar) as signer,
    cast(null as varchar) as recipient,
    cast(null as decimal(38, 9)) as alpha
where false
{% else %}
with seed_file as (
    select json, filename
    from read_json_objects('{{ pattern }}', filename=true)
    qualify row_number() over (order by filename desc) = 1
),
entries as (
    select unnest(map_entries(cast(json as map(varchar, json)))) as kv
    from seed_file
)
select
    kv.key                                                        as tx_hash,
    {{ to_ts("kv.value ->> 'timestamp'") }}                       as tx_ts,
    cast(kv.value ->> 'block_number' as bigint)                   as block_number,
    kv.value ->> 'id'                                             as extrinsic_id,
    kv.value ->> 'signer_address'                                 as signer,
    kv.value -> 'args' ->> 'destination_coldkey'                  as recipient,
    {{ rao("kv.value -> 'args' ->> 'alpha_amount'") }}            as alpha
from entries
{% endif %}
