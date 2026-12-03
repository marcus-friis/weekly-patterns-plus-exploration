CREATE OR REPLACE TABLE prism_normals AS
SELECT
    c.CELL_ID,
    EXTRACT(MONTH FROM n.DATE)::INTEGER AS MONTH,
    EXTRACT(DAY FROM n.DATE)::INTEGER AS DAY,
    n.TMIN AS TMIN,
    n.TMEAN AS TMEAN,
    n.TMAX AS TMAX
FROM read_parquet('data/prism/prism_normals/*.parquet') n
JOIN prism_cells c
  ON n.ROW = c.ROW
 AND n.COL = c.COL;

CREATE OR REPLACE TABLE prism_t_daily AS
WITH d AS (
    SELECT
        c.CELL_ID,
        date AS DATE,
        EXTRACT(MONTH FROM date) AS MONTH,
        EXTRACT(DAY FROM date) AS DAY,
        tmin AS TMIN,
        tmean AS TMEAN,
        tmax AS TMAX
    FROM read_parquet('data/prism/prism_daily/*.parquet') p
    JOIN prism_cells c
      ON p.ROW = c.ROW
     AND p.COL = c.COL
)
SELECT
    d.CELL_ID,
    d.DATE,
    d.TMIN,
    d.TMEAN,
    d.TMAX,
    n.TMIN AS TMIN_NORM,
    n.TMEAN AS TMEAN_NORM,
    n.TMAX AS TMAX_NORM
FROM d
LEFT JOIN prism_normals n
  ON d.CELL_ID = n.CELL_ID
 AND d.MONTH = n.MONTH
 AND d.DAY = n.DAY
ORDER BY d.DATE, d.CELL_ID;

CREATE OR REPLACE TABLE prism_t_weekly AS
SELECT
    CELL_ID,
    DATE_TRUNC('week', DATE)::TIMESTAMP AS DATE_RANGE_START,                      -- Monday
    (DATE_TRUNC('week', DATE) + INTERVAL 6 DAY)::TIMESTAMP AS DATE_RANGE_END,     -- Sunday
    AVG(TMEAN) AS AVG_TMEAN,
    AVG(TMIN)  AS AVG_TMIN,
    AVG(TMAX)  AS AVG_TMAX,
    AVG(TMEAN - TMEAN_NORM) AS AVG_TMEAN_ANOM,
    AVG(TMIN  - TMIN_NORM)  AS AVG_TMIN_ANOM,
    AVG(TMAX  - TMAX_NORM)  AS AVG_TMAX_ANOM,
    COUNT(*) AS NUM_TEMPERATURE_DAYS
FROM prism_t_daily
GROUP BY CELL_ID, DATE_TRUNC('week', DATE);


CREATE OR REPLACE TABLE cbg_t_weekly AS
SELECT
    bgpc.GEOID,
    t.DATE_RANGE_START,
    t.DATE_RANGE_END,
    SUM(bgpc.BG_WEIGHT * t.AVG_TMEAN) AS AVG_TMEAN,
    SUM(bgpc.BG_WEIGHT * t.AVG_TMIN) AS AVG_TMIN,
    SUM(bgpc.BG_WEIGHT * t.AVG_TMAX) AS AVG_TMAX,
    SUM(bgpc.BG_WEIGHT * t.AVG_TMEAN_ANOM) AS AVG_TMEAN_ANOM,
    SUM(bgpc.BG_WEIGHT * t.AVG_TMIN_ANOM) AS AVG_TMIN_ANOM,
    SUM(bgpc.BG_WEIGHT * t.AVG_TMAX_ANOM) AS AVG_TMAX_ANOM,
    SUM(bgpc.BG_WEIGHT) AS TEMPERATURE_COVERAGE
FROM cbg_prism_cells bgpc
JOIN prism_t_weekly t USING (CELL_ID)
GROUP BY 1,2,3;
