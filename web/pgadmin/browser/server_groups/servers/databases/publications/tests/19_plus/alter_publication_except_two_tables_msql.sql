ALTER PUBLICATION test_publication_except
    SET ALL TABLES EXCEPT (TABLE ONLY public.test_table_pub_except_1, TABLE ONLY public.test_table_pub_except_2), ALL SEQUENCES;