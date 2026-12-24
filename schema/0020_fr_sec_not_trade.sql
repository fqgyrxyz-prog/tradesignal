-- 0020 (monitor 2026-12-24): SEC document 2026-26206 (Regulation NMS "trade-through" rule) was marked trade-relevant
-- because its title contains "trade". Keyword matches no longer count for SEC, CFTC and FTC documents.
UPDATE fr_documents SET trade_relevant = 0
 WHERE trade_relevant = 1
   AND agencies IS NOT NULL
   AND (agencies LIKE '%Securities and Exchange Commission%' OR agencies LIKE '%Commodity Futures Trading Commission%'
        OR agencies LIKE '%Federal Trade Commission%')
   AND NOT (agencies LIKE '%International Trade%' OR agencies LIKE '%Customs and Border Protection%'
            OR agencies LIKE '%Trade Representative%' OR agencies LIKE '%Industry and Security%'
            OR agencies LIKE '%Foreign Assets Control%' OR agencies LIKE '%Foreign-Trade Zones%');
