-- Classification must neither drop nor duplicate lines.
select (select count(*) from {{ ref('stg_retail__lines') }}) as raw_lines,
       (select count(*) from {{ ref('int_lines_classified') }}) as classified_lines
where raw_lines <> classified_lines
