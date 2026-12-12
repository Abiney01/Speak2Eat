-- Idempotent post-push indexes and table-scoped CHECK constraints.
-- Applied by scripts/init.sh, scripts/init.ps1, and test_order_schema_constraints.py.

CREATE INDEX IF NOT EXISTS ix_dish_embeddings_embedding_hnsw
  ON dish_embeddings USING hnsw (embedding vector_cosine_ops);

DO $$ BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_order_items_quantity_positive'
      AND conrelid = 'order_items'::regclass
  ) THEN
    ALTER TABLE order_items
      ADD CONSTRAINT chk_order_items_quantity_positive CHECK (quantity > 0);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_order_items_price_paise_nonneg'
      AND conrelid = 'order_items'::regclass
  ) THEN
    ALTER TABLE order_items
      ADD CONSTRAINT chk_order_items_price_paise_nonneg CHECK (price_paise >= 0);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_orders_total_paise_nonneg'
      AND conrelid = 'orders'::regclass
  ) THEN
    ALTER TABLE orders
      ADD CONSTRAINT chk_orders_total_paise_nonneg CHECK (total_paise >= 0);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_preferences_budget_min_nonneg'
      AND conrelid = 'preferences'::regclass
  ) THEN
    ALTER TABLE preferences
      ADD CONSTRAINT chk_preferences_budget_min_nonneg
      CHECK (budget_min_paise IS NULL OR budget_min_paise >= 0);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_preferences_budget_max_bounds'
      AND conrelid = 'preferences'::regclass
  ) THEN
    ALTER TABLE preferences
      ADD CONSTRAINT chk_preferences_budget_max_bounds
      CHECK (budget_max_paise IS NULL OR (budget_max_paise >= 0 AND budget_max_paise <= 5000000));
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_preferences_budget_range_valid'
      AND conrelid = 'preferences'::regclass
  ) THEN
    ALTER TABLE preferences
      ADD CONSTRAINT chk_preferences_budget_range_valid
      CHECK (budget_min_paise IS NULL OR budget_max_paise IS NULL OR budget_max_paise >= budget_min_paise);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_favorite_dishes_price_paise_nonneg'
      AND conrelid = 'favorite_dishes'::regclass
  ) THEN
    ALTER TABLE favorite_dishes
      ADD CONSTRAINT chk_favorite_dishes_price_paise_nonneg CHECK (price_paise >= 0);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_favorite_dishes_order_count_nonneg'
      AND conrelid = 'favorite_dishes'::regclass
  ) THEN
    ALTER TABLE favorite_dishes
      ADD CONSTRAINT chk_favorite_dishes_order_count_nonneg CHECK (order_count >= 0);
  END IF;
END $$;

CREATE OR REPLACE VIEW user_mood_dish_stats AS
SELECT
  o.user_id,
  o.provider,
  o.restaurant_id,
  oi.item_id,
  MAX(oi.name) AS name,
  m.mood_tag,
  COUNT(DISTINCT o.id)::int AS order_count,
  MAX(o.placed_at) AS last_ordered_at
FROM orders o
JOIN order_items oi ON oi.order_id = o.id
CROSS JOIN LATERAL unnest(o.mood_tags) AS m(mood_tag)
WHERE o.status IN ('PLACED', 'SIMULATED')
GROUP BY o.user_id, o.provider, o.restaurant_id, oi.item_id, m.mood_tag;
