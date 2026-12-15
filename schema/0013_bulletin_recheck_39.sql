-- Vol. 60, No. 39 was read with no CBP notices found (new file name 26_1202_bulletin_vol_60_no_39.pdf).
-- Remove the record so the next run reads it again and leaves a diagnostics sample of its text.
DELETE FROM item_entities WHERE item_id = '0f420185a13586781b7718711d1d4b33bf1c93b0';
DELETE FROM items WHERE item_id = '0f420185a13586781b7718711d1d4b33bf1c93b0';
