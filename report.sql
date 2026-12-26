CREATE VIEW summary AS
WITH activity AS (
    SELECT 1 + (step-1)/24 AS day, channel, SUM(volume) AS transactions,
           SUM(volume*fraud) AS cases, SUM(volume*alert) AS alerts,
           SUM(volume*alert*fraud) AS hits, SUM(volume*source_flag) AS flags,
           SUM(volume*source_flag*fraud) AS flag_hits,
           SUM(cents*fraud) AS fraud_cents, SUM(cents*fraud*alert) AS hit_cents
    FROM hourly GROUP BY day, channel
), days AS (SELECT DISTINCT day FROM activity),
types AS (SELECT DISTINCT channel FROM activity)
SELECT d.day, t.channel, COALESCE(a.transactions,0) AS transactions,
       COALESCE(a.cases,0) AS cases, COALESCE(a.alerts,0) AS alerts,
       COALESCE(a.hits,0) AS hits, COALESCE(a.flags,0) AS flags,
       COALESCE(a.flag_hits,0) AS flag_hits, COALESCE(a.fraud_cents,0) AS fraud_cents,
       COALESCE(a.hit_cents,0) AS hit_cents
FROM days d CROSS JOIN types t
LEFT JOIN activity a ON a.day=d.day AND a.channel=t.channel;

CREATE VIEW busy_days AS
WITH daily AS (
    SELECT day, SUM(alerts) AS alerts, SUM(hits) AS hits
    FROM summary WHERE day <= (SELECT MAX(step)/24 FROM hourly)
    GROUP BY day
), ranked AS (
    SELECT *, DENSE_RANK() OVER (ORDER BY alerts DESC) AS workload_rank,
           alerts - LAG(alerts) OVER (ORDER BY day) AS change_from_prior_day
    FROM daily
)
SELECT * FROM ranked WHERE alerts > (SELECT AVG(alerts) FROM daily);