-- Mirrors fetch_burns(): every SN8 burn_alpha call = newest burns seed (full cache) + raw burn pages, deduplicated
-- on burn_key in silver. Not tied to one run, because a raw run only holds the last ~2 h of burns.
select ts, block_number, extrinsic_id, hotkey, coldkey,
       cast(alpha_burned as double) as alpha_burned, cast(tao_value as double) as tao_value
from {{ ref('stg_taostats__burns') }}
order by block_number, coalesce(extrinsic_id, '')
