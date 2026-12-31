-- Rows and md5 of the ordered rows, whole rows included (party ids, parser_version).
SET default_transaction_read_only = on;
SELECT 'party' AS what, count(*), md5(string_agg(md5(t::text), '' ORDER BY party_id)) FROM core.party t
UNION ALL SELECT 'artwork_acquisition', count(*), md5(string_agg(md5(t::text), '' ORDER BY artwork_id, seq)) FROM core.artwork_acquisition t
UNION ALL SELECT 'provenance_event', count(*), md5(string_agg(md5(t::text), '' ORDER BY artwork_id, seq)) FROM core.provenance_event t
UNION ALL SELECT 'artwork_doc', count(*), md5(string_agg(md5(t::text), '' ORDER BY artwork_id)) FROM core.artwork_doc t;
