-- First live run (2026-12-15) took two 2019 yearly index PDFs (Vol. 53, No. 2 and No. 3) for issues.
-- Remove those two records; the fixed adapter skips index PDFs and old volumes.
DELETE FROM item_entities WHERE item_id IN ('8f2167046e6277a0fc2f68e78e36cf81ed19a3c2', '72dec1246f936299c4b72a65c14211d154206857');
DELETE FROM items WHERE item_id IN ('8f2167046e6277a0fc2f68e78e36cf81ed19a3c2', '72dec1246f936299c4b72a65c14211d154206857');
