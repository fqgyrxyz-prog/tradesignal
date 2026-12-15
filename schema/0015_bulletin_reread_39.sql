-- Vol. 60, No. 39 holds only a Federal Circuit opinion (no CBP notices). Remove the record once more so the
-- next run reads it with the court-decision parser and lists the reprinted appeal in the issue summary.
DELETE FROM item_entities WHERE item_id = '0f420185a13586781b7718711d1d4b33bf1c93b0';
DELETE FROM items WHERE item_id = '0f420185a13586781b7718711d1d4b33bf1c93b0';
