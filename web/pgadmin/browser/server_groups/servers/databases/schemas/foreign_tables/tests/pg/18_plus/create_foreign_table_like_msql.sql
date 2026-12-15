CREATE FOREIGN TABLE public.ft_like(
    LIKE public.ft_like_src INCLUDING CONSTRAINTS INCLUDING DEFAULTS,
    col3 integer
)
    SERVER test_fs_for_ft_like;

ALTER FOREIGN TABLE public.ft_like
    OWNER TO <OWNER>;
