SELECT currency AS id, count(*) AS invoices, sum(gross_cents) AS gross_cents
FROM billing.invoices WHERE state='POSTED' GROUP BY currency;
