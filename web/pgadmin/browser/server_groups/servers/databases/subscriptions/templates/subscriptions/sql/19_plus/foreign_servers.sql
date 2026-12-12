SELECT fs.srvname
FROM pg_catalog.pg_foreign_server fs
JOIN pg_catalog.pg_foreign_data_wrapper fdw ON fdw.oid = fs.srvfdw
WHERE fdw.fdwconnection <> 0
ORDER BY fs.srvname;
