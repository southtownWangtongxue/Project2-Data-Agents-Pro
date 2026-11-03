---
type: metric-definition
title: 活跃客户
tags: [指标, 客户]
generated:
  by: openwiki/0.7.2
  at: "2026-11-02T00:00:00Z"
---

# 活跃客户

活跃客户指最近 30 天内有成功订单的客户。

## 口径

按 `orders.created_at` 过滤最近 30 天，排除已取消订单。

```sql
select customer_id
from orders
where status = 'paid'
  and created_at >= now() - interval '30 days'
```

## 注意事项

同一客户只计一次，按 `customer_id` 去重。
