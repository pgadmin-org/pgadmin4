CREATE FOREIGN TABLE public.ft_generated_virtual(
    col1 bigint,
    col_stored bigint GENERATED ALWAYS AS (col1 * 2) STORED,
    col_virtual bigint GENERATED ALWAYS AS (col1) VIRTUAL
)
    SERVER test_fs_for_ft_virtual;

ALTER FOREIGN TABLE public.ft_generated_virtual
    OWNER TO <OWNER>;
