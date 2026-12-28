-- Small integer fixture only. Compare every zero-, one- and two-row removal.
-- Target IDs are original CSV record positions. Retain at least one row.
WITH target AS (SELECT id, days FROM observations WHERE year = 2026),
ref AS (SELECT sum(days) AS total, count(*) AS n FROM observations WHERE year = 2025),
choices(k, a, b) AS (
    SELECT 0, NULL, NULL
    UNION ALL SELECT 1, id, NULL FROM target
    UNION ALL SELECT 2, x.id, y.id FROM target x JOIN target y ON x.id < y.id
),
remaining AS (
    SELECT k, a, b, sum(days) AS total, count(*) AS n
    FROM choices JOIN target ON id IS NOT a AND id IS NOT b
    GROUP BY k, a, b
)
SELECT k, a, b, r.total, r.n,
       CASE WHEN r.total * ref.n > ref.total * r.n THEN 'reversal'
            WHEN r.total * ref.n = ref.total * r.n THEN 'tie'
            ELSE 'holds' END AS outcome
FROM remaining r CROSS JOIN ref
ORDER BY k, a, b
