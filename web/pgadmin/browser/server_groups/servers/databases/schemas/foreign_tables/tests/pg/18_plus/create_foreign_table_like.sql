-- FOREIGN TABLE: public.ft_like

-- DROP FOREIGN TABLE IF EXISTS public.ft_like;

CREATE FOREIGN TABLE IF NOT EXISTS public.ft_like(
    col1 bigint NOT NULL DEFAULT 42,
    col2 text COLLATE pg_catalog."default",
    col3 integer
)
    SERVER test_fs_for_ft_like;

ALTER FOREIGN TABLE public.ft_like
    OWNER TO <OWNER>;

ALTER FOREIGN TABLE public.ft_like
    ADD CONSTRAINT ft_like_src_col1_check CHECK (col1 > 0);
