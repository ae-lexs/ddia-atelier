# queries/

The five baseline questions of the chapter 3 experiment, written by hand against each model:

1. One artwork, everything about it
2. Artworks that share a donor
3. Two hops through shared artists or donors
4. Group by period
5. A provenance chain

One file per question, `q1_one_artwork.sql` to `q5_provenance.sql`; the queries are part of the experiment, and Alexis writes them. Run one with `make query FILE=queries/q1_one_artwork.sql`. See `docs/RELATIONAL-DESIGN.md` for how each question reads on the relational model.
