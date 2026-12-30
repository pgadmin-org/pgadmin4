-- FUNCTION: public.Function5_$%{}[]()&*^!@"'`\/#()

-- DROP FUNCTION IF EXISTS public."Function5_$%{}[]()&*^!@""'`\/#"();

CREATE OR REPLACE FUNCTION public."Function5_$%{}[]()&*^!@""'`\/#"(
	)
    RETURNS integer
    LANGUAGE 'sql'
    COST 100
    VOLATILE SECURITY DEFINER PARALLEL UNSAFE
    SET search_path=''
AS $BODY$
select 2;
$BODY$;

ALTER FUNCTION public."Function5_$%{}[]()&*^!@""'`\/#"()
    OWNER TO <OWNER>;
