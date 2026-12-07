import sqlite3

from demo.library_transfer.conversation.packets import Collection


def test_normalized_publisher_offsets_resolve_to_unique_original_characters():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE docs(domain,id,body)")
    db.execute("INSERT INTO docs VALUES(?,?,?)", ("govt", "p", "Opening.   Period\n\n\t  and  value. Afterwards."))
    coll = Collection(db, "govt")
    ident, lo, hi = coll.original_span("p-10-26", "Period and value.")
    assert ident == "p"
    assert db.execute("SELECT body FROM docs").fetchone()[0][lo:hi] == "Period\n\n\t  and  value."
    db.close()
