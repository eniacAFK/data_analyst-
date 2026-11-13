-- Заполнение номинального справочника дат: 2025-01-01 .. 2030-12-31.
-- Скрипт идемпотентен: dim_date — ReplacingMergeTree с ключом date_id.

INSERT INTO dim_date (date_id, date, month, day_of_week)
SELECT
    toUInt32(toYYYYMMDD(d)) AS date_id,
    d                       AS date,
    toMonth(d)              AS month,
    toDayOfWeek(d)          AS day_of_week
FROM
(
    SELECT toDate('2025-01-01') + number AS d
    FROM numbers(dateDiff('day', toDate('2025-01-01'), toDate('2031-01-01')))
);
