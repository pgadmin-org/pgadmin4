-- Column: public.ft_virtual_generated.col_virtual

-- ALTER FOREIGN TABLE IF EXISTS public.ft_virtual_generated DROP COLUMN IF EXISTS col_virtual;

ALTER FOREIGN TABLE IF EXISTS public.ft_virtual_generated
    ADD COLUMN col_virtual bigint GENERATED ALWAYS AS ((1000 + 1)) VIRTUAL;

COMMENT ON COLUMN public.ft_virtual_generated.col_virtual
    IS 'test comment';
