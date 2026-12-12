-- FOREIGN TABLE: public.ft_like_src

-- DROP FOREIGN TABLE IF EXISTS public.ft_like_src;

CREATE FOREIGN TABLE IF NOT EXISTS public.ft_like_src(
    col1 bigint NOT NULL DEFAULT 42,
    col2 text COLLATE pg_catalog."default"
)
    SERVER test_fs_for_ft_like;

ALTER FOREIGN TABLE public.ft_like_src
    OWNER TO <OWNER>;

ALTER FOREIGN TABLE public.ft_like_src
    ADD CONSTRAINT ft_like_src_col1_check CHECK (col1 > 0);
