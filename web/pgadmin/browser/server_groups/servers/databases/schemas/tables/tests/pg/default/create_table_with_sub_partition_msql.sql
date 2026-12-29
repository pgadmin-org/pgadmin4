CREATE TABLE public."table_with_sub_partition_$%{}[]()&*^!@""'`\/#"
(
    id integer,
    status text,
    arr numeric
) PARTITION BY RANGE (arr);

ALTER TABLE IF EXISTS public."table_with_sub_partition_$%{}[]()&*^!@""'`\/#"
    OWNER to <OWNER>;

CREATE TABLE public."cust_arr_small PARTITION" PARTITION OF public."table_with_sub_partition_$%{}[]()&*^!@""'`\/#"
    FOR VALUES FROM (20) TO (25)
    PARTITION BY LIST (status);
