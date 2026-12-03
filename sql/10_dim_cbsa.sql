CREATE OR REPLACE TABLE cbsa_geo AS
SELECT *
FROM ST_Read('data/tl_2025_us_cbsa/tl_2025_us_cbsa.shp');


CREATE OR REPLACE TABLE cbsa_counties AS
SELECT
    "CBSA Code" AS CBSAFP,
    "CBSA Title" AS CBSA_TITLE,
    CASE "Metropolitan/Micropolitan Statistical Area"
        WHEN 'Metropolitan Statistical Area' THEN 'Metropolitan'
        WHEN 'Micropolitan Statistical Area' THEN 'Micropolitan'
    END AS CBSA_TYPE,
    NULLIF("CSA Code", '') AS CSAFP,
    NULLIF("CSA Title", '') AS CSA_TITLE,
    "FIPS State Code" AS STATEFP,
    "FIPS County Code" AS COUNTYFP,
    "FIPS State Code" || "FIPS County Code" AS COUNTY_GEOID,
    "County/County Equivalent" AS COUNTY_NAME,
    "Central/Outlying County" = 'Central' AS IS_CENTRAL_COUNTY
FROM read_xlsx(
    'data/list1_2023.xlsx',
    range = 'A3:L2000',
    header = true,
    all_varchar = true
)
WHERE "CBSA Code" SIMILAR TO '[0-9]{5}';


CREATE OR REPLACE TABLE cbsa_estimates AS
SELECT
    CBSA::VARCHAR AS CBSAFP,
    POPESTIMATE2024 AS POP_2024,
    POPESTIMATE2025 AS POP_2025
FROM read_csv(
    'data/cbsa-est2025-alldata.csv',
    encoding = 'latin-1',
    header = true,
    types = {'CBSA': 'VARCHAR'}
)
WHERE LSAD IN (
    'Metropolitan Statistical Area',
    'Micropolitan Statistical Area'
);


CREATE OR REPLACE TABLE cbsa AS
WITH county_metadata AS (
    SELECT
        CBSAFP,
        any_value(CBSA_TYPE) AS CBSA_TYPE,
        any_value(CSAFP) AS CSAFP,
        any_value(CSA_TITLE) AS CSA_NAME
    FROM cbsa_counties
    GROUP BY CBSAFP
),
combined AS (
    SELECT
        g.CBSAFP,
        g.NAME AS CBSA_NAME,
        g.NAMELSAD AS CBSA_NAME_FULL,
        COALESCE(m.CSAFP, g.CSAFP) AS CSAFP,
        m.CSA_NAME,
        g.LSAD,
        m.CBSA_TYPE,
        e.POP_2024,
        e.POP_2025,
        g.GEOM
    FROM cbsa_geo g
    LEFT JOIN county_metadata m ON g.CBSAFP = m.CBSAFP
    LEFT JOIN cbsa_estimates e ON g.CBSAFP = e.CBSAFP
)
SELECT
    *,
    ROW_NUMBER() OVER (
        PARTITION BY LSAD
        ORDER BY POP_2025 DESC NULLS LAST, CBSAFP
    ) AS POP_RANK_IN_TYPE
FROM combined;
