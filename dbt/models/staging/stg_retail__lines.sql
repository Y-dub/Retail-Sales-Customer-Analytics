-- One row per raw transaction line, typed, in file order.
-- InvoiceDate is m/d/yyyy h:mm in the source file.

with raw as (
    select *
    from read_csv(
        '{{ var("raw_path") }}',
        header = true,
        encoding = 'latin-1',
        types = {
            'InvoiceNo': 'VARCHAR', 'StockCode': 'VARCHAR', 'Description': 'VARCHAR',
            'Quantity': 'INTEGER', 'InvoiceDate': 'VARCHAR', 'UnitPrice': 'DOUBLE',
            'CustomerID': 'DOUBLE', 'Country': 'VARCHAR'
        }
    )
)

select
    row_number() over () as line_id,
    "InvoiceNo"                                        as invoice_no,
    "StockCode"                                        as stock_code,
    "Description"                                      as description,
    "Quantity"                                         as quantity,
    strptime("InvoiceDate", '%m/%d/%Y %H:%M')          as invoiced_at,
    "UnitPrice"                                        as unit_price,
    cast("CustomerID" as integer)                      as customer_id,
    "Country"                                          as country,
    "Quantity" * "UnitPrice"                           as line_value,
    starts_with(coalesce("InvoiceNo", ''), 'C')        as is_cancellation
from raw
