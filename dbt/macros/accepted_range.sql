{% test accepted_range(model, column_name, min_value=None, max_value=None) %}

select *
from {{ model }}
where
  1=1
  and (
    {% if min_value is not none %}
      {{ column_name }} < {{ min_value }}
    {% else %}
      false
    {% endif %}
    or
    {% if max_value is not none %}
      {{ column_name }} > {{ max_value }}
    {% else %}
      false
    {% endif %}
  )

{% endtest %}


