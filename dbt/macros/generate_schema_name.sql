-- Use the layer name (silver / intermediate / gold) as the schema, not "<target>_<layer>":
-- dev and prod are already separate DuckDB files, so no prefix is needed.
{% macro generate_schema_name(custom_schema_name, node) -%}
  {{ custom_schema_name if custom_schema_name else target.schema }}
{%- endmacro %}
