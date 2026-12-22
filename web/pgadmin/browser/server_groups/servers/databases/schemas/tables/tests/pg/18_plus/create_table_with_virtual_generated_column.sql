-- Table: public.table_generated_virtual

-- DROP TABLE IF EXISTS public.table_generated_virtual;

CREATE TABLE IF NOT EXISTS public.table_generated_virtual
(
    col_a integer,
    col_stored integer GENERATED ALWAYS AS ((col_a * 2)) STORED,
    col_virtual integer GENERATED ALWAYS AS ((col_a * 3)) VIRTUAL
)

TABLESPACE pg_default;

ALTER TABLE IF EXISTS public.table_generated_virtual
    OWNER to <OWNER>;
