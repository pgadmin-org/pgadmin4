-- Table: public.table_with_sub_partition_$%{}[]()&*^!@"'`\/#

-- DROP TABLE IF EXISTS public."table_with_sub_partition_$%{}[]()&*^!@""'`\/#";

CREATE TABLE IF NOT EXISTS public."table_with_sub_partition_$%{}[]()&*^!@""'`\/#"
(
    id integer,
    status text COLLATE pg_catalog."default",
    arr numeric
) PARTITION BY RANGE (arr);

ALTER TABLE IF EXISTS public."table_with_sub_partition_$%{}[]()&*^!@""'`\/#"
    OWNER to <OWNER>;

-- Partitions SQL

CREATE TABLE public."cust_arr_small PARTITION" PARTITION OF public."table_with_sub_partition_$%{}[]()&*^!@""'`\/#"
    FOR VALUES FROM ('20') TO ('25')
    PARTITION BY LIST (status);

ALTER TABLE IF EXISTS public."cust_arr_small PARTITION"
    OWNER to <OWNER>;
