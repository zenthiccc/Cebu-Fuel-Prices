select product, product_group, sort_order
from {{ ref('products') }}
