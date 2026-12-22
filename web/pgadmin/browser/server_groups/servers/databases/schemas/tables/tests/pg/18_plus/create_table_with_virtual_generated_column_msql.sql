CREATE TABLE public.table_generated_virtual
(
    col_a integer,
    col_stored integer GENERATED ALWAYS AS (col_a * 2) STORED,
    col_virtual integer GENERATED ALWAYS AS (col_a * 3) VIRTUAL
);

ALTER TABLE IF EXISTS public.table_generated_virtual
    OWNER to <OWNER>;
