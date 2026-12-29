-- Type: range_type_$%{}[]()&*^!@"'`\/#

-- DROP TYPE IF EXISTS public."range_type_$%{}[]()&*^!@""'`\/#";

CREATE TYPE public."range_type_$%{}[]()&*^!@""'`\/#" AS RANGE
(
    SUBTYPE=bool,
    SUBTYPE_OPCLASS = bool_ops,
    MULTIRANGE_TYPE_NAME = "multirange schema".multirange_type
);

ALTER TYPE public."range_type_$%{}[]()&*^!@""'`\/#"
    OWNER TO <OWNER>;

COMMENT ON TYPE public."range_type_$%{}[]()&*^!@""'`\/#"
    IS 'multirange type in another schema';
