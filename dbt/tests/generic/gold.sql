-- Row count between min and max (inclusive). Fails on an empty mart, which replaces the in-script empty check.
{% test row_count_between(model, min=1, max=none) %}
select n from (select count(*) as n from {{ model }})
where n < {{ min }}{% if max is not none %} or n > {{ max }}{% endif %}
{% endtest %}

-- Every non-null value > 0 (reserve alpha, totals).
{% test positive(model, column_name) %}
select {{ column_name }} from {{ model }} where {{ column_name }} <= 0
{% endtest %}
