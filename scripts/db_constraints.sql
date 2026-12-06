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
END $$;
