-- 100,000 items. Payload ≈ 200 bytes so a cache entry is a realistic size.
DROP TABLE IF EXISTS items;
CREATE TABLE items (
  id      integer PRIMARY KEY,
  name    text    NOT NULL,
  payload text    NOT NULL
);
INSERT INTO items (id, name, payload)
SELECT g,
       'item-' || g,
       repeat(md5(g::text), 6)        -- 32 chars × 6 = 192 chars
FROM generate_series(1, 100000) AS g;
ANALYZE items;
SELECT count(*) AS items_seeded FROM items;
